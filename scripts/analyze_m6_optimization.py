#!/usr/bin/env python3

import argparse
import csv
import json
import statistics
from pathlib import Path

from analyze_results import read_json, read_jsonl, validate_benchmarks


VARIANTS = ("libc", "jemalloc", "hplf_locked", "hplf_cached_mutex",
            "hplf_cached_atomic")


def fail(message: str) -> None:
    raise SystemExit(f"M6.2 analysis error: {message}")


def require_common(row: dict, commit: str, path: Path) -> None:
    if row.get("schema") != "hplf-benchmark-v1":
        fail(f"{path}: unexpected schema")
    if row.get("status") != "measurement" or row.get("exit_status") != 0:
        fail(f"{path}: unsuccessful measurement row")
    if row.get("commit") != commit or row.get("dirty") is not False:
        fail(f"{path}: source identity mismatch")
    if row.get("threads") != 8 or row.get("seed") != 20260912:
        fail(f"{path}: thread or seed mismatch")
    if row.get("warmup_seconds") != 1.0 or row.get("duration_seconds") != 3.0:
        fail(f"{path}: duration mismatch")
    if row.get("live_slots") != 4096 or row.get("fixed_size_bytes") != 64:
        fail(f"{path}: allocation parameter mismatch")
    if row.get("variant") not in VARIANTS:
        fail(f"{path}: unexpected allocator variant")


def select_baseline(rows: list[dict], kind: str) -> list[dict]:
    selected = []
    for row in rows:
        if row.get("threads") != 8 or row.get("fixed_size_bytes") != 64:
            continue
        if kind == "throughput" and row.get("workload") in ("fixed", "random"):
            selected.append(row)
        elif kind == "latency" and row.get("workload") == "fixed":
            selected.append(row)
        elif kind == "trim" and row.get("workload") == "random":
            selected.append(row)
    return selected


def validate_timing(rows: list[dict], commit: str, path: Path,
                    workloads: tuple[str, ...], sample_every: int) -> None:
    expected_count = len(VARIANTS) * len(workloads) * 5
    if len(rows) != expected_count:
        fail(f"{path}: expected {expected_count} rows, found {len(rows)}")
    validate_benchmarks(path, rows, commit, "measurement", 5,
                        sampled=sample_every != 0)
    keys = set()
    for row in rows:
        require_common(row, commit, path)
        if row.get("workload") not in workloads:
            fail(f"{path}: unexpected workload")
        if row.get("sample_every") != sample_every:
            fail(f"{path}: sample interval mismatch")
        if row.get("trim_attempted") is not False:
            fail(f"{path}: timing row attempted trim")
        repetition = row.get("repetition")
        if repetition not in range(1, 6):
            fail(f"{path}: invalid repetition")
        key = (row["variant"], row["workload"], repetition)
        if key in keys:
            fail(f"{path}: duplicate timing cell {key}")
        keys.add(key)
        if sample_every == 0 and row.get("sample_count") is not None:
            fail(f"{path}: throughput row sampled latency")
        if sample_every != 0 and not row.get("sample_count"):
            fail(f"{path}: latency row has no samples")


def validate_trim(rows: list[dict], commit: str, path: Path) -> None:
    if len(rows) != len(VARIANTS):
        fail(f"{path}: expected five rows, found {len(rows)}")
    validate_benchmarks(path, rows, commit, "measurement", 1,
                        sampled=False, require_trim=True)
    seen = set()
    for row in rows:
        require_common(row, commit, path)
        if row.get("workload") != "random" or row.get("repetition") != 1:
            fail(f"{path}: trim workload mismatch")
        if row.get("sample_every") != 0 or row.get("trim_attempted") is not True:
            fail(f"{path}: row is not an explicit trim probe")
        if row["variant"] in seen:
            fail(f"{path}: duplicate trim variant")
        seen.add(row["variant"])


def median_for(rows: list[dict], variant: str, workload: str,
               field: str) -> float:
    values = [float(row[field]) for row in rows
              if row["variant"] == variant and row["workload"] == workload]
    if len(values) != 5:
        fail(f"missing five values for {variant}/{workload}/{field}")
    return statistics.median(values)


def throughput(rows: list[dict], variant: str, workload: str) -> float:
    values = [row["calls_total"] * 1_000_000_000 / row["elapsed_ns"]
              for row in rows
              if row["variant"] == variant and row["workload"] == workload]
    if len(values) != 5:
        fail(f"missing five throughput values for {variant}/{workload}")
    return statistics.median(values)


def relative_median(rows: list[dict], variant: str, workload: str,
                    field: str | None = None) -> float:
    by_variant = {row["repetition"]: row for row in rows
                  if row["variant"] == variant and row["workload"] == workload}
    by_libc = {row["repetition"]: row for row in rows
               if row["variant"] == "libc" and row["workload"] == workload}
    if set(by_variant) != set(range(1, 6)) or set(by_libc) != set(range(1, 6)):
        fail(f"missing relative values for {variant}/{workload}/{field}")
    ratios = []
    for repetition in range(1, 6):
        variant_row = by_variant[repetition]
        libc_row = by_libc[repetition]
        if field is None:
            variant_value = (variant_row["calls_total"] * 1_000_000_000 /
                             variant_row["elapsed_ns"])
            libc_value = (libc_row["calls_total"] * 1_000_000_000 /
                          libc_row["elapsed_ns"])
        else:
            variant_value = float(variant_row[field])
            libc_value = float(libc_row[field])
        ratios.append(variant_value / libc_value)
    return statistics.median(ratios)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()

    baseline_environment = read_json(args.baseline / "environment.json")
    candidate_environment = read_json(args.candidate / "environment.json")
    baseline_commit = baseline_environment.get("commit")
    candidate_commit = candidate_environment.get("commit")
    if baseline_commit != candidate_environment.get("baseline_commit"):
        fail("candidate does not name the supplied baseline commit")
    if candidate_environment.get("dirty") is not False:
        fail("candidate environment is dirty")

    baseline_throughput = select_baseline(
        read_jsonl(args.baseline / "throughput.jsonl"), "throughput")
    baseline_latency = select_baseline(
        read_jsonl(args.baseline / "latency.jsonl"), "latency")
    baseline_trim = select_baseline(
        read_jsonl(args.baseline / "trim.jsonl"), "trim")
    candidate_throughput = read_jsonl(args.candidate / "throughput.jsonl")
    candidate_latency = read_jsonl(args.candidate / "latency.jsonl")
    candidate_trim = read_jsonl(args.candidate / "trim.jsonl")

    validate_timing(baseline_throughput, baseline_commit,
                    args.baseline / "throughput.jsonl", ("fixed", "random"), 0)
    validate_timing(candidate_throughput, candidate_commit,
                    args.candidate / "throughput.jsonl", ("fixed", "random"), 0)
    validate_timing(baseline_latency, baseline_commit,
                    args.baseline / "latency.jsonl", ("fixed",), 100)
    validate_timing(candidate_latency, candidate_commit,
                    args.candidate / "latency.jsonl", ("fixed",), 100)
    validate_trim(baseline_trim, baseline_commit, args.baseline / "trim.jsonl")
    validate_trim(candidate_trim, candidate_commit, args.candidate / "trim.jsonl")

    comparisons = []

    def add(metric: str, variant: str, baseline: float, candidate: float) -> None:
        comparisons.append({
            "metric": metric,
            "variant": variant,
            "baseline": baseline,
            "candidate": candidate,
            "percent_change": (candidate / baseline - 1.0) * 100.0
                               if baseline else None,
        })

    for variant in VARIANTS:
        for workload in ("fixed", "random"):
            add(f"{workload}_calls_per_second", variant,
                throughput(baseline_throughput, variant, workload),
                throughput(candidate_throughput, variant, workload))
            add(f"{workload}_throughput_relative_to_libc", variant,
                relative_median(baseline_throughput, variant, workload),
                relative_median(candidate_throughput, variant, workload))
        for field in ("allocation_latency_p99_ns", "free_latency_p99_ns"):
            add(field, variant,
                median_for(baseline_latency, variant, "fixed", field),
                median_for(candidate_latency, variant, "fixed", field))
            add(f"{field}_relative_to_libc", variant,
                relative_median(baseline_latency, variant, "fixed", field),
                relative_median(candidate_latency, variant, "fixed", field))
        baseline_row = next(row for row in baseline_trim
                            if row["variant"] == variant)
        candidate_row = next(row for row in candidate_trim
                             if row["variant"] == variant)
        add("trim_seconds", variant,
            baseline_row["trim_elapsed_ns"] / 1_000_000_000,
            candidate_row["trim_elapsed_ns"] / 1_000_000_000)
        add("trimmed_bytes", variant, baseline_row["trimmed_bytes"],
            candidate_row["trimmed_bytes"])
        add("post_trim_rss_bytes", variant, baseline_row["post_trim_rss_bytes"],
            candidate_row["post_trim_rss_bytes"])

    output_path = args.candidate / "comparison.csv"
    with output_path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, lineterminator="\n", fieldnames=(
            "metric", "variant", "baseline", "candidate", "percent_change"))
        writer.writeheader()
        writer.writerows(comparisons)
    validation = {
        "schema": "hplf-m6.2-validation-v1",
        "baseline_commit": baseline_commit,
        "candidate_commit": candidate_commit,
        "status": "valid",
        "throughput_rows_per_run": 50,
        "latency_rows_per_run": 25,
        "trim_rows_per_run": 5,
        "timing_repetitions": 5,
    }
    with (args.candidate / "validation.json").open(
            "w", encoding="utf-8", newline="\n") as output:
        json.dump(validation, output, indent=2)
        output.write("\n")
    print(f"validated M6.2 comparison in {args.candidate}")


if __name__ == "__main__":
    main()
