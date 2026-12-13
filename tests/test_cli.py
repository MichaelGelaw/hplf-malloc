"""Exercise actual process status and JSON output failures."""
import json
import os
import subprocess
import sys
import unittest

BENCH, WORKER, STRESS = sys.argv[1:4]
del sys.argv[1:4]


class CliTests(unittest.TestCase):
    bench_args = ["--workload", "fixed", "--threads", "1",
                  "--warmup-seconds", "0.001", "--seconds", "0.001",
                  "--live-slots", "1"]
    worker_args = ["--workers", "1", "--jobs", "1"]

    def test_seed_matches_worker(self):
        for seed in (0, 1):
            args = [BENCH, *self.bench_args, "--workload", "random",
                    "--threads", str(seed + 1), "--live-slots", "32",
                    "--seconds", "0.03", "--seed", str(seed)]
            rows = [json.loads(subprocess.check_output(args, timeout=10))
                    for _ in range(2)]
            self.assertEqual(rows[0]["trace_checksum"], rows[1]["trace_checksum"])
            for row in rows:
                self.assertGreater(row["malloc_calls"], 0)
                self.assertGreater(row["free_calls"], 0)

    def test_all_latency_pairs_recorded(self):
        args = [BENCH, *self.bench_args, "--seconds", "0.03", "--sample-every", "1"]
        row = json.loads(subprocess.check_output(args, timeout=10))
        self.assertEqual(row["latency_method"], "histogram-512-v1")
        self.assertEqual(row["allocation_sample_count"], row["completed_operations"])
        self.assertEqual(row["free_sample_count"], row["completed_operations"])

    def test_commit_string_round_trip(self):
        commit = 'test"\\path\n\tend'
        env = dict(os.environ, HPLF_BENCHMARK_COMMIT=commit)
        for binary, args in ((BENCH, self.bench_args),
                             (WORKER, self.worker_args)):
            with self.subTest(binary=binary):
                result = subprocess.run([binary, *args], env=env,
                                        capture_output=True, text=True, timeout=10)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout)["commit"], commit)
                self.assertEqual(len(result.stdout.splitlines()), 1)

    def test_stdout_write_failure(self):
        for binary, args in ((BENCH, self.bench_args),
                             (WORKER, self.worker_args)):
            with self.subTest(binary=binary), open("/dev/full", "w") as full:
                result = subprocess.run([binary, *args], stdout=full,
                                        stderr=subprocess.PIPE, text=True, timeout=10)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("output error", result.stderr)

    def test_file_write_failure(self):
        result = subprocess.run([BENCH, *self.bench_args, "--output", "/dev/full"],
                                capture_output=True, text=True, timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("output error", result.stderr)

    def test_unsigned_inputs(self):
        for binary, option in ((WORKER, "--seed"), (WORKER, "--jobs"),
                               (STRESS, "--seed"), (STRESS, "--operations")):
            for value in ("-1", " -1", "+1", " 1"):
                with self.subTest(binary=binary, option=option, value=value):
                    result = subprocess.run([binary, option, value],
                                            capture_output=True, text=True, timeout=10)
                    self.assertEqual(result.returncode, 2)


if __name__ == "__main__":
    unittest.main()
