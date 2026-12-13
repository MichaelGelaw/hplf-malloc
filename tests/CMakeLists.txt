add_executable(hplf_test_platform test_platform.c)
hplf_configure_target(hplf_test_platform)
target_link_libraries(hplf_test_platform PRIVATE Threads::Threads)

add_test(NAME platform COMMAND hplf_test_platform)
set_tests_properties(platform PROPERTIES
    LABELS "platform;unit"
    TIMEOUT 10
)

add_executable(hplf_test_checked_math test_checked_math.c)
hplf_configure_target(hplf_test_checked_math)
target_include_directories(hplf_test_checked_math PRIVATE ${PROJECT_SOURCE_DIR}/src)

add_test(NAME checked_math COMMAND hplf_test_checked_math)
set_tests_properties(checked_math PROPERTIES
    LABELS "unit"
    TIMEOUT 10
)

add_executable(hplf_test_os_memory
    test_os_memory.c
    ${PROJECT_SOURCE_DIR}/src/os_memory.c
)
hplf_configure_target(hplf_test_os_memory)
target_link_libraries(hplf_test_os_memory PRIVATE Threads::Threads)
target_compile_definitions(hplf_test_os_memory PRIVATE HPLF_TESTING)
target_include_directories(hplf_test_os_memory PRIVATE ${PROJECT_SOURCE_DIR}/src)

add_test(NAME os_memory COMMAND hplf_test_os_memory)
set_tests_properties(os_memory PROPERTIES
    LABELS "unit"
    TIMEOUT 10
)

add_executable(hplf_test_layout test_layout.c)
hplf_configure_target(hplf_test_layout)
target_include_directories(hplf_test_layout PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_link_libraries(hplf_test_layout PRIVATE hplf_static)

add_test(NAME layout COMMAND hplf_test_layout)
set_tests_properties(layout PROPERTIES
    LABELS "unit"
    TIMEOUT 10
)

add_executable(hplf_test_size_class
    test_size_class.c
    ${PROJECT_SOURCE_DIR}/src/size_class.c
)
hplf_configure_target(hplf_test_size_class)
target_include_directories(hplf_test_size_class PRIVATE ${PROJECT_SOURCE_DIR}/src)

add_test(NAME size_class COMMAND hplf_test_size_class)
set_tests_properties(size_class PROPERTIES
    LABELS "unit"
    TIMEOUT 10
)

add_library(hplf_test_allocator_core STATIC ${HPLF_SOURCES})
hplf_configure_target(hplf_test_allocator_core)
target_compile_definitions(hplf_test_allocator_core PRIVATE HPLF_TESTING)
target_include_directories(hplf_test_allocator_core
    PUBLIC ${PROJECT_SOURCE_DIR}/include
    PRIVATE ${PROJECT_SOURCE_DIR}/src
)
target_link_libraries(hplf_test_allocator_core PRIVATE Threads::Threads)

add_executable(hplf_test_slab test_slab.c)
hplf_configure_target(hplf_test_slab)
target_compile_definitions(hplf_test_slab PRIVATE HPLF_TESTING)
target_include_directories(hplf_test_slab PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_link_libraries(hplf_test_slab PRIVATE
    hplf_test_allocator_core
    Threads::Threads
)

add_test(NAME slab COMMAND hplf_test_slab)
set_tests_properties(slab PROPERTIES
    LABELS "unit"
    TIMEOUT 20
)

add_library(hplf_test_pattern STATIC support/pattern.c)
hplf_configure_target(hplf_test_pattern)
target_include_directories(hplf_test_pattern PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/support)

add_executable(hplf_test_api test_api.c)
hplf_configure_target(hplf_test_api)
target_compile_definitions(hplf_test_api PRIVATE HPLF_TESTING)
target_include_directories(hplf_test_api PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_link_libraries(hplf_test_api PRIVATE
    hplf_test_allocator_core
    hplf_test_pattern
)

add_test(NAME api COMMAND hplf_test_api)
set_tests_properties(api PROPERTIES
    LABELS "api;unit"
    TIMEOUT 20
)

add_executable(hplf_test_trim test_trim.c)
hplf_configure_target(hplf_test_trim)
target_compile_definitions(hplf_test_trim PRIVATE
    HPLF_TESTING
    HPLF_TEST_VARIANT_NAME="locked"
)
target_include_directories(hplf_test_trim PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_link_libraries(hplf_test_trim PRIVATE
    hplf_test_allocator_core
    Threads::Threads
)

function(hplf_add_trim_scenarios prefix target labels)
    add_test(NAME ${prefix} COMMAND ${target} full)
    add_test(NAME ${prefix}_pinned COMMAND ${target} pinned)
    add_test(NAME ${prefix}_rollback COMMAND ${target} rollback)
    add_test(NAME ${prefix}_workers COMMAND ${target} workers)
    set_tests_properties(
        ${prefix}
        ${prefix}_pinned
        ${prefix}_rollback
        ${prefix}_workers
        PROPERTIES LABELS "${labels}" TIMEOUT 30
    )
endfunction()

hplf_add_trim_scenarios(trim hplf_test_trim "api;unit;reclamation")

add_executable(hplf_test_randomized test_randomized.c)
hplf_configure_target(hplf_test_randomized)
target_compile_definitions(hplf_test_randomized PRIVATE HPLF_TESTING)
target_include_directories(hplf_test_randomized PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_link_libraries(hplf_test_randomized PRIVATE
    hplf_test_allocator_core
    hplf_test_pattern
)

add_test(NAME randomized COMMAND hplf_test_randomized)
set_tests_properties(randomized PROPERTIES
    LABELS "api;randomized"
    TIMEOUT 120
)

add_executable(hplf_test_cache
    test_cache.c
    ${PROJECT_SOURCE_DIR}/src/thread_cache.c
    ${PROJECT_SOURCE_DIR}/src/transfer_mutex.c
    ${PROJECT_SOURCE_DIR}/src/size_class.c
)
hplf_configure_target(hplf_test_cache)
target_compile_definitions(hplf_test_cache PRIVATE HPLF_TESTING)
target_include_directories(hplf_test_cache PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_link_libraries(hplf_test_cache PRIVATE Threads::Threads)

add_test(NAME cache COMMAND hplf_test_cache)
set_tests_properties(cache PROPERTIES
    LABELS "unit;concurrency;cache"
    TIMEOUT 20
)

add_executable(hplf_test_transfer_atomic
    test_transfer_atomic.c
    ${PROJECT_SOURCE_DIR}/src/transfer_atomic.c
)
hplf_configure_target(hplf_test_transfer_atomic)
target_compile_definitions(hplf_test_transfer_atomic PRIVATE
    HPLF_TRANSFER_ATOMIC_TESTING
)
target_include_directories(hplf_test_transfer_atomic
    PRIVATE ${PROJECT_SOURCE_DIR}/src
)
target_link_libraries(hplf_test_transfer_atomic PRIVATE Threads::Threads)

add_test(NAME transfer_atomic COMMAND hplf_test_transfer_atomic)
set_tests_properties(transfer_atomic PROPERTIES
    LABELS "unit;concurrency;atomic"
    PASS_REGULAR_EXPRESSION "atomic-transfer controlled schedules passed"
    TIMEOUT 20
)

add_library(hplf_test_cached_mutex_core STATIC ${HPLF_CACHED_MUTEX_SOURCES})
hplf_configure_target(hplf_test_cached_mutex_core)
target_compile_definitions(hplf_test_cached_mutex_core PRIVATE
    HPLF_TESTING
    HPLF_VARIANT_CACHED
    HPLF_VARIANT_CACHED_MUTEX
)
target_include_directories(hplf_test_cached_mutex_core
    PUBLIC ${PROJECT_SOURCE_DIR}/include
    PRIVATE ${PROJECT_SOURCE_DIR}/src
)
target_link_libraries(hplf_test_cached_mutex_core PRIVATE Threads::Threads)

add_executable(hplf_test_cached_allocator test_cached_allocator.c)
hplf_configure_target(hplf_test_cached_allocator)
target_compile_definitions(hplf_test_cached_allocator PRIVATE
    HPLF_TESTING
    HPLF_VARIANT_CACHED
    HPLF_VARIANT_CACHED_MUTEX
)
target_include_directories(hplf_test_cached_allocator PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_link_libraries(hplf_test_cached_allocator PRIVATE
    hplf_test_cached_mutex_core
    Threads::Threads
)

add_test(NAME cached_allocator COMMAND hplf_test_cached_allocator)
set_tests_properties(cached_allocator PROPERTIES
    LABELS "api;unit;concurrency;cache"
    PASS_REGULAR_EXPRESSION "cached-mutex local_hits="
    TIMEOUT 20
)

add_executable(hplf_test_thread_lifecycle test_thread_lifecycle.c)
hplf_configure_target(hplf_test_thread_lifecycle)
target_compile_definitions(hplf_test_thread_lifecycle PRIVATE
    HPLF_TESTING
    HPLF_VARIANT_CACHED
    HPLF_VARIANT_CACHED_MUTEX
)
target_include_directories(hplf_test_thread_lifecycle
    PRIVATE ${PROJECT_SOURCE_DIR}/src
)
target_link_libraries(hplf_test_thread_lifecycle PRIVATE
    hplf_test_cached_mutex_core
    Threads::Threads
)
foreach(scenario IN ITEMS
        churn
        cross-free
        key-failure
        map-failure
        registration-failure
        descriptor-unmap
        late-callback
        callback-order)
    add_test(NAME thread_lifecycle_${scenario}
        COMMAND hplf_test_thread_lifecycle ${scenario}
    )
    set_tests_properties(thread_lifecycle_${scenario} PROPERTIES
        LABELS "api;concurrency;cache;lifecycle"
        PASS_REGULAR_EXPRESSION "thread-lifecycle scenario=${scenario} ok"
        TIMEOUT 120
    )
endforeach()

add_executable(hplf_test_cached_api test_api.c)
hplf_configure_target(hplf_test_cached_api)
target_compile_definitions(hplf_test_cached_api PRIVATE HPLF_TESTING)
target_include_directories(hplf_test_cached_api PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_link_libraries(hplf_test_cached_api PRIVATE
    hplf_test_cached_mutex_core
    hplf_test_pattern
)
add_test(NAME cached_api COMMAND hplf_test_cached_api)
set_tests_properties(cached_api PROPERTIES LABELS "api;cache" TIMEOUT 20)

add_executable(hplf_test_cached_randomized test_randomized.c)
hplf_configure_target(hplf_test_cached_randomized)
target_compile_definitions(hplf_test_cached_randomized PRIVATE HPLF_TESTING)
target_include_directories(hplf_test_cached_randomized PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_link_libraries(hplf_test_cached_randomized PRIVATE
    hplf_test_cached_mutex_core
    hplf_test_pattern
)
add_test(NAME cached_randomized COMMAND hplf_test_cached_randomized)
set_tests_properties(cached_randomized PROPERTIES
    LABELS "api;randomized;cache"
    TIMEOUT 120
)

add_executable(hplf_test_cached_trim test_trim.c)
hplf_configure_target(hplf_test_cached_trim)
target_compile_definitions(hplf_test_cached_trim PRIVATE
    HPLF_TESTING
    HPLF_VARIANT_CACHED
    HPLF_TEST_VARIANT_NAME="cached-mutex"
)
target_include_directories(hplf_test_cached_trim PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_link_libraries(hplf_test_cached_trim PRIVATE
    hplf_test_cached_mutex_core
    Threads::Threads
)
hplf_add_trim_scenarios(
    cached_trim
    hplf_test_cached_trim
    "api;cache;concurrency;reclamation"
)
add_test(NAME cached_trim_stale COMMAND hplf_test_cached_trim stale)
set_tests_properties(cached_trim_stale PROPERTIES
    LABELS "api;cache;reclamation"
    TIMEOUT 30
)

add_library(hplf_test_cached_atomic_core STATIC ${HPLF_CACHED_ATOMIC_SOURCES})
hplf_configure_target(hplf_test_cached_atomic_core)
target_compile_definitions(hplf_test_cached_atomic_core PRIVATE
    HPLF_TESTING
    HPLF_VARIANT_CACHED
    HPLF_VARIANT_CACHED_ATOMIC
)
target_include_directories(hplf_test_cached_atomic_core
    PUBLIC ${PROJECT_SOURCE_DIR}/include
    PRIVATE ${PROJECT_SOURCE_DIR}/src
)
target_link_libraries(hplf_test_cached_atomic_core PRIVATE Threads::Threads)

add_executable(hplf_test_atomic_allocator test_cached_allocator.c)
hplf_configure_target(hplf_test_atomic_allocator)
target_compile_definitions(hplf_test_atomic_allocator PRIVATE
    HPLF_TESTING
    HPLF_VARIANT_CACHED
    HPLF_VARIANT_CACHED_ATOMIC
    HPLF_TEST_VARIANT_NAME="cached-atomic"
)
target_include_directories(hplf_test_atomic_allocator
    PRIVATE ${PROJECT_SOURCE_DIR}/src
)
target_link_libraries(hplf_test_atomic_allocator PRIVATE
    hplf_test_cached_atomic_core
    Threads::Threads
)
add_test(NAME atomic_allocator COMMAND hplf_test_atomic_allocator)
set_tests_properties(atomic_allocator PROPERTIES
    LABELS "api;unit;concurrency;cache;atomic"
    PASS_REGULAR_EXPRESSION "cached-atomic local_hits="
    TIMEOUT 20
)

add_executable(hplf_test_atomic_api test_api.c)
hplf_configure_target(hplf_test_atomic_api)
target_compile_definitions(hplf_test_atomic_api PRIVATE HPLF_TESTING)
target_include_directories(hplf_test_atomic_api PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_link_libraries(hplf_test_atomic_api PRIVATE
    hplf_test_cached_atomic_core
    hplf_test_pattern
)
add_test(NAME atomic_api COMMAND hplf_test_atomic_api)
set_tests_properties(atomic_api PROPERTIES LABELS "api;atomic" TIMEOUT 20)

add_executable(hplf_test_atomic_randomized test_randomized.c)
hplf_configure_target(hplf_test_atomic_randomized)
target_compile_definitions(hplf_test_atomic_randomized PRIVATE HPLF_TESTING)
target_include_directories(hplf_test_atomic_randomized
    PRIVATE ${PROJECT_SOURCE_DIR}/src
)
target_link_libraries(hplf_test_atomic_randomized PRIVATE
    hplf_test_cached_atomic_core
    hplf_test_pattern
)
add_test(NAME atomic_randomized COMMAND hplf_test_atomic_randomized)
set_tests_properties(atomic_randomized PROPERTIES
    LABELS "api;randomized;atomic"
    TIMEOUT 120
)

add_executable(hplf_test_atomic_trim test_trim.c)
hplf_configure_target(hplf_test_atomic_trim)
target_compile_definitions(hplf_test_atomic_trim PRIVATE
    HPLF_TESTING
    HPLF_VARIANT_CACHED
    HPLF_TEST_VARIANT_NAME="cached-atomic"
)
target_include_directories(hplf_test_atomic_trim PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_link_libraries(hplf_test_atomic_trim PRIVATE
    hplf_test_cached_atomic_core
    Threads::Threads
)
hplf_add_trim_scenarios(
    atomic_trim
    hplf_test_atomic_trim
    "api;atomic;concurrency;reclamation"
)
add_test(NAME atomic_trim_stale COMMAND hplf_test_atomic_trim stale)
set_tests_properties(atomic_trim_stale PROPERTIES
    LABELS "api;atomic;reclamation"
    TIMEOUT 30
)

add_executable(hplf_test_atomic_thread_lifecycle test_thread_lifecycle.c)
hplf_configure_target(hplf_test_atomic_thread_lifecycle)
target_compile_definitions(hplf_test_atomic_thread_lifecycle PRIVATE
    HPLF_TESTING
    HPLF_VARIANT_CACHED
    HPLF_VARIANT_CACHED_ATOMIC
)
target_include_directories(hplf_test_atomic_thread_lifecycle
    PRIVATE ${PROJECT_SOURCE_DIR}/src
)
target_link_libraries(hplf_test_atomic_thread_lifecycle PRIVATE
    hplf_test_cached_atomic_core
    Threads::Threads
)
foreach(scenario IN ITEMS
        churn
        cross-free
        key-failure
        map-failure
        registration-failure
        descriptor-unmap
        late-callback
        callback-order)
    add_test(NAME atomic_thread_lifecycle_${scenario}
        COMMAND hplf_test_atomic_thread_lifecycle ${scenario}
    )
    set_tests_properties(atomic_thread_lifecycle_${scenario} PROPERTIES
        LABELS "api;concurrency;cache;lifecycle;atomic"
        PASS_REGULAR_EXPRESSION "thread-lifecycle scenario=${scenario} ok"
        TIMEOUT 120
    )
endforeach()

function(hplf_add_stress_test target core variant cached)
    add_executable(${target} test_stress.c)
    hplf_configure_target(${target})
    target_compile_definitions(${target} PRIVATE
        HPLF_TESTING
        HPLF_STRESS_VARIANT_NAME="${variant}"
    )
    if(cached)
        target_compile_definitions(${target} PRIVATE
            HPLF_STRESS_CACHED
            HPLF_VARIANT_CACHED
        )
    endif()
    target_include_directories(${target} PRIVATE ${PROJECT_SOURCE_DIR}/src)
    target_link_libraries(${target} PRIVATE
        ${core}
        hplf_test_pattern
        Threads::Threads
    )
endfunction()

hplf_add_stress_test(hplf_test_stress_locked
    hplf_test_allocator_core locked FALSE)
hplf_add_stress_test(hplf_test_stress_cached_mutex
    hplf_test_cached_mutex_core cached_mutex TRUE)
hplf_add_stress_test(hplf_test_stress_cached_atomic
    hplf_test_cached_atomic_core cached_atomic TRUE)

foreach(variant IN ITEMS locked cached_mutex cached_atomic)
    add_test(NAME stress_${variant}_large_only
        COMMAND hplf_test_stress_${variant} --threads 1 --operations 1 --seed 0)
    set_tests_properties(stress_${variant}_large_only PROPERTIES
        LABELS "stress;${variant}" TIMEOUT 10)
    add_test(NAME stress_${variant}_smoke
        COMMAND hplf_test_stress_${variant}
            --threads 4
            --operations 100000
            --seed 20260912
    )
    set_tests_properties(stress_${variant}_smoke PROPERTIES
        LABELS "api;concurrency;stress;${variant}"
        PASS_REGULAR_EXPRESSION
            "\"status\":\"ok\".*\"variant\":\"${variant}\""
        TIMEOUT 60
    )
endforeach()

add_test(NAME stress_cached_atomic_oversubscribed_smoke
    COMMAND hplf_test_stress_cached_atomic
        --threads 16
        --operations 100000
        --seed 20260913
)
set_tests_properties(stress_cached_atomic_oversubscribed_smoke PROPERTIES
    LABELS "api;concurrency;stress;cached_atomic;oversubscribed"
    PASS_REGULAR_EXPRESSION
        "\"status\":\"ok\".*\"variant\":\"cached_atomic\".*\"threads\":16"
    TIMEOUT 60
)

find_program(HPLF_BASH_PROGRAM bash REQUIRED)
set(HPLF_CLIENT_SANITIZER none)
if(HPLF_ENABLE_ASAN_UBSAN)
    set(HPLF_CLIENT_SANITIZER address,undefined)
elseif(HPLF_ENABLE_TSAN)
    set(HPLF_CLIENT_SANITIZER thread)
endif()

add_test(NAME installed_client
    COMMAND ${HPLF_BASH_PROGRAM}
        ${PROJECT_SOURCE_DIR}/scripts/test_install.sh
        ${PROJECT_SOURCE_DIR}
        ${PROJECT_BINARY_DIR}
        ${HPLF_CLIENT_SANITIZER}
        ${CMAKE_C_COMPILER}
)
set_tests_properties(installed_client PROPERTIES
    LABELS "integration;packaging"
    PASS_REGULAR_EXPRESSION "installed-client mode=SHARED"
    RUN_SERIAL TRUE
    TIMEOUT 120
)

add_executable(hplf_test_benchmark_failures test_benchmark_failures.c)
hplf_configure_target(hplf_test_benchmark_failures)
target_link_libraries(hplf_test_benchmark_failures PRIVATE Threads::Threads)
foreach(scenario IN ITEMS realloc payload clock queue ring error-buffer latency)
    add_test(NAME benchmark_failure_${scenario}
        COMMAND hplf_test_benchmark_failures ${scenario})
    set_tests_properties(benchmark_failure_${scenario} PROPERTIES
        LABELS "benchmark;failure" TIMEOUT 10)
endforeach()

find_package(Python3 3.10 COMPONENTS Interpreter REQUIRED)
if(HPLF_BUILD_TELEMETRY)
    add_test(NAME telemetry_replay
        COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/test_telemetry.py
            $<TARGET_FILE:hplf_diagnose_locked>
            $<TARGET_FILE:hplf_diagnose_cached_mutex>
            $<TARGET_FILE:hplf_diagnose_cached_atomic>
            $<TARGET_FILE:hplf_bench_locked>)
    set_tests_properties(telemetry_replay PROPERTIES
        LABELS "benchmark;telemetry" TIMEOUT 60)
endif()
add_test(NAME analysis_validation
    COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/test_analysis.py)
set_tests_properties(analysis_validation PROPERTIES
    LABELS "benchmark;validation" TIMEOUT 20)

add_test(NAME cli_validation
    COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/test_cli.py
        $<TARGET_FILE:hplf_bench_libc>
        $<TARGET_FILE:hplf_worker_pool_libc>
        $<TARGET_FILE:hplf_test_stress_locked>)
set_tests_properties(cli_validation PROPERTIES
    LABELS "benchmark;integration;failure" TIMEOUT 30)
