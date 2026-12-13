#include "adapter.h"
#include "diagnostic.h"

#include <errno.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>

static int parse_number(const char *text, uint64_t *number)
{
    char *end;
    if (*text < '0' || *text > '9') {
        return 0;
    }
    errno = 0;
    *number = strtoull(text, &end, 10);
    return errno == 0 && *end == '\0';
}

static int report(const struct benchmark_config *config, size_t steps,
                  const struct diagnostic_result *result)
{
    const struct hplf_heap *heap = &result->heap;
    printf("{\"schema\":\"hplf-telemetry-v1\",\"variant\":\"%s\","
           "\"workload\":\"%s\",\"threads\":%zu,\"steps\":%zu,"
           "\"seed\":%" PRIu64 ",\"live_slots\":%zu,\"fixed_size_bytes\":%zu,"
           "\"trace_checksum\":\"%016" PRIx64 "\",\"checksum\":\"%016" PRIx64 "\","
           "\"operations\":%" PRIu64,
           benchmark_adapter_name(), benchmark_workload_name(config->workload),
           config->threads, steps, config->seed, config->live_slots, config->fixed_size,
           result->trace_checksum, result->payload_checksum, result->operations);
#define PRINT_EVENT(name) printf(",\"" #name "\":%" PRIu64, result->events.name);
    HPLF_EVENT_FIELDS(PRINT_EVENT)
#undef PRINT_EVENT
    printf(",\"cached_bytes\":%zu,\"requested_bytes\":%zu,\"live_capacity\":%zu,"
           "\"internal_slack_bytes\":%zu,\"slabs\":%zu,\"slab_bytes\":%zu,"
           "\"slots\":%zu,\"live_blocks\":%zu,\"free_slab_bytes\":%zu,"
           "\"partial_free_slots\":%zu,\"partial_free_capacity\":%zu,"
           "\"metadata_padding_bytes\":%zu",
           result->cached_bytes, result->requested_bytes, heap->live_capacity,
           heap->live_capacity - result->requested_bytes, heap->slabs, heap->slab_bytes,
           heap->slots, heap->live_slots, heap->free_slab_bytes, heap->partial_free_slots,
           heap->partial_free_capacity, heap->metadata_padding_bytes);
    printf(",\"maps\":%" PRIu64 ",\"unmaps\":%" PRIu64
           ",\"mapped_bytes\":%" PRIu64 ",\"post_free_mapped_bytes\":%" PRIu64
           ",\"trimmed_bytes\":%zu,\"post_trim_mapped_bytes\":%" PRIu64
           ",\"total_maps\":%" PRIu64 ",\"total_unmaps\":%" PRIu64 "}\n",
           result->live.maps, result->live.unmaps, result->live.mapped_bytes,
           result->after_free.mapped_bytes, result->trimmed_bytes,
           result->after_trim.mapped_bytes, result->after_trim.maps,
           result->after_trim.unmaps);
    return fflush(stdout) == 0 && !ferror(stdout);
}

int main(int argc, char **argv)
{
    struct benchmark_config config = {.fixed_size = 64};
    struct diagnostic_result result;
    uint64_t threads, steps, slots;

    if (argc != 6 || !benchmark_workload_parse(argv[1], &config.workload) ||
        config.workload > BENCHMARK_HANDOFF ||
        !parse_number(argv[2], &threads) || !threads || threads > 64 ||
        !parse_number(argv[3], &steps) || !steps || steps > SIZE_MAX / threads ||
        !parse_number(argv[4], &slots) || !slots || slots > 100000 ||
        !parse_number(argv[5], &config.seed)) {
        fprintf(stderr, "usage: %s fixed|random|mixed|handoff|burst|large "
                        "threads steps-per-source live-slots seed\n", argv[0]);
        return 2;
    }
    config.threads = (size_t)threads;
    config.live_slots = (size_t)slots;
    if (!benchmark_diagnose(&config, (size_t)steps, &result)) {
        fputs("diagnostic replay or accounting check failed\n", stderr);
        return 1;
    }
    return report(&config, (size_t)steps, &result) ? 0 : 1;
}
