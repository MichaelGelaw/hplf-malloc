"""Reject corrupt records before they can become performance evidence."""
import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import analyze_results as analysis
import analyze_m6_optimization as optimization


class AnalysisTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = ROOT / "benchmarks/results/m6.1-wsl2-20260913"
        cls.commit = analysis.read_json(cls.directory / "environment.json")["commit"]
        cls.rows = analysis.read_jsonl(cls.directory / "throughput.jsonl")
        cls.latency = analysis.read_jsonl(cls.directory / "latency.jsonl")
        cls.workers = analysis.read_jsonl(cls.directory / "worker_pool.jsonl")
        cls.trim = analysis.read_jsonl(cls.directory / "trim.jsonl")

    def validate(self, rows, sampled=False):
        analysis.validate_benchmarks(Path("test.jsonl"), rows, self.commit,
                                     "measurement", 1, sampled)

    def test_canonical_records(self):
        self.validate(self.rows)
        self.validate(self.latency, sampled=True)
        analysis.validate_workers(Path("workers"), self.workers, self.commit, 5)
        analysis.validate_benchmarks(Path("trim"), self.trim, self.commit,
                                     "measurement", 1, False, True)

    def test_bad_benchmark_fields(self):
        mutations = {
            "elapsed_ns": 1, "duration_seconds": 0.1,
            "warmup_seconds": float("nan"), "threads": True,
            "repetition": 0, "calls_total": 1, "malloc_calls": -1,
            "queue_only": True, "workload": "missing",
            "sample_count": 2, "post_trim_rss_bytes": 0,
        }
        for field, value in mutations.items():
            with self.subTest(field=field):
                row = copy.deepcopy(self.rows[0])
                row[field] = value
                with self.assertRaises(SystemExit):
                    self.validate([row])

    def test_missing_fields(self):
        for field in ("queue_only", "fixed_size_bytes", "malloc_calls",
                      "baseline_virtual_bytes"):
            row = copy.deepcopy(self.rows[0])
            del row[field]
            with self.subTest(field=field), self.assertRaises(SystemExit):
                self.validate([row])

    def test_incompatible_inputs(self):
        for field, value in (("seed", 1), ("live_slots", 1),
                             ("trace_checksum", "wrong"),
                             ("warmup_seconds", 2)):
            first = copy.deepcopy(self.rows[0])
            second = copy.deepcopy(first)
            second["repetition"] = 2
            second[field] = value
            with self.subTest(field=field), self.assertRaises(SystemExit):
                self.validate([first, second])

    def test_bad_latency(self):
        for field, value in (("sample_count", 1),
                             ("free_sample_count", False),
                             ("allocation_latency_p50_ns", 10**12)):
            row = copy.deepcopy(self.latency[0])
            row[field] = value
            with self.subTest(field=field), self.assertRaises(SystemExit):
                self.validate([row], sampled=True)

    def test_incompatible_workers(self):
        first = copy.deepcopy(self.workers[0])
        second = copy.deepcopy(first)
        second["repetition"] = 2
        second["seed"] += 1
        with self.assertRaises(SystemExit):
            analysis.validate_workers(Path("workers"), [first, second],
                                      self.commit, 1)

    def test_optimization_reuses_validation(self):
        rows = optimization.select_baseline(copy.deepcopy(self.rows), "throughput")
        rows[0]["elapsed_ns"] = 1
        with self.assertRaises(SystemExit):
            optimization.validate_timing(rows, self.commit, Path("timing"),
                                         ("fixed", "random"), 0)


if __name__ == "__main__":
    unittest.main()
