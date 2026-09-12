#!/usr/bin/env python3
"""Validate all resume records and campaign parameters before emitting any keys."""
import json
import math
import os
from pathlib import Path
import sys

from analyze_results import (fail, read_json, read_jsonl,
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
                if not math.isfinite(parsed) or not 0 < parsed <= 3600:
                    fail(f"invalid duration: {field}")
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
    status = ("measurement" if config["warmup_seconds"] >= 1 and
              config["measured_seconds"] >= 3 else "smoke")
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
        for row in rows:
            if row["seed"] != config["seed"]:
                fail(f"{path}: seed differs from campaign")
            if not 1 <= row["repetition"] <= config["repetitions"]:
                fail(f"{path}: repetition outside campaign")
            if kind == "worker_pool":
                if (row["jobs_requested"] != config["worker_jobs"] or
                        row["workers_requested"] not in config["worker_counts"] or
                        row["queue_capacity"] != 64):
                    fail(f"{path}: worker parameters differ from campaign")
                key = (row["allocator"].removeprefix("hplf_"),
                       row["workers_requested"], row["repetition"])
            else:
                if (row["warmup_seconds"] != config["warmup_seconds"] or
                        row["duration_seconds"] != config["measured_seconds"]):
                    fail(f"{path}: durations differ from campaign")
                workload, threads = row["workload"], row["threads"]
                size, samples = row["fixed_size_bytes"], row["sample_every"]
                slots = config["burst_slots"] if workload == "burst" else config["live_slots"]
                if row["live_slots"] != slots:
                    fail(f"{path}: live-slot count differs from campaign")
                if kind == "trim":
                    allowed = (workload == "random" and threads == 8 and
                               size == 64 and samples == 0 and row["repetition"] == 1)
                elif kind == "latency":
                    allowed = (workload == "fixed" and size == 64 and
                               threads in config["latency_threads"] and
                               samples == config["sample_every"])
                else:
                    allowed = samples == 0 and (
                        (workload in ("fixed", "random", "mixed", "handoff") and
                         size == 64 and threads in config["core_threads"]) or
                        (workload == "fixed" and size in (16, 4096) and
                         threads in config["edge_threads"]) or
                        (workload in ("burst", "large", "ring", "churn", "queue") and
                         size == 64 and threads in config["edge_threads"]))
                if not allowed:
                    fail(f"{path}: cell is outside the saved campaign")
                variant = row["variant"].removeprefix("hplf_")
                key = ((variant,) if kind == "trim" else
                       (variant, workload, threads, row["repetition"], size, samples))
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
