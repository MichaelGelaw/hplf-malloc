# Engineering report

## Purpose and release boundary

`hplf` is a C11 allocator study for Linux. Its public boundary is a six-function
explicit C API, delivered as installed static and shared libraries. It does not
interpose on libc. The default installed implementation is the globally locked
baseline; cached mutex and cached atomic variants are repository comparison
targets used by tests and benchmarks.

The design prioritizes auditability: checked layout arithmetic, metadata outside
client storage, deterministic fault injection, explicit ownership states, bounded
thread-local caching, controlled atomic schedules, and caller-coordinated
reclamation. The version in `CMakeLists.txt` is 0.1.0.

## Layout and allocation paths

Small requests use these payload capacities:

```text
16, 32, 48, 64, 96, 128, 192, 256,
384, 512, 768, 1024, 1536, 2048, 3072, 4096
```

Each class grows through a page-rounded 64 KiB slab mapping. A slab starts with
its registry and trim metadata, followed by aligned slots. Each slot is an aligned
block prefix plus payload capacity. The prefix records kind, capacity, requested
size, free-list link, and either the owning slab or the original large mapping.
The payload address is recovered using a checked, fixed prefix offset. Requests
above 4096 bytes use a dedicated page-rounded mapping and are unmapped directly
on free.

The locked implementation serializes small-list and registry operations. Cached
implementations place freed small blocks in the freeing thread's cache; allocation
first checks that local cache. A cache holds no more than 32 blocks in one class,
64 KiB of aggregate slot storage (including prefix and padding), and takes at most 16 blocks per refill.
Blocks exceeding a cap are published to the shared transfer backend.

Cache descriptors use separate mappings and a pthread-key destructor. Setup
failure selects a permanent uncached path for that thread, so a cache allocation
failure cannot lose an application free. Cross-thread free is supported when the
application itself synchronizes transfer of the live object.

## Ownership, memory ordering, and progress

A small slot is in exactly one state: live, locally free, shared free, or held in
a private transfer. Only the exclusive owner writes its link and requested size.
Mapped slab storage remains alive during normal allocation and free operations.

The atomic backend stores one `_Atomic(struct hplf_block *)` head per size class
and requires `ATOMIC_POINTER_LOCK_FREE == 2`. Publishers prepend a privately
prepared chain using release compare-and-exchange. They treat the observed old
head as an opaque address and never follow its link. Detachers use acquire
exchange to claim the complete list and traverse it only after ownership transfers.
This avoids the stale-successor hazard of a conventional Treiber pop. Publication
and detachment are lock-free under the C implementation's always-lock-free pointer
atomic guarantee and normal forward-progress assumptions, but they provide no
per-thread starvation bound.

That statement does not make the allocator lock-free. TLS initialization and
destruction, mutex comparison transfers, slab registry work, mappings, allocation
growth, large allocation/free, and trim may block.

Both cached backends store a private batch's tail and count in its first free
block before publishing it. The tail pointer shares space with the large
mapping metadata, and the count occupies the live requested-size field.
After detachment, the owner visits one head per published batch to recover
the total count and final tail. It follows individual links to split the refill
prefix, then republishes the remainder as one batch. An accumulation of
single-block publications can still require a linear traversal.

## Quiescent reclamation

`hplf_trim_quiescent` requires an application-created global quiescent point:

1. every worker flushes its cache and stops allocator activity or exits;
2. the coordinator observes those events and flushes itself;
3. no allocator call or TLS destructor overlaps trim;
4. participants resume only after trim returns.

Trim detaches each free list, partitions blocks into temporary per-slab chains,
and walks the slab registry. It releases a slab only when the detached population
accounts for every slot. Partial slabs are restored. If `munmap` fails, registry
and free-list ownership is restored and the bytes are not reported as reclaimed.
Large blocks and flushed thread descriptors whose unmap fails hold their own
retry records. The next quiescent trim detaches those records and retries each
once. A repeated failure stays pending. The byte count includes all successful
unmaps during that call. No allocator-recursive scratch allocation is used.

## Validation

The suite covers checked arithmetic and mapping failures; size boundaries and
alignment; API edge cases; randomized allocation models; cache limits; synchronized
cross-thread handoff; thread churn and pthread setup failures; controlled atomic
interleavings; quiescent full, partial, worker, stale-head, and rollback scenarios;
stress; installation; shared-library use; benchmark schemas; and the worker-pool
consumer.

A clean Linux export of revision `7f50ba3` passed all 97 CTest cases under
GCC Release, GCC Debug, Clang Debug, ASan/UBSan and TSan on x86-64 WSL2.
The Release build with jemalloc enabled passed 99 of 99. The stress matrix
completed 150 million Release operations across three variants, ten seeds
and 1/2/4/8/16 threads. Reduced ASan/UBSan and TSan matrices each completed
1.8 million operations with two seeds and 1/4/16 threads. These results cover
the exercised schedules. Other interleavings may still expose defects.

Installed static and shared clients produced the same integration checksum,
`3834029160418063669`, and each trim reclaimed 196,608 bytes. The installed shared
library exported only the six public API symbols and had no C++ runtime dependency.
GitHub Actions is configured for the five CMake presets, but no hosted result is
claimed for the local commits described here.

## Performance methodology and results

The [December 2026 comparison](benchmark-2026-12-13.md) includes the current
cache accounting, transfer batches and full-window latency histograms. The
[diagnostic replay guide](telemetry.md) describes the separate instrumented
targets and the retention experiment.

### Historical campaigns

The comparative campaign ran on Ubuntu 26.04 under WSL2, an Intel i7-1165G7 with
4 physical/8 logical CPUs, GCC 15.2 Release (`-O3 -DNDEBUG`), glibc 2.43, and
jemalloc 5.3.0. Each timing cell used five processes/runs, a one-second warmup,
a three-second measurement, rotating allocator order, and fixed replay inputs.
Core scaling covered 1/2/4/8/16 threads; 16 was oversubscribed. RSS figures are
whole-process observations including the harness.

The September campaigns predate the cache byte accounting correction, batch
traversal changes and full-window latency histograms. The following figures
describe those historical revisions.

Selected eight-thread medians:

| Workload | glibc | jemalloc | locked | cached mutex | cached atomic |
|---|---:|---:|---:|---:|---:|
| Fixed 64-byte operations/s | 11.74 M | 10.95 M | 1.58 M | 11.06 M | 11.21 M |
| Random-small calls/s | 11.02 M | 10.98 M | 2.73 M | 0.85 M | 0.77 M |
| Fixed allocation p99 | 67 ns | 69 ns | 20,078 ns | 76 ns | 76 ns |
| Fixed free p99 | 69 ns | 71 ns | 19,689 ns | 87 ns | 87 ns |

The historical sampler stopped after each worker filled its share of 100,000
sample pairs. In the full campaign 45 of 50 latency runs reached the cap.
At eight threads the libc and cached runs sampled roughly the first 29–31%
of operations in aggregate, while the locked runs sampled throughout.
The historical p99 comparisons therefore cover different parts of each run.

Current sampled fixed-size runs time every scheduled pair through the end of
measurement. The harness resets per-worker histograms after warmup and pools
the bins after joining. The JSON field `latency_method` identifies
`histogram-512-v1`. Values below 1,024 ns are exact. Above that threshold
each doubling has 512 bins, and the reported nearest-rank percentile uses
the bin's lower bound with less than 0.2% rounding error.

The cached fixed-size fast path reached 94.2%–95.4% of glibc at 64 bytes and was
slightly above glibc in the narrow 4096-byte fixed test. It did not generalize:
cached atomic reached only 6.94% of glibc on random-small and 8.04% on the
mixed-lifetime workload. In random-small, cached variants retained roughly
1.3 GiB before explicit trim, compared with about 38 MiB peak process RSS for
glibc. These losses are part of the result, not hidden as tuning opportunities.

The original cached trim repeatedly scanned interleaved lists for each slab. A
linear partition-by-owner rewrite changed the recorded random/8-thread trim times:

| Variant | Before | After | Speedup | After post-trim RSS |
|---|---:|---:|---:|---:|
| Cached mutex | 396.256 s | 0.369 s | 1,073x | 3.59 MiB |
| Cached atomic | 545.879 s | 0.393 s | 1,388x | 3.57 MiB |

The candidate used the same benchmark parameters, preserved low post-trim RSS,
and did not materially regress fixed throughput after same-run normalization to
glibc. This is a single-host WSL2 result, not a portable speedup claim.

Reproduction inputs and outputs are committed in:

- [`benchmarks/results/m6.1-wsl2-20260913`](../benchmarks/results/m6.1-wsl2-20260913/)
  for the full comparison;
- [`benchmarks/results/m6.2-trim-linear-wsl2-20260913`](../benchmarks/results/m6.2-trim-linear-wsl2-20260913/)
  for the trim experiment.

Each directory includes the exact command, environment, raw JSONL, summaries,
and SHA-256 manifest. `scripts/analyze_results.py` and
`scripts/analyze_m6_optimization.py` regenerate and validate the derived data.

The historical commit IDs in the M3 and M6 environments are absent from the
current Git history. The raw data supports recomputing summaries. Rebuilding
the original binaries requires separate copies of those source revisions.

For a new comparison, run `scripts/run_m6_benchmarks.sh <experiment-id>` in
a clean checkout with jemalloc installed. Add `--resume` to continue with the
same settings. The runner records the host, saves a compressed Git archive of
the build inputs in `source.tar.gz`, and checksums it alongside the results.
The archive excludes prior campaign data. The analyzer uses `run-config.json`
to check every expected variant, workload, thread count and repetition.
Resume permits unfinished groups. Final analysis requires the complete matrix.
Runs with less than one second of warmup or three seconds of measurement are
classified as smoke tests.

## Supported use and known limits

The supported use is an explicit allocator library on Linux for experimentation,
testing, and systems-programming study. Callers must obey normal allocation
ownership rules and the additional trim protocol.

Known limits are:

- no interposition, aligned-allocation extensions, `reallocarray`, or Windows/macOS
  implementation;
- no concurrent reclamation or internal stop-the-world coordination;
- no hardening against invalid/double frees beyond the documented API contract;
- no ASan poison/unpoison integration for individual slab slots;
- no claim that the complete allocator is lock-free or wait-free;
- high retention and low throughput on recorded random/mixed cached workloads;
- performance evidence from one WSL2 system, without hardware-counter profiles;
- hosted CI status must be checked separately from the committed local evidence.

## Evidence-backed project statement

Designed and implemented a Linux C11 slab allocator with checked mmap layouts,
16 small-object classes, separately mapped large allocations, bounded pthread
caches, synchronized cross-thread frees, and lock-free whole-list transfers;
validated three allocator variants across GCC, Clang, ASan/UBSan, TSan, controlled
interleavings, and a 150-million-operation stress matrix, then used reproducible
glibc/jemalloc benchmarks to identify and replace a quadratic quiescent-trim
algorithm, reducing its measured WSL2 random/8-thread time by 1,073x–1,388x while
preserving explicit reclamation and failure-rollback guarantees.
