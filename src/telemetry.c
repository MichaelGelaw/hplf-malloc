#include "telemetry.h"

#ifdef HPLF_VARIANT_CACHED
#include "thread_cache_lifecycle.h"
#endif

#include <errno.h>
#include <stdatomic.h>

_Thread_local struct hplf_events hplf_thread_events;

/* Slow-path counters survive worker exit, including pthread key destructors.
 * Snapshot consistency comes from the caller's quiescence protocol. */
static _Atomic uint64_t maps;
static _Atomic uint64_t unmaps;
static _Atomic uint64_t mapped_bytes;

void hplf_telemetry_map(size_t length)
{
    atomic_fetch_add_explicit(&maps, 1, memory_order_relaxed);
    atomic_fetch_add_explicit(&mapped_bytes, length, memory_order_relaxed);
}

void hplf_telemetry_unmap(size_t length)
{
    atomic_fetch_add_explicit(&unmaps, 1, memory_order_relaxed);
    atomic_fetch_sub_explicit(&mapped_bytes, length, memory_order_relaxed);
}

struct hplf_mappings hplf_telemetry_mappings_quiescent(void)
{
    return (struct hplf_mappings){
        .maps = atomic_load_explicit(&maps, memory_order_relaxed),
        .unmaps = atomic_load_explicit(&unmaps, memory_order_relaxed),
        .mapped_bytes = atomic_load_explicit(&mapped_bytes, memory_order_relaxed)
    };
}

int hplf_telemetry_lock(pthread_mutex_t *mutex, uint64_t *locks, uint64_t *busy)
{
    /* A busy trylock is a contention observation, not a wait duration. */
    ++*locks;
    int status = pthread_mutex_trylock(mutex);
    if (status != EBUSY) {
        return status;
    }
    ++*busy;
    return pthread_mutex_lock(mutex);
}

size_t hplf_telemetry_cached_bytes(void)
{
#ifdef HPLF_VARIANT_CACHED
    struct hplf_thread_cache *cache = hplf_cache_current();
    return cache == NULL ? 0 : cache->total_slot_bytes;
#else
    return 0;
#endif
}
