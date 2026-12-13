#ifndef HPLF_SUPPORT_RANDOM_H
#define HPLF_SUPPORT_RANDOM_H

#include <stdint.h>

static inline uint64_t mix64(uint64_t value)
{
    value ^= value >> 30;
    value *= UINT64_C(0xbf58476d1ce4e5b9);
    value ^= value >> 27;
    value *= UINT64_C(0x94d049bb133111eb);
    return value ^ (value >> 31);
}

static inline uint64_t random_next(uint64_t *state)
{
    uint64_t value = *state;

    value ^= value >> 12;
    value ^= value << 25;
    value ^= value >> 27;
    *state = value;
    return value * UINT64_C(0x2545f4914f6cdd1d);
}

/* Xorshift cannot leave state zero. Keep existing nonzero traces reproducible
 * and give the worker whose index equals the seed a nonzero starting point. */
static inline uint64_t worker_random_state(uint64_t seed, uint64_t index)
{
    uint64_t state = mix64(seed ^ index);
    return state == 0 ? UINT64_C(0x9e3779b97f4a7c15) : state;
}

#endif
