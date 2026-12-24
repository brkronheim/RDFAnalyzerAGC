// Same-kernel integrated control using ROOT RDataFrame directly.
#include "Systematics.h"
#include <ROOT/RDataFrame.hxx>
#include <TFile.h>
#include <correction.h>
#include <fastforest.h>
#include <chrono>
#include <cstdlib>
#include <optional>
#include <fstream>
#include <iomanip>
#include <iostream>

namespace {
using agcml::Doubles;
using agcml::Floats;
using Clock = std::chrono::steady_clock;
using Histograms = std::vector<std::pair<std::string, ROOT::RDF::RResultPtr<TH1D>>>;
using Weights = std::vector<std::pair<std::string, std::string>>;
using Counts = std::vector<std::pair<std::string, ROOT::RDF::RResultPtr<ULong64_t>>>;
using Models = std::array<fastforest::FastForest, 2>;

std::vector<std::string> inputFiles(const char *filename) {
  std::ifstream stream(filename);
  std::vector<std::string> files;
  for (std::string file; std::getline(stream, file);) {
    if (file.empty()) throw std::runtime_error("empty source path");
    files.push_back(file);
  }
  if (files.empty()) throw std::runtime_error("no inputs in file list");
  return files;
}

template <typename Value>
void book(ROOT::RDF::RNode node, Histograms &histograms, const ROOT::RDF::TH1DModel &model,
          const std::string &value, const Weights &weights) {
  for (const auto &[label, column] : weights) {
    const std::string key = label == "Nominal" ? model.fName.Data() : label + "/" + model.fName.Data();
    histograms.emplace_back(key, node.Histo1D<Value, double>(
        {key.c_str(), "", model.fNbinsX, model.fXLow, model.fXUp}, value, column));
  }
}

std::vector<ROOT::RDF::TH1DModel> histogramModels(const char *filename) {
  std::ifstream stream(filename);
  std::vector<ROOT::RDF::TH1DModel> histograms;
  std::string name;
  int bins;
  double low, high;
  while (stream >> name >> bins >> low >> high)
    histograms.emplace_back(name.c_str(), "", bins, low, high);
  if (histograms.size() != 20 || !stream.eof()) throw std::runtime_error("expected twenty BDT histograms");
  return histograms;
}

Weights weightVariations(ROOT::RDF::RNode &node, const correction::Correction::Ref &correction,
                         double normalization, bool wjets) {
  node = node.Define("weight_pts", agcml::selectedWeightPts, {"Jet_pt", "Jet_eta", "Jet_jetId"});
  Weights weights;
  const auto add = [&](const std::string &family, const std::string &label, std::size_t jet) {
    for (const std::string direction : {"up", "down"}) {
      const auto name = label + "_" + direction;
      const auto column = "weight_" + name;
      node = node.Define(column, [correction, family, direction, jet, normalization](const Doubles &pts) {
        return normalization * correction->evaluate({family, direction, pts.at(jet)});
      }, {"weight_pts"});
      weights.emplace_back(name, column);
    }
  };
  for (std::size_t i = 0; i < 4; ++i) add("btag_var", "btag_var_" + std::to_string(i), i);
  if (wjets) add("scale_var", "scale_var", 0);
  return weights;
}

Floats scores(const Models &models, const Floats &features, ULong64_t event) {
  const auto &model = models[event % 2 == 0 ? 1 : 0];
  Floats output(features.size() / 20);
  for (std::size_t row = 0; row < output.size(); ++row)
    output[row] = 1. / (1. + std::exp(-model(features.data() + row * 20)));
  return output;
}

const ROOT::RDF::ColumnNames_t leptonColumns{
    "Electron_pt", "Electron_eta", "Electron_cutBased", "Electron_sip3d", "Muon_pt", "Muon_eta",
    "Muon_tightId", "Muon_sip3d", "Muon_pfRelIso04_all", "pt_min", "lepton_eta_max",
    "sip_max", "muon_iso_max", "electron_id"};
const ROOT::RDF::ColumnNames_t featureColumns{
    "varied_pt", "Jet_eta", "Jet_phi", "Jet_mass", "Jet_btagCSVV2", "Jet_qgl", "Jet_jetId",
    "Electron_pt", "Electron_eta", "Electron_phi", "Electron_mass", "Electron_cutBased", "Electron_sip3d",
    "Muon_pt", "Muon_eta", "Muon_phi", "Muon_mass", "Muon_tightId", "Muon_sip3d", "Muon_pfRelIso04_all",
    "pt_min", "lepton_eta_max", "jet_eta_max", "sip_max", "muon_iso_max", "btag_min",
    "electron_id", "jet_id_mask", "min_jets", "min_tags", "max_jets"};

struct Selection {
  float pt, leptonEta, jetEta, sip, iso, btag;
  int electronId, jetId, minJets, minTags, maxJets;

  explicit Selection(const char *filename) {
    std::ifstream stream(filename);
    if (!(stream >> pt >> leptonEta >> jetEta >> sip >> iso >> btag
          >> electronId >> jetId >> minJets >> minTags >> maxJets))
      throw std::runtime_error("invalid selection inputs");
  }

  ROOT::RDF::RNode apply(ROOT::RDF::RNode node) const {
    const auto real = [&](const std::string &name, float value) { node = node.Define(name, [value] { return value; }); };
    const auto integral = [&](const std::string &name, int value) { node = node.Define(name, [value] { return value; }); };
    real("pt_min", pt);
    real("lepton_eta_max", leptonEta);
    real("jet_eta_max", jetEta);
    real("sip_max", sip);
    real("muon_iso_max", iso);
    real("btag_min", btag);
    integral("electron_id", electronId);
    integral("jet_id_mask", jetId);
    integral("min_jets", minJets);
    integral("min_tags", minTags);
    integral("max_jets", maxJets);
    return node.Filter(agcml::oneLepton, leptonColumns, "one_lepton");
  }
};

void writeHistograms(std::ostream &out, const Histograms &histograms) {
  bool first = true;
  for (const auto &[name, item] : histograms) {
    // ROOT exposes result materialization through a non-const handle.
    auto result = item;
    const auto &histogram = result.GetValue();
    out << (first ? "" : ",") << '"' << name << "\":{\"sumw\":[";
    first = false;
    for (int i = 0; i <= histogram.GetNbinsX() + 1; ++i)
      out << (i ? "," : "") << histogram.GetBinContent(i);
    out << "],\"sumw2\":[";
    for (int i = 0; i <= histogram.GetNbinsX() + 1; ++i) {
      const auto error = histogram.GetBinError(i);
      out << (i ? "," : "") << error * error;
    }
    out << "]}";
  }
}
}

int main(int argc, char **argv) {
  try {
    const auto start = Clock::now();
    if (argc != 10) throw std::runtime_error(
        "usage: rdf-agc-integrated-bare files selection histogram-models corrections model-dir process mode norm output");
    const std::string process = argv[6], mode = argv[7], modelDir = argv[5];
    const auto stageSetting=std::getenv("AGC_STAGE");
    const std::string stage=stageSetting ? stageSetting : "integrated";
    if (stage!="reco" && stage!="features" && stage!="score" && stage!="integrated")
      throw std::runtime_error("expected reco, features, score or integrated stage");
    const bool score=stage=="score" || stage=="integrated";
    const bool shape=mode=="all" || mode=="shapes";
    const bool weight=mode=="all" || mode=="weights";
    if (!shape && !weight && mode!="nominal") throw std::runtime_error("unsupported systematic mode");
    if(const auto requested=std::getenv("AGC_RDF_THREADS")) {
      const int threads=std::stoi(requested);
      if(threads<1) throw std::runtime_error("expected positive thread count");
      if(threads>1) ROOT::EnableImplicitMT(threads);
    }
    const auto normalization = std::stod(argv[8]);
    const auto selection = Selection(argv[2]);
    const auto histogramDefinitions = histogramModels(argv[3]);
    std::vector<std::string> names;
    for (std::size_t i = 0; i < histogramDefinitions.size(); ++i) names.push_back("f" + std::to_string(i));
    std::optional<Models> models;
    if(score) models.emplace(Models{fastforest::load_txt(modelDir + "/model_even.txt", names),
                                    fastforest::load_txt(modelDir + "/model_odd.txt", names)});
    ROOT::RDataFrame frame("Events", inputFiles(argv[1]));
    const auto initialized = Clock::now();
    auto inputCount = frame.Count();
    auto gen = frame.Define("weight_gen", [](float value) { return double(value); }, {"genWeight"})
                    .Define("weight_sign", [](float value) { return double((value > 0) - (value < 0)); }, {"genWeight"});
    auto genSum = gen.Sum<double>("weight_gen");
    auto signSum = gen.Sum<double>("weight_sign");
    auto lepton = selection.apply(frame).Define("weight_nominal", [normalization] { return normalization; });
    auto nominal = lepton.Define("varied_pt", agcml::nominalPt, {"Jet_pt"});
    Weights otherWeights;
    if (weight) {
      auto corrections=correction::CorrectionSet::from_file(argv[4]);
      otherWeights = weightVariations(nominal, corrections->at("event_systematics"), normalization, process == "wjets");
    }
    std::vector<std::pair<std::string, ROOT::RDF::RNode>> shapes{{"Nominal", nominal}};
    if (shape) {
      shapes.emplace_back("pt_scale_up", lepton.Define("varied_pt", agcml::scalePt, {"Jet_pt"}));
      shapes.emplace_back("pt_res_up", lepton.Define("varied_pt", agcml::resolutionPt,
                                                     {"Jet_pt", "event", "run", "luminosityBlock"}));
    }
    Histograms histograms;
    Counts selected;
    std::vector<std::pair<std::string, ROOT::RDF::RResultPtr<double>>> rows;
    for (auto &[label, node] : shapes) {
      Weights weights{{label, "weight_nominal"}};
      if (label == "Nominal") weights.insert(weights.end(), otherWeights.begin(), otherWeights.end());
      auto reconstruction = node.Define("reconstruction", agcml::reconstruct<double>,
          {"varied_pt", "Jet_eta", "Jet_phi", "Jet_mass", "Jet_btagCSVV2", "Jet_jetId"}).Define(
          "observable", [](const Doubles &values) { return values[1]; }, {"reconstruction"});
      for (int region = 0; region < 2; ++region) {
        auto passed = reconstruction.Filter([region](const Doubles &values) { return values[0] == region; }, {"reconstruction"});
        book<double>(passed, histograms, {region == 0 ? "reco/4j1b" : "reco/4j2b", "", 25, 50, 550}, "observable", weights);
      }
      if(stage=="reco") continue;
      auto inference = node.Define("features", agcml::features<double>, featureColumns)
          .Filter([](const Floats &features) { return !features.empty(); }, {"features"});
      if(score) {
        inference=inference.Define("scores", [&models](const Floats &features, ULong64_t event) {
            return scores(*models, features, event); }, {"features", "event"});
      }
      auto count = inference.Count();
      for (const auto &[name, column] : weights) selected.emplace_back(name, count);
      if(label=="Nominal" || stageSetting) rows.emplace_back(label,inference.Define("rows",
          [score](const Floats &values) { return double(values.size()/(score ? 1 : 20)); },
          {score ? "scores" : "features"}).Sum<double>("rows"));
      if(stage!="integrated") continue;
      inference=inference.Define("winner", agcml::winner, {"features", "scores"});
      for (std::size_t i = 0; i < histogramDefinitions.size(); ++i) {
        const auto column = "feature_" + std::to_string(i);
        auto value = inference.Define(column, [i](const Floats &winner) { return winner.at(i); }, {"winner"});
        book<float>(value, histograms, histogramDefinitions[i], column, weights);
      }
    }

    const auto ready = Clock::now();
    inputCount.GetValue();
    const auto executed=Clock::now();
    for (auto &[name, item] : histograms) item.GetValue();
    const auto finished = Clock::now();
    std::ofstream out(argv[9]);
    out << std::setprecision(17) << "{\"counts\":{\"input\":" << inputCount.GetValue()
        << ",\"selected\":" << (selected.empty() ? 0 : selected.front().second.GetValue())
        << ",\"permutation_rows\":" << (rows.empty() ? 0 : rows.front().second.GetValue());
    for(auto iter=rows.begin(); iter!=rows.end(); ++iter)
      if(iter!=rows.begin()) out<<",\"permutation_rows/"<<iter->first<<"\":"<<iter->second.GetValue();
    for (auto &[label, item] : selected) out << ",\"selected/" << label << "\":" << item.GetValue();
    out << "},\"histograms\":{";
    writeHistograms(out, histograms);
    out<<"},\"reconstruction_fills\":{";
    bool first=true;
    for(auto& item:histograms) if(item.first.find("reco/")!=std::string::npos) {
      out<<(first ? "" : ",")<<'"'<<item.first<<"\":"<<item.second.GetValue().GetEntries();
      first=false;
    }
    const auto seconds = [](auto a, auto b) { return std::chrono::duration<double>(b - a).count(); };
    out << "},\"bookkeeping\":{\"genweight_sum\":" << genSum.GetValue() << ",\"genweight_sign_sum\":" << signSum.GetValue()
        << "},\"initialization_s\":" << seconds(start, initialized) << ",\"booking_s\":" << seconds(initialized, ready)
        << ",\"setup_s\":" << seconds(start, ready) << ",\"execute_s\":" << seconds(ready, finished)
        << ",\"run_s\":" << seconds(ready, executed) << ",\"materialization_s\":" << seconds(executed, finished)
        << ",\"histogram_actions\":" << histograms.size() << ",\"event_loops\":" << frame.GetNRuns()
        << ",\"root_io\":{\"bytes_read\":" << TFile::GetFileBytesRead()
        << ",\"read_calls\":" << TFile::GetFileReadCalls() << "}}\n";
    if (!out || frame.GetNRuns() != 1) throw std::runtime_error("incomplete bare RDF execution");
  } catch (const std::exception &error) {
    std::cerr << error.what() << '\n';
    return 1;
  }
}
