// Standalone matched task-2 analysis and bare-RDF control.
#include "AgcWorkload.h"
#include "AgcSplitWorkload.h"
#include <analyzer.h>
#include <ConfigurationManager.h>
#include <TFile.h>
#include <TH1D.h>
#include <RVersion.h>
#include <RootRegistryOptimization.h>
#include <chrono>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <memory>
#include <sys/resource.h>

using Node = ROOT::RDF::RNode;
using Hist = ROOT::RDF::RResultPtr<TH1D>;
using Clock = std::chrono::steady_clock;

struct EventRow {
  UInt_t run;
  UInt_t lumi;
  ULong64_t event;
  rdfbench::AgcResult physics;
};

struct Booked {
  std::vector<std::pair<std::string, Hist>> histograms;
  std::vector<std::pair<std::string, ROOT::RDF::RResultPtr<std::vector<EventRow>>>> events;
  std::vector<std::pair<std::string, ROOT::RDF::RResultPtr<ULong64_t>>> counts;
};

void book(Node df, const std::string &result, const std::string &variation,
          Booked &booked, const std::string &mask = "", bool auditEvents = false) {
  if (!mask.empty()) df = df.Filter([](bool passes) { return passes; }, {mask});
  df = df.Filter([](const rdfbench::AgcResult &r) { return r.region >= 0; }, {result})
         .Define("__agc_observable_" + variation,
                 [](const rdfbench::AgcResult &r) { return r.observable; }, {result});
  if (auditEvents) {
    auto rows = df.Define("agc_audit_row", [](UInt_t run, UInt_t lumi, ULong64_t event,
                                             const rdfbench::AgcResult &physics) {
      return EventRow{run, lumi, event, physics};
    }, {"run", "luminosityBlock", "event", result});
    booked.events.emplace_back(variation, rows.Take<EventRow>("agc_audit_row"));
  }
  for (int region = 0; region < 2; ++region) {
    const auto regionName = region == 0 ? "4j1b" : "4j2b";
    auto node = df.Filter([region](const rdfbench::AgcResult &r) { return r.region == region; }, {result});
    const std::string key = std::string(regionName) + "/" + variation;
    booked.counts.emplace_back(key, node.Count());
    const auto observable = "__agc_observable_" + variation;
    booked.histograms.emplace_back(key, node.Histo1D<double>({key.c_str(), "", 25, 50, 550}, observable));
    if (variation != "nominal") continue;
    for (int index = 0; index < 4; ++index) {
      for (int sign : {1, -1}) {
        const auto label = ("btag_var_" + std::to_string(index)) +
                           std::string(sign > 0 ? "_up" : "_down");
        const auto weight = "__agc_weight_" + label;
        auto weighted = node.Define(weight, [index, sign](const rdfbench::AgcResult &r) {
          return rdfbench::btagWeight(r, index, sign);
        }, {result});
        const auto weightKey = std::string(regionName) + "/" + label;
        booked.histograms.emplace_back(weightKey, weighted.Histo1D<double, double>(
            {weightKey.c_str(), "", 25, 50, 550}, observable, weight));
      }
    }
  }
}

int main(int argc, char **argv) {
  try {
    if (argc != 4) throw std::runtime_error("usage: rdf-agc-benchmark core|bare config.txt result.json");
    const auto start = Clock::now();
    auto initialized = start;
    const std::string backend = argv[1];
    Booked booked;
    std::string graphLayout = "bare";
    std::unique_ptr<Analyzer> analyzer;
    std::unique_ptr<ROOT::RDataFrame> dataframe;
    std::unique_ptr<ROOT::RDF::RNode> finalNode;
    if (backend == "core") {
      analyzer = std::make_unique<Analyzer>(argv[2]);
      initialized = Clock::now();
      const auto &settings = analyzer->getConfigurationProvider().getConfigMap();
      const bool auditEvents = settings.count("agcAuditEvents") && settings.at("agcAuditEvents") == "true";
      std::vector<std::string> shifts{"pt_scale_up"};
      booked.counts.emplace_back("input", analyzer->getDataFrameProvider().getDataFrame().Count());
      analyzer->DefineNominal("agc_pt", [](const rdfbench::Floats &pt) { return pt; }, {"Jet_pt"});
      analyzer->DefineNominal("agc_pt_scale", rdfbench::scaleJets, {"Jet_pt"});
      analyzer->getSystematicManager().registerVariationColumn("agc_pt", "pt_scale_up", "agc_pt_scale");
      const auto scaleSetting = settings.find("agcShapeScales");
      if (scaleSetting != settings.end()) {
        const auto scales = analyzer->getConfigurationProvider().getList("agcShapeScales");
        if (scales.empty() || std::stof(scales.front()) != 1.03f)
          throw std::runtime_error("shape stress list must begin with canonical 1.03");
        for (size_t i = 1; i < scales.size(); ++i) {
          const float scale = std::stof(scales[i]);
          if (!std::isfinite(scale) || scale <= 0) throw std::runtime_error("invalid stress scale");
          const auto label = "pt_stress_"+std::to_string(i), column = "agc_pt_"+label;
          analyzer->DefineNominal(column, [scale](const rdfbench::Floats &pt) { return pt*scale; }, {"Jet_pt"});
          analyzer->getSystematicManager().registerVariationColumn("agc_pt", label, column);
          shifts.push_back(label);
        }
      }
      analyzer->Filter("lepton", rdfbench::oneLepton,
                        {"Electron_pt", "Electron_eta", "Electron_cutBased", "Electron_sip3d",
                         "Muon_pt", "Muon_eta", "Muon_tightId", "Muon_sip3d", "Muon_pfRelIso04_all"});
      const auto found = settings.find("agcGraphLayout");
      const std::string layout = found == settings.end() ? "bundled" : found->second;
      graphLayout = layout;
      if (layout == "bundled") {
        analyzer->Define("agc_result", rdfbench::summarize,
                         {"agc_pt", "Jet_eta", "Jet_phi", "Jet_mass", "Jet_btagCSVV2", "Jet_jetId"});
      } else if (layout == "fused") {
        analyzer->Define("agc_result", rdfbench::split::fused,
                         {"agc_pt", "Jet_eta", "Jet_phi", "Jet_mass", "Jet_btagCSVV2", "Jet_jetId"});
      } else if (layout == "split" || layout == "factored" || layout == "factored-gated") {
        analyzer->Define("agc_quality", rdfbench::split::quality, {"Jet_eta", "Jet_jetId"});
        analyzer->Define("agc_selected", rdfbench::split::selected, {"agc_pt", "agc_quality"});
        analyzer->Define("agc_region", rdfbench::split::region, {"agc_selected", "Jet_btagCSVV2"});
        analyzer->Define("agc_ht", rdfbench::split::ht, {"agc_pt", "agc_selected", "agc_region"});
        analyzer->Define("agc_first_four", rdfbench::split::firstFour, {"agc_pt", "agc_selected", "agc_region"});
        if (layout == "factored" || layout == "factored-gated") {
          if (layout == "factored-gated") {
            std::vector<std::string> regions{"agc_region"};
            for (const auto &shift : shifts) regions.push_back(analyzer->getSystematicManager().getVariationColumnName("agc_region", shift));
            if (regions.size() == 2)
              analyzer->DefineNominal("agc_needs_geometry", rdfbench::split::anyTrijet(std::make_index_sequence<2>{}), regions);
            else if (regions.size() == 9)
              analyzer->DefineNominal("agc_needs_geometry", rdfbench::split::anyTrijet(std::make_index_sequence<9>{}), regions);
            else throw std::runtime_error("gated experiment supports one or eight pT shifts");
            analyzer->Define("agc_geometry", rdfbench::split::guardedGeometry,
                {"Jet_eta", "Jet_phi", "Jet_mass", "agc_quality", "agc_needs_geometry"});
          } else analyzer->Define("agc_geometry", rdfbench::split::geometry, {"Jet_eta", "Jet_phi", "Jet_mass", "agc_quality"});
          analyzer->Define("agc_trijet", rdfbench::split::trijetFactored,
              {"agc_pt", "agc_geometry", "Jet_btagCSVV2", "agc_selected", "agc_region"});
        } else {
          analyzer->Define("agc_trijet", rdfbench::split::trijet,
              {"agc_pt", "Jet_eta", "Jet_phi", "Jet_mass", "Jet_btagCSVV2", "agc_selected", "agc_region"});
        }
        analyzer->Define("agc_result", rdfbench::split::assemble,
            {"agc_region", "agc_ht", "agc_trijet", "agc_first_four"});
      } else throw std::runtime_error("unknown agcGraphLayout");
      analyzer->Filter("jets", [](const rdfbench::AgcResult &r) { return r.region >= 0; }, {"agc_result"});
      auto df = analyzer->getDataFrameProvider().getDataFrame();
      auto &systematics = analyzer->getSystematicManager();
      book(df, "agc_result", "nominal", booked, systematics.getSelectionMaskColumn("Nominal"), auditEvents);
      for (const auto &shift : shifts)
        book(df, systematics.getVariationColumnName("agc_result", shift), shift, booked,
             systematics.getSelectionMaskColumn(shift), auditEvents);
      finalNode = std::make_unique<Node>(df);
    } else if (backend == "bare") {
      ConfigurationManager config(argv[2]);
      const auto &settings = config.getConfigMap();
      const bool auditEvents = settings.count("agcAuditEvents") && config.get("agcAuditEvents") == "true";
      const auto threads = std::stoi(config.get("threads"));
      if (threads > 1) ROOT::EnableImplicitMT(threads);
      dataframe = std::make_unique<ROOT::RDataFrame>("Events", config.getList("fileList"));
      initialized = Clock::now();
      booked.counts.emplace_back("input", dataframe->Count());
      auto df = dataframe->Filter(rdfbench::oneLepton,
                       {"Electron_pt", "Electron_eta", "Electron_cutBased", "Electron_sip3d",
                        "Muon_pt", "Muon_eta", "Muon_tightId", "Muon_sip3d", "Muon_pfRelIso04_all"});
      auto nominal = df.Define("agc_result", rdfbench::summarize,
                               {"Jet_pt", "Jet_eta", "Jet_phi", "Jet_mass", "Jet_btagCSVV2", "Jet_jetId"});
      auto shifted = df.Define("agc_pt_scale", rdfbench::scaleJets, {"Jet_pt"})
                        .Define("agc_result", rdfbench::summarize,
                                {"agc_pt_scale", "Jet_eta", "Jet_phi", "Jet_mass", "Jet_btagCSVV2", "Jet_jetId"});
      book(nominal, "agc_result", "nominal", booked, "", auditEvents);
      book(shifted, "agc_result", "pt_scale_up", booked, "", auditEvents);
      finalNode = std::make_unique<Node>(df);
    } else throw std::runtime_error("unknown backend: " + backend);
    const auto bookedAt = Clock::now();
    if (analyzer) analyzer->run();
    booked.histograms.front().second.GetValue();
    const auto executedAt = Clock::now();
    std::ofstream out(argv[3]);
    out << std::setprecision(17) << "{\"backend\":\"" << backend << "\",\"histograms\":{";
    bool first = true;
    for (auto &item : booked.histograms) {
      if (!first) out << ',';
      first = false;
      const auto &hist = item.second.GetValue();
      out << '"' << item.first << "\":{\"sumw\":[";
      for (int bin = 0; bin <= 26; ++bin) {
        if (bin) out << ',';
        out << hist.GetBinContent(bin);
      }
      out << "],\"sumw2\":[";
      for (int bin = 0; bin <= 26; ++bin) {
        if (bin) out << ',';
        const auto error = hist.GetBinError(bin);
        out << error * error;
      }
      out << "]}";
    }
    out << "},\"counts\":{";
    first = true;
    for (auto &item : booked.counts) {
      if (!first) out << ',';
      first = false;
      out << '"' << item.first << "\":" << item.second.GetValue();
    }
    const auto seconds = [](auto a, auto b) { return std::chrono::duration<double>(b-a).count(); };
    rusage usage{};
    getrusage(RUSAGE_SELF, &usage);
    out << "}";
    if (!booked.events.empty()) {
      out << ",\"event_rows\":[";
      bool firstRow = true;
      for (auto &branch : booked.events) for (const auto &row : branch.second.GetValue()) {
        out << (firstRow ? "" : ",") << '[' << std::quoted(branch.first) << ',' << row.run << ','
            << row.lumi << ',' << row.event << ',' << row.physics.region << ',' << row.physics.observable;
        if (branch.first == "nominal") {
          for (int index = 0; index < 4; ++index)
            for (int sign : {1, -1}) out << ',' << rdfbench::btagWeight(row.physics, index, sign);
        }
        out << ']';
        firstRow = false;
      }
      out << ']';
    }
    out << ",\"graph_layout\":\"" << graphLayout << "\",\"graph_columns\":[";
    first = true;
    for (const auto &column : finalNode->GetDefinedColumnNames()) if (column.rfind("agc_", 0) == 0) {
      out << (first ? "" : ",") << '"' << column << '"'; first = false;
    }
    out << "],\"root_version\":\"" << ROOT_RELEASE << "\""
        << ",\"root_registry\":\"" << rdf::rootRegistryOptimizationStatus().implementation << "\""
        << ",\"histogram_actions\":" << booked.histograms.size()
        << ",\"defined_columns_on_analysis_node\":" << finalNode->GetDefinedColumnNames().size()
        << ",\"initialization_s\":" << seconds(start, initialized)
        << ",\"booking_s\":" << seconds(initialized, bookedAt)
        << ",\"result_serialization_s\":" << seconds(executedAt, Clock::now())
        << ",\"setup_s\":" << seconds(start, bookedAt)
        << ",\"execute_s\":" << seconds(bookedAt, executedAt)
        << ",\"cpu_s\":" << usage.ru_utime.tv_sec + usage.ru_stime.tv_sec +
            (usage.ru_utime.tv_usec + usage.ru_stime.tv_usec) / 1.e6
        << ",\"peak_rss_mib\":" << usage.ru_maxrss / 1024.
        << ",\"event_loops\":" << finalNode->GetNRuns() << "}\n";
    if (!out) throw std::runtime_error("cannot write benchmark result");
  } catch (const std::exception &error) {
    std::cerr << error.what() << '\n';
    return 1;
  }
}
