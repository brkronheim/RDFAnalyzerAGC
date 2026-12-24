// ATLAS HZZ direct-TTree graph. Public framework interfaces are unchanged.
#include "AtlasWorkload.h"
#include <analyzer.h>
#if __has_include(<HistogramVariations.h>)
#include <HistogramVariations.h>
#endif
#include <ConfigurationManager.h>
#include <RootRegistryOptimization.h>
#include <RVersion.h>
#include <TH1D.h>
#include <chrono>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <memory>
#include <sys/resource.h>

using Node = ROOT::RDF::RNode;
using Clock = std::chrono::steady_clock;
using Hist = ROOT::RDF::RResultPtr<TH1D>;
struct Bins { std::vector<double> sumw, sumw2; };
using Histograms = std::map<std::string, Bins>;
using EventRow = std::tuple<ULong64_t, double, float, float, float, float>;

void addHistogram(Histograms &all, const std::string &name, const Bins &bins) {
  auto found = all.find(name);
  if (found == all.end()) { all.emplace(name, bins); return; }
  for (size_t i = 0; i < bins.sumw.size(); ++i) {
    found->second.sumw[i] += bins.sumw[i]; found->second.sumw2[i] += bins.sumw2[i];
  }
}

int main(int argc, char **argv) {
  try {
    if (argc != 4) throw std::runtime_error("usage: rdf-agc-atlas core|bare jobs.txt result.json");
    const std::string backend = argv[1];
    if (backend != "core" && backend != "bare") throw std::runtime_error("unknown backend");
    std::ifstream jobs(argv[2]);
    if (!jobs) throw std::runtime_error("cannot open job list");
    Histograms all;
    std::map<std::string, unsigned long long> counts{{"input", 0}};
    std::vector<std::pair<std::string, unsigned>> loops;
    std::vector<EventRow> eventRows;
    double setup = 0, execute = 0;
    int nbins = 0, low = 0, high = 0;
    std::string path;
    while (std::getline(jobs, path)) {
      if (path.empty()) continue;
      const auto start = Clock::now();
      ConfigurationManager config(path);
      const auto sample = config.get("atlasSample"), category = config.get("atlasCategory");
      const bool data = config.get("atlasData") == "true";
      const auto &settings = config.getConfigMap();
      const bool audit = settings.count("atlasAuditEvents") && settings.at("atlasAuditEvents") == "true";
      const double norm = std::stod(config.get("atlasNormalization"));
      const auto constants = config.parsePairBasedConfig(config.resolveConfigPath(config.get("intConfig")));
      auto integer = [&](const char *key) { return std::stoi(constants.at(key)); };
      nbins = integer("atlas_bins"); low = integer("atlas_low"); high = integer("atlas_high");
      std::unique_ptr<Analyzer> analyzer;
      std::unique_ptr<ROOT::RDataFrame> rdf;
      std::unique_ptr<Node> node;
      if (backend == "core") {
        analyzer = std::make_unique<Analyzer>(path);
        node = std::make_unique<Node>(analyzer->getDataFrameProvider().getDataFrame());
      } else {
        rdf = std::make_unique<ROOT::RDataFrame>("mini", config.getList("fileList"));
        node = std::make_unique<Node>(*rdf);
        for (const auto &entry : constants) {
          const int value = std::stoi(entry.second);
          *node = node->Define(entry.first, [value] { return value; });
        }
      }
      auto input = node->Count();
      const auto four = [](unsigned int n, int expected) { return n == static_cast<unsigned>(expected); };
      if (analyzer) {
        analyzer->Filter("four", four, {"lep_n", "atlas_nleptons"});
        *node = analyzer->getDataFrameProvider().getDataFrame();
      } else *node = node->Filter(four, {"lep_n", "atlas_nleptons"});
      auto fourCount = node->Count();
      const std::vector<std::string> selection = {"lep_charge", "lep_type", "atlas_nleptons", "atlas_charge",
          "atlas_types_4e", "atlas_types_2e2mu", "atlas_types_4mu"};
      if (analyzer) {
        analyzer->Filter("flavour", atlas::select, selection);
        *node = analyzer->getDataFrameProvider().getDataFrame();
      } else *node = node->Filter(atlas::select, selection);
      auto selected = node->Count();
      auto define = [&](const std::string &name, auto function, const std::vector<std::string> &inputs) {
        if (analyzer) { analyzer->DefineNominal(name, function, inputs); *node = analyzer->getDataFrameProvider().getDataFrame(); }
        else *node = node->Define(name, function, inputs);
      };
      define("atlas_mass", atlas::mass, {"lep_pt", "lep_eta", "lep_phi", "lep_E", "atlas_mass_unit", "atlas_nleptons"});
      std::vector<std::pair<std::string, Hist>> booked;
      std::unique_ptr<ROOT::RDF::RResultPtr<ULong64_t>> negative;
      std::unique_ptr<ROOT::RDF::RResultPtr<std::vector<EventRow>>> eventAction;
      if (data) {
        booked.emplace_back("nominal", node->Histo1D<double>({"m4l", "", nbins, double(low), double(high)}, "atlas_mass"));
      } else {
        negative = std::make_unique<ROOT::RDF::RResultPtr<ULong64_t>>(
            node->Filter([](float weight) { return weight < 0; }, {"mcWeight"}).Count());
        define("atlas_norm", [norm] { return norm; }, {});
        define("atlas_weights", atlas::weights, {"mcWeight", "scaleFactor_ELE", "scaleFactor_MUON",
            "scaleFactor_LepTRIGGER", "scaleFactor_PILEUP", "atlas_norm", "atlas_sf_up", "atlas_sf_down", "atlas_sf_den"});
        for (int i = 0; i < 3; ++i) define("atlas_weight_" + std::to_string(i),
            [i](const atlas::Floats &weights) { return weights.at(i); }, {"atlas_weights"});
        define("atlas_mass_up", atlas::scale, {"atlas_mass", "atlas_mass_up_num", "atlas_mass_den"});
        define("atlas_mass_down", atlas::scale, {"atlas_mass", "atlas_mass_down_num", "atlas_mass_den"});
        if (analyzer) {
          auto &systematics = analyzer->getSystematicManager();
          systematics.registerVariationColumn("atlas_mass", "m4lUP", "atlas_mass_up");
          systematics.registerVariationColumn("atlas_mass", "m4lDOWN", "atlas_mass_down");
          systematics.registerVariationColumn("atlas_weight_0", "scaleFactorUP", "atlas_weight_1");
          systematics.registerVariationColumn("atlas_weight_0", "scaleFactorDOWN", "atlas_weight_2");
        }
        if (audit) {
          auto rows = node->Define("atlas_audit_row", [](ULong64_t entry, double mass, float gen, float w0, float w1, float w2) {
            return EventRow{entry, mass, gen, w0, w1, w2};
          }, {"rdfentry_", "atlas_mass", "mcWeight", "atlas_weight_0", "atlas_weight_1", "atlas_weight_2"});
          eventAction = std::make_unique<ROOT::RDF::RResultPtr<std::vector<EventRow>>>(rows.Take<EventRow>("atlas_audit_row"));
        }
#if __has_include(<HistogramVariations.h>)
        if (analyzer && analyzer->getSystematicManager().strictDefinitions()) {
          const auto labels = analyzer->getSystematicManager().getVariationLabels();
          auto results = rdf::BookHistogramVariations<double, float>(
              *analyzer, {"m4l", "", nbins, double(low), double(high)}, "atlas_mass", "atlas_weight_0");
          for (size_t index = 0; index < labels.size(); ++index)
            booked.emplace_back(labels[index] == "Nominal" ? "nominal" : labels[index], std::move(results[index]));
        } else
#endif
        for (const std::string label : {"nominal", "scaleFactorUP", "scaleFactorDOWN", "m4lUP", "m4lDOWN"}) {
          std::string mass = "atlas_mass", weight = "atlas_weight_0";
          if (analyzer && label != "nominal") {
            auto &systematics = analyzer->getSystematicManager();
            mass = systematics.getVariationColumnName(mass, label);
            weight = systematics.getVariationColumnName(weight, label);
          } else {
            if (label == "m4lUP") mass = "atlas_mass_up";
            if (label == "m4lDOWN") mass = "atlas_mass_down";
            if (label == "scaleFactorUP") weight = "atlas_weight_1";
            if (label == "scaleFactorDOWN") weight = "atlas_weight_2";
          }
          booked.emplace_back(label, node->Histo1D<double, float>(
              {label.c_str(), "", nbins, double(low), double(high)}, mass, weight));
        }
      }
      const auto ready = Clock::now();
      if (analyzer) analyzer->run();
      booked.front().second.GetValue();
      if (eventAction) eventRows = eventAction->GetValue();
      const auto end = Clock::now();
      setup += std::chrono::duration<double>(ready-start).count();
      execute += std::chrono::duration<double>(end-ready).count();
      counts["input"] += input.GetValue();
      counts[sample+"/input"] = input.GetValue();
      counts[sample+"/four_leptons"] = fourCount.GetValue();
      counts[sample+"/selected"] = selected.GetValue();
      counts[sample+"/negative_selected"] = negative ? negative->GetValue() : 0;
      loops.emplace_back(sample, node->GetNRuns());
      for (auto &entry : booked) {
        const auto &hist = entry.second.GetValue();
        Bins bins;
        for (int bin = 0; bin <= nbins+1; ++bin) {
          bins.sumw.push_back(hist.GetBinContent(bin));
          bins.sumw2.push_back(hist.GetSumw2N() ? hist.GetSumw2()->At(bin) : hist.GetBinContent(bin));
        }
        addHistogram(all, "sample/"+sample+"/"+entry.first, bins);
        addHistogram(all, "category/"+category+"/"+entry.first, bins);
      }
    }
    if (loops.empty()) throw std::runtime_error("empty job list");
    rusage usage{}; getrusage(RUSAGE_SELF, &usage);
    std::ofstream out(argv[3]);
    out << std::setprecision(17) << "{\"backend\":" << std::quoted(backend) << ",\"counts\":{";
    bool first = true;
    for (const auto &entry : counts) { if (!first) out << ','; first = false; out << std::quoted(entry.first) << ':' << entry.second; }
    out << "},\"histograms\":{"; first = true;
    for (const auto &entry : all) {
      if (!first) out << ','; first = false;
      out << std::quoted(entry.first) << ":{";
      for (const auto &field : {std::make_pair("sumw", &entry.second.sumw), std::make_pair("sumw2", &entry.second.sumw2)}) {
        if (std::string(field.first) == "sumw2") out << ',';
        out << std::quoted(field.first) << ":[";
        for (size_t i = 0; i < field.second->size(); ++i) { if (i) out << ','; out << field.second->at(i); }
        out << ']';
      }
      out << '}';
    }
    out << "},\"samples\":[";
    for (size_t i = 0; i < loops.size(); ++i) {
      if (i) out << ',';
      out << "{\"name\":" << std::quoted(loops[i].first) << ",\"event_loops\":" << loops[i].second << '}';
    }
    out << "],\"event_rows\":[";
    first = true;
    for (const auto &[entry, mass, gen, w0, w1, w2] : eventRows) {
      out << (first ? "" : ",") << '[' << entry << ',' << mass << ',' << gen << ',' << w0 << ',' << w1 << ',' << w2 << ']';
      first = false;
    }
    out << "],\"binning\":{\"bins\":" << nbins << ",\"low\":" << low << ",\"high\":" << high << '}'
        << ",\"setup_s\":" << setup << ",\"execute_s\":" << execute
        << ",\"cpu_s\":" << usage.ru_utime.tv_sec+usage.ru_stime.tv_sec+(usage.ru_utime.tv_usec+usage.ru_stime.tv_usec)/1e6
        << ",\"peak_rss_mib\":" << usage.ru_maxrss/1024.
        << ",\"root_version\":" << std::quoted(ROOT_RELEASE)
        << ",\"root_registry\":" << std::quoted(rdf::rootRegistryOptimizationStatus().implementation) << "}\n";
    if (!out) throw std::runtime_error("cannot write result");
  } catch (const std::exception &error) { std::cerr << error.what() << '\n'; return 1; }
}
