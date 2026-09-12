#!/usr/bin/env bash

set -euo pipefail

resume=false
if [[ $# -lt 1 || $# -gt 2 || ! "$1" =~ ^[A-Za-z0-9._-]+$ ||
      (${2:-} != "" && ${2:-} != "--resume") ]]; then
    echo "usage: $0 experiment-id [--resume]" >&2
    exit 2
fi
if [[ ${2:-} == "--resume" ]]; then
    resume=true
fi

source_dir=$(realpath "$(dirname "$0")/..")
result_dir="$source_dir/benchmarks/results/$1"
throughput_file="$result_dir/throughput.jsonl"
latency_file="$result_dir/latency.jsonl"
worker_file="$result_dir/worker_pool.jsonl"
trim_file="$result_dir/trim.jsonl"
seed=${HPLF_M6_SEED:-20260912}
repetitions=${HPLF_M6_REPETITIONS:-5}
warmup_seconds=${HPLF_M6_WARMUP_SECONDS:-1}
measured_seconds=${HPLF_M6_SECONDS:-3}
live_slots=${HPLF_M6_LIVE_SLOTS:-4096}
burst_slots=${HPLF_M6_BURST_SLOTS:-100000}
core_threads=${HPLF_M6_CORE_THREADS:-"1 2 4 8 16"}
edge_threads=${HPLF_M6_EDGE_THREADS:-"1 8"}
latency_threads=${HPLF_M6_LATENCY_THREADS:-"1 8"}
worker_counts=${HPLF_M6_WORKERS:-"1 8"}
worker_jobs=${HPLF_M6_WORKER_JOBS:-100000}
sample_every=${HPLF_M6_SAMPLE_EVERY:-100}
variants=(libc jemalloc locked cached_mutex cached_atomic)

if [[ -e "$result_dir" && $resume == false ]]; then
    echo "result directory already exists: $result_dir" >&2
    exit 1
fi
if [[ ! -d "$result_dir" && $resume == true ]]; then
    echo "cannot resume missing result directory: $result_dir" >&2
    exit 1
fi
if [[ ! "$repetitions" =~ ^[1-9][0-9]*$ ||
      ! "$sample_every" =~ ^[1-9][0-9]*$ ]]; then
    echo "repetitions and sample interval must be positive integers" >&2
    exit 2
fi
if ! git -C "$source_dir" diff --quiet --ignore-submodules -- ||
   ! git -C "$source_dir" diff --cached --quiet --ignore-submodules --; then
    echo "M6 measurements require a clean tracked worktree" >&2
    exit 1
fi

cmake --preset release -S "$source_dir" -DHPLF_BUILD_JEMALLOC_COMPARATOR=ON
cmake --build "$source_dir/build/release" -j 2
commit=$(git -C "$source_dir" rev-parse HEAD)
if [[ $resume == true ]]; then
    recorded_commit=$(python3 -c \
        'import json,sys; print(json.load(open(sys.argv[1]))["commit"])' \
        "$result_dir/environment.json")
    if [[ "$recorded_commit" != "$commit" ]]; then
        echo "resume commit mismatch: results=$recorded_commit source=$commit" >&2
        exit 1
    fi
else
    mkdir -p "$result_dir"
fi

kernel=$(uname -r)
architecture=$(uname -m)
logical_cpus=$(getconf _NPROCESSORS_ONLN)
page_size=$(getconf PAGESIZE)
memory_bytes=$(awk '/^MemTotal:/ {print $2 * 1024}' /proc/meminfo)
available_bytes=$(awk '/^MemAvailable:/ {print $2 * 1024}' /proc/meminfo)
cpu_model=$(lscpu | awk -F: '/^Model name:/ {value=$2; sub(/^[[:space:]]+/, "", value); print value; exit}')
physical_cores=$(lscpu | awk -F: '/^Core\(s\) per socket:/ {gsub(/[[:space:]]/, "", $2); cores=$2} /^Socket\(s\):/ {gsub(/[[:space:]]/, "", $2); sockets=$2} END {print cores * sockets}')
threads_per_core=$(lscpu | awk -F: '/^Thread\(s\) per core:/ {gsub(/[[:space:]]/, "", $2); print $2}')
numa_nodes=$(lscpu | awk -F: '/^NUMA node\(s\):/ {gsub(/[[:space:]]/, "", $2); print $2}')
jemalloc_package=$(dpkg-query -W -f='${Version}' libjemalloc2 2>/dev/null || echo unknown)
affinity=$(taskset -pc $$ 2>&1 | sed 's/"/\\"/g')
governor=$(cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor 2>/dev/null || echo unavailable)
load_average=$(cut -d' ' -f1-3 /proc/loadavg)
c_flags=$(cmake -LA -N "$source_dir/build/release" |
    awk -F= '/^CMAKE_C_FLAGS_RELEASE:STRING=/ {print substr($0, index($0, "=") + 1)}')
glibc_tunables=${GLIBC_TUNABLES:-default}
malloc_conf=${MALLOC_CONF:-default}

if [[ $resume == false ]]; then
    printf '%s\n' \
        "{\"schema\":\"hplf-benchmark-environment-v2\",\"commit\":\"$commit\",\"dirty\":false,\"environment\":\"WSL2\",\"kernel\":\"$kernel\",\"architecture\":\"$architecture\",\"logical_cpus\":$logical_cpus,\"physical_cores\":$physical_cores,\"threads_per_core\":$threads_per_core,\"numa_nodes\":$numa_nodes,\"page_size\":$page_size,\"memory_bytes\":$memory_bytes,\"available_bytes\":$available_bytes,\"cpu_model\":\"$cpu_model\",\"compiler\":\"gcc-$(gcc -dumpfullversion)\",\"c_flags_release\":\"$c_flags\",\"build_type\":\"Release\",\"jemalloc_package\":\"$jemalloc_package\",\"glibc_tunables\":\"$glibc_tunables\",\"malloc_conf\":\"$malloc_conf\",\"hplf_tunables\":\"compile-time defaults\",\"affinity\":\"$affinity\",\"governor\":\"$governor\",\"load_average_start\":\"$load_average\",\"repetitions\":$repetitions,\"warmup_seconds\":$warmup_seconds,\"measured_seconds\":$measured_seconds,\"live_slots\":$live_slots,\"burst_slots\":$burst_slots,\"sample_every\":$sample_every}" \
        > "$result_dir/environment.json"

    cat > "$result_dir/command.txt" <<EOF
Command: scripts/run_m6_benchmarks.sh $1
Commit: $commit (clean tracked worktree)
Variants: libc, jemalloc, hplf_locked, hplf_cached_mutex, hplf_cached_atomic
Core: fixed/random/mixed/handoff at threads [$core_threads]
Fixed-size boundary probes: 16 and 4096 bytes at threads [$edge_threads]
Edge: burst/large/ring/churn/queue at threads [$edge_threads]
Latency: fixed malloc/free sampled every $sample_every operations at threads [$latency_threads]
Worker pool: $worker_jobs jobs at workers [$worker_counts], queue capacity 64
Durations: ${warmup_seconds}s warmup + ${measured_seconds}s measured, $repetitions repetitions
Order: five-variant rotation changes the first allocator each repetition
Timing rows: explicit --no-trim; one separate random/8-thread trim probe per allocator
Timing environment: WSL2; do not generalize as native-Linux performance
EOF
fi

declare -A completed_benchmarks=()
declare -A completed_workers=()
declare -A completed_trims=()
# Command substitution propagates parse failures under set -e. Process
# substitution would hide errors and accept a partial checkpoint.
checkpoint=$(python3 "$source_dir/scripts/benchmark_checkpoint.py" \
    "$result_dir" "$commit" "$resume" "$seed" "$repetitions" \
    "$warmup_seconds" "$measured_seconds" "$live_slots" "$burst_slots" \
    "$core_threads" "$edge_threads" "$latency_threads" "$worker_counts" \
    "$worker_jobs" "$sample_every")
while IFS=$'\t' read -r kind key; do
    case "$kind" in
        throughput|latency) completed_benchmarks["$key"]=1 ;;
        worker_pool) completed_workers["$key"]=1 ;;
        trim) completed_trims["$key"]=1 ;;
    esac
done <<< "$checkpoint"

run_benchmark() {
    local variant=$1 workload=$2 threads=$3 repetition=$4 samples=$5 slots=$6 size=$7
    local key="$variant:$workload:$threads:$repetition:$size:$samples"
    local executable="$source_dir/build/release/benchmarks/hplf_bench_$variant"
    if [[ -n ${completed_benchmarks[$key]:-} ]]; then
        return
    fi
    timeout --foreground 60s env \
        HPLF_BENCHMARK_COMMIT="$commit" HPLF_BENCHMARK_DIRTY=false \
        "$executable" --workload "$workload" --threads "$threads" \
        --seed "$seed" --warmup-seconds "$warmup_seconds" \
        --seconds "$measured_seconds" --live-slots "$slots" \
        --size "$size" --sample-every "$samples" --repetition "$repetition" \
        --no-trim \
        --output "$8"
    completed_benchmarks["$key"]=1
}

run_rotated_cell() {
    local workload=$1 threads=$2 samples=$3 slots=$4 output=$5 size=${6:-64}
    local repetition offset index variant
    for ((repetition = 1; repetition <= repetitions; ++repetition)); do
        offset=$(((repetition - 1) % ${#variants[@]}))
        for ((index = 0; index < ${#variants[@]}; ++index)); do
            variant=${variants[$(((index + offset) % ${#variants[@]}))]}
            run_benchmark "$variant" "$workload" "$threads" \
                "$repetition" "$samples" "$slots" "$size" "$output"
        done
    done
}

for workload in fixed random mixed handoff; do
    for threads in $core_threads; do
        run_rotated_cell "$workload" "$threads" 0 "$live_slots" "$throughput_file"
    done
done

for size in 16 4096; do
    for threads in $edge_threads; do
        run_rotated_cell fixed "$threads" 0 "$live_slots" "$throughput_file" "$size"
    done
done
for workload in burst large ring churn queue; do
    for threads in $edge_threads; do
        slots=$live_slots
        if [[ "$workload" == burst ]]; then
            slots=$burst_slots
        fi
        run_rotated_cell "$workload" "$threads" 0 "$slots" "$throughput_file"
    done
done
for threads in $latency_threads; do
    run_rotated_cell fixed "$threads" "$sample_every" "$live_slots" "$latency_file"
done

for ((repetition = 1; repetition <= repetitions; ++repetition)); do
    offset=$(((repetition - 1) % ${#variants[@]}))
    for workers in $worker_counts; do
        for ((index = 0; index < ${#variants[@]}; ++index)); do
            variant=${variants[$(((index + offset) % ${#variants[@]}))]}
            suffix=$variant
            if [[ "$variant" == locked ]]; then
                suffix=hplf
            fi
            key="$variant:$workers:$repetition"
            if [[ -n ${completed_workers[$key]:-} ]]; then
                continue
            fi
            timeout --foreground 60s env \
                HPLF_BENCHMARK_COMMIT="$commit" HPLF_BENCHMARK_DIRTY=false \
                "$source_dir/build/release/examples/hplf_worker_pool_$suffix" \
                --workers "$workers" --jobs "$worker_jobs" --seed "$seed" \
                --queue-capacity 64 --repetition "$repetition" --no-trim \
                >> "$worker_file"
            completed_workers["$key"]=1
        done
    done
done

# Trim is an explicit footprint/reclamation probe rather than hidden process
# teardown. One representative repetition is enough because trim duration is not
# used as a throughput timing cell; the longer cap records pathological behavior.
for variant in "${variants[@]}"; do
    if [[ -n ${completed_trims[$variant]:-} ]]; then
        continue
    fi
    timeout --foreground 300s env \
        HPLF_BENCHMARK_COMMIT="$commit" HPLF_BENCHMARK_DIRTY=false \
        "$source_dir/build/release/benchmarks/hplf_bench_$variant" \
        --workload random --threads 8 --seed "$seed" \
        --warmup-seconds "$warmup_seconds" --seconds "$measured_seconds" \
        --live-slots "$live_slots" --size 64 --sample-every 0 \
        --repetition 1 --output "$trim_file"
    completed_trims["$variant"]=1
done

if command -v perf >/dev/null 2>&1; then
    set +e
    perf stat -e cycles,instructions,cache-misses,branches,context-switches,page-faults \
        "$source_dir/build/release/benchmarks/hplf_bench_cached_atomic" \
        --workload random --threads 8 --seed "$seed" --warmup-seconds 1 \
        --seconds 3 --live-slots "$live_slots" --output /dev/null \
        > "$result_dir/profile.stdout" 2> "$result_dir/profile.txt"
    profile_status=$?
    set -e
    printf '\nperf_exit_status=%d\n' "$profile_status" >> "$result_dir/profile.txt"
else
    printf '%s\n' \
        "perf is unavailable in this WSL2 environment; no hardware-counter or sampled profile was recorded." \
        > "$result_dir/profile.txt"
fi

python3 "$source_dir/scripts/analyze_results.py" \
    "$result_dir" --minimum-repetitions "$repetitions"
(
    cd "$result_dir"
    sha256sum environment.json command.txt run-config.json throughput.jsonl latency.jsonl \
        worker_pool.jsonl trim.jsonl profile.txt analysis.json *_summary.csv *.svg \
        > SHA256SUMS
)
echo "wrote $result_dir"
