#include "../worker_pool_adapter.h"

#include <stddef.h>
#include <stdlib.h>

extern int mallctl(const char *name,
                   void *old_value,
                   size_t *old_length,
                   void *new_value,
                   size_t new_length);

const char *worker_allocator_name(void)
{
    return "jemalloc";
}

const char *worker_allocator_version(void)
{
    const char *version = "unknown";
    size_t length = sizeof(version);

    return mallctl("version", &version, &length, NULL, 0) == 0
               ? version
               : "unknown";
}

void *worker_allocate(size_t size)
{
    return malloc(size);
}

void worker_deallocate(void *pointer)
{
    free(pointer);
}

void worker_thread_flush(void)
{
}

size_t worker_trim(void)
{
    return 0;
}
