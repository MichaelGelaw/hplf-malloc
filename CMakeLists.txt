cmake_minimum_required(VERSION 3.25)

project(hplf VERSION 0.1.0 LANGUAGES C)

if(NOT CMAKE_SYSTEM_NAME STREQUAL "Linux")
    message(FATAL_ERROR "hplf currently supports Linux only")
endif()

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_C_EXTENSIONS OFF)

option(HPLF_ENABLE_ASAN_UBSAN "Enable AddressSanitizer and UndefinedBehaviorSanitizer" OFF)
option(HPLF_ENABLE_TSAN "Enable ThreadSanitizer" OFF)
option(HPLF_BUILD_JEMALLOC_COMPARATOR "Build optional jemalloc comparison targets" OFF)
option(HPLF_BUILD_TELEMETRY "Build separate instrumented allocator diagnostics" OFF)

if(HPLF_ENABLE_ASAN_UBSAN AND HPLF_ENABLE_TSAN)
    message(FATAL_ERROR "ASan/UBSan and TSan must run in separate builds")
endif()

find_package(Threads REQUIRED)
if(HPLF_BUILD_JEMALLOC_COMPARATOR)
    find_library(HPLF_JEMALLOC_LIBRARY NAMES jemalloc)
    if(NOT HPLF_JEMALLOC_LIBRARY)
        find_file(HPLF_JEMALLOC_RUNTIME
            NAMES libjemalloc.so.2
            PATHS /usr/lib /lib
            PATH_SUFFIXES x86_64-linux-gnu aarch64-linux-gnu
        )
        set(HPLF_JEMALLOC_LIBRARY "${HPLF_JEMALLOC_RUNTIME}")
    endif()
    if(NOT HPLF_JEMALLOC_LIBRARY)
        message(FATAL_ERROR
            "HPLF_BUILD_JEMALLOC_COMPARATOR requires libjemalloc"
        )
    endif()
endif()
include(CTest)
include(GNUInstallDirs)

function(hplf_configure_target target)
    target_compile_options(${target} PRIVATE -Wall -Wextra -Wpedantic)
    target_compile_definitions(${target} PRIVATE
        _DEFAULT_SOURCE
        _POSIX_C_SOURCE=200809L
    )

    if(HPLF_ENABLE_ASAN_UBSAN)
        target_compile_options(${target} PRIVATE
            -fsanitize=address,undefined
            -fno-omit-frame-pointer
        )
        target_link_options(${target} PRIVATE -fsanitize=address,undefined)
    elseif(HPLF_ENABLE_TSAN)
        target_compile_options(${target} PRIVATE
            -fsanitize=thread
            -fno-omit-frame-pointer
        )
        target_link_options(${target} PRIVATE -fsanitize=thread)
    endif()
endfunction()

set(HPLF_SOURCES
    ${PROJECT_SOURCE_DIR}/src/allocator.c
    ${PROJECT_SOURCE_DIR}/src/os_memory.c
    ${PROJECT_SOURCE_DIR}/src/size_class.c
    ${PROJECT_SOURCE_DIR}/src/slab.c
)

set(HPLF_CACHED_COMMON_SOURCES
    ${HPLF_SOURCES}
    ${PROJECT_SOURCE_DIR}/src/thread_cache.c
    ${PROJECT_SOURCE_DIR}/src/thread_cache_lifecycle.c
)

set(HPLF_CACHED_MUTEX_SOURCES
    ${HPLF_CACHED_COMMON_SOURCES}
    ${PROJECT_SOURCE_DIR}/src/transfer_mutex.c
)

set(HPLF_CACHED_ATOMIC_SOURCES
    ${HPLF_CACHED_COMMON_SOURCES}
    ${PROJECT_SOURCE_DIR}/src/transfer_atomic.c
)

add_library(hplf_static STATIC ${HPLF_SOURCES})
add_library(hplf_shared SHARED ${HPLF_SOURCES})

foreach(target IN ITEMS hplf_static hplf_shared)
    hplf_configure_target(${target})
    target_include_directories(${target}
        PUBLIC
            $<BUILD_INTERFACE:${PROJECT_SOURCE_DIR}/include>
            $<INSTALL_INTERFACE:${CMAKE_INSTALL_INCLUDEDIR}>
        PRIVATE
            ${PROJECT_SOURCE_DIR}/src
    )
    target_link_libraries(${target} PRIVATE Threads::Threads)
    set_target_properties(${target} PROPERTIES
        C_VISIBILITY_PRESET hidden
        OUTPUT_NAME hplf
    )
endforeach()

add_library(hplf_cached_mutex_static STATIC ${HPLF_CACHED_MUTEX_SOURCES})
add_library(hplf_cached_mutex_shared SHARED ${HPLF_CACHED_MUTEX_SOURCES})
foreach(target IN ITEMS hplf_cached_mutex_static hplf_cached_mutex_shared)
    hplf_configure_target(${target})
    target_compile_definitions(${target} PRIVATE
        HPLF_VARIANT_CACHED
        HPLF_VARIANT_CACHED_MUTEX
    )
    target_include_directories(${target}
        PUBLIC $<BUILD_INTERFACE:${PROJECT_SOURCE_DIR}/include>
        PRIVATE ${PROJECT_SOURCE_DIR}/src
    )
    target_link_libraries(${target} PRIVATE Threads::Threads)
    set_target_properties(${target} PROPERTIES
        C_VISIBILITY_PRESET hidden
        OUTPUT_NAME hplf_cached_mutex
    )
endforeach()

add_library(hplf_cached_atomic_static STATIC ${HPLF_CACHED_ATOMIC_SOURCES})
add_library(hplf_cached_atomic_shared SHARED ${HPLF_CACHED_ATOMIC_SOURCES})
foreach(target IN ITEMS hplf_cached_atomic_static hplf_cached_atomic_shared)
    hplf_configure_target(${target})
    target_compile_definitions(${target} PRIVATE
        HPLF_VARIANT_CACHED
        HPLF_VARIANT_CACHED_ATOMIC
    )
    target_include_directories(${target}
        PUBLIC $<BUILD_INTERFACE:${PROJECT_SOURCE_DIR}/include>
        PRIVATE ${PROJECT_SOURCE_DIR}/src
    )
    target_link_libraries(${target} PRIVATE Threads::Threads)
    set_target_properties(${target} PROPERTIES
        C_VISIBILITY_PRESET hidden
        OUTPUT_NAME hplf_cached_atomic
    )
endforeach()

set_target_properties(hplf_cached_mutex_shared PROPERTIES
    VERSION ${PROJECT_VERSION}
    SOVERSION ${PROJECT_VERSION_MAJOR}
)

set_target_properties(hplf_cached_atomic_shared PROPERTIES
    VERSION ${PROJECT_VERSION}
    SOVERSION ${PROJECT_VERSION_MAJOR}
)

set_target_properties(hplf_shared PROPERTIES
    VERSION ${PROJECT_VERSION}
    SOVERSION ${PROJECT_VERSION_MAJOR}
)

install(TARGETS hplf_static hplf_shared
    ARCHIVE DESTINATION ${CMAKE_INSTALL_LIBDIR}
    LIBRARY DESTINATION ${CMAKE_INSTALL_LIBDIR}
)
install(FILES include/hplf/allocator.h
    DESTINATION ${CMAKE_INSTALL_INCLUDEDIR}/hplf
)

if(HPLF_BUILD_TELEMETRY)
    # Keep diagnostic objects out of all installed and timed targets.
    foreach(variant IN ITEMS locked cached_mutex cached_atomic)
        set(target hplf_telemetry_${variant})
        string(TOUPPER "${variant}" suffix)
        if(variant STREQUAL "locked")
            set(sources ${HPLF_SOURCES})
        else()
            set(sources ${HPLF_${suffix}_SOURCES})
        endif()
        add_library(${target} STATIC ${sources} src/telemetry.c)
        hplf_configure_target(${target})
        target_compile_definitions(${target} PUBLIC HPLF_TELEMETRY)
        if(NOT variant STREQUAL "locked")
            target_compile_definitions(${target} PRIVATE
                HPLF_VARIANT_CACHED HPLF_VARIANT_${suffix})
        endif()
        target_include_directories(${target} PUBLIC include src)
        target_link_libraries(${target} PUBLIC Threads::Threads)
    endforeach()
endif()

if(BUILD_TESTING)
    add_subdirectory(tests)
endif()

add_subdirectory(examples)
add_subdirectory(benchmarks)
