#include <hplf/allocator.h>

#include "pattern.h"

#ifdef HPLF_STRESS_CACHED
#include "allocator_test.h"
#endif

#include <errno.h>
#include <inttypes.h>
#include <pthread.h>
#include <sched.h>
#include <stdatomic.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifndef HPLF_STRESS_VARIANT_NAME
#define HPLF_STRESS_VARIANT_NAME "unknown"
#endif

#define HPLF_STRESS_MAX_THREADS ((size_t)64)
#define HPLF_STRESS_LIVE_SLOTS ((size_t)32)

enum stress_failure_code {
    STRESS_OK,
    STRESS_ALLOCATE_NULL,
    STRESS_ZERO_MISMATCH,
    STRESS_LIVE_CORRUPTION,
    STRESS_REALLOCATE_NULL,
    STRESS_REALLOCATE_CORRUPTION,
    STRESS_THREAD_CREATE,
    STRESS_THREAD_JOIN,
    STRESS_OPERATION_COUNT,
    STRESS_OWNERSHIP_SNAPSHOT,
    STRESS_TRIM
};

struct stress_failure {
    _Atomic int code;
    size_t worker;
    size_t operation;
    size_t slot;
    size_t size;
    int system_error;
};

struct stress_config {
    size_t threads;
    size_t operations;
    uint64_t seed;
};

struct stress_shared {
    struct stress_config config;
    struct stress_failure failure;
    _Atomic bool start;
};

struct stress_live {
    unsigned char *pointer;
    size_t size;
    uint64_t key;
};

struct stress_worker {
    struct stress_shared *shared;
    size_t index;
    size_t first_operation;
    size_t operation_count;
    size_t completed;
};

static uint64_t next_random(uint64_t *state)
{
    uint64_t value = *state;

    value ^= value >> 12;
    value ^= value << 25;
    value ^= value >> 27;
    *state = value;
    return value * UINT64_C(0x2545f4914f6cdd1d);
}

static uint64_t mix64(uint64_t value)
{
    value ^= value >> 30;
    value *= UINT64_C(0xbf58476d1ce4e5b9);
    value ^= value >> 27;
    value *= UINT64_C(0x94d049bb133111eb);
    return value ^ (value >> 31);
}

static size_t stress_size(uint64_t random, size_t operation)
{
    if (operation % 4093 == 0) {
        return 4097 + (size_t)(random % 4096);
    }
    if (operation % 127 == 0) {
        return 257 + (size_t)(random % 3840);
    }
    return 1 + (size_t)(random % 256);
}

static void report_failure(struct stress_shared *shared,
                           enum stress_failure_code code,
                           size_t worker,
                           size_t operation,
                           size_t slot,
                           size_t size,
                           int system_error)
{
    int expected = STRESS_OK;

    /* Only the CAS winner writes detail fields; main reads them after all joins. */
    if (atomic_compare_exchange_strong(&shared->failure.code,
                                       &expected,
                                       code)) {
        shared->failure.worker = worker;
        shared->failure.operation = operation;
        shared->failure.slot = slot;
        shared->failure.size = size;
        shared->failure.system_error = system_error;
    }
}

static bool check_entry(struct stress_worker *worker,
                        const struct stress_live *entry,
                        size_t operation,
                        size_t slot,
                        enum stress_failure_code code)
{
    if (entry->pointer != NULL &&
        !hplf_test_pattern_matches(entry->pointer, entry->size, entry->key)) {
        report_failure(worker->shared,
                       code,
                       worker->index,
                       operation,
                       slot,
                       entry->size,
                       0);
        return false;
    }
    return true;
}

static void *run_stress_worker(void *argument)
{
    struct stress_worker *worker = argument;
    struct stress_live live[HPLF_STRESS_LIVE_SLOTS] = {0};
    uint64_t state = mix64(worker->shared->config.seed ^ worker->index);
    size_t local_operation;

    while (!atomic_load_explicit(&worker->shared->start, memory_order_acquire)) {
        (void)sched_yield();
    }

    for (local_operation = 0;
         local_operation < worker->operation_count &&
         atomic_load(&worker->shared->failure.code) == STRESS_OK;
         ++local_operation) {
        size_t operation = worker->first_operation + local_operation;
        uint64_t random = next_random(&state);
        size_t slot = (size_t)(random % HPLF_STRESS_LIVE_SLOTS);
        struct stress_live *entry = &live[slot];

        if (!check_entry(worker,
                         entry,
                         operation,
                         slot,
                         STRESS_LIVE_CORRUPTION)) {
            break;
        }
        if (entry->pointer == NULL) {
            size_t size = stress_size(next_random(&state), operation);
            uint64_t key = next_random(&state);

            if ((random & 7) == 0) {
                size_t byte;

                entry->pointer = hplf_calloc(1, size);
                if (entry->pointer != NULL) {
                    for (byte = 0; byte < size; ++byte) {
                        if (entry->pointer[byte] != 0) {
                            report_failure(worker->shared,
                                           STRESS_ZERO_MISMATCH,
                                           worker->index,
                                           operation,
                                           slot,
                                           size,
                                           0);
                            break;
                        }
                    }
                }
            } else {
                entry->pointer = hplf_malloc(size);
            }
            if (entry->pointer == NULL) {
                report_failure(worker->shared,
                               STRESS_ALLOCATE_NULL,
                               worker->index,
                               operation,
                               slot,
                               size,
                               errno);
                break;
            }
            if (atomic_load(&worker->shared->failure.code) != STRESS_OK) {
                break;
            }
            entry->size = size;
            entry->key = key;
            hplf_test_pattern_fill(entry->pointer, entry->size, entry->key);
        } else if ((random & 3) == 0) {
            hplf_free(entry->pointer);
            *entry = (struct stress_live){0};
        } else {
            size_t new_size = stress_size(next_random(&state), operation);
            size_t preserved = entry->size < new_size ? entry->size : new_size;
            unsigned char *replacement;
            uint64_t new_key = next_random(&state);

            replacement = hplf_realloc(entry->pointer, new_size);

            if (replacement == NULL) {
                report_failure(worker->shared,
                               STRESS_REALLOCATE_NULL,
                               worker->index,
                               operation,
                               slot,
                               new_size,
                               errno);
                break;
            }
            if (!hplf_test_pattern_matches(replacement,
                                           preserved,
                                           entry->key)) {
                report_failure(worker->shared,
                               STRESS_REALLOCATE_CORRUPTION,
                               worker->index,
                               operation,
                               slot,
                               preserved,
                               0);
                /* A successful resize may shrink storage; do not check it using
                 * the old length again during cleanup.
                 */
                hplf_free(replacement);
                *entry = (struct stress_live){0};
                break;
            }
            entry->pointer = replacement;
            entry->size = new_size;
            entry->key = new_key;
            hplf_test_pattern_fill(entry->pointer, entry->size, entry->key);
        }

        ++worker->completed;
        if ((local_operation & 1023) == 0) {
            size_t live_slot;

            for (live_slot = 0;
                 live_slot < HPLF_STRESS_LIVE_SLOTS;
                 ++live_slot) {
                if (!check_entry(worker,
                                 &live[live_slot],
                                 operation,
                                 live_slot,
                                 STRESS_LIVE_CORRUPTION)) {
                    break;
                }
            }
        }
    }

    for (local_operation = 0;
         local_operation < HPLF_STRESS_LIVE_SLOTS;
         ++local_operation) {
        if (check_entry(worker,
                        &live[local_operation],
                        worker->first_operation + worker->completed,
                        local_operation,
                        STRESS_LIVE_CORRUPTION)) {
            hplf_free(live[local_operation].pointer);
        }
    }
    hplf_thread_flush();
    return NULL;
}

static bool parse_size(const char *text, size_t minimum, size_t *value)
{
    char *end;
    uintmax_t parsed;

    if (text == NULL || text[0] < '0' || text[0] > '9') {
        return false;
    }
    errno = 0;
    parsed = strtoumax(text, &end, 10);
    if (errno != 0 || end == text || *end != '\0' || parsed < minimum ||
        parsed > SIZE_MAX) {
        return false;
    }
    *value = (size_t)parsed;
    return true;
}

static bool parse_seed(const char *text, uint64_t *value)
{
    char *end;
    uintmax_t parsed;

    if (text == NULL || text[0] < '0' || text[0] > '9') {
        return false;
    }
    errno = 0;
    parsed = strtoumax(text, &end, 0);
    if (errno != 0 || end == text || *end != '\0' || parsed > UINT64_MAX) {
        return false;
    }
    *value = (uint64_t)parsed;
    return true;
}

static bool parse_arguments(int argc,
                            char **argv,
                            struct stress_config *config)
{
    int index;

    *config = (struct stress_config){4, 100000, UINT64_C(20260912)};
    for (index = 1; index < argc; index += 2) {
        if (index + 1 == argc) {
            return false;
        }
        if (strcmp(argv[index], "--threads") == 0) {
            if (!parse_size(argv[index + 1], 1, &config->threads) ||
                config->threads > HPLF_STRESS_MAX_THREADS) {
                return false;
            }
        } else if (strcmp(argv[index], "--operations") == 0) {
            if (!parse_size(argv[index + 1], 1, &config->operations)) {
                return false;
            }
        } else if (strcmp(argv[index], "--seed") == 0) {
            if (!parse_seed(argv[index + 1], &config->seed)) {
                return false;
            }
        } else {
            return false;
        }
    }
    return true;
}

static const char *failure_name(int code)
{
    static const char *const names[] = {
        "ok", "allocate_null", "zero_mismatch", "live_corruption",
        "reallocate_null", "reallocate_corruption", "thread_create",
        "thread_join", "operation_count", "ownership_snapshot", "trim"
    };

    return code >= STRESS_OK && code <= STRESS_TRIM ? names[code] : "unknown";
}

int main(int argc, char **argv)
{
    struct stress_shared shared = {0};
    struct stress_worker workers[HPLF_STRESS_MAX_THREADS] = {0};
    pthread_t threads[HPLF_STRESS_MAX_THREADS];
    size_t created = 0;
    size_t index;
    size_t completed = 0;
    size_t released;
    int code;

    if (!parse_arguments(argc, argv, &shared.config)) {
        fprintf(stderr,
                "usage: %s [--threads 1..64] [--operations N] [--seed N]\n",
                argv[0]);
        return 2;
    }
    atomic_init(&shared.failure.code, STRESS_OK);
    atomic_init(&shared.start, false);

    for (index = 0; index < shared.config.threads; ++index) {
        size_t quotient = shared.config.operations / shared.config.threads;
        size_t remainder = shared.config.operations % shared.config.threads;
        int error;

        workers[index].shared = &shared;
        workers[index].index = index;
        workers[index].first_operation = index * quotient +
                                         (index < remainder ? index : remainder);
        workers[index].operation_count = quotient + (index < remainder ? 1 : 0);
        error = pthread_create(&threads[index], NULL, run_stress_worker,
                               &workers[index]);
        if (error != 0) {
            report_failure(&shared, STRESS_THREAD_CREATE, index, 0, 0, 0, error);
            break;
        }
        ++created;
    }
    atomic_store_explicit(&shared.start, true, memory_order_release);
    for (index = 0; index < created; ++index) {
        int error = pthread_join(threads[index], NULL);

        if (error != 0) {
            report_failure(&shared, STRESS_THREAD_JOIN, index, 0, 0, 0, error);
        } else {
            completed += workers[index].completed;
        }
    }
    if (atomic_load(&shared.failure.code) == STRESS_OK &&
        completed != shared.config.operations) {
        report_failure(&shared,
                       STRESS_OPERATION_COUNT,
                       SIZE_MAX,
                       completed,
                       0,
                       shared.config.operations,
                       0);
    }

#ifdef HPLF_STRESS_CACHED
    if (atomic_load(&shared.failure.code) == STRESS_OK) {
        struct hplf_cached_test_snapshot snapshot;

        if (!hplf_cached_test_snapshot(&snapshot) || snapshot.live_blocks != 0 ||
            snapshot.current_local_blocks != 0 ||
            snapshot.shared_free_blocks != snapshot.total_slots) {
            report_failure(&shared,
                           STRESS_OWNERSHIP_SNAPSHOT,
                           SIZE_MAX,
                           completed,
                           0,
                           snapshot.live_blocks,
                           0);
        }
    }
#endif
    released = 0;
    if (atomic_load(&shared.failure.code) == STRESS_OK) {
        released = hplf_trim_quiescent();
        if (released == 0) {
            report_failure(&shared, STRESS_TRIM, SIZE_MAX, completed, 0, 0, 0);
        }
    }
    code = atomic_load(&shared.failure.code);
    printf("{\"schema\":\"hplf-stress-v1\",\"status\":\"%s\","
           "\"variant\":\"%s\",\"seed\":%" PRIu64 ",\"threads\":%zu,"
           "\"operations_requested\":%zu,\"operations_completed\":%zu,"
           "\"failure\":\"%s\",\"worker\":%zu,\"operation\":%zu,"
           "\"slot\":%zu,\"size\":%zu,\"system_error\":%d,"
           "\"trimmed_bytes\":%zu}\n",
           code == STRESS_OK ? "ok" : "failed",
           HPLF_STRESS_VARIANT_NAME,
           shared.config.seed,
           shared.config.threads,
           shared.config.operations,
           completed,
           failure_name(code),
           shared.failure.worker,
           shared.failure.operation,
           shared.failure.slot,
           shared.failure.size,
           shared.failure.system_error,
           released);
    return code == STRESS_OK && completed == shared.config.operations ? 0 : 1;
}
