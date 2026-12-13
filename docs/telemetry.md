# Allocator telemetry

Use these diagnostics to investigate cache reuse, synchronization and slab
occupancy. Each process uses one instrumented HPLF implementation. The normal
libraries, installed API and timed benchmarks do not link the counters. Counting
events changes scheduling and adds work, so keep the two types of runs separate.

## Replay a trace

```sh
cmake --preset release -DHPLF_BUILD_TELEMETRY=ON
cmake --build --preset release -j
ctest --preset release -R telemetry
build/release/benchmarks/hplf_diagnose_cached_atomic random 8 65536 4096 20260912
```

Choose the suffix `locked`, `cached_mutex` or `cached_atomic`. The arguments are
workload, threads, steps per source, live slots per worker and seed. One JSON
object goes to standard output on success. Run a new process for each replay.

- `fixed` pairs a 64-byte allocation and free. `large` pairs allocation and free
  across the boundary for dedicated mappings.
- `random` and `mixed` apply one trace entry per step. Mixed keeps one quarter
  of the slots live throughout the replay.
- `handoff` uses one source per producer and drains the queue before the
  checkpoint. A single worker plays both roles. With more workers the first
  half, rounded down, produce.
- `burst` fills all slots and then drains them. Set steps equal to live slots
  to measure the first crest, or twice that count to measure the first drain.

All workloads use the timed harness's trace generator and payload checks. There
is no warmup. The trace checksum covers the generated entries. Equal step budgets
also allow comparison of payload checksums and live sets across HPLF variants.
A timed run usually executes a different number of steps.

## Collect and verify

From a clean checkout on Linux, use a new experiment name to build the three
diagnostic targets in a temporary Release directory and collect 360 replays.

```sh
python3 scripts/run_telemetry.py my-telemetry
python3 scripts/run_telemetry.py my-telemetry --verify
```

The [recorded campaign](../benchmarks/results/m8-telemetry-wsl2-20261213/)
uses seed 20260912 and five repetitions with rotating variant order. Fixed,
random, mixed and handoff run at 1, 2, 4, 8 and 16 threads for 65,536 steps
per source with 4,096 live slots per worker. Burst uses 15,000 steps and slots
at 1 and 8 threads. Large uses 4,096 steps and slots at 1 and 8 threads.
`--verify` checks the manifest, expected rows, replay agreement, accounting
identities and regenerated CSV. The CSV reports medians of per-run measurements.
An undefined ratio has an empty cell. Medians of different columns need not add
up to the median of the total.

To check retention as the same random trace repeats, run
`python3 scripts/run_telemetry.py my-growth --growth`. This collects 90
separate processes at 1 and 8 threads using 65,536, 262,144 and 524,288 steps
per worker. The verifier requires matching trace checksums, live block counts,
requested bytes and live capacity across the three budgets at each thread
count. Use `--verify` alone to verify either campaign.

## Retention under repeated work

![The cached variants grow from about 132 MiB to 698 and 804 MiB while locked stays near 37 MiB](slab-retention.svg)

The [WSL2 growth probe](../benchmarks/results/m8-growth-wsl2-20261213/telemetry_summary.csv)
records a separate process for every point and repetition. At one thread
all variants mapped 5.5 MiB of slabs at every step count. At eight threads,
the live totals at each checkpoint were 5,628 blocks, 10.95 MiB requested
and 12.77 MiB of class capacity.

| Steps per worker | Locked MiB | Cached mutex MiB | Cached atomic MiB |
| ---: | ---: | ---: | ---: |
| 65,536 | 37.00 | 132.13 | 131.19 |
| 262,144 | 37.31 | 460.25 | 456.88 |
| 524,288 | 36.94 | 697.63 | 803.81 |

At the last checkpoint the median fully empty slab mappings alone occupied
607.88 MiB for cached mutex and 712.56 MiB for cached atomic. Before flushing,
the eight local caches together held less than 0.5 MiB of slot storage in the
median run for each variant. Thus reducing the local byte cap alone offers
little direct saving. The larger question is how often shared free blocks
are unavailable to other workers during a refill. The counters cannot tell
whether an empty list reflects actual demand or a concurrent detachment.
All 90 runs released every allocator mapping after cleanup and quiescent trim.
These three checkpoints establish growth over the tested interval only.

## Read the counters

1. **Before flushing**, workers save thread-local event counts and the amount
   of slot storage in their caches. These totals include mixed setup and exclude
   final flush, free and trim. A hit finds the requested class locally. A miss
   has a cache but no local block of that class. A bypass has no cache.
   `cache_hit_pct` uses hits plus misses as the denominator. `direct_takes`
   counts blocks taken directly from detached storage when the cache cannot
   supply a block even after refill, including bypasses. A transfer can move
   the same block repeatedly. Published and detached block totals include
   every such transfer.
2. **After all workers flush and stop**, the coordinator counts live slots and
   checks the payload of each outstanding allocation. `internal_slack_bytes`
   equals live class capacity minus requested bytes. `occupied_slot_pct` counts
   slots without weighting them by size. `partial_free_capacity` counts unused
   payload space on slabs with live blocks. `free_slab_bytes` includes each
   empty slab's entire mapping. `metadata_padding_bytes` covers headers, slot
   prefixes, alignment gaps and tails across *all* slabs, including empty
   slabs. Adding it to the empty mappings would double count their overhead.
3. **After cleanup and thread exit**, descriptor mappings are gone. The runner
   checks that remaining mapped bytes equal slab bytes. After quiescent trim it
   requires zero outstanding bytes and matching successful map and unmap counts.
   Mapped bytes track allocator mappings. Process RSS also reflects page
   residency, stacks, traces and other allocations.

The instrumented lock path counts a busy observation when a first
`pthread_mutex_trylock` returns `EBUSY`, then takes the lock normally.
Registry and transfer lock counts have separate denominators. These observations
give no wait duration. The atomic path counts failed weak compare-exchanges
during publication, which can include spurious failures. A retries-per-100
rate can exceed 100 and cannot be equated to a mutex busy percentage.
