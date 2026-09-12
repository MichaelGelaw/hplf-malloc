#ifndef HPLF_ALLOCATOR_TEST_H
#define HPLF_ALLOCATOR_TEST_H

#include "size_class.h"

#include <stdbool.h>
#include <stddef.h>

#ifdef HPLF_TESTING
struct hplf_trim_test_snapshot {
    size_t slab_count;
    size_t slab_bytes;
    size_t total_slots;
    size_t free_slots;
    size_t live_slots;
    bool list_links_valid;
    bool unique_free_slots;
};

/* Requires the public trim precondition: every participant is stopped/flushed. */
bool hplf_trim_test_snapshot(struct hplf_trim_test_snapshot *snapshot);
#ifdef HPLF_VARIANT_CACHED
/* Negative-test seam: replace one quiescent shared head with an opaque address. */
void hplf_trim_test_replace_transfer_head(size_t class_index, void *head);
#endif
#endif

#if defined(HPLF_TESTING) && defined(HPLF_VARIANT_CACHED)
struct hplf_cached_test_stats {
    size_t local_hits;
    size_t shared_refills;
    size_t slab_misses;
    size_t published_blocks;
};

struct hplf_cached_test_snapshot {
    size_t slab_count;
    size_t total_slots;
    size_t shared_free_blocks;
    size_t current_local_blocks;
    size_t current_local_bytes;
    size_t live_blocks;
    bool cache_counts_match;
    bool transfer_counts_match;
    bool unique_free_blocks;
};

void hplf_cached_test_stats_reset(void);
void hplf_cached_test_stats_get(struct hplf_cached_test_stats *stats);
bool hplf_cached_test_snapshot(struct hplf_cached_test_snapshot *snapshot);
#endif

#endif
