#!/usr/bin/env python3
"""Validate M6 raw records and derive CSV summaries plus dependency-free SVGs."""

from __future__ import annotations

import argparse
import csv
import html
import json
import math
import statistics
from collections import defaultdict
from pathlib import Path


VARIANT_ORDER = [
    "libc",
    "jemalloc",
    "hplf_locked",
    "hplf_cached_mutex",
    "hplf_cached_atomic",
]
COLORS = {
    "libc": "#4e79a7",
    "jemalloc": "#f28e2b",
    "hplf_locked": "#e15759",
    "hplf_cached_mutex": "#76b7b2",
    "hplf_cached_atomic": "#59a14f",
}


def fail(message: str) -> None:
    raise SystemExit(f"analysis error: {message}")


def read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        fail(f"cannot read {path}: {error}")
    if not isinstance(value, dict):
        fail(f"{path} must contain one JSON object")
    return value


def read_jsonl(path: Path) -> list[dict]:
    rows = []
    try:
        with path.open(encoding="utf-8") as stream:
            for line_number, line in enumerate(stream, 1):
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError as error:
                    fail(f"{path}:{line_number}: malformed JSON: {error}")
                if not isinstance(row, dict):
                    fail(f"{path}:{line_number}: row is not an object")
                row["_source_line"] = line_number
                rows.append(row)
    except OSError as error:
        fail(f"cannot read {path}: {error}")
    if not rows:
        fail(f"{path} contains no records")
    return rows


def require(row: dict, fields: list[str], source: str) -> None:
    missing = [field for field in fields if field not in row]
    if missing:
        fail(f"{source}: missing fields: {', '.join(missing)}")


def require_integer(row: dict, field: str, source: str, minimum: int = 0) -> None:
    require(row, [field], source)
    if type(row[field]) is not int or row[field] < minimum:
        fail(f"{source}: {field} must be an integer >= {minimum}")


def validate_common(row: dict, commit: str, source: str) -> None:
    require(row, ["commit", "dirty", "elapsed_ns", "exit_status"], source)
    if row["commit"] != commit:
        fail(f"{source}: commit {row['commit']!r} != environment commit {commit!r}")
    if row["dirty"] is not False:
        fail(f"{source}: dirty must be false")
    require_integer(row, "elapsed_ns", source, 1)
    require_integer(row, "exit_status", source)
    if row["exit_status"] != 0:
        fail(f"{source}: exit_status is not zero")


def benchmark_source(path: Path, row: dict) -> str:
    return f"{path}:{row['_source_line']}"


def validate_benchmarks(path: Path, rows: list[dict], commit: str,
                        expected_status: str, minimum_repetitions: int,
                        sampled: bool, require_trim: bool = False) -> None:
    groups: dict[tuple, list[dict]] = defaultdict(list)
    inputs: dict[tuple, tuple] = {}
    required = [
        "schema", "status", "variant", "variant_version", "workload",
        "threads", "seed", "repetition", "warmup_seconds",
        "duration_seconds", "live_slots", "calls_total",
        "completed_operations", "trace_checksum", "checksum",
        "sample_every", "trim_attempted", "trim_elapsed_ns",
        "peak_rss_bytes", "post_free_rss_bytes", "post_trim_rss_bytes",
        "fixed_size_bytes", "queue_only", "malloc_calls", "calloc_calls",
        "realloc_calls", "free_calls", "trimmed_bytes", "sample_count",
        "baseline_rss_bytes", "baseline_virtual_bytes", "peak_virtual_bytes",
        "post_free_virtual_bytes", "post_trim_virtual_bytes",
    ]
    for row in rows:
        source = benchmark_source(path, row)
        require(row, required, source)
        validate_common(row, commit, source)
        if row["schema"] != "hplf-benchmark-v1":
            fail(f"{source}: unexpected schema")
        if row["status"] != expected_status:
            fail(f"{source}: expected status {expected_status!r}")
        if row["variant"] not in VARIANT_ORDER:
            fail(f"{source}: unknown variant {row['variant']!r}")
        if not isinstance(row["variant_version"], str) or not row["variant_version"]:
            fail(f"{source}: missing allocator version")
        for field in ("threads", "repetition", "live_slots", "fixed_size_bytes",
                      "completed_operations"):
            require_integer(row, field, source, 1)
        for field in ("seed", "sample_every", "calls_total", "malloc_calls",
                      "calloc_calls", "realloc_calls", "free_calls", "trimmed_bytes"):
            require_integer(row, field, source)
        if row["calls_total"] != sum(row[field] for field in
                                     ("malloc_calls", "calloc_calls",
                                      "realloc_calls", "free_calls")):
            fail(f"{source}: allocator call counts do not sum to calls_total")
        if row["workload"] not in {
                "fixed", "random", "mixed", "burst", "large",
                "handoff", "ring", "churn", "queue"}:
            fail(f"{source}: unknown workload")
        if type(row["queue_only"]) is not bool or (
                row["queue_only"] != (row["workload"] == "queue")):
            fail(f"{source}: queue_only does not match workload")
        for field in ("warmup_seconds", "duration_seconds"):
            value = row[field]
            if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
                fail(f"{source}: {field} must be finite and positive")
        if expected_status == "measurement" and (
                row["warmup_seconds"] < 1 or row["duration_seconds"] < 3):
            fail(f"{source}: measurement duration is below the protocol minimum")
        if row["elapsed_ns"] < round(row["duration_seconds"] * 1_000_000_000):
            fail(f"{source}: elapsed_ns is shorter than the measured duration")
        # Summaries deliberately group only by workload/threads/size. Reject input
        # differences that would otherwise be silently merged or compared.
        input_key = (row["workload"], row["threads"], row["fixed_size_bytes"])
        signature = tuple(row[field] for field in (
            "seed", "live_slots", "warmup_seconds", "duration_seconds",
            "sample_every", "trace_checksum"))
        if inputs.setdefault(input_key, signature) != signature:
            fail(f"{source}: incompatible inputs or trace checksum for {input_key}")
        if row["completed_operations"] <= 0:
            fail(f"{source}: completed operation count must be positive")
        if row["queue_only"] is True:
            if row["calls_total"] != 0:
                fail(f"{source}: queue-only control unexpectedly called an allocator")
        elif row["calls_total"] <= 0:
            fail(f"{source}: allocator call count must be positive")
        if not isinstance(row["trace_checksum"], str) or not row["trace_checksum"]:
            fail(f"{source}: trace checksum is missing")
        if not isinstance(row["checksum"], str) or not row["checksum"]:
            fail(f"{source}: payload checksum is missing")
        for field in ("baseline_rss_bytes", "baseline_virtual_bytes",
                      "peak_rss_bytes", "peak_virtual_bytes",
                      "post_free_rss_bytes", "post_free_virtual_bytes"):
            require_integer(row, field, source)
        if require_trim:
            if row["trim_attempted"] is not True:
                fail(f"{source}: trim probe did not attempt trim")
            for field in ("trim_elapsed_ns", "post_trim_rss_bytes",
                          "post_trim_virtual_bytes"):
                require_integer(row, field, source)
        elif (row["trim_attempted"] is not False or
              row["trim_elapsed_ns"] is not None or row["trimmed_bytes"] != 0 or
              row["post_trim_rss_bytes"] is not None or
              row["post_trim_virtual_bytes"] is not None):
            fail(f"{source}: timing row unexpectedly includes trim")
        if sampled:
            require(row, [
                "allocation_sample_count", "allocation_latency_p50_ns",
                "allocation_latency_p95_ns", "allocation_latency_p99_ns",
                "free_sample_count", "free_latency_p50_ns",
                "free_latency_p95_ns", "free_latency_p99_ns",
            ], source)
            if row["sample_every"] <= 0:
                fail(f"{source}: sampled row has no sample interval")
            for field in (
                "allocation_sample_count", "allocation_latency_p50_ns",
                "allocation_latency_p95_ns", "allocation_latency_p99_ns",
                "free_sample_count", "free_latency_p50_ns",
                "free_latency_p95_ns", "free_latency_p99_ns",
            ):
                require_integer(row, field, source, 1)
            require_integer(row, "sample_count", source, 1)
            if row.get("latency_method") == "histogram-512-v1":
                if row["allocation_sample_count"] != row["free_sample_count"]:
                    fail(f"{source}: unequal sample pair counts")
                # Each worker may end with fewer than one interval left over.
                remaining = (row["completed_operations"] -
                             row["allocation_sample_count"] * row["sample_every"])
                if not 0 <= remaining <= row["threads"] * (row["sample_every"] - 1):
                    fail(f"{source}: samples do not span the operation count")
            if row["sample_count"] != (
                    row["allocation_sample_count"] + row["free_sample_count"]):
                fail(f"{source}: sample counts do not sum")
            for operation in ("allocation", "free"):
                values = [row[f"{operation}_latency_{p}_ns"]
                          for p in ("p50", "p95", "p99")]
                if values != sorted(values):
                    fail(f"{source}: latency percentiles are out of order")
        elif row["sample_every"] != 0 or row["sample_count"] is not None:
            fail(f"{source}: throughput row unexpectedly samples latency")

        key = (row["variant"], row["workload"], row["threads"],
               row["fixed_size_bytes"], row["seed"], row["live_slots"],
               row["sample_every"])
        groups[key].append(row)

    for key, group in groups.items():
        repetitions = [row["repetition"] for row in group]
        if len(group) < minimum_repetitions:
            fail(f"{path}: cell {key} has only {len(group)} repetitions")
        if len(set(repetitions)) != len(repetitions):
            fail(f"{path}: cell {key} has duplicate repetitions")


def validate_workers(path: Path, rows: list[dict], commit: str,
                     minimum_repetitions: int) -> None:
    groups: dict[tuple, list[dict]] = defaultdict(list)
    checksums: dict[tuple, set[tuple[str, str]]] = defaultdict(set)
    inputs: dict[int, tuple] = {}
    required = [
        "schema", "status", "allocator", "allocator_version", "repetition",
        "workers_requested", "jobs_requested", "jobs_produced",
        "jobs_consumed", "queue_capacity", "seed", "expected_checksum",
        "checksum", "duplicate_jobs", "invalid_jobs", "missing_jobs",
        "abandoned_jobs", "trim_attempted", "workers_started",
        "allocation_failure_at", "thread_failure_at",
    ]
    for row in rows:
        source = benchmark_source(path, row)
        require(row, required, source)
        validate_common(row, commit, source)
        if row["schema"] != "hplf-worker-pool-v1" or row["status"] != "ok":
            fail(f"{source}: worker-pool run did not succeed")
        if row["allocator"] not in VARIANT_ORDER:
            fail(f"{source}: unknown allocator {row['allocator']!r}")
        if not isinstance(row["allocator_version"], str) or not row["allocator_version"]:
            fail(f"{source}: missing allocator version")
        for field in ("repetition", "workers_requested", "workers_started",
                      "jobs_requested", "jobs_produced", "jobs_consumed",
                      "queue_capacity"):
            require_integer(row, field, source, 1)
        for field in ("seed", "duplicate_jobs", "invalid_jobs", "missing_jobs",
                      "abandoned_jobs"):
            require_integer(row, field, source)
        if row["workers_started"] != row["workers_requested"]:
            fail(f"{source}: incomplete worker startup")
        if row["allocation_failure_at"] is not None or row["thread_failure_at"] is not None:
            fail(f"{source}: timing row enables fault injection")
        signature = tuple(row[field] for field in
                          ("seed", "jobs_requested", "queue_capacity"))
        if inputs.setdefault(row["workers_requested"], signature) != signature:
            fail(f"{source}: incompatible worker-pool inputs")
        if row["jobs_requested"] <= 0 or row["jobs_produced"] != row["jobs_requested"]:
            fail(f"{source}: incomplete production")
        if row["jobs_consumed"] != row["jobs_requested"]:
            fail(f"{source}: incomplete consumption")
        if any(row[field] != 0 for field in (
                "duplicate_jobs", "invalid_jobs", "missing_jobs", "abandoned_jobs")):
            fail(f"{source}: worker-pool integrity counters are nonzero")
        if row["checksum"] != row["expected_checksum"]:
            fail(f"{source}: worker-pool checksum mismatch")
        if row["trim_attempted"] is not False:
            fail(f"{source}: worker timing row unexpectedly includes trim")
        key = (row["allocator"], row["workers_requested"], row["jobs_requested"],
               row["queue_capacity"], row["seed"])
        groups[key].append(row)
        trace_key = (row["workers_requested"], row["jobs_requested"],
                     row["queue_capacity"], row["seed"], row["repetition"])
        checksums[trace_key].add((row["expected_checksum"], row["checksum"]))
    for key, group in groups.items():
        repetitions = [row["repetition"] for row in group]
        if len(group) < minimum_repetitions:
            fail(f"{path}: cell {key} has only {len(group)} repetitions")
        if len(set(repetitions)) != len(repetitions):
            fail(f"{path}: cell {key} has duplicate repetitions")
    for key, values in checksums.items():
        if len(values) != 1:
            fail(f"{path}: allocators processed different worker input for {key}")


def campaign_status(config: dict) -> str:
    if config["warmup_seconds"] >= 1 and config["measured_seconds"] >= 3:
        return "measurement"
    return "smoke"


def campaign_config(directory: Path, environment: dict) -> dict:
    path = directory / "run-config.json"
    fields = ("commit", "warmup_seconds", "measured_seconds", "repetitions",
              "live_slots", "burst_slots", "sample_every")
    require(environment, list(fields), str(directory / "environment.json"))
    if path.exists():
        config = read_json(path)
        if any(config.get(k) != environment[k] for k in fields):
            fail(f"{path}: environment and campaign disagree")
    else:
        # The archived M6.1 campaign predates run-config.json. Its matrix is
        # recorded in command.txt. Never infer missing groups from observed rows.
        config = dict(environment, core_threads=[1, 2, 4, 8, 16],
                      edge_threads=[1, 8], latency_threads=[1, 8],
                      worker_counts=[1, 8], worker_jobs=100000, seed=20260912)
    for name in ("core_threads", "edge_threads", "latency_threads", "worker_counts"):
        values = config.get(name)
        if (not isinstance(values, list) or not values or
                any(type(n) is not int or not 1 <= n <= 64 for n in values) or
                len(values) != len(set(values))):
            fail(f"{path}: invalid {name}")
    for name in ("repetitions", "worker_jobs", "live_slots", "burst_slots", "sample_every"):
        require_integer(config, name, str(path), 1)
    require_integer(config, "seed", str(path))
    for name in ("warmup_seconds", "measured_seconds"):
        value = config[name]
        if type(value) not in (int, float) or not 0 < value <= 3600:
            fail(f"{path}: invalid {name}")
    return config


def campaign_cells(kind: str, config: dict) -> set[tuple]:
    if kind == "worker_pool":
        cells = {(workers, config["worker_jobs"], 64)
                 for workers in config["worker_counts"]}
    elif kind == "trim":
        cells = {("random", 8, 64, 0)}
    elif kind == "latency":
        cells = {("fixed", threads, 64, config["sample_every"])
                 for threads in config["latency_threads"]}
    elif kind == "throughput":
        cells = {(workload, threads, 64, 0)
                 for threads in config["core_threads"]
                 for workload in ("fixed", "random", "mixed", "handoff")}
        for threads in config["edge_threads"]:
            cells.update(("fixed", threads, size, 0) for size in (16, 4096))
            cells.update((workload, threads, 64, 0)
                         for workload in ("burst", "large", "ring", "churn", "queue"))
    else:
        fail(f"unknown campaign file: {kind}")
    return {(variant, *cell) for variant in VARIANT_ORDER for cell in cells}


def validate_campaign(kind: str, rows: list[dict], config: dict,
                      *, complete: bool) -> None:
    """Check the planned matrix. Only resume may accept unfinished cells."""
    cells = campaign_cells(kind, config)
    repetitions = 1 if kind == "trim" else config["repetitions"]
    seen = defaultdict(set)
    for row in rows:
        if row["seed"] != config["seed"]:
            fail(f"{kind}: seed differs from campaign")
        if kind == "worker_pool":
            key = (row["allocator"], row["workers_requested"],
                   row["jobs_requested"], row["queue_capacity"])
        else:
            slots = "burst_slots" if row["workload"] == "burst" else "live_slots"
            if (row["live_slots"] != config[slots] or
                    row["warmup_seconds"] != config["warmup_seconds"] or
                    row["duration_seconds"] != config["measured_seconds"]):
                fail(f"{kind}: slot count or duration differs from campaign")
            key = (row["variant"], row["workload"], row["threads"],
                   row["fixed_size_bytes"], row["sample_every"])
        repetition = row["repetition"]
        if key not in cells or not 1 <= repetition <= repetitions:
            fail(f"{kind}: cell {key} or repetition outside campaign")
        if repetition in seen[key]:
            fail(f"{kind}: duplicate repetition {repetition} for {key}")
        seen[key].add(repetition)
    if complete:
        for key in sorted(cells):
            if len(seen[key]) != repetitions:
                fail(f"{kind}: expected {repetitions} runs for {key}, found {len(seen[key])}")


def median(values: list[float]) -> float:
    return float(statistics.median(values))


def variant_key(name: str) -> int:
    return VARIANT_ORDER.index(name)


def throughput_value(row: dict) -> tuple[float, str]:
    seconds = row["elapsed_ns"] / 1_000_000_000.0
    if row["workload"] in {"random", "mixed"}:
        return row["calls_total"] / seconds, "calls/s"
    return row["completed_operations"] / seconds, "workload_operations/s"


def write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames,
                                lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def write_text_lf(path: Path, contents: str) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write(contents)


def summarize_throughput(rows: list[dict]) -> list[dict]:
    groups: dict[tuple, list[float]] = defaultdict(list)
    units = {}
    for row in rows:
        value, unit = throughput_value(row)
        key = (row["variant"], row["workload"], row["threads"],
               row["fixed_size_bytes"])
        groups[key].append(value)
        units[key] = unit
    medians = {key: median(values) for key, values in groups.items()}
    output = []
    for key in sorted(groups, key=lambda item: (item[1], item[3], item[2],
                                                variant_key(item[0]))):
        variant, workload, threads, fixed_size = key
        values = groups[key]
        baseline = medians.get((variant, workload, 1, fixed_size))
        libc = medians.get(("libc", workload, threads, fixed_size))
        value = medians[key]
        output.append({
            "variant": variant, "workload": workload, "threads": threads,
            "fixed_size_bytes": fixed_size,
            "repetitions": len(values), "unit": units[key],
            "median": f"{value:.6f}", "minimum": f"{min(values):.6f}",
            "maximum": f"{max(values):.6f}",
            "scaling_vs_1_thread": "" if baseline is None else f"{value / baseline:.6f}",
            "efficiency": "" if baseline is None else f"{value / baseline / threads:.6f}",
            "speedup_vs_libc": "" if libc is None else f"{value / libc:.6f}",
        })
    return output


def summarize_latency(rows: list[dict]) -> list[dict]:
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for row in rows:
        groups[(row["variant"], row["workload"], row["threads"],
                row["fixed_size_bytes"])].append(row)
    output = []
    for key in sorted(groups, key=lambda item: (item[1], item[3], item[2],
                                                variant_key(item[0]))):
        variant, workload, threads, fixed_size = key
        group = groups[key]
        record = {"variant": variant, "workload": workload, "threads": threads,
                  "fixed_size_bytes": fixed_size,
                  "repetitions": len(group),
                  "allocation_samples_total": sum(r["allocation_sample_count"] for r in group),
                  "free_samples_total": sum(r["free_sample_count"] for r in group)}
        for operation in ("allocation", "free"):
            for percentile in ("p50", "p95", "p99"):
                field = f"{operation}_latency_{percentile}_ns"
                record[f"median_run_{field}"] = f"{median([r[field] for r in group]):.3f}"
        output.append(record)
    return output


def summarize_memory(rows: list[dict]) -> list[dict]:
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for row in rows:
        groups[(row["variant"], row["workload"], row["threads"],
                row["fixed_size_bytes"])].append(row)
    fields = [
        "baseline_rss_bytes", "peak_rss_bytes", "post_free_rss_bytes",
        "post_trim_rss_bytes", "baseline_virtual_bytes", "peak_virtual_bytes",
        "post_free_virtual_bytes", "post_trim_virtual_bytes",
    ]
    output = []
    for key in sorted(groups, key=lambda item: (item[1], item[3], item[2],
                                                variant_key(item[0]))):
        variant, workload, threads, fixed_size = key
        group = groups[key]
        record = {"variant": variant, "workload": workload, "threads": threads,
                  "fixed_size_bytes": fixed_size,
                  "repetitions": len(group)}
        for field in fields:
            values = [r[field] for r in group if r[field] is not None]
            record[f"median_{field}"] = "" if not values else f"{median(values):.0f}"
        output.append(record)
    return output


def summarize_workers(rows: list[dict]) -> list[dict]:
    groups: dict[tuple, list[float]] = defaultdict(list)
    for row in rows:
        rate = row["jobs_consumed"] / (row["elapsed_ns"] / 1_000_000_000.0)
        groups[(row["allocator"], row["workers_requested"])].append(rate)
    output = []
    for key in sorted(groups, key=lambda item: (item[1], variant_key(item[0]))):
        allocator, workers = key
        values = groups[key]
        output.append({"allocator": allocator, "workers": workers,
                       "repetitions": len(values), "unit": "jobs/s",
                       "median": f"{median(values):.6f}",
                       "minimum": f"{min(values):.6f}",
                       "maximum": f"{max(values):.6f}"})
    return output


def summarize_trim(rows: list[dict]) -> list[dict]:
    output = []
    for row in sorted(rows, key=lambda item: variant_key(item["variant"])):
        output.append({
            "variant": row["variant"], "workload": row["workload"],
            "threads": row["threads"], "fixed_size_bytes": row["fixed_size_bytes"],
            "trimmed_bytes": row["trimmed_bytes"],
            "trim_elapsed_ns": row["trim_elapsed_ns"],
            "peak_rss_bytes": row["peak_rss_bytes"],
            "post_free_rss_bytes": row["post_free_rss_bytes"],
            "post_trim_rss_bytes": row["post_trim_rss_bytes"],
            "peak_virtual_bytes": row["peak_virtual_bytes"],
            "post_free_virtual_bytes": row["post_free_virtual_bytes"],
            "post_trim_virtual_bytes": row["post_trim_virtual_bytes"],
        })
    return output


def svg_document(title: str, body: str, width: int, height: int) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}"><rect width="100%" height="100%" fill="white"/>'
            f'<style>text{{font-family:system-ui,sans-serif;fill:#222}}.axis{{stroke:#777;stroke-width:1}}'
            f'.grid{{stroke:#ddd;stroke-width:1}}</style><text x="24" y="30" font-size="20" '
            f'font-weight="bold">{html.escape(title)}</text>{body}</svg>\n')


def line_chart(path: Path, title: str, rows: list[dict], category: str,
               x_name: str, y_name: str) -> None:
    width, height = 920, 520
    left, top, plot_width, plot_height = 85, 60, 650, 390
    points: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for row in rows:
        points[str(row[category])].append((float(row[x_name]), float(row[y_name])))
    all_points = [point for values in points.values() for point in values]
    if not all_points:
        fail(f"cannot draw empty chart {path}")
    xs = sorted({point[0] for point in all_points})
    maximum = max(point[1] for point in all_points)
    maximum = maximum if maximum > 0 else 1.0
    x_position = {value: left + (0 if len(xs) == 1 else
                  xs.index(value) * plot_width / (len(xs) - 1)) for value in xs}
    body = [f'<line class="axis" x1="{left}" y1="{top}" x2="{left}" y2="{top + plot_height}"/>',
            f'<line class="axis" x1="{left}" y1="{top + plot_height}" x2="{left + plot_width}" y2="{top + plot_height}"/>']
    for index in range(5):
        value = maximum * index / 4
        y = top + plot_height - plot_height * index / 4
        body.append(f'<line class="grid" x1="{left}" y1="{y:.1f}" x2="{left + plot_width}" y2="{y:.1f}"/>')
        body.append(f'<text x="{left - 8}" y="{y + 4:.1f}" font-size="11" text-anchor="end">{value:.3g}</text>')
    for value in xs:
        x = x_position[value]
        body.append(f'<text x="{x:.1f}" y="{top + plot_height + 22}" font-size="11" text-anchor="middle">{value:g}</text>')
    for series_index, name in enumerate(VARIANT_ORDER):
        values = sorted(points.get(name, []))
        if not values:
            continue
        coordinates = [(x_position[x], top + plot_height - y / maximum * plot_height) for x, y in values]
        color = COLORS[name]
        body.append(f'<polyline fill="none" stroke="{color}" stroke-width="2" points="' +
                    " ".join(f"{x:.1f},{y:.1f}" for x, y in coordinates) + '"/>')
        for x, y in coordinates:
            body.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3" fill="{color}"/>')
        legend_y = top + 18 * series_index
        body.append(f'<rect x="760" y="{legend_y - 9}" width="12" height="12" fill="{color}"/>')
        body.append(f'<text x="778" y="{legend_y + 1}" font-size="12">{html.escape(name)}</text>')
    body.append(f'<text x="{left + plot_width / 2}" y="{height - 18}" text-anchor="middle" font-size="13">{html.escape(x_name)}</text>')
    body.append(f'<text x="18" y="{top + plot_height / 2}" transform="rotate(-90 18 {top + plot_height / 2})" text-anchor="middle" font-size="13">{html.escape(y_name)}</text>')
    write_text_lf(path, svg_document(title, "".join(body), width, height))


def bar_chart(path: Path, title: str, values: list[tuple[str, float]],
              unit: str) -> None:
    width, height = 920, 500
    left, top, plot_width, plot_height = 80, 60, 800, 330
    maximum = max((value for _, value in values), default=0) or 1.0
    slot = plot_width / max(len(values), 1)
    body = [f'<line class="axis" x1="{left}" y1="{top + plot_height}" x2="{left + plot_width}" y2="{top + plot_height}"/>']
    for index, (name, value) in enumerate(values):
        bar_height = value / maximum * plot_height
        x = left + index * slot + slot * 0.15
        y = top + plot_height - bar_height
        color = COLORS.get(name.split()[0], "#4e79a7")
        body.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{slot * .7:.1f}" height="{bar_height:.1f}" fill="{color}"/>')
        body.append(f'<text x="{x + slot * .35:.1f}" y="{top + plot_height + 18}" font-size="10" text-anchor="middle">{html.escape(name)}</text>')
        body.append(f'<text x="{x + slot * .35:.1f}" y="{max(y - 5, 48):.1f}" font-size="10" text-anchor="middle">{value:.3g}</text>')
    body.append(f'<text x="18" y="{top + plot_height / 2}" transform="rotate(-90 18 {top + plot_height / 2})" text-anchor="middle" font-size="13">{html.escape(unit)}</text>')
    write_text_lf(path, svg_document(title, "".join(body), width, height))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("result_directory", type=Path)
    parser.add_argument("--minimum-repetitions", type=int, default=5)
    parser.add_argument("--expected-status", choices=("measurement", "smoke"))
    args = parser.parse_args()
    if args.minimum_repetitions <= 0:
        fail("minimum repetitions must be positive")

    directory = args.result_directory
    environment = read_json(directory / "environment.json")
    require(environment, ["schema", "commit", "dirty"], str(directory / "environment.json"))
    if environment["schema"] != "hplf-benchmark-environment-v2":
        fail("unexpected environment schema")
    if environment["dirty"] is not False:
        fail("environment dirty flag must be false")
    config = campaign_config(directory, environment)
    expected_status = campaign_status(config)
    if args.expected_status is not None and args.expected_status != expected_status:
        fail("requested status disagrees with campaign durations")
    commit = environment["commit"]
    throughput = read_jsonl(directory / "throughput.jsonl")
    latency = read_jsonl(directory / "latency.jsonl")
    workers = read_jsonl(directory / "worker_pool.jsonl")
    trim = read_jsonl(directory / "trim.jsonl")
    validate_benchmarks(directory / "throughput.jsonl", throughput, commit,
                        expected_status, args.minimum_repetitions, False)
    validate_benchmarks(directory / "latency.jsonl", latency, commit,
                        expected_status, args.minimum_repetitions, True)
    validate_benchmarks(directory / "trim.jsonl", trim, commit,
                        expected_status, 1, False, True)
    validate_workers(directory / "worker_pool.jsonl", workers, commit,
                     args.minimum_repetitions)

    for kind, rows in (("throughput", throughput), ("latency", latency),
                       ("trim", trim), ("worker_pool", workers)):
        validate_campaign(kind, rows, config, complete=True)

    throughput_summary = summarize_throughput(throughput)
    latency_summary = summarize_latency(latency)
    memory_summary = summarize_memory(throughput)
    trim_summary = summarize_trim(trim)
    worker_summary = summarize_workers(workers)
    write_csv(directory / "throughput_summary.csv", list(throughput_summary[0]), throughput_summary)
    write_csv(directory / "latency_summary.csv", list(latency_summary[0]), latency_summary)
    write_csv(directory / "memory_summary.csv", list(memory_summary[0]), memory_summary)
    write_csv(directory / "trim_summary.csv", list(trim_summary[0]), trim_summary)
    write_csv(directory / "worker_pool_summary.csv", list(worker_summary[0]), worker_summary)

    for workload in ("fixed", "random", "mixed", "handoff"):
        chart_rows = [row for row in throughput_summary
                      if row["workload"] == workload and
                      (workload != "fixed" or row["fixed_size_bytes"] == 64)]
        line_chart(directory / f"throughput_{workload}.svg",
                   f"{workload}: median throughput by thread count", chart_rows,
                   "variant", "threads", "median")
    maximum_latency_threads = max(row["threads"] for row in latency_summary)
    latency_values = []
    for row in latency_summary:
        if row["threads"] == maximum_latency_threads:
            latency_values.append((row["variant"] + " alloc",
                                   float(row["median_run_allocation_latency_p99_ns"])))
            latency_values.append((row["variant"] + " free",
                                   float(row["median_run_free_latency_p99_ns"])))
    bar_chart(directory / "latency_p99.svg",
              f"Median per-run p99 at {maximum_latency_threads} threads",
              latency_values, "nanoseconds")
    memory_candidates = [row for row in memory_summary if row["workload"] == "mixed"]
    measured_threads = sorted({row["threads"] for row in memory_candidates})
    eligible_threads = [count for count in measured_threads
                        if count <= int(environment["logical_cpus"])]
    memory_threads = max(eligible_threads or measured_threads[:1])
    memory_values = [(row["variant"], float(row["median_peak_rss_bytes"]) / (1024 * 1024))
                     for row in memory_candidates if row["threads"] == memory_threads]
    bar_chart(directory / "footprint_peak_rss.svg",
              f"Mixed workload median peak RSS at {memory_threads} threads",
              memory_values, "MiB (whole process)")
    line_chart(directory / "worker_pool.svg", "Worker-pool end-to-end throughput",
               worker_summary, "allocator", "workers", "median")

    analysis = {
        "schema": "hplf-analysis-v1", "commit": commit,
        "minimum_repetitions": args.minimum_repetitions,
        "throughput_raw_rows": len(throughput), "latency_raw_rows": len(latency),
        "worker_pool_raw_rows": len(workers),
        "trim_raw_rows": len(trim),
        "throughput_cells": len(throughput_summary),
        "latency_cells": len(latency_summary),
        "worker_pool_cells": len(worker_summary),
        "trim_cells": len(trim_summary),
        "latency_summary_note": "median of per-run percentiles; not a pooled quantile",
        "footprint_note": "whole-process /proc values, including benchmark harness",
    }
    write_text_lf(directory / "analysis.json",
                  json.dumps(analysis, indent=2) + "\n")
    print(f"validated and analyzed {directory}")


if __name__ == "__main__":
    main()
