add_executable(hplf_worker_pool_libc
    worker_pool.c
    adapters/libc.c
)
hplf_configure_target(hplf_worker_pool_libc)
target_include_directories(hplf_worker_pool_libc PRIVATE ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(hplf_worker_pool_libc PRIVATE Threads::Threads)

if(HPLF_BUILD_JEMALLOC_COMPARATOR)
    add_executable(hplf_worker_pool_jemalloc
        worker_pool.c
        adapters/jemalloc.c
    )
    hplf_configure_target(hplf_worker_pool_jemalloc)
    target_include_directories(hplf_worker_pool_jemalloc
        PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}
    )
    target_link_libraries(hplf_worker_pool_jemalloc PRIVATE
        ${HPLF_JEMALLOC_LIBRARY}
        Threads::Threads
    )
endif()

add_executable(hplf_worker_pool_hplf
    worker_pool.c
    adapters/hplf.c
)
hplf_configure_target(hplf_worker_pool_hplf)
target_compile_definitions(hplf_worker_pool_hplf PRIVATE
    HPLF_WORKER_ADAPTER_NAME="hplf_locked"
)
target_include_directories(hplf_worker_pool_hplf PRIVATE ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(hplf_worker_pool_hplf PRIVATE hplf_static Threads::Threads)

add_executable(hplf_worker_pool_cached_atomic
    worker_pool.c
    adapters/hplf.c
)
hplf_configure_target(hplf_worker_pool_cached_atomic)
target_compile_definitions(hplf_worker_pool_cached_atomic PRIVATE
    HPLF_WORKER_ADAPTER_NAME="hplf_cached_atomic"
)
target_include_directories(hplf_worker_pool_cached_atomic
    PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}
)
target_link_libraries(hplf_worker_pool_cached_atomic PRIVATE
    hplf_cached_atomic_static
    Threads::Threads
)

add_executable(hplf_worker_pool_cached_mutex
    worker_pool.c
    adapters/hplf.c
)
hplf_configure_target(hplf_worker_pool_cached_mutex)
target_compile_definitions(hplf_worker_pool_cached_mutex PRIVATE
    HPLF_WORKER_ADAPTER_NAME="hplf_cached_mutex"
)
target_include_directories(hplf_worker_pool_cached_mutex
    PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}
)
target_link_libraries(hplf_worker_pool_cached_mutex PRIVATE
    hplf_cached_mutex_static
    Threads::Threads
)

if(BUILD_TESTING)
    find_program(HPLF_EXAMPLE_BASH_PROGRAM bash REQUIRED)
    add_test(NAME worker_pool
        COMMAND ${HPLF_EXAMPLE_BASH_PROGRAM}
            ${PROJECT_SOURCE_DIR}/scripts/test_worker_pool.sh
            $<TARGET_FILE:hplf_worker_pool_libc>
            $<TARGET_FILE:hplf_worker_pool_hplf>
            BUILD
    )
    set_tests_properties(worker_pool PROPERTIES
        LABELS "integration;worker-pool"
        PASS_REGULAR_EXPRESSION "worker-pool validation mode=BUILD"
        TIMEOUT 30
    )
    add_test(NAME worker_pool_cached_atomic
        COMMAND ${HPLF_EXAMPLE_BASH_PROGRAM}
            ${PROJECT_SOURCE_DIR}/scripts/test_worker_pool.sh
            $<TARGET_FILE:hplf_worker_pool_libc>
            $<TARGET_FILE:hplf_worker_pool_cached_atomic>
            ATOMIC
    )
    set_tests_properties(worker_pool_cached_atomic PROPERTIES
        LABELS "integration;worker-pool;concurrency;atomic"
        PASS_REGULAR_EXPRESSION "worker-pool validation mode=ATOMIC"
        TIMEOUT 30
    )
    add_test(NAME worker_pool_no_trim
        COMMAND hplf_worker_pool_cached_mutex
            --workers 2
            --jobs 1000
            --seed 43
            --queue-capacity 17
            --no-trim
    )
    set_tests_properties(worker_pool_no_trim PROPERTIES
        LABELS "integration;worker-pool;metrics"
        PASS_REGULAR_EXPRESSION
            "\"status\":\"ok\".*\"trim_attempted\":false"
        TIMEOUT 30
    )
    if(HPLF_BUILD_JEMALLOC_COMPARATOR)
        add_test(NAME worker_pool_jemalloc
            COMMAND hplf_worker_pool_jemalloc
                --workers 4
                --jobs 1000
                --seed 23
                --queue-capacity 17
        )
        set_tests_properties(worker_pool_jemalloc PROPERTIES
            LABELS "integration;worker-pool;comparator"
            PASS_REGULAR_EXPRESSION
                "\"status\":\"ok\".*\"allocator\":\"jemalloc\""
            TIMEOUT 30
        )
    endif()
endif()
