#!/usr/bin/env python3
"""Validate all resume records and campaign parameters before emitting any keys."""
import json
import math
import os
from pathlib import Path
import sys

from analyze_results import (campaign_status, validate_campaign, fail, read_json, read_jsonl,
                             validate_benchmarks, validate_workers)

FIELDS = ("seed", "repetitions", "warmup_seconds", "measured_seconds",
          "live_slots", "burst_slots", "core_threads", "edge_threads",
          "latency_threads", "worker_counts", "worker_jobs", "sample_every")
THREAD_FIELDS = ("core_threads", "edge_threads", "latency_threads", "worker_counts")


def configuration(commit: str, values: list[str]) -> dict:
    if len(values) != len(FIELDS):
        fail("checkpoint requires all campaign parameters")
    result = {"commit": commit}
    for field, value in zip(FIELDS, values):
        try:
            if field in THREAD_FIELDS:
                if any(not item.isascii() or not item.isdecimal()
                       for item in value.split()):
                    fail(f"invalid thread list: {field}")
                parsed = [int(item) for item in value.split()]
                if (not parsed or len(set(parsed)) != len(parsed) or
                        any(count < 1 or count > 64 for count in parsed)):
                    fail(f"invalid thread list: {field}")
            elif field in ("warmup_seconds", "measured_seconds"):
                parsed = float(value)
                if not math.isfinite(parsed) or not 1e-9 <= parsed <= 3600:
                    fail(f"invalid duration: {field}")
                # Match the benchmark driver's conversion to whole nanoseconds.
                parsed = int(parsed * 1_000_000_000) / 1_000_000_000
            else:
                if not value.isascii() or not value.isdecimal():
                    fail(f"invalid unsigned integer: {field}")
                parsed = int(value)
                minimum = 0 if field == "seed" else 1
                maximum = 100000 if field in ("live_slots", "burst_slots") else 2**63 - 1
                if field == "seed":
                    maximum = 2**64 - 1
                if not minimum <= parsed <= maximum:
                    fail(f"out-of-range parameter: {field}")
        except ValueError:
            fail(f"invalid checkpoint parameter: {field}")
        result[field] = parsed
    for variable in ("GLIBC_TUNABLES", "MALLOC_CONF"):
        result[variable] = os.environ.get(variable, "")
    return result


def completed_rows(directory: Path, config: dict) -> list[tuple[str, str]]:
    completed = []
    status = campaign_status(config)
    for kind in ("throughput", "latency", "trim", "worker_pool"):
        path = directory / f"{kind}.jsonl"
        if not path.exists() or path.stat().st_size == 0:
            continue
        rows = read_jsonl(path)
        if kind == "worker_pool":
            validate_workers(path, rows, config["commit"], 1)
        else:
            validate_benchmarks(path, rows, config["commit"], status, 1,
                                kind == "latency", kind == "trim")
        validate_campaign(kind, rows, config, complete=False)
        for row in rows:
            if kind == "worker_pool":
                key = (row["allocator"].removeprefix("hplf_"),
                       row["workers_requested"], row["repetition"])
            else:
                variant = row["variant"].removeprefix("hplf_")
                key = ((variant,) if kind == "trim" else
                       (variant, row["workload"], row["threads"], row["repetition"],
                        row["fixed_size_bytes"], row["sample_every"]))
            completed.append((kind, ":".join(map(str, key))))
    return completed


def main() -> None:
    if len(sys.argv) != 4 + len(FIELDS):
        fail("usage: benchmark_checkpoint.py directory commit resume [campaign parameters]")
    directory, commit, resume = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
    config = configuration(commit, sys.argv[4:])
    path = directory / "run-config.json"
    if resume == "true":
        if read_json(path) != config:
            fail("resume configuration differs from saved campaign")
        # Validate everything first: a partial JSONL record must fail the command,
        # never leave the shell with a partially populated checkpoint.
        completed = completed_rows(directory, config)
        for kind, key in completed:
            print(f"{kind}\t{key}")
    elif resume == "false":
        with path.open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(config, stream, indent=2)
            stream.write("\n")
    else:
        fail("resume must be true or false")


if __name__ == "__main__":
    main()
