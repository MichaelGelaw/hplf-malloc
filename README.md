# hplf

`hplf` is a Linux-only C11 research allocator built to make allocator design,
concurrency, reclamation, and measurement choices inspectable. It provides an
explicit allocation API rather than replacing the process allocator.

The repository contains three implementations with the same API:

- `hplf`: a globally locked slab allocator and the installed library;
- `hplf_cached_mutex`: bounded per-thread caches with mutex-protected transfers;
- `hplf_cached_atomic`: the same caches with lock-free whole-list transfers.

The cached variants are comparison targets, not installed production libraries.
The atomic claim applies only to their shared transfer primitive; mapping, slab
growth, cache lifecycle, and reclamation can block.

## Build and test

The default presets target 64-bit Linux with glibc, pthreads and always-lock-free
pointer atomics. Install CMake 3.25 or newer, Ninja, GCC (Clang for
`debug-clang`), Python 3.10 or newer, Bash, binutils and standard GNU shell
utilities. The benchmark scripts also use Git and the Linux `/proc` filesystem.

```sh
cmake --preset release
cmake --build --preset release -j
ctest --preset release
```

Debug, Clang, ASan/UBSan, and TSan presets are also provided:

```sh
cmake --preset debug
cmake --build --preset debug -j
ctest --preset debug
```

Replace `debug` with `debug-clang`, `asan-ubsan`, or `tsan`. Sanitizer builds
are intentionally separate. The optional jemalloc benchmark comparator can be
enabled with `-DHPLF_BUILD_JEMALLOC_COMPARATOR=ON`.

For cache hit rates, slab occupancy, mapping counts and contention, enable
`-DHPLF_BUILD_TELEMETRY=ON` and follow the [diagnostic replay guide](docs/telemetry.md).
The option adds separate executables and leaves the timed targets unchanged.

To install the locked static/shared library and public header:

```sh
cmake --install build/release --prefix "$PWD/install"
```

## API

Include `<hplf/allocator.h>` and link `libhplf`:

```c
#include <hplf/allocator.h>

void *p = hplf_calloc(32, sizeof(int));
if (p != NULL) {
    void *resized = hplf_realloc(p, 64 * sizeof(int));
    if (resized != NULL) {
        p = resized;
    }
}
hplf_free(p);
```

The public functions are `hplf_malloc`, `hplf_free`, `hplf_calloc`,
`hplf_realloc`, `hplf_thread_flush`, and `hplf_trim_quiescent`. Zero-size,
null-pointer, overflow, failure-preservation, and `errno` behavior is documented
in [the public header](include/hplf/allocator.h).

Each participating thread must flush its cache and stop allocator activity or
exit before the coordinator calls `hplf_trim_quiescent`. The coordinator must
also flush its own cache. Trim releases fully free slabs and retries failed
large-allocation and thread-descriptor unmaps once per call.

## Design at a glance

Requests up to 4096 bytes use one of 16 size classes in page-rounded 64 KiB slab
mappings. Every slot contains a private metadata prefix followed by storage
aligned for fundamental C types. Larger requests receive dedicated mappings.
Pointer recovery uses the fixed prefix offset, not address masking.

Cached variants retain at most 32 blocks per class and 64 KiB of complete slot storage
(including metadata and alignment padding) per thread, refilling up to 16 blocks. Thread descriptors are separately mapped,
registered for pthread exit cleanup, and fall back to an uncached path if setup
fails. Quiescent trim partitions detached free blocks by owning slab and releases
only slabs whose complete slot population is accounted for.

See the [engineering report](docs/engineering-report.md) for invariants, progress
limits, validation, benchmark results, and known limitations.

## Measured results

The [December 2026 comparison](docs/benchmark-2026-12-13.md) covers five
allocators on one eight-logical-CPU WSL2 host. At eight threads, cached atomic
reached 10.50 million 64-byte pairs/s (96% of glibc) and 3.30 million random
calls/s (33% of glibc). Median peak process memory on random allocation reached
2,464 MiB for cached atomic and 41 MiB for locked HPLF. The
[retention probe](docs/telemetry.md#retention-under-repeated-work) shows how
empty slab mappings accumulate with repeated work.

### Earlier measurements

Historical five-run Release measurements on one 8-logical-CPU WSL2 laptop
predate the slot-byte accounting and batch traversal changes. They found the cached
atomic variant at 11.21 million fixed 64-byte operations/s with eight threads
(95.4% of glibc), but only 0.77 million calls/s on random-small allocation
(6.94% of glibc). This is a workload-specific research result, not a claim that
`hplf` is generally faster.

An algorithmic change reduced cached quiescent-trim time from 396.256 to 0.369
seconds for the mutex variant and from 545.879 to 0.393 seconds for the atomic
variant in the recorded random/8-thread probe. The public raw data, environment,
commands, checksums, summaries, and charts are under
[`benchmarks/results`](benchmarks/results/).

The historical source revisions are absent from this repository's Git history.
The [engineering report](docs/engineering-report.md) covers the limits of the
recorded latency samples and how new runs preserve their sources.

## Scope and limitations

- Linux only; the recorded performance environment is WSL2, not native Linux.
- Explicit API only: no `LD_PRELOAD`, aligned-allocation extensions, or drop-in
  replacement for the system allocator.
- No concurrent trim. Calling trim without the documented global-quiescence
  protocol is outside the API contract.
- The allocator as a whole is not lock-free, and the atomic variant requires
  always-lock-free pointer atomics.
- ASan cannot independently detect every intra-slab boundary error because slot
  poison/unpoison integration is not implemented.
- The current caches perform poorly and retain substantial memory on the recorded
  random-size and mixed-lifetime workloads.
- The project is research/portfolio software, not a hardened general-purpose
  allocator.

## License

MIT. See [LICENSE](LICENSE).
