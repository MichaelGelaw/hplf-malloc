#ifndef HPLF_TRANSFER_LIST_H
#define HPLF_TRANSFER_LIST_H

#include "block.h"

#include <stddef.h>

/* A nonempty descriptor exclusively owns first..last and every next_free link. */
struct hplf_transfer_list {
    struct hplf_block *first;
    struct hplf_block *last;
    size_t count;
};

static inline void hplf_transfer_list_clear(struct hplf_transfer_list *list)
{
    list->first = NULL;
    list->last = NULL;
    list->count = 0;
}

static inline void hplf_transfer_list_from_chain(
    struct hplf_transfer_list *list,
    struct hplf_block *first)
{
    struct hplf_block *block = first;
    struct hplf_block *last = NULL;
    size_t count = 0;

    while (block != NULL) {
        last = block;
        block = block->next_free;
        ++count;
    }
    list->first = first;
    list->last = last;
    list->count = count;
}

/* SD-023: record the private batch before publication. The tail's link will
 * point to the next batch. Only the detach owner may read these summaries.
 * Republishing a remainder coalesces it into one batch, even after a split. */
static inline void hplf_transfer_list_mark_batch(
    const struct hplf_transfer_list *list)
{
    list->first->owner.small.batch_tail = list->last;
    list->first->batch_count = list->count;
}

static inline void hplf_transfer_list_from_batches(
    struct hplf_transfer_list *list,
    struct hplf_block *first)
{
    struct hplf_block *head = first;

    hplf_transfer_list_clear(list);
    list->first = first;
    while (head != NULL) {
        list->count += head->batch_count;
        list->last = head->owner.small.batch_tail;
        head = list->last->next_free;
    }
}

/* Moves at most maximum_count leading nodes from source into output. */
static inline void hplf_transfer_list_take_prefix(
    struct hplf_transfer_list *source,
    size_t maximum_count,
    struct hplf_transfer_list *output)
{
    struct hplf_block *last;
    size_t taken;

    hplf_transfer_list_clear(output);
    if (source->first == NULL || maximum_count == 0) {
        return;
    }

    taken = source->count < maximum_count ? source->count : maximum_count;
    last = source->first;
    while (--taken != 0) {
        last = last->next_free;
    }
    taken = source->count < maximum_count ? source->count : maximum_count;

    output->first = source->first;
    output->last = last;
    output->count = taken;
    source->first = last->next_free;
    last->next_free = NULL;
    source->count -= taken;
    if (source->first == NULL) {
        source->last = NULL;
    }
}

#endif
