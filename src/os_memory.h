#ifndef HPLF_OS_MEMORY_H
#define HPLF_OS_MEMORY_H

#include <stdbool.h>
#include <stddef.h>

struct hplf_os_mapping {
    void *base;
    size_t length;
};

/* On failure, the caller's output value is unchanged. */
bool hplf_os_page_size(size_t *page_size);

/*
 * Maps at least minimum_length bytes, rounded to the runtime page size. Ownership
 * transfers to output only on success; zero-length and overflowing requests fail.
 */
bool hplf_os_map(size_t minimum_length, struct hplf_os_mapping *output);

/*
 * On success, clears mapping and reports its exact byte length. On failure,
 * mapping and released_bytes remain unchanged, so the caller retains ownership.
 */
bool hplf_os_unmap(struct hplf_os_mapping *mapping, size_t *released_bytes);

/* Consumes an entire writable mapping. After a failure its first page holds
 * the retry record. The optional callback runs once, after successful release. */
size_t hplf_os_release(void *base, size_t length, void (*on_release)(size_t));
size_t hplf_os_retry_quiescent(void);

#ifdef HPLF_TESTING
struct hplf_os_test_counters {
    size_t page_queries;
    size_t map_attempts;
    size_t unmap_attempts;
    size_t successful_maps;
    size_t successful_unmaps;
};

void hplf_os_test_faults_reset(void);
void hplf_os_test_fail_page_query_on(size_t call_number);
void hplf_os_test_fail_map_on(size_t call_number);
void hplf_os_test_fail_unmap_on(size_t call_number);
void hplf_os_test_get_counters(struct hplf_os_test_counters *counters);
#endif

#endif
