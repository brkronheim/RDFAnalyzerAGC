# Explicit opt-in benchmark target; no CMS extension dependency is required for
# this task's simplified corrections and input schema.
add_executable(rdf-agc-benchmark EXCLUDE_FROM_ALL src/analysis.cc)
target_compile_features(rdf-agc-benchmark PRIVATE cxx_std_17)
target_link_libraries(rdf-agc-benchmark PRIVATE coreAll)
add_executable(rdf-agc-inference EXCLUDE_FROM_ALL src/inference.cc)
target_compile_features(rdf-agc-inference PRIVATE cxx_std_17)
target_link_libraries(rdf-agc-inference PRIVATE coreAll)
add_executable(rdf-agc-inference-kernel EXCLUDE_FROM_ALL src/inference_kernel.cc
    $<TARGET_OBJECTS:fastforest>)
target_compile_features(rdf-agc-inference-kernel PRIVATE cxx_std_17)
target_include_directories(rdf-agc-inference-kernel PRIVATE
    ${CMAKE_SOURCE_DIR}/core/extern/XGBoost-FastForest/include)
add_executable(rdf-agc-atlas EXCLUDE_FROM_ALL atlas/analysis.cc)
target_compile_features(rdf-agc-atlas PRIVATE cxx_std_17)
target_link_libraries(rdf-agc-atlas PRIVATE coreAll)
if(BUILD_TESTS AND Python_EXECUTABLE)
    add_test(NAME AgcComparisonContractTest COMMAND ${Python_EXECUTABLE}
        -m unittest discover -s ${CMAKE_CURRENT_SOURCE_DIR}/tests -v)
endif()
if(BUILD_TESTS)
    add_executable(testAgcWorkload tests/test_workload.cc)
    target_include_directories(testAgcWorkload PRIVATE src)
    target_link_libraries(testAgcWorkload PRIVATE coreAll gtest gtest_main)
    add_test(NAME AgcWorkloadTest COMMAND testAgcWorkload)
endif()

add_executable(rdf-agc-io EXCLUDE_FROM_ALL src/io.cc)
target_compile_features(rdf-agc-io PRIVATE cxx_std_17)
target_link_libraries(rdf-agc-io PRIVATE coreAll)

add_executable(rdf-agc-integrated EXCLUDE_FROM_ALL integrated/analysis.cc)
target_compile_features(rdf-agc-integrated PRIVATE cxx_std_17)
target_link_libraries(rdf-agc-integrated PRIVATE coreAll)

add_executable(rdf-agc-simple EXCLUDE_FROM_ALL simple/analysis.cc)
target_compile_features(rdf-agc-simple PRIVATE cxx_std_17)
target_link_libraries(rdf-agc-simple PRIVATE coreAll)

# Direct ROOT control for the same minimal HT graph. No framework runtime.
add_executable(rdf-agc-simple-bare EXCLUDE_FROM_ALL simple/bare_analysis.cc)
target_compile_features(rdf-agc-simple-bare PRIVATE cxx_std_17)
target_link_libraries(rdf-agc-simple-bare PRIVATE ROOT::ROOTDataFrame ROOT::Hist ROOT::Tree)

add_executable(rdf-agc-hist-stress EXCLUDE_FROM_ALL stress/histograms.cc)
target_compile_features(rdf-agc-hist-stress PRIVATE cxx_std_17)
target_link_libraries(rdf-agc-hist-stress PRIVATE coreAll)

# Prepared HT-only shape/weight comparison. Existing targets remain unchanged;
# these opt-in controls require their own native/output acceptance before timing.
add_subdirectory(systematics_ht)
