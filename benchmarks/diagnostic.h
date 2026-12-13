#ifndef HPLF_DIAGNOSTIC_H
#define HPLF_DIAGNOSTIC_H

#include "telemetry.h"
#include "workloads.h"

struct diagnostic_result {
    struct hplf_events events;
    struct hplf_heap heap;
    struct hplf_mappings live;
    struct hplf_mappings after_free;
    struct hplf_mappings after_trim;
    uint64_t trace_checksum;
    uint64_t payload_checksum;
    uint64_t operations;
    size_t cached_bytes;
    size_t requested_bytes;
    size_t trimmed_bytes;
};

/* Single cold replay per process. All steps finish before the heap census. */
bool benchmark_diagnose(const struct benchmark_config *config, size_t steps,
                        struct diagnostic_result *result);

#endif
