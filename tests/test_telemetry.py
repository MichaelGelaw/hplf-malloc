"""Check synchronized diagnostic accounting against known traces and the timed harness."""
import json
import subprocess
import sys
import unittest

LOCKED, MUTEX, ATOMIC, BENCH = sys.argv[1:5]
del sys.argv[1:5]


class TelemetryTests(unittest.TestCase):
    def replay(self, workload, threads, steps, slots=100):
        rows = []
        for binary in (LOCKED, MUTEX, ATOMIC):
            args = [binary, workload, str(threads), str(steps), str(slots), "17"]
            row = json.loads(subprocess.check_output(args, timeout=10))
            self.assertEqual(row["schema"], "hplf-telemetry-v1")
            sources = max(threads // 2, 1) if workload == "handoff" else threads
            self.assertEqual(row["operations"], steps * sources)
            self.assertEqual(row["requested_bytes"] + row["internal_slack_bytes"],
                             row["live_capacity"])
            self.assertLessEqual(row["live_capacity"] + row["partial_free_capacity"]
                                 + row["metadata_padding_bytes"], row["slab_bytes"])
            self.assertLessEqual(row["live_blocks"] + row["partial_free_slots"],
                                 row["slots"])
            self.assertLessEqual(row["registry_busy"], row["registry_locks"])
            self.assertLessEqual(row["transfer_busy"], row["transfer_locks"])
            self.assertGreaterEqual(row["mapped_bytes"], row["slab_bytes"])
            self.assertEqual(row["post_free_mapped_bytes"], row["slab_bytes"])
            self.assertEqual(row["trimmed_bytes"], row["slab_bytes"])
            self.assertEqual(row["post_trim_mapped_bytes"], 0)
            self.assertEqual(row["total_maps"], row["total_unmaps"])
            if binary == LOCKED:
                self.assertEqual(row["cache_hits"] + row["cache_misses"]
                                 + row["cached_bytes"] + row["detaches"], 0)
            else:
                self.assertEqual(row["cache_hits"] + row["cache_misses"]
                                 + row["cache_bypasses"], row["small_requests"])
            if binary == MUTEX:
                self.assertEqual(row["transfer_locks"], row["detaches"] + row["publications"])
            else:
                self.assertEqual(row["transfer_locks"], 0)
            if binary != ATOMIC:
                self.assertEqual(row["cas_retries"], 0)
            if rows:
                for key in ("trace_checksum", "checksum", "live_blocks",
                            "requested_bytes", "live_capacity", "small_requests"):
                    self.assertEqual(row[key], rows[0][key], key)
            rows.append(row)
        return rows

    def test_fixed_reuse(self):
        locked, mutex, atomic = self.replay("fixed", 1, 100)
        self.assertEqual(locked["registry_locks"], 200)
        for row in (mutex, atomic):
            self.assertEqual((row["cache_hits"], row["cache_misses"]), (99, 1))
            self.assertGreater(row["cached_bytes"], 0)
            self.assertEqual(row["free_slab_bytes"], row["slab_bytes"])
            self.assertEqual(row["live_blocks"], 0)

    def test_burst_crest_and_drain(self):
        for row in self.replay("burst", 2, 100):
            self.assertEqual(row["live_blocks"], 200)
            self.assertGreater(row["internal_slack_bytes"], 0)
            self.assertGreater(row["partial_free_capacity"], 0)
        for row in self.replay("burst", 2, 200):
            self.assertEqual(row["free_slab_bytes"], row["slab_bytes"])
            self.assertEqual(row["partial_free_slots"], 0)

    def test_dedicated_mappings(self):
        for row in self.replay("large", 1, 100):
            self.assertGreater(row["unmaps"], 0)
            self.assertEqual(row["unmaps"] + row["small_requests"], 100)

    def test_timed_traces(self):
        for workload in ("random", "mixed", "handoff"):
            with self.subTest(workload=workload):
                args = [BENCH, "--workload", workload, "--threads", "4", "--seed", "17",
                        "--live-slots", "512", "--warmup-seconds", "0.005",
                        "--seconds", "0.03", "--no-trim"]
                timed = json.loads(subprocess.check_output(args, timeout=10))
                for row in self.replay(workload, 4, 8192, 512):
                    self.assertEqual(row["trace_checksum"], timed["trace_checksum"])
                    if workload == "handoff":
                        self.assertEqual(row["live_blocks"], 0)
                    else:
                        self.assertGreater(row["live_blocks"], 0)

    def test_bad_arguments(self):
        for field, value in enumerate(("queue", "65", "0", "-1", "9x")):
            args = [LOCKED, "fixed", "1", "1", "1", "1"]
            args[field + 1] = value
            result = subprocess.run(args, capture_output=True, timeout=5)
            self.assertEqual(result.returncode, 2)
            self.assertFalse(result.stdout)


if __name__ == "__main__":
    unittest.main()
