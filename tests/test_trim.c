#include <hplf/allocator.h>

#include "allocator_test.h"
#include "os_memory.h"
#ifdef HPLF_VARIANT_CACHED
#include "thread_cache_lifecycle.h"
#endif

#include <pthread.h>
#include <sched.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#ifndef HPLF_TEST_VARIANT_NAME
#define HPLF_TEST_VARIANT_NAME "locked"
#endif

#define CHECK(condition)                                                        \
    do {                                                                        \
        if (!(condition)) {                                                     \
            fprintf(stderr, "check failed at %s:%d: %s\n",                    \
                    __FILE__, __LINE__, #condition);                            \
            return 1;                                                           \
        }                                                                       \
    } while (0)

static int check_empty_snapshot(void)
{
    struct hplf_trim_test_snapshot snapshot;

    CHECK(hplf_trim_test_snapshot(&snapshot));
    CHECK(snapshot.slab_count == 0);
    CHECK(snapshot.slab_bytes == 0);
    CHECK(snapshot.total_slots == 0);
    CHECK(snapshot.free_slots == 0);
    CHECK(snapshot.live_slots == 0);
    CHECK(snapshot.list_links_valid);
    CHECK(snapshot.unique_free_slots);
    return 0;
}

static int test_full_multiclass_and_reuse(void)
{
    const size_t sizes[] = {16, 192, 4096};
    unsigned char *pointers[sizeof(sizes) / sizeof(sizes[0])];
    struct hplf_trim_test_snapshot before;
    struct hplf_os_test_counters counters;
    unsigned char *after_trim;
    size_t index;

    hplf_os_test_faults_reset();
    for (index = 0; index < sizeof(sizes) / sizeof(sizes[0]); ++index) {
        pointers[index] = hplf_malloc(sizes[index]);
        CHECK(pointers[index] != NULL);
        memset(pointers[index], (int)(0x31 + index), sizes[index]);
    }
    for (index = 0; index < sizeof(sizes) / sizeof(sizes[0]); ++index) {
        hplf_free(pointers[index]);
    }
    hplf_thread_flush();

    CHECK(hplf_trim_test_snapshot(&before));
    CHECK(before.slab_count == sizeof(sizes) / sizeof(sizes[0]));
    CHECK(before.free_slots == before.total_slots);
    CHECK(before.live_slots == 0);
    CHECK(hplf_trim_quiescent() == before.slab_bytes);
    CHECK(check_empty_snapshot() == 0);
    CHECK(hplf_trim_quiescent() == 0);

    hplf_os_test_get_counters(&counters);
    CHECK(counters.successful_unmaps == before.slab_count);

    /* Reclamation must leave every variant able to create and release new slabs. */
    after_trim = hplf_malloc(384);
    CHECK(after_trim != NULL);
    memset(after_trim, 0xa6, 384);
    CHECK(after_trim[0] == 0xa6 && after_trim[383] == 0xa6);
    hplf_free(after_trim);
    hplf_thread_flush();
    CHECK(hplf_trim_quiescent() != 0);
    return check_empty_snapshot();
}

static int test_one_live_slot_pins_only_its_slab(void)
{
    enum { ALLOCATION_COUNT = 1024 };
    unsigned char *pointers[ALLOCATION_COUNT];
    struct hplf_trim_test_snapshot before;
    struct hplf_trim_test_snapshot after;
    size_t released;
    size_t index;

    for (index = 0; index < ALLOCATION_COUNT; ++index) {
        pointers[index] = hplf_malloc(16);
        CHECK(pointers[index] != NULL);
        memset(pointers[index], (int)(index & 0xff), 16);
    }
    memset(pointers[0], 0x5a, 16);
    for (index = 1; index < ALLOCATION_COUNT; ++index) {
        hplf_free(pointers[index]);
    }
    hplf_thread_flush();

    CHECK(hplf_trim_test_snapshot(&before));
    CHECK(before.slab_count == 2);
    CHECK(before.live_slots == 1);
    CHECK(before.free_slots + 1 == before.total_slots);
    released = hplf_trim_quiescent();
    CHECK(released != 0 && released < before.slab_bytes);
    CHECK(hplf_trim_test_snapshot(&after));
    CHECK(after.slab_count == 1);
    CHECK(after.slab_bytes == before.slab_bytes - released);
    CHECK(after.live_slots == 1);
    CHECK(after.free_slots + 1 == after.total_slots);
    CHECK(pointers[0][0] == 0x5a && pointers[0][15] == 0x5a);
    CHECK(hplf_trim_quiescent() == 0);

    hplf_free(pointers[0]);
    hplf_thread_flush();
    CHECK(hplf_trim_quiescent() == after.slab_bytes);
    return check_empty_snapshot();
}

static int test_unmap_failure_restores_every_reference(void)
{
    struct hplf_trim_test_snapshot before;
    struct hplf_trim_test_snapshot restored;
    struct hplf_os_test_counters counters;
    unsigned char *pointer = hplf_malloc(768);

    CHECK(pointer != NULL);
    memset(pointer, 0x77, 768);
    hplf_free(pointer);
    hplf_thread_flush();
    CHECK(hplf_trim_test_snapshot(&before));
    CHECK(before.slab_count == 1 && before.live_slots == 0);

    hplf_os_test_faults_reset();
    hplf_os_test_fail_unmap_on(1);
    CHECK(hplf_trim_quiescent() == 0);
    hplf_os_test_get_counters(&counters);
    CHECK(counters.unmap_attempts == 1);
    CHECK(counters.successful_unmaps == 0);
    CHECK(hplf_trim_test_snapshot(&restored));
    CHECK(restored.slab_count == before.slab_count);
    CHECK(restored.slab_bytes == before.slab_bytes);
    CHECK(restored.total_slots == before.total_slots);
    CHECK(restored.free_slots == before.free_slots);
    CHECK(restored.live_slots == 0);

    hplf_os_test_faults_reset();
    CHECK(hplf_trim_quiescent() == before.slab_bytes);
    return check_empty_snapshot();
}

#ifdef HPLF_VARIANT_CACHED
static int test_stale_head_is_rejected_before_dereference(void)
{
    struct hplf_trim_test_snapshot snapshot;
    void *pointer = hplf_malloc(16);

    CHECK(pointer != NULL);
    hplf_free(pointer);
    hplf_thread_flush();
    CHECK(hplf_trim_test_snapshot(&snapshot));

    /* A deliberately invalid opaque address must be classified, not followed. */
    hplf_trim_test_replace_transfer_head(0, (void *)(uintptr_t)1);
    CHECK(!hplf_trim_test_snapshot(&snapshot));
    CHECK(!snapshot.list_links_valid);
    return 0;
}
#endif

enum { WORKER_COUNT = 4 };

struct worker_control {
    _Atomic size_t ready;
    _Atomic int phase;
};

struct worker_argument {
    struct worker_control *control;
    unsigned char *pointer;
    size_t size;
    unsigned char pattern;
};

static void wait_for_phase(const struct worker_control *control, int phase)
{
    while (atomic_load_explicit(&control->phase, memory_order_acquire) < phase) {
        (void)sched_yield();
    }
}

static void *trim_worker(void *context)
{
    struct worker_argument *argument = context;

    argument->pointer = hplf_malloc(argument->size);
    if (argument->pointer == NULL) {
        return (void *)(uintptr_t)1;
    }
    memset(argument->pointer, argument->pattern, argument->size);
    hplf_thread_flush();
    (void)atomic_fetch_add_explicit(&argument->control->ready,
                                    1,
                                    memory_order_release);
    wait_for_phase(argument->control, 1);

    if (argument->pointer[0] != argument->pattern ||
        argument->pointer[argument->size - 1] != argument->pattern) {
        return (void *)(uintptr_t)2;
    }
    hplf_free(argument->pointer);
    hplf_thread_flush();
    (void)atomic_fetch_add_explicit(&argument->control->ready,
                                    1,
                                    memory_order_release);
    wait_for_phase(argument->control, 2);
    return NULL;
}

static void wait_for_ready(const struct worker_control *control, size_t count)
{
    while (atomic_load_explicit(&control->ready, memory_order_acquire) < count) {
        (void)sched_yield();
    }
}

static int test_stopped_workers_flush_before_each_trim(void)
{
    const size_t sizes[WORKER_COUNT] = {16, 192, 768, 4096};
    struct worker_control control = {
        .ready = ATOMIC_VAR_INIT(0),
        .phase = ATOMIC_VAR_INIT(0)
    };
    struct worker_argument arguments[WORKER_COUNT];
    pthread_t threads[WORKER_COUNT];
    struct hplf_trim_test_snapshot snapshot;
    size_t index;
#ifdef HPLF_VARIANT_CACHED
    struct hplf_cache_lifecycle_test_stats lifecycle;

    hplf_cache_lifecycle_test_reset();
#endif

    for (index = 0; index < WORKER_COUNT; ++index) {
        arguments[index] = (struct worker_argument){
            .control = &control,
            .pointer = NULL,
            .size = sizes[index],
            .pattern = (unsigned char)(0x81 + index)
        };
        CHECK(pthread_create(&threads[index], NULL, trim_worker,
                             &arguments[index]) == 0);
    }

    wait_for_ready(&control, WORKER_COUNT);
    CHECK(hplf_trim_test_snapshot(&snapshot));
    CHECK(snapshot.slab_count == WORKER_COUNT);
    CHECK(snapshot.live_slots == WORKER_COUNT);
    for (index = 0; index < WORKER_COUNT; ++index) {
        CHECK(arguments[index].pointer[0] == arguments[index].pattern);
        CHECK(arguments[index].pointer[sizes[index] - 1] ==
              arguments[index].pattern);
    }
    CHECK(hplf_trim_quiescent() == 0);
#ifdef HPLF_VARIANT_CACHED
    hplf_cache_lifecycle_test_get(&lifecycle);
    CHECK(lifecycle.active_descriptors == WORKER_COUNT);
    CHECK(lifecycle.descriptor_unmaps == 0);
#endif

    atomic_store_explicit(&control.phase, 1, memory_order_release);
    wait_for_ready(&control, 2 * WORKER_COUNT);
    CHECK(hplf_trim_test_snapshot(&snapshot));
    CHECK(snapshot.live_slots == 0);
    CHECK(snapshot.free_slots == snapshot.total_slots);
    CHECK(hplf_trim_quiescent() == snapshot.slab_bytes);
    CHECK(check_empty_snapshot() == 0);
#ifdef HPLF_VARIANT_CACHED
    hplf_cache_lifecycle_test_get(&lifecycle);
    CHECK(lifecycle.active_descriptors == WORKER_COUNT);
    CHECK(lifecycle.descriptor_unmaps == 0);
#endif

    atomic_store_explicit(&control.phase, 2, memory_order_release);
    for (index = 0; index < WORKER_COUNT; ++index) {
        void *result;

        CHECK(pthread_join(threads[index], &result) == 0);
        CHECK(result == NULL);
    }
#ifdef HPLF_VARIANT_CACHED
    hplf_cache_lifecycle_test_get(&lifecycle);
    CHECK(lifecycle.active_descriptors == 0);
    CHECK(lifecycle.descriptor_unmaps == WORKER_COUNT);
    CHECK(lifecycle.descriptor_maps == WORKER_COUNT);
#endif
    return 0;
}

int main(int argc, char **argv)
{
    int result;

    CHECK(argc == 2);
    if (strcmp(argv[1], "full") == 0) {
        result = test_full_multiclass_and_reuse();
    } else if (strcmp(argv[1], "pinned") == 0) {
        result = test_one_live_slot_pins_only_its_slab();
    } else if (strcmp(argv[1], "rollback") == 0) {
        result = test_unmap_failure_restores_every_reference();
#ifdef HPLF_VARIANT_CACHED
    } else if (strcmp(argv[1], "stale") == 0) {
        result = test_stale_head_is_rejected_before_dereference();
#endif
    } else if (strcmp(argv[1], "workers") == 0) {
        result = test_stopped_workers_flush_before_each_trim();
    } else {
        fprintf(stderr, "unknown trim scenario: %s\n", argv[1]);
        return 2;
    }
    if (result == 0) {
        printf("trim variant=%s scenario=%s status=ok\n",
               HPLF_TEST_VARIANT_NAME, argv[1]);
    }
    return result;
}
