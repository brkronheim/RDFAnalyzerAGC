# Source-only prepared targets; parent CMake integration is a separate step.
add_executable(rdf-agc-systematics-ht EXCLUDE_FROM_ALL core.cc)
target_compile_features(rdf-agc-systematics-ht PRIVATE cxx_std_17)
target_link_libraries(rdf-agc-systematics-ht PRIVATE ${AGC_CORE_TARGET})

add_executable(rdf-agc-systematics-ht-bare EXCLUDE_FROM_ALL bare.cc)
target_compile_features(rdf-agc-systematics-ht-bare PRIVATE cxx_std_17)
target_link_libraries(rdf-agc-systematics-ht-bare PRIVATE
    ROOT::ROOTDataFrame ROOT::Hist ROOT::Tree)
