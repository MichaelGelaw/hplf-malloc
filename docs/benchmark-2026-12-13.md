# HPLF benchmark results, 13 December 2026

**Keep the locked implementation as the installed default.** Caching brings
64-byte throughput close to glibc and improves handoff throughput. With
variable sizes, both caches retain hundreds of MiB of completely empty slabs
as the same trace repeats. The next experiment should address access to
shared free blocks during refill.

## Eight-thread results

These are medians of five fresh processes per cell on a four-core, eight-logical-CPU
WSL2 host. Rates are **millions per second**. Fixed and large count complete
allocation/free pairs. Random and mixed count individual API calls. Burst counts
one allocation or release per step. Handoff includes a shared queue and payload
checks. Compare across a row, since different rows do different work.

| Workload | glibc | jemalloc | Locked | Cached mutex | Cached atomic |
|---|---:|---:|---:|---:|---:|
| Fixed 16 B | 30.505 | 30.157 | 1.693 | 27.176 | 26.714 |
| Fixed 64 B | 10.943 | 10.849 | 1.500 | 10.540 | 10.501 |
| Fixed 4 KiB | 9.599 | 10.602 | 1.481 | 10.276 | 10.094 |
| Random sizes | 10.037 | 9.501 | 2.558 | 3.131 | 3.299 |
| Mixed lifetimes | 9.950 | 9.855 | 2.455 | 3.392 | 3.501 |
| Cross-thread handoff | 0.992 | 1.086 | 1.099 | 1.322 | 1.338 |
| Burst | 7.745 | 5.862 | 2.032 | 3.790 | 4.840 |
| Large pairs | 9.591 | 6.760 | 0.0536 | 0.0533 | 0.0527 |
| Ring transfers | 0.0224 | 0.0222 | 0.0221 | 0.0223 | 0.0224 |
| Thread creation and exit | 0.0586 | 0.0316 | 0.0588 | 0.0157 | 0.0157 |
| Queue control, no allocation | 1.609 | 1.650 | 1.628 | 1.628 | 1.605 |

The [throughput CSV](../benchmarks/results/m8-wsl2-20261213/throughput_summary.csv)
gives all 170 cells and their ranges. The cached variants were within 0.4% of
each other at 64 B. Their five-run ranges overlapped on fixed, random, mixed
and handoff. There is little basis for picking one as a universal winner.

- **Scaling depends on size and lifetime.** Cached atomic rose from 3.71 to
  10.50 million 64-byte pairs/s between one and eight threads. Its random
  rate peaked at 5.31 million calls/s with two threads and fell to 3.30
  million with eight. At eight threads it achieved 32.9% of glibc's random
  throughput and 35.2% of glibc's mixed throughput.
- **Handoff has a memory cost.** Cached atomic completed 34.9% more handoffs/s
  than glibc at eight threads. Its median peak resident set reached 615 MiB,
  compared with 4 MiB for glibc. The queue control shows how much work the
  harness itself performs. Subtracting rates would give a misleading estimate
  of allocation cost.
- **Large allocations follow a different path.** This trace uses 4,096 B,
  4,097 B, 64 KiB and 1 MiB. The last three sizes use dedicated mappings in
  HPLF. In the eight-thread diagnostic replay, 24,516 of 32,768 pairs unmapped
  a dedicated allocation. The similar performance of all HPLF variants makes
  this a separate issue from small-object cache tuning. The trace touches only
  a prefix and the final byte, so full-buffer bandwidth remains unmeasured.

### Latency and application throughput

| Eight threads or workers | glibc | jemalloc | Locked | Cached mutex | Cached atomic |
|---|---:|---:|---:|---:|---:|
| Fixed 64 B allocation p99, ns | 92 | 95 | 21,536 | 109 | 110 |
| Fixed 64 B free p99, ns | 67 | 71 | 21,312 | 91 | 92 |
| Worker pool, jobs/s | 31,870 | 31,843 | 28,197 | 28,051 | 27,618 |

[Latency](../benchmarks/results/m8-wsl2-20261213/latency_summary.csv) is the
median of five per-run percentiles. The harness samples every 100th pair
throughout a separate timed window. With one worker the
[worker pool](../benchmarks/results/m8-wsl2-20261213/worker_pool_summary.csv)
handled 397,665 jobs/s on glibc and 200,921 on cached atomic. All five
implementations slowed sharply with eight workers. The end-to-end numbers
include scheduling and the bounded queue. The allocation microbenchmark
advantage over locked HPLF did not translate into a worker-pool win.

## Where memory goes

| Median whole-process peak RSS, MiB | glibc | jemalloc | Locked | Cached mutex | Cached atomic |
|---|---:|---:|---:|---:|---:|
| Random | 37.88 | 45.88 | 40.88 | 2,001.38 | 2,463.75 |
| Mixed | 49.25 | 59.13 | 54.25 | 2,313.75 | 2,973.50 |
| Burst | 247.88 | 1,351.81 | 295.00 | 2,399.38 | 2,719.13 |

[Process memory](../benchmarks/results/m8-wsl2-20261213/memory_summary.csv)
includes the harness, threads and resident pages. A faster implementation
does more work in three seconds. The following **untimed**, equal-work
replays separate slab retention from differences in completed work.

![Growth in mapped slabs over repeated random traces](slab-retention.svg)

The [growth experiment](telemetry.md#retention-under-repeated-work) held the
checkpoint totals at 5,628 live blocks requesting 10.95 MiB across eight
workers. At 524,288 steps per worker, cached atomic mapped a median 803.81
MiB in slabs, of which the median completely empty slab footprint was 712.56
MiB. Locked HPLF stayed near 37 MiB. At one thread each variant stayed at
5.5 MiB. The growth was specific to the concurrent cached runs in this test.

The [standard diagnostic replays](../benchmarks/results/m8-telemetry-wsl2-20261213/telemetry_summary.csv)
show why the fixed test is a poor proxy for random allocation.

- Cached atomic hit locally on 99.998% of fixed requests and 75.19% of random
  requests. On random requests 22.68% of non-hits took a block directly,
  with zero cache bypasses. Rounding to size classes added 16.54% to live
  requested bytes for all variants.
- On random, locked HPLF observed a busy registry mutex on 44.23% of 503,328
  lock attempts. Cached mutex observed busy transfer locks on 10.56% of
  roughly 182,000 attempts. Cached atomic recorded 0.95 failed weak
  compare-exchanges per 100 publications on random and 6.12 on handoff.
  These counters measure different events and give no wait times.

Each [trim probe](../benchmarks/results/m8-wsl2-20261213/trim_summary.csv)
ran once after random allocation at eight threads. Locked HPLF returned
37.75 MiB in 9.06 ms, cached mutex returned 2,222.94 MiB in 767 ms and
cached atomic returned 2,754.75 MiB in 1,106 ms. All three ended below
3.5 MiB RSS. This shows that quiescent cleanup can release the retained
memory. A pause of that size can still be costly for a running application.
The glibc and jemalloc adapters implement trim as a no-op.

## Recommended experiments

1. **Test size-class synchronization first (upgrade 5).** A refill detaches
   a whole class list before returning its unused tail. Another worker can see
   an empty class during this interval. Test a per-class lock that removes only
   the required batch and coordinates growth on a confirmed miss. Count new
   slabs and compare the same three step budgets. This is a hypothesis about
   the cause of retention. Neither the empty-list counts nor the RSS data
   alone establish it.
2. **Then test adaptive cache limits (upgrade 2).** Vary refill and eviction
   batches using per-class demand. Keep the existing byte limit as a control.
   Compare random and mixed throughput, empty slabs, peak RSS and fixed p99.
   Smaller local caches alone cannot directly release hundreds of MiB of
   shared slabs.
3. **Add per-slot ASan support (upgrade 3) before concurrent reclamation
   (upgrade 6).** Revisit concurrent trim only if retention remains a problem
   after controlling slab growth. Preserve a quiescent reference implementation
   for correctness and memory comparisons.
4. **Treat CMake packaging (upgrade 7) as independent.** Prioritize it when
   external consumers need it. If large objects matter, separately assess
   reuse of dedicated mappings with a strict retained-byte limit.

## Method and reproduction

GCC 15.2 Release, glibc 2.43 and jemalloc 5.3.0 ran under Ubuntu WSL2 on
an i7-1165G7. The core sweep used 1, 2, 4, 8 and 16 threads. Sixteen
oversubscribes this host. A one-second warmup preceded each three-second
timing window. The allocator starting order rotated across five repetitions.
Worker pools processed 100,000 jobs each. Builds, tests and instrumented
replays ran in gaps between timed processes. Hardware profiling was unavailable.
This single-host comparison cannot establish native Linux performance.

The [timing archive](../benchmarks/results/m8-wsl2-20261213/) contains 850
throughput, 50 latency, 50 worker-pool and 5 trim rows. The five ordinary
Release benchmark executables rebuilt with telemetry targets enabled matched
the measured executables byte for byte. All 450 diagnostic trace checksums
matched their timed counterparts. The diagnostic runs start cold and use
fixed operation counts. Their counters do not enter the timed results.

Use clean Linux checkouts of the revisions indicated below, with the jemalloc
development package available. The burst override caps the maximum requested
payload at 468.75 MiB across eight threads. It does not cap allocator mappings
or RSS. The generated command file omits this override, which is recorded in
the [run configuration](../benchmarks/results/m8-wsl2-20261213/run-config.json).

```sh
# 0391974
HPLF_M6_BURST_SLOTS=15000 scripts/run_m6_benchmarks.sh m8-wsl2-20261213
# a1fc4c4
python3 scripts/run_telemetry.py m8-telemetry-wsl2-20261213
# afe795a
python3 scripts/run_telemetry.py m8-growth-wsl2-20261213 --growth
```

Every result directory includes its measured source archive and SHA-256
manifest. From the current checkout, verify the recorded outputs with

```sh
for dir in benchmarks/results/m8-*20261213; do (cd "$dir" && sha256sum -c SHA256SUMS) || exit 1; done
python3 scripts/run_telemetry.py m8-telemetry-wsl2-20261213 --verify
python3 scripts/run_telemetry.py m8-growth-wsl2-20261213 --verify
```
