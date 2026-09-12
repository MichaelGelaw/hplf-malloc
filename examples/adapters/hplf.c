#include "worker_pool_adapter.h"

#include <hplf/allocator.h>

#ifndef HPLF_WORKER_ADAPTER_NAME
#define HPLF_WORKER_ADAPTER_NAME "hplf_locked"
#endif

const char *worker_allocator_name(void)
{
    return HPLF_WORKER_ADAPTER_NAME;
}

const char *worker_allocator_version(void)
{
    return "0.1.0";
}

void *worker_allocate(size_t size)
{
    return hplf_malloc(size);
}

void worker_deallocate(void *pointer)
{
    hplf_free(pointer);
}

void worker_thread_flush(void)
{
    hplf_thread_flush();
}

size_t worker_trim(void)
{
    return hplf_trim_quiescent();
}
