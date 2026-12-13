#!/usr/bin/env bash

set -euo pipefail

if [[ $# -ne 3 ]]; then
    echo "usage: $0 locked-binary cached-mutex-binary cached-atomic-binary" >&2
    exit 2
fi

read -r -a thread_counts <<<"${HPLF_STRESS_THREADS:-1 2 4 8 16}"
read -r -a seeds <<<"${HPLF_STRESS_SEEDS:-2026091201 2026091202 2026091203 2026091204 2026091205 2026091206 2026091207 2026091208 2026091209 2026091210}"
operations=${HPLF_STRESS_OPERATIONS:-1000000}
timeout_seconds=${HPLF_STRESS_TIMEOUT_SECONDS:-120}
names=(locked cached_mutex cached_atomic)
binaries=("$1" "$2" "$3")

for variant_index in "${!binaries[@]}"; do
    for threads in "${thread_counts[@]}"; do
        for seed in "${seeds[@]}"; do
            timeout --foreground "${timeout_seconds}s" \
                "${binaries[$variant_index]}" \
                --threads "$threads" \
                --operations "$operations" \
                --seed "$seed"
        done
    done
    echo "stress variant=${names[$variant_index]} complete" >&2
done
