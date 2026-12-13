#ifndef HPLF_TELEMETRY_H
#define HPLF_TELEMETRY_H

#ifdef HPLF_TELEMETRY
#include <pthread.h>
#include <stddef.h>
#include <stdint.h>

/* SD-025: one writer per event buffer. Copy it from the owning thread
 * before cache flush or teardown. No shared writes on cache hits. */
#define HPLF_EVENT_FIELDS(X) \
    X(small_requests) X(cache_hits) X(cache_misses) X(cache_bypasses) \
    X(refill_blocks) X(direct_takes) X(evicted_blocks) \
    X(detaches) X(empty_detaches) X(detached_blocks) \
    X(publications) X(published_blocks) X(cas_retries) \
    X(registry_locks) X(registry_busy) X(transfer_locks) X(transfer_busy)

struct hplf_events {
#define HPLF_FIELD(name) uint64_t name;
    HPLF_EVENT_FIELDS(HPLF_FIELD)
#undef HPLF_FIELD
};

extern _Thread_local struct hplf_events hplf_thread_events;

struct hplf_mappings {
    uint64_t maps;
    uint64_t unmaps;
    uint64_t mapped_bytes;
};

struct hplf_heap {
    size_t slabs;
    size_t slab_bytes;
    size_t slots;
    size_t live_slots;
    size_t live_capacity;
    size_t free_slab_bytes;
    size_t partial_free_slots;
    size_t partial_free_capacity;
    size_t metadata_padding_bytes;
};

void hplf_telemetry_map(size_t length);
void hplf_telemetry_unmap(size_t length);
int hplf_telemetry_lock(pthread_mutex_t *mutex, uint64_t *locks, uint64_t *busy);
size_t hplf_telemetry_cached_bytes(void);

/* Caller stops all allocator activity. For the slab snapshot, all participating
 * threads must also flush. Live dedicated mappings are outside slab metrics. */
struct hplf_mappings hplf_telemetry_mappings_quiescent(void);
struct hplf_heap hplf_telemetry_heap_quiescent(void);

#define HPLF_COUNT(field, value) (hplf_thread_events.field += (value))
#define HPLF_LOCK(mutex, name) \
    hplf_telemetry_lock((mutex), &hplf_thread_events.name##_locks, \
                        &hplf_thread_events.name##_busy)
#else
#define HPLF_COUNT(field, value) ((void)0)
#define HPLF_LOCK(mutex, name) pthread_mutex_lock(mutex)
#endif

#endif
