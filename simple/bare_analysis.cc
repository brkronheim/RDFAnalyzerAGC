// Matched nominal HT control using ROOT directly, without framework managers.
#include "../src/AgcWorkload.h"
#include <ROOT/RDataFrame.hxx>
#include <TH1D.h>
#include <chrono>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <sstream>

int main(int argc, char** argv) {
  try {
    if (argc != 3) throw std::runtime_error("usage: rdf-agc-simple-bare comma-separated-files|@file-list result.json");
    using Clock = std::chrono::steady_clock;
    auto start = Clock::now();
    std::vector<std::string> files;
    if (argv[1][0] == '@') {
      std::ifstream stream(argv[1] + 1);
      if (!stream) throw std::runtime_error("Cannot open explicit input file list");
      for (std::string name; std::getline(stream, name);) {
        if (name.empty()) throw std::runtime_error("Empty path in explicit input file list");
        files.push_back(name);
      }
    } else {
      std::stringstream stream(argv[1]);
      for (std::string name; std::getline(stream, name, ',');) files.push_back(name);
    }
    if (files.empty()) throw std::runtime_error("No input files supplied");
    ROOT::DisableImplicitMT();
    ROOT::RDataFrame frame("Events", files);
    auto input = frame.Count();
    auto all = frame.Define("simple_genweight", [](float value) { return double(value); }, {"genWeight"})
        .Define("simple_sign", [](float value) { return double((value > 0) - (value < 0)); }, {"genWeight"});
    auto gen = all.Sum<double>("simple_genweight"), sign = all.Sum<double>("simple_sign");
    auto node = all.Filter(rdfbench::oneLepton, {"Electron_pt", "Electron_eta", "Electron_cutBased", "Electron_sip3d",
        "Muon_pt", "Muon_eta", "Muon_tightId", "Muon_sip3d", "Muon_pfRelIso04_all"})
        .Define("simple_summary", [](const rdfbench::Floats& pt, const rdfbench::Floats& eta,
                                     const rdfbench::Floats& tags, const rdfbench::Ints& ids) {
          int n = 0, b = 0; double ht = 0.;
          for (std::size_t i = 0; i < pt.size(); ++i)
            if (pt[i] > 30.f && std::abs(eta[i]) < 2.4f && (ids[i] & 4)) {
              ++n; b += tags[i] > .5f; ht += double(pt[i]);
            }
          return std::array<double, 2>{double(n >= 4 && b == 1), ht};
        }, {"Jet_pt", "Jet_eta", "Jet_btagCSVV2", "Jet_jetId"})
        .Filter([](const std::array<double, 2>& value) { return bool(value[0]); }, {"simple_summary"})
        .Define("simple_ht", [](const std::array<double, 2>& value) { return value[1]; }, {"simple_summary"});
    auto selected = node.Count();
    auto histogram = node.Histo1D<double>({"ht", "", 25, 50, 550}, "simple_ht");
    auto ready = Clock::now(); histogram.GetValue(); auto end = Clock::now();
    const auto& h = histogram.GetValue();
    std::ofstream out(argv[2]); out << std::setprecision(17);
    out << "{\"counts\":{\"input\":" << input.GetValue() << ",\"selected\":" << selected.GetValue()
        << "},\"histograms\":{\"ht\":{\"sumw\":[";
    for (int i = 0; i <= 26; ++i) out << (i ? "," : "") << h.GetBinContent(i);
    out << "],\"sumw2\":[";
    for (int i = 0; i <= 26; ++i) { auto e = h.GetBinError(i); out << (i ? "," : "") << e * e; }
    out << "]}},\"bookkeeping\":{\"genweight_sum\":" << gen.GetValue() << ",\"genweight_sign_sum\":" << sign.GetValue()
        << "},\"setup_s\":" << std::chrono::duration<double>(ready-start).count()
        << ",\"execute_s\":" << std::chrono::duration<double>(end-ready).count()
        << ",\"event_loops\":" << frame.GetNRuns() << "}";
    return 0;
  } catch (const std::exception& error) { std::cerr << error.what() << '\n'; return 1; }
}
