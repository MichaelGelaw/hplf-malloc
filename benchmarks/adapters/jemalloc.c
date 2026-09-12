#include "adapter.h"

#include <stddef.h>
#include <stdlib.h>

/* jemalloc's stable mallctl ABI exposes the linked runtime's exact version. */
extern int mallctl(const char *name,
                   void *old_value,
                   size_t *old_length,
                   void *new_value,
                   size_t new_length);

const char *benchmark_adapter_name(void)
{
    return "jemalloc";
}

const char *benchmark_adapter_version(void)
{
    const char *version = "unknown";
    size_t length = sizeof(version);

    return mallctl("version", &version, &length, NULL, 0) == 0
               ? version
               : "unknown";
}

void *benchmark_allocate(size_t size)
{
    return malloc(size);
}

void *benchmark_allocate_zeroed(size_t count, size_t size)
{
    return calloc(count, size);
}

void *benchmark_resize(void *pointer, size_t size)
{
    return realloc(pointer, size);
}

void benchmark_deallocate(void *pointer)
{
    free(pointer);
}

void benchmark_flush(void)
{
}

size_t benchmark_trim(void)
{
    return 0;
}
