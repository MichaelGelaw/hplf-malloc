#ifndef HPLF_TRANSFER_H
#define HPLF_TRANSFER_H

#ifdef HPLF_TELEMETRY
#include <stddef.h>
/* Only the selected backend defines this observer. No concurrent traversal. */
struct hplf_block *hplf_transfer_peek_quiescent(size_t class_index);
#endif

#if defined(HPLF_VARIANT_CACHED_MUTEX) && defined(HPLF_VARIANT_CACHED_ATOMIC)
#error "select exactly one cached transfer implementation"
#elif defined(HPLF_VARIANT_CACHED_MUTEX)
#include "transfer_mutex.h"
#define hplf_transfer_publish hplf_transfer_mutex_publish
#define hplf_transfer_detach hplf_transfer_mutex_detach
#ifdef HPLF_TESTING
#define hplf_transfer_test_detach_head hplf_transfer_mutex_test_detach_head
#define hplf_transfer_test_replace_head hplf_transfer_mutex_test_replace_head
#endif
#elif defined(HPLF_VARIANT_CACHED_ATOMIC)
#include "transfer_atomic.h"
#define hplf_transfer_publish hplf_transfer_atomic_publish
#define hplf_transfer_detach hplf_transfer_atomic_detach
#ifdef HPLF_TESTING
#define hplf_transfer_test_detach_head hplf_transfer_atomic_test_detach_head
#define hplf_transfer_test_replace_head hplf_transfer_atomic_test_replace_head
#endif
#else
#error "cached allocator requires a transfer implementation"
#endif

#endif
