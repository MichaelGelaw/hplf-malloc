"""Collect untimed HPLF diagnostics in fresh processes, or verify a saved campaign."""
import argparse
from collections import defaultdict
import csv
import hashlib
import io
import json
from pathlib import Path
import re
from statistics import median
import subprocess
import tempfile

from benchmark_environment import metadata

ROOT = Path(__file__).resolve().parents[1]
VARIANTS = ("locked", "cached_mutex", "cached_atomic")
REPETITIONS = 5
SEED = 20260912
FILES = ("environment.json", "source.tar.gz", "telemetry.jsonl", "telemetry_summary.csv")


def cases(growth=False):
    if growth:
        # End on even multiples of the same 4096-entry trace. Check the live
        # set independently of each longer run's cumulative payload checksum.
        for threads in (1, 8):
            for steps in (65536, 262144, 524288):
                yield "random", threads, steps, 4096
        return
    for workload in ("fixed", "random", "mixed", "handoff"):
        for threads in (1, 2, 4, 8, 16):
            yield workload, threads, 65536, 4096
    for threads in (1, 8):
        # Stop after the last allocation, before the first burst free.
        yield "burst", threads, 15000, 15000
        yield "large", threads, 4096, 4096


def plan(growth=False):
    for workload, threads, steps, slots in cases(growth):
        for repetition in range(REPETITIONS):
            for index in range(len(VARIANTS)):
                variant = VARIANTS[(index + repetition) % len(VARIANTS)]
                yield variant, workload, threads, steps, slots, repetition + 1


def percent(count, total):
    return 100 * count / total if total else None


def metrics(row):
    return {
        "cache_hit_pct": percent(row["cache_hits"], row["cache_hits"] + row["cache_misses"]),
        "direct_pct_of_nonhits": percent(row["direct_takes"],
                                         row["cache_misses"] + row["cache_bypasses"]),
        "registry_busy_pct": percent(row["registry_busy"], row["registry_locks"]),
        "transfer_busy_pct": percent(row["transfer_busy"], row["transfer_locks"]),
        "retries_per_100_publications": percent(row["cas_retries"], row["publications"])
            if row["variant"] == "hplf_cached_atomic" else None,
        "slack_pct_of_requested": percent(row["internal_slack_bytes"], row["requested_bytes"]),
        "occupied_slot_pct": percent(row["live_blocks"], row["slots"]),
    }


def summarize(lines, growth=False):
    groups = defaultdict(list)
    fingerprints = {}
    endpoints = {}
    for line, spec in zip(lines, plan(growth), strict=True):
        row = json.loads(line)
        variant, workload, threads, steps, slots, repetition = spec
        sources = max(1, threads // 2) if workload == "handoff" else threads
        expected = {
            "schema": "hplf-telemetry-v1", "variant": "hplf_" + variant,
            "workload": workload, "threads": threads, "steps": steps, "live_slots": slots,
            "fixed_size_bytes": 64, "seed": SEED, "repetition": repetition,
            "operations": steps * sources, "post_trim_mapped_bytes": 0,
            "total_unmaps": row["total_maps"], "post_free_mapped_bytes": row["slab_bytes"],
            "trimmed_bytes": row["slab_bytes"],
            "live_capacity": row["requested_bytes"] + row["internal_slack_bytes"],
        }
        if variant != "locked":
            expected["small_requests"] = (row["cache_hits"] + row["cache_misses"]
                                          + row["cache_bypasses"])
        for field, value in expected.items():
            if row[field] != value:
                raise ValueError(f"{spec}: unexpected {field}={row[field]}")
        fingerprint = tuple(row[key] for key in ("trace_checksum", "checksum", "operations",
                            "live_blocks", "requested_bytes", "live_capacity", "small_requests"))
        if fingerprints.setdefault((workload, threads, steps), fingerprint) != fingerprint:
            raise ValueError(f"{spec}: inconsistent trace, payload or live set")
        endpoint = tuple(row[key] for key in ("trace_checksum", "live_blocks",
                                              "requested_bytes", "live_capacity"))
        if endpoints.setdefault((workload, threads), endpoint) != endpoint:
            raise ValueError(f"{spec}: live totals changed across step counts")
        groups[workload, threads, row["variant"], steps].append(row | metrics(row))

    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    labels = ("schema", "workload", "threads", "variant", "steps", "live_slots", "seed",
              "fixed_size_bytes", "repetition", "trace_checksum", "checksum")
    columns = [key for key in next(iter(groups.values()))[0] if key not in labels]
    writer.writerow(["workload", "threads", "variant", "runs", "steps", "live_slots",
                     *["median_" + key for key in columns]])
    for (workload, threads, variant, steps), rows in groups.items():
        values = []
        for column in columns:
            samples = [row[column] for row in rows if row[column] is not None]
            values.append(round(median(samples), 5) if samples else "")
        writer.writerow([workload, threads, variant, len(rows), steps, rows[0]["live_slots"],
                         *values])
    return output.getvalue().encode()


def manifest(directory):
    return "".join(f"{hashlib.sha256((directory / name).read_bytes()).hexdigest()}  {name}\n"
                   for name in FILES).encode()


def collect(directory, growth):
    if subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT):
        raise SystemExit("Run in a clean checkout with no untracked inputs.")
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    with tempfile.TemporaryDirectory() as build:
        subprocess.run(["cmake", "--preset", "release", "-B", build,
                        "-DHPLF_BUILD_TELEMETRY=ON", "-DBUILD_TESTING=OFF"], cwd=ROOT, check=True)
        subprocess.run(["cmake", "--build", build, "-j", "4", "--target",
                        *["hplf_diagnose_" + v for v in VARIANTS]], cwd=ROOT, check=True)
        directory.mkdir(parents=True)
        subprocess.run(["git", "archive", "--format=tar.gz",
                        "--output=" + str(directory / "source.tar.gz"), commit, "--",
                        "CMakeLists.txt", "CMakePresets.json", "LICENSE", "README.md",
                        "src", "include", "support", "examples", "scripts", "tests",
                        "benchmarks/CMakeLists.txt", "benchmarks/adapters",
                        "benchmarks/*.c", "benchmarks/*.h"], cwd=ROOT, check=True)
        env = metadata(commit, False, None)
        env.update(telemetry=True, seed=SEED, repetitions=REPETITIONS, growth=growth,
                   command="python3 scripts/run_telemetry.py " + directory.name
                           + (" --growth" if growth else ""))
        (directory / "environment.json").write_text(json.dumps(env) + "\n", encoding="utf-8")
        with (directory / "telemetry.jsonl").open("w", encoding="utf-8") as output:
            for variant, workload, threads, steps, slots, repetition in plan(growth):
                binary = Path(build) / "benchmarks" / ("hplf_diagnose_" + variant)
                args = [binary, workload, str(threads), str(steps), str(slots), str(SEED)]
                row = json.loads(subprocess.check_output(args, timeout=120))
                row["repetition"] = repetition
                print(json.dumps(row, separators=(",", ":")), file=output, flush=True)
    with (directory / "telemetry.jsonl").open(encoding="utf-8") as raw:
        (directory / "telemetry_summary.csv").write_bytes(summarize(raw, growth))
    (directory / "SHA256SUMS").write_bytes(manifest(directory))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiment")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify", action="store_true")
    mode.add_argument("--growth", action="store_true",
                      help="repeat the random trace at three increasing step counts")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", args.experiment):
        parser.error("invalid experiment ID")
    directory = ROOT / "benchmarks/results" / args.experiment
    if not args.verify:
        if directory.exists():
            parser.error("result directory already exists")
        collect(directory, args.growth)
    if (directory / "SHA256SUMS").read_bytes() != manifest(directory):
        raise SystemExit("telemetry manifest mismatch")
    growth = json.loads((directory / "environment.json").read_bytes()).get("growth", False)
    with (directory / "telemetry.jsonl").open(encoding="utf-8") as raw:
        if (directory / "telemetry_summary.csv").read_bytes() != summarize(raw, growth):
            raise SystemExit("telemetry summary mismatch")
    print(f"Verified {len(list(plan(growth)))} replays in {args.experiment}")


if __name__ == "__main__":
    main()
