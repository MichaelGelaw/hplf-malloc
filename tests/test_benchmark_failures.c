/* Compile the private harness here so failure ownership is directly testable. */
#include <time.h>

static int fail_clock_at;
static int clock_calls;

static int fault_clock_gettime(clockid_t clock, struct timespec *value)
{
    if (fail_clock_at != 0 && ++clock_calls == fail_clock_at) {
        return -1;
    }
    return clock_gettime(clock, value);
}

#define clock_gettime fault_clock_gettime
#include "../benchmarks/workloads.c"
#undef clock_gettime

#define CHECK(condition) do {     if (!(condition)) {         fprintf(stderr, "check failed at %s:%d: %s\n",                 __FILE__, __LINE__, #condition);         return 1;     } } while (0)

struct allocation {
    struct allocation *next;
    size_t size;
    max_align_t alignment;
    unsigned char payload[];
};

static pthread_mutex_t allocation_mutex = PTHREAD_MUTEX_INITIALIZER;
static struct allocation *allocations;
static size_t allocation_calls;
static size_t invalid_frees;
static int fail_allocations;
static int corrupt_resize;

void *benchmark_allocate(size_t size)
{
    struct allocation *allocation;

    (void)pthread_mutex_lock(&allocation_mutex);
    ++allocation_calls;
    if (fail_allocations) {
        (void)pthread_mutex_unlock(&allocation_mutex);
        return NULL;
    }
    allocation = malloc(sizeof(*allocation) + size);
    if (allocation != NULL) {
        allocation->size = size;
        allocation->next = allocations;
        allocations = allocation;
    }
    (void)pthread_mutex_unlock(&allocation_mutex);
    return allocation == NULL ? NULL : allocation->payload;
}

void benchmark_deallocate(void *pointer)
{
    struct allocation **link;

    if (pointer == NULL) {
        return;
    }
    (void)pthread_mutex_lock(&allocation_mutex);
    for (link = &allocations; *link != NULL; link = &(*link)->next) {
        if ((*link)->payload == pointer) {
            struct allocation *allocation = *link;
            *link = allocation->next;
            free(allocation);
            (void)pthread_mutex_unlock(&allocation_mutex);
            return;
        }
    }
    ++invalid_frees;
    (void)pthread_mutex_unlock(&allocation_mutex);
}

void *benchmark_allocate_zeroed(size_t count, size_t size)
{
    void *pointer = benchmark_allocate(count * size);
    if (pointer != NULL) {
        memset(pointer, 0, count * size);
    }
    return pointer;
}

void *benchmark_resize(void *pointer, size_t size)
{
    struct allocation *old;
    unsigned char *replacement = benchmark_allocate(size);

    if (replacement == NULL) {
        return NULL;
    }
    for (old = allocations; old != NULL; old = old->next) {
        if (old->payload == pointer) {
            memcpy(replacement, pointer, old->size < size ? old->size : size);
            benchmark_deallocate(pointer);
            if (corrupt_resize) {
                replacement[0] ^= 1;
            }
            return replacement;
        }
    }
    abort();
}

void benchmark_flush(void) {}
size_t benchmark_trim(void) { return 0; }

static struct benchmark_config config_for(enum benchmark_workload workload)
{
    return (struct benchmark_config){
        .workload = workload, .threads = 1, .seed = 17,
        .warmup_ns = 1000000, .duration_ns = 1000000,
        .live_slots = 1, .fixed_size = 64, .repetition = 1
    };
}

static int test_realloc_validation_cleanup(void)
{
    struct benchmark_config config = config_for(BENCHMARK_RANDOM);
    struct run_context run = {.config = &config};
    struct live_slot slot = {0};
    struct worker_context worker = {.run = &run, .slots = &slot};
    struct worker_stats stats = {0};
    struct trace_entry entry = {.size = 64, .key = 4, .kind = TRACE_TOGGLE};

    CHECK(slot_allocate(&slot, &entry, &stats, 0));
    entry.size = 16;
    corrupt_resize = 1;
    CHECK(!execute_entry(&worker, &entry, &stats));
    corrupt_resize = 0;
    cleanup_slots(&worker);
    CHECK(invalid_frees == 0);
    CHECK(allocations == NULL);
    return 0;
}

static int test_corrupt_pair_cleanup(void)
{
    struct live_slot slot = {0};
    struct worker_stats stats = {0};
    struct trace_entry entry = {.size = 64, .key = 4};

    CHECK(slot_allocate(&slot, &entry, &stats, 0));
    slot.pointer[0] ^= 1;
    CHECK(!slot_release(&slot, &stats));
    CHECK(slot.pointer == NULL);
    CHECK(allocations == NULL);
    return 0;
}

static int test_sample_clock_failure_cleanup(void)
{
    struct benchmark_config config = config_for(BENCHMARK_FIXED);
    struct run_context run = {.config = &config};
    struct worker_context worker = {.run = &run};
    struct worker_stats stats = {0};
    struct trace_entry entry = {.size = 64, .key = 4};

    config.sample_every = 1;
    fail_clock_at = 2;
    clock_calls = 0;
    CHECK(!execute_pair(&worker, &entry, &stats));
    fail_clock_at = 0;
    CHECK(allocations == NULL);
    return 0;
}

static int test_queued_failure_cleanup(void)
{
    struct benchmark_config config = config_for(BENCHMARK_HANDOFF);
    struct run_context run;
    struct queue_item item = {.size = 64};

    if (!prepare_run(&run, &config)) {
        destroy_run(&run);
        return 1;
    }
    item.pointer = benchmark_allocate(item.size);
    if (item.pointer == NULL || !queue_push(&run, item)) {
        benchmark_deallocate(item.pointer);
        destroy_run(&run);
        return 1;
    }
    destroy_run(&run);
    CHECK(allocations == NULL);
    return 0;
}

static int test_ring_failure_before_entry(void)
{
    struct benchmark_config config = config_for(BENCHMARK_RING);
    struct run_context run;
    pthread_t thread;
    size_t before = allocation_calls;

    if (!prepare_run(&run, &config)) {
        destroy_run(&run);
        return 1;
    }
    if (pthread_create(&thread, NULL, run_worker, &run.workers[0]) != 0) {
        destroy_run(&run);
        return 1;
    }
    wait_for_count(&run, &run.ready);
    set_phase(&run, PHASE_PREPARE_WARMUP);
    wait_for_count(&run, &run.warmup_ready);
    reset_phase_state(&run);
    run.deadline_ns = 0;
    fail_allocations = 1;
    /* Model a peer failing before this worker enters the collective phase. */
    atomic_store(&run.failed, 1);
    set_phase(&run, PHASE_WARMUP);
    wait_for_count(&run, &run.warmup_done);
    set_phase(&run, PHASE_STOP);
    CHECK(pthread_join(thread, NULL) == 0);
    fail_allocations = 0;
    destroy_run(&run);
    CHECK(allocation_calls == before + 1);
    CHECK(allocations == NULL);
    return 0;
}

static int test_latency_window(void)
{
    static struct latency_histogram histogram;
    for (size_t i = 0; i < 100000; ++i) {
        record_latency(&histogram, 80);
    }
    for (size_t i = 0; i < 2000; ++i) {
        record_latency(&histogram, 4096);
    }
    CHECK(histogram.count == 102000);
    CHECK(latency_percentile(&histogram, 95) == 80);
    CHECK(latency_percentile(&histogram, 99) == 4096);
    record_latency(&histogram, UINT64_MAX);
    CHECK(latency_percentile(&histogram, 100) == (UINT64_C(1023) << 54));
    return 0;
}

static int test_null_error_buffer(void)
{
    struct benchmark_config config = config_for(BENCHMARK_FIXED);
    struct benchmark_result result;
    CHECK(!benchmark_run(&config, &result, NULL, 16));
    return 0;
}

int main(int argc, char **argv)
{
    CHECK(argc == 2);
    if (strcmp(argv[1], "latency") == 0) return test_latency_window();
    if (strcmp(argv[1], "realloc") == 0) return test_realloc_validation_cleanup();
    if (strcmp(argv[1], "payload") == 0) return test_corrupt_pair_cleanup();
    if (strcmp(argv[1], "clock") == 0) return test_sample_clock_failure_cleanup();
    if (strcmp(argv[1], "queue") == 0) return test_queued_failure_cleanup();
    if (strcmp(argv[1], "ring") == 0) return test_ring_failure_before_entry();
    if (strcmp(argv[1], "error-buffer") == 0) return test_null_error_buffer();
    return 2;
}
