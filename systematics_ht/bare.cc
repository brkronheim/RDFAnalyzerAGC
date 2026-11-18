// Direct ROOT control: identical HT physics, no RDFAnalyzerCore orchestration.
#include "Workload.h"
#include "Results.h"
#include <iostream>

int main(int argc, char** argv) {
  try {
    if (argc != 4) throw std::invalid_argument("usage: rdf-agc-systematics-ht-bare @files.txt result.json manifest-sha256");
    agcht::validateManifestToken(argv[3]);
    const auto started = agcht::Clock::now();
    const auto files = agcht::readFiles(argv[1]);
    ROOT::DisableImplicitMT();
    ROOT::RDataFrame frame("Events", files);
    auto raw = frame.Define("sht_genweight", [](Float_t value) { return double(value); }, {"genWeight"})
        .Define("sht_sign", [](Float_t value) { return double((value > 0) - (value < 0)); }, {"genWeight"});
    agcht::Booked booked{frame.Count(), raw.Sum<double>("sht_genweight"), raw.Sum<double>("sht_sign"), {}, {}};
    auto leptons = raw.Filter(rdfbench::oneLepton, agcht::leptonColumns())
        .Define("sht_shifted_pt", agcht::scalePt, {"Jet_pt"})
        .Define("sht_nominal_summary", agcht::summarize, {"Jet_pt", "Jet_eta", "Jet_btagCSVV2", "Jet_jetId"})
        .Define("sht_shifted_summary", agcht::summarize, {"sht_shifted_pt", "Jet_eta", "Jet_btagCSVV2", "Jet_jetId"})
        .Define("sht_weight", [] { return 1.; });
    auto nominal = leptons.Filter([](const agcht::Summary& value) { return bool(value[0]); }, {"sht_nominal_summary"})
        .Define("sht_nominal_ht", [](const agcht::Summary& value) { return value[1]; }, {"sht_nominal_summary"});
    auto shifted = leptons.Filter([](const agcht::Summary& value) { return bool(value[0]); }, {"sht_shifted_summary"})
        .Define("sht_shifted_ht", [](const agcht::Summary& value) { return value[1]; }, {"sht_shifted_summary"});
    agcht::book(nominal, "nominal", "sht_nominal_ht", "sht_weight", booked);
    agcht::book(shifted, "pt_scale_up", "sht_shifted_ht", "sht_weight", booked);
    for (std::size_t index = 0; index < 4; ++index) {
      for (const int direction : {1, -1}) {
        const auto label = "btag_var_" + std::to_string(index) + (direction > 0 ? "_up" : "_down");
        const auto weight = "sht_weight_" + label;
        auto weighted = nominal.Define(weight, [index, direction](const agcht::Summary& value) {
          return agcht::weight(value, index, direction);
        }, {"sht_nominal_summary"});
        agcht::book(weighted, label, "sht_nominal_ht", weight, booked);
      }
    }
    const auto ready = agcht::Clock::now();
    agcht::force(booked);
    const auto finished = agcht::Clock::now();
    agcht::write(argv[2], "bare", files, argv[3], booked,
        std::chrono::duration<double>(ready - started).count(),
        std::chrono::duration<double>(finished - ready).count(), frame.GetNRuns());
  } catch (const std::exception& error) {
    std::cerr << error.what() << '\n';
    return 1;
  }
}
