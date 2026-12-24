# Use the installed Core SDK from an independent build or the targets of a
# parent RDFAnalyzerCore checkout.
if(CMAKE_SOURCE_DIR STREQUAL CMAKE_CURRENT_SOURCE_DIR)
    cmake_minimum_required(VERSION 3.20)
    project(RDFAnalyzerAGC LANGUAGES CXX)
    set(AGC_CORE_VERSION "1.2.0" CACHE STRING "Exact RDFAnalyzerCore SDK version")
    find_package(RDFAnalyzerCore ${AGC_CORE_VERSION} EXACT CONFIG REQUIRED)
    set(AGC_CORE_TARGET RDFAnalyzer::Core)
else()
    set(AGC_CORE_TARGET coreAll)
endif()

# Explicit opt-in benchmark target; no CMS extension dependency is required for
# this task's simplified corrections and input schema.
add_executable(rdf-agc-benchmark EXCLUDE_FROM_ALL src/analysis.cc)
target_compile_features(rdf-agc-benchmark PRIVATE cxx_std_17)
target_link_libraries(rdf-agc-benchmark PRIVATE ${AGC_CORE_TARGET})
add_executable(rdf-agc-inference EXCLUDE_FROM_ALL src/inference.cc)
target_compile_features(rdf-agc-inference PRIVATE cxx_std_17)
target_link_libraries(rdf-agc-inference PRIVATE ${AGC_CORE_TARGET})
# The preloaded-matrix diagnostic links a Core build-tree object target.
if(TARGET fastforest)
    add_executable(rdf-agc-inference-kernel EXCLUDE_FROM_ALL src/inference_kernel.cc
        $<TARGET_OBJECTS:fastforest>)
    target_compile_features(rdf-agc-inference-kernel PRIVATE cxx_std_17)
    target_include_directories(rdf-agc-inference-kernel PRIVATE
        ${CMAKE_SOURCE_DIR}/core/extern/XGBoost-FastForest/include)
endif()
add_executable(rdf-agc-atlas EXCLUDE_FROM_ALL atlas/analysis.cc)
target_compile_features(rdf-agc-atlas PRIVATE cxx_std_17)
target_link_libraries(rdf-agc-atlas PRIVATE ${AGC_CORE_TARGET})
if(BUILD_TESTS AND TARGET coreAll AND Python_EXECUTABLE)
    add_test(NAME AgcComparisonContractTest COMMAND ${Python_EXECUTABLE}
        -m unittest discover -s ${CMAKE_CURRENT_SOURCE_DIR}/tests -v)
endif()
if(BUILD_TESTS AND TARGET coreAll)
    add_executable(testAgcWorkload tests/test_workload.cc)
    target_include_directories(testAgcWorkload PRIVATE src)
    target_link_libraries(testAgcWorkload PRIVATE ${AGC_CORE_TARGET} gtest gtest_main)
    add_test(NAME AgcWorkloadTest COMMAND testAgcWorkload)
endif()

add_executable(rdf-agc-io EXCLUDE_FROM_ALL src/io.cc)
target_compile_features(rdf-agc-io PRIVATE cxx_std_17)
target_link_libraries(rdf-agc-io PRIVATE ${AGC_CORE_TARGET})

add_executable(rdf-agc-integrated EXCLUDE_FROM_ALL integrated/analysis.cc)
target_compile_features(rdf-agc-integrated PRIVATE cxx_std_17)
target_link_libraries(rdf-agc-integrated PRIVATE ${AGC_CORE_TARGET})

add_executable(rdf-agc-simple EXCLUDE_FROM_ALL simple/analysis.cc)
target_compile_features(rdf-agc-simple PRIVATE cxx_std_17)
target_link_libraries(rdf-agc-simple PRIVATE ${AGC_CORE_TARGET})

# Direct ROOT control for the same minimal HT graph. No framework runtime.
add_executable(rdf-agc-simple-bare EXCLUDE_FROM_ALL simple/bare_analysis.cc)
target_compile_features(rdf-agc-simple-bare PRIVATE cxx_std_17)
target_link_libraries(rdf-agc-simple-bare PRIVATE ROOT::ROOTDataFrame ROOT::Hist ROOT::Tree)

add_executable(rdf-agc-hist-stress EXCLUDE_FROM_ALL stress/histograms.cc)
target_compile_features(rdf-agc-hist-stress PRIVATE cxx_std_17)
target_link_libraries(rdf-agc-hist-stress PRIVATE ${AGC_CORE_TARGET})

# Prepared HT-only shape/weight comparison. Existing targets remain unchanged;
# these opt-in controls require their own native/output acceptance before timing.
add_subdirectory(systematics_ht)

# Strict graph diagnostic for an SDK with native TH1 variation booking.
if(NOT DEFINED AGC_CORE_VERSION OR AGC_CORE_VERSION VERSION_GREATER_EQUAL "1.2.0")
    add_executable(rdf-agc-strict-probe EXCLUDE_FROM_ALL tests/strict_booking_probe.cc)
    target_compile_features(rdf-agc-strict-probe PRIVATE cxx_std_17)
    target_link_libraries(rdf-agc-strict-probe PRIVATE ${AGC_CORE_TARGET})
endif()

# The integrated direct-RDF control pulls FastForest and correctionlib objects
# from the SDK's static archive. It deliberately skips the SDK link interface
# so no Core graph code or ROOT interposition enters the executable.
if(TARGET RDFAnalyzer::Core AND TARGET _rdf_sdk_core)
    get_target_property(AGC_SDK_PREFIX RDFAnalyzer::Core RDF_SDK_PREFIX)
    add_executable(rdf-agc-integrated-bare EXCLUDE_FROM_ALL integrated/bare_analysis.cc)
    target_compile_features(rdf-agc-integrated-bare PRIVATE cxx_std_17)
    target_include_directories(rdf-agc-integrated-bare PRIVATE "${AGC_SDK_PREFIX}/include/rdfanalyzer/dependencies")
    target_link_libraries(rdf-agc-integrated-bare PRIVATE _rdf_sdk_core ROOT::ROOTDataFrame ROOT::Hist ROOT::Tree ZLIB::ZLIB)
    option(AGC_BARE_MATCH_ALLOCATOR "Link the installed SDK allocator into the direct RDF control" OFF)
    if(AGC_BARE_MATCH_ALLOCATOR)
        target_sources(rdf-agc-integrated-bare PRIVATE "${AGC_SDK_PREFIX}/lib64/rdfanalyzer/native/static.c.o")
    endif()
endif()
