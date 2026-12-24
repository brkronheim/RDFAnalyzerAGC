#include "Systematics.h"
#include <analyzer.h>
#if __has_include(<HistogramVariations.h>)
#include <HistogramVariations.h>
#define AGC_HAS_HISTOGRAM_VARIATIONS 1
#endif
#include <BDTManager.h>
#include <CorrectionManager.h>
#include <correction.h>
#include <TFile.h>
#include <TH1D.h>
#include <chrono>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <optional>
#include <set>
#include <sys/resource.h>

using Histograms = std::vector<std::pair<std::string, ROOT::RDF::RResultPtr<TH1D>>>;

#ifdef AGC_HAS_HISTOGRAM_VARIATIONS
template <typename Value>
void bookVariations(Analyzer &analysis, Histograms &histograms,
                    const ROOT::RDF::TH1DModel &model, const std::string &column,
                    const std::vector<std::string> &expected, const std::string &selection = {}) {
  const auto axis = analysis.getSystematicManager().getVariationLabels();
  if (std::set<std::string>(axis.begin(), axis.end()) !=
      std::set<std::string>(expected.begin(), expected.end()))
    throw std::runtime_error("native histogram axis differs from the AGC template contract");
  auto results = rdf::BookHistogramVariations<Value, double>(
      analysis, model, column, "agc_weight", selection);
  const std::string name = model.fName.Data();
  for (size_t index = 0; index < axis.size(); ++index) {
    // Keep the external template keys even though ROOT names append the label.
    const auto key = axis[index] == "Nominal" ? name : axis[index] + "/" + name;
    histograms.emplace_back(key, std::move(results[index]));
  }
}
#endif

int main(int argc,char** argv) {
  try {
    if(argc!=3) throw std::runtime_error("usage: rdf-agc-integrated config result.json");
    using Clock=std::chrono::steady_clock;
    const auto start=Clock::now();
    Analyzer a(argv[1]);
    const auto& cfg=a.getConfigurationProvider();
    const auto& settings=cfg.getConfigMap();
    const bool systematic=settings.count("agcMlSystematics") && cfg.get("agcMlSystematics")=="true";
    const auto mode=settings.count("agcMlSystematicMode") ? cfg.get("agcMlSystematicMode") : "all";
    if(mode!="all" && mode!="shapes" && mode!="weights" && mode!="nominal") throw std::runtime_error("agcMlSystematicMode must be all, shapes, weights or nominal");
    const bool helper=settings.count("agcNativeHistogramHelper") && cfg.get("agcNativeHistogramHelper")=="true";
#ifndef AGC_HAS_HISTOGRAM_VARIATIONS
    if(helper) throw std::runtime_error("native histogram helper is unavailable in this Core SDK");
#endif
    if(helper && !systematic) throw std::runtime_error("native histogram helper requires the normalized contract");
    const auto initialized=Clock::now();
    const bool audit=settings.count("agcAuditCalls") && cfg.get("agcAuditCalls")=="true";
    const double normalization=systematic ? std::stod(cfg.get("agcNormalization")) : 1.;
    const auto stage=settings.count("agcStage") ? cfg.get("agcStage") : "integrated";
    if(stage!="reco" && stage!="features" && stage!="score" && stage!="integrated")
      throw std::runtime_error("expected reco, features, score or integrated stage");
    const bool score=stage=="score" || stage=="integrated";
    const auto manager=score ? BDTManager::create(a) : nullptr;
    auto input=a.getDataFrameProvider().getDataFrame().Count();
    std::optional<ROOT::RDF::RResultPtr<double>> genweights,signs;
    if(settings.count("agcBookGenWeights") && cfg.get("agcBookGenWeights")=="true") {
      auto raw=a.getDataFrameProvider().getDataFrame()
        .Define("agc_book_genweight",[](float value){return double(value);},{"genWeight"})
        .Define("agc_book_sign",[](float value){return double((value>0)-(value<0));},{"genWeight"});
      genweights=raw.Sum<double>("agc_book_genweight");signs=raw.Sum<double>("agc_book_sign");
    }
    auto& sys=a.getSystematicManager();
    std::vector<std::string> labels{"Nominal"};
    if(systematic) {
      a.DefineNominal("agc_pt",agcml::nominalPt,{"Jet_pt"});
      a.DefineNominal("agc_weight",[normalization](){return normalization;});
      if(mode!="weights" && mode!="nominal") {
      a.DefineNominal("agc_pt_scale",agcml::scalePt,{"Jet_pt"});
      a.DefineNominal("agc_pt_resolution",agcml::resolutionPt,{"Jet_pt","event","run","luminosityBlock"});
      sys.registerVariationColumn("agc_pt","pt_scale_up","agc_pt_scale");
      sys.registerVariationColumn("agc_pt","pt_res_up","agc_pt_resolution");
      labels.insert(labels.end(),{"pt_scale_up","pt_res_up"});
      }
      if(mode!="shapes" && mode!="nominal") {
      a.DefineNominal("agc_weight_pts",agcml::selectedWeightPts,{"Jet_pt","Jet_eta","Jet_jetId"});
      const bool direct=settings.count("agcDirectCorrections") && cfg.get("agcDirectCorrections")=="true";
      const auto corrections=direct ? nullptr : CorrectionManager::create(a,"agc_corrections");
      const auto payload=direct ? correction::CorrectionSet::from_file(cfg.get("agcCorrections")) : nullptr;
      const auto bookWeight=[&](size_t jet,const std::string& family,const std::string& suffix) {
        const auto pt="agc_weight_pt_"+std::to_string(jet),name=family+"_"+std::to_string(jet);
        if(!direct) {
          if(family=="btag_var")
            a.DefineNominal(pt,[jet](const agcml::Doubles& values){return values.at(jet);},{"agc_weight_pts"});
          corrections->registerCorrection(name,cfg.get("agcCorrections"),"event_systematics",{pt});
        }
        for(const std::string direction:{"up","down"}) {
          const auto label=suffix+"_"+direction,factor="agc_factor_"+label,weight="agc_weight_"+label;
          if(direct) {
            const auto correction=payload->at("event_systematics");
            a.DefineNominal(weight,[correction,normalization,family,direction,jet](const agcml::Doubles& values) {
              return normalization*correction->evaluate({family,direction,values.at(jet)});
            },{"agc_weight_pts"});
          } else {
            corrections->applyCorrection(name,{family,direction},{pt},factor);
            a.DefineNominal(weight,[normalization](double f){return normalization*f;},{factor});
          }
          sys.registerVariationColumn("agc_weight",label,weight);
          labels.push_back(label);
        }
      };
      for(size_t i=0;i<4;++i) bookWeight(i,"btag_var","btag_var_"+std::to_string(i));
      if(settings.count("agcProcess") && cfg.get("agcProcess")=="wjets") bookWeight(0,"scale_var","scale_var");
      }
    }
    std::vector<std::string> columns{
      "Jet_pt","Jet_eta","Jet_phi","Jet_mass","Jet_btagCSVV2","Jet_qgl","Jet_jetId",
      "Electron_pt","Electron_eta","Electron_phi","Electron_mass","Electron_cutBased","Electron_sip3d",
      "Muon_pt","Muon_eta","Muon_phi","Muon_mass","Muon_tightId","Muon_sip3d","Muon_pfRelIso04_all",
      "agc_ml_pt_min","agc_ml_lepton_eta_max","agc_ml_jet_eta_max","agc_ml_sip_max","agc_ml_muon_iso_max","agc_ml_btag_min",
      "agc_ml_electron_id","agc_ml_jet_id_mask","agc_ml_min_jets","agc_ml_min_tags","agc_ml_max_jets"};
    a.Filter("one_lepton",agcml::oneLepton,
      {"Electron_pt","Electron_eta","Electron_cutBased","Electron_sip3d","Muon_pt","Muon_eta","Muon_tightId","Muon_sip3d","Muon_pfRelIso04_all",
       "agc_ml_pt_min","agc_ml_lepton_eta_max","agc_ml_sip_max","agc_ml_muon_iso_max","agc_ml_electron_id"});
    auto oneLeptonCount=a.getDataFrameProvider().getDataFrame().Count();
    Histograms histograms;
    if(settings.count("agcReconstruction") && cfg.get("agcReconstruction")=="true") {
      const std::vector<std::string> recoColumns{systematic ? "agc_pt":"Jet_pt","Jet_eta","Jet_phi","Jet_mass","Jet_btagCSVV2","Jet_jetId"};
      if(systematic)a.Define("agc_reconstruction",agcml::reconstruct<double>,recoColumns);
      else a.Define("agc_reconstruction",agcml::reconstruct<float>,recoColumns);
#ifdef AGC_HAS_HISTOGRAM_VARIATIONS
      if (helper) {
        a.Define("agc_reco_observable", [](const ROOT::VecOps::RVec<double> &values) { return values[1]; },
                 {"agc_reconstruction"});
        for (int region = 0; region < 2; ++region) {
          const std::string selection = "agc_reco_pass_" + std::to_string(region);
          a.Define(selection, [region](const ROOT::VecOps::RVec<double> &values) { return values[0] == region; },
                   {"agc_reconstruction"});
          const auto name = region == 0 ? "reco/4j1b" : "reco/4j2b";
          bookVariations<double>(a, histograms, {name, "", 25, 50, 550},
                                 "agc_reco_observable", labels, selection);
        }
      } else
#endif
      {
      const auto reco=a.getDataFrameProvider().getDataFrame();
      for(const auto& label:labels)for(int region=0;region<2;++region) {
        const auto result=sys.getVariationColumnName("agc_reconstruction",label);
        auto slice=reco;
        if(systematic)slice=slice.Filter([](bool pass){return pass;},{sys.getSelectionMaskColumn(label)});
        slice=slice.Filter([region](const ROOT::VecOps::RVec<double>& values){return values[0]==region;},{result})
          .Define("agc_reco_observable",[](const ROOT::VecOps::RVec<double>& values){return values[1];},{result});
        const std::string name=region==0 ? "reco/4j1b":"reco/4j2b",key=label=="Nominal" ? name:label+"/"+name;
        const ROOT::RDF::TH1DModel model{key.c_str(),"",25,50,550};
        if(systematic)histograms.emplace_back(key,slice.Histo1D<double,double>(model,"agc_reco_observable",sys.getVariationColumnName("agc_weight",label)));
        else histograms.emplace_back(key,slice.Histo1D<double>(model,"agc_reco_observable"));
      }
      }
    }
    std::optional<ROOT::RDF::RResultPtr<ULong64_t>> selected;
    std::optional<ROOT::RDF::RResultPtr<double>> rows;
    std::vector<std::pair<std::string,ROOT::RDF::RResultPtr<double>>> shapeRows;
    std::vector<std::pair<std::string,ROOT::RDF::RResultPtr<ULong64_t>>> selectionCounts;
    if(stage!="reco") {
    if(systematic) {
      columns[0]="agc_pt";
      if(audit)a.Define("agc_features",agcml::features<double,true>,columns);
      else a.Define("agc_features",agcml::features<double>,columns);
    } else {
      if(audit)a.Define("agc_features",agcml::features<float,true>,columns);
      else a.Define("agc_features",agcml::features<float>,columns);
    }
    a.Filter("ml_region",[](const agcml::Floats& values){return !values.empty();},{"agc_features"});
    if(score) {
    if(!settings.count("bdtFlatRowsInputColumn")) {
      a.Define("input_score_even",[](const agcml::Floats& values){return values;},{"agc_features"});
      a.Define("input_score_odd",[](const agcml::Floats& values){return values;},{"agc_features"});
    }
    a.DefineNominal("run_even_model",[](ULong64_t event){return bool(event%2);},{"event"});
    a.DefineNominal("run_odd_model",[](ULong64_t event){return !bool(event%2);},{"event"});
    const auto flag = [&](const char *key) {
      const auto it = settings.find(key);
      return it != settings.end() && it->second == "true";
    };
    if (flag("agcRawRanking")) {
      manager->applyBDTWithMargin("score_even", "margin_even");
      manager->applyBDTWithMargin("score_odd", "margin_odd");
    } else if (flag("agcFoldScores")) {
      manager->applyFoldedBDT("agc_scores", "agc_features", "score_even", "score_odd");
    } else {
      manager->applyAllBDTs();
    }
    const auto selectFold = [](const agcml::Floats& even, const agcml::Floats& odd, ULong64_t event) {
      return event%2 ? even : odd;
    };
    if (!flag("agcFoldScores") || flag("agcRawRanking"))
      a.Define("agc_scores", selectFold, {"score_even", "score_odd", "event"});
    if (flag("agcRawRanking")) {
      a.Define("agc_margins", selectFold, {"margin_even", "margin_odd", "event"});
      a.Define("agc_winner", agcml::winner, {"agc_features", "agc_margins"});
    } else {
      a.Define("agc_winner", agcml::winner, {"agc_features", "agc_scores"});
    }
    }
    a.DefineNominal("source_entry",[](ULong64_t i){return i;},{"rdfentry_"});
    if(systematic) for(const auto& label:(mode=="weights" || mode=="nominal") ? std::vector<std::string>{"Nominal"}:std::vector<std::string>{"Nominal","pt_scale_up","pt_res_up"})
      a.DefineNominal("agc_pass_"+label,[](bool pass){return pass;},{sys.getSelectionMaskColumn(label)});
    auto node=a.getDataFrameProvider().getDataFrame();
    auto nominal=node;
    if(systematic) nominal=nominal.Filter([](bool pass){return pass;},{sys.getSelectionMaskColumn("Nominal")});
    selected=nominal.Count();
    const std::string rowsColumn=score ? "agc_scores" : "agc_features";
    const auto countRows=[score](const agcml::Floats& values){return double(values.size()/(score ? 1 : 20));};
    rows=nominal.Define("agc_nrows",countRows,{rowsColumn}).Sum<double>("agc_nrows");
    if(stage!="integrated" || settings.count("agcStage")) {
      for(const auto& label:labels) {
        if(label!="pt_scale_up" && label!="pt_res_up") continue;
        auto varied=node.Filter([](bool pass){return pass;},{sys.getSelectionMaskColumn(label)});
        shapeRows.emplace_back(label,varied.Define("agc_nrows",countRows,
          {sys.getVariationColumnName(rowsColumn,label)}).Sum<double>("agc_nrows"));
      }
    }
    if(stage!="integrated") {
      for(const auto& label:labels) {
        auto slice=systematic ? node.Filter([](bool pass){return pass;},{sys.getSelectionMaskColumn(label)}) : node;
        selectionCounts.emplace_back(label,slice.Count());
      }
    } else {
    const auto definitions=cfg.parseMultiKeyConfig(cfg.get("agcMlHistConfig"),{"name","bins","low","high"});
    if(definitions.size()!=20) throw std::runtime_error("expected twenty ML histograms");
    for(const auto& label:labels) {
      auto slice=node;
      if(systematic) slice=slice.Filter([](bool pass){return pass;},{sys.getSelectionMaskColumn(label)});
      selectionCounts.emplace_back(label,slice.Count());
      if(helper) continue;
      const auto winner=sys.getVariationColumnName("agc_winner",label);
      const auto weight=systematic ? sys.getVariationColumnName("agc_weight",label) : "";
      for(size_t i=0;i<definitions.size();++i) {
      const auto& d=definitions[i];const auto name=d.at("name"),column="agc_feature_"+std::to_string(i);
      const auto key=label=="Nominal" ? name : label+"/"+name;
      auto value=slice.Define(column,[i](const agcml::Floats& values){return values.at(i);},{winner});
      const ROOT::RDF::TH1DModel model{key.c_str(),"",std::stoi(d.at("bins")),std::stod(d.at("low")),std::stod(d.at("high"))};
      if(systematic) histograms.emplace_back(key,value.Histo1D<float,double>(model,column,weight));
      else histograms.emplace_back(key,value.Histo1D<float>(model,column));
      }
    }
#ifdef AGC_HAS_HISTOGRAM_VARIATIONS
    if (helper) {
      const auto setting = settings.find("agcHistogramBank");
      const bool grouped = setting != settings.end() && setting->second == "true";
      std::vector<rdf::HistogramVariationRequest> requests;
      for (size_t i = 0; i < definitions.size(); ++i) {
        const auto &d = definitions[i];
        const auto &name = d.at("name");
        const auto column = "agc_feature_" + std::to_string(i);
        a.Define(column, [i](const agcml::Floats &values) { return values.at(i); }, {"agc_winner"});
        const ROOT::RDF::TH1DModel model{name.c_str(), "", std::stoi(d.at("bins")),
                                          std::stod(d.at("low")), std::stod(d.at("high"))};
        if (grouped) requests.push_back({model, column, "agc_weight", {}});
        else bookVariations<float>(a, histograms, model, column, labels);
      }
      if (grouped) {
        auto bank = rdf::BookHistogramVariationBank<float, double>(a, requests);
        if (std::set<std::string>(bank.labels.begin(), bank.labels.end()) !=
            std::set<std::string>(labels.begin(), labels.end()))
          throw std::runtime_error("native histogram bank axis differs from the AGC template contract");
        for (size_t i = 0; i < requests.size(); ++i) {
          const std::string name = requests[i].model.fName.Data();
          for (size_t slot = 0; slot < bank.labels.size(); ++slot) {
            const auto &label = bank.labels[slot];
            histograms.emplace_back(label == "Nominal" ? name : label + "/" + name,
                                    std::move(bank.histograms[i][slot]));
          }
        }
      }
    }
#endif
    }
    }
    auto finalNode=a.getDataFrameProvider().getDataFrame();
    const auto definedColumns = a.getDataFrameProvider().getDataFrame().GetDefinedColumnNames().size();
    const auto booked=Clock::now();
    a.run();
    const auto executed=Clock::now();
    for(auto& item:histograms) item.second.GetValue();
    const auto finished=Clock::now();
    std::ofstream out(argv[2]);out<<std::setprecision(17)<<"{\"backend\":\"core\",\"counts\":{\"input\":"<<input.GetValue()<<",\"selected\":"<<(selected ? selected->GetValue() : 0)<<",\"permutation_rows\":"<<(rows ? rows->GetValue() : 0);
    if(systematic) for(auto& item:selectionCounts)out<<",\"selected/"<<item.first<<"\":"<<item.second.GetValue();
    for(auto& item:shapeRows) out<<",\"permutation_rows/"<<item.first<<"\":"<<item.second.GetValue();
    out<<"},\"histograms\":{";
    bool first=true;
    for(auto& item:histograms) {
      const auto& h=item.second.GetValue();out<<(first ? "" : ",")<<'"'<<item.first<<"\":{\"sumw\":[";first=false;
      for(int b=0;b<=h.GetNbinsX()+1;++b) out<<(b ? "," : "")<<h.GetBinContent(b);
      out<<"],\"sumw2\":[";
      for(int b=0;b<=h.GetNbinsX()+1;++b) {const double e=h.GetBinError(b);out<<(b ? "," : "")<<e*e;}
      out<<"]}";
    }
    rusage u{};getrusage(RUSAGE_SELF,&u);
    out<<"},\"reconstruction_fills\":{";
    first=true;
    for(auto& item:histograms) if(item.first.find("reco/")!=std::string::npos) {
      out<<(first ? "" : ",")<<'"'<<item.first<<"\":"<<item.second.GetValue().GetEntries();
      first=false;
    }
    out<<"},\"bookkeeping\":{";
    if(genweights)out<<"\"genweight_sum\":"<<genweights->GetValue()<<",\"genweight_sign_sum\":"<<signs->GetValue();
    out<<"}";
    if(audit)out<<",\"dependency_audit\":{\"feature_calls\":"<<agcml::featureCalls.load()<<",\"one_lepton_events\":"<<oneLeptonCount.GetValue()
      <<",\"feature_definitions\":"<<(systematic && mode!="weights" && mode!="nominal" ? 3:1)<<"}";
    const auto seconds=[](auto x,auto y){return std::chrono::duration<double>(y-x).count();};
    out<<",\"histogram_actions\":"<<histograms.size()
       <<",\"defined_columns_on_analysis_node\":"<<definedColumns
       <<",\"native_histogram_booking\":\"" << (helper ? "helper" : "manual") << "\""
       <<",\"initialization_s\":"<<seconds(start,initialized)<<",\"booking_s\":"<<seconds(initialized,booked)
       <<",\"setup_s\":"<<seconds(start,booked)<<",\"execute_s\":"<<seconds(booked,finished)
       <<",\"run_s\":"<<seconds(booked,executed)<<",\"materialization_s\":"<<seconds(executed,finished)
       <<",\"event_loops\":"<<finalNode.GetNRuns()<<",\"cpu_s\":"<<u.ru_utime.tv_sec+u.ru_stime.tv_sec+(u.ru_utime.tv_usec+u.ru_stime.tv_usec)/1.e6
       <<",\"root_io\":{\"bytes_read\":"<<TFile::GetFileBytesRead()
       <<",\"read_calls\":"<<TFile::GetFileReadCalls()<<"}"
       <<",\"peak_rss_mib\":"<<u.ru_maxrss/1024.<<"}\n";
    if(!out)throw std::runtime_error("cannot write result");
  }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
