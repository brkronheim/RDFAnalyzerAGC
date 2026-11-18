#include "Systematics.h"
#include <analyzer.h>
#include <BDTManager.h>
#include <CorrectionManager.h>
#include <TH1D.h>
#include <chrono>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <optional>
#include <sys/resource.h>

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
    const bool audit=settings.count("agcAuditCalls") && cfg.get("agcAuditCalls")=="true";
    const double normalization=systematic ? std::stod(cfg.get("agcNormalization")) : 1.;
    auto manager=BDTManager::create(a);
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
      auto corrections=CorrectionManager::create(a,"agc_corrections");
      for(size_t i=0;i<4;++i) {
        const auto pt="agc_weight_pt_"+std::to_string(i),name="agc_btag_"+std::to_string(i);
        a.DefineNominal(pt,[i](const agcml::Doubles& values){return values.at(i);},{"agc_weight_pts"});
        corrections->registerCorrection(name,cfg.get("agcCorrections"),"event_systematics",{pt});
        for(const auto direction:{"up","down"}) {
          const auto label="btag_var_"+std::to_string(i)+"_"+direction, factor="agc_factor_"+label,weight="agc_weight_"+label;
          corrections->applyCorrection(name,{"btag_var",direction},{pt},factor);
          a.DefineNominal(weight,[normalization](double f){return normalization*f;},{factor});
          sys.registerVariationColumn("agc_weight",label,weight);
          labels.push_back(label);
        }
      }
      if(settings.count("agcProcess") && cfg.get("agcProcess")=="wjets") {
        const std::string pt="agc_weight_pt_0",name="agc_wjets_scale";
        corrections->registerCorrection(name,cfg.get("agcCorrections"),"event_systematics",{pt});
        for(const auto direction:{"up","down"}) {
          const auto label=std::string("scale_var_")+direction,factor="agc_factor_"+label,weight="agc_weight_"+label;
          corrections->applyCorrection(name,{"scale_var",direction},{pt},factor);
          a.DefineNominal(weight,[normalization](double f){return normalization*f;},{factor});
          sys.registerVariationColumn("agc_weight",label,weight);labels.push_back(label);
        }
      }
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
    std::vector<std::pair<std::string,ROOT::RDF::RResultPtr<TH1D>>> histograms;
    if(settings.count("agcReconstruction") && cfg.get("agcReconstruction")=="true") {
      const std::vector<std::string> recoColumns{systematic ? "agc_pt":"Jet_pt","Jet_eta","Jet_phi","Jet_mass","Jet_btagCSVV2","Jet_jetId"};
      if(systematic)a.Define("agc_reconstruction",agcml::reconstruct<double>,recoColumns);
      else a.Define("agc_reconstruction",agcml::reconstruct<float>,recoColumns);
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
    if(systematic) {
      columns[0]="agc_pt";
      if(audit)a.Define("agc_features",agcml::features<double,true>,columns);
      else a.Define("agc_features",agcml::features<double>,columns);
    } else {
      if(audit)a.Define("agc_features",agcml::features<float,true>,columns);
      else a.Define("agc_features",agcml::features<float>,columns);
    }
    a.Filter("ml_region",[](const agcml::Floats& values){return !values.empty();},{"agc_features"});
    if(!settings.count("bdtFlatRowsInputColumn")) {
      a.Define("input_score_even",[](const agcml::Floats& values){return values;},{"agc_features"});
      a.Define("input_score_odd",[](const agcml::Floats& values){return values;},{"agc_features"});
    }
    a.DefineNominal("run_even_model",[](ULong64_t event){return bool(event%2);},{"event"});
    a.DefineNominal("run_odd_model",[](ULong64_t event){return !bool(event%2);},{"event"});
    manager->applyAllBDTs();
    a.Define("agc_scores",[](const agcml::Floats& even,const agcml::Floats& odd,ULong64_t event){return event%2 ? even:odd;},
             {"score_even","score_odd","event"});
    a.Define("agc_winner",agcml::winner,{"agc_features","agc_scores"});
    a.DefineNominal("source_entry",[](ULong64_t i){return i;},{"rdfentry_"});
    if(systematic) for(const auto& label:(mode=="weights" || mode=="nominal") ? std::vector<std::string>{"Nominal"}:std::vector<std::string>{"Nominal","pt_scale_up","pt_res_up"})
      a.DefineNominal("agc_pass_"+label,[](bool pass){return pass;},{sys.getSelectionMaskColumn(label)});
    auto node=a.getDataFrameProvider().getDataFrame();
    auto nominal=node;
    if(systematic) nominal=nominal.Filter([](bool pass){return pass;},{sys.getSelectionMaskColumn("Nominal")});
    auto selected=nominal.Count();
    auto rowNode=nominal.Define("agc_nrows",[](const agcml::Floats& values){return double(values.size());},{"agc_scores"});
    auto rows=rowNode.Sum<double>("agc_nrows");
    std::vector<std::pair<std::string,ROOT::RDF::RResultPtr<ULong64_t>>> selectionCounts;
    const auto definitions=cfg.parseMultiKeyConfig(cfg.get("agcMlHistConfig"),{"name","bins","low","high"});
    if(definitions.size()!=20) throw std::runtime_error("expected twenty ML histograms");
    for(const auto& label:labels) {
      auto slice=node;
      if(systematic) slice=slice.Filter([](bool pass){return pass;},{sys.getSelectionMaskColumn(label)});
      selectionCounts.emplace_back(label,slice.Count());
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
    const auto booked=Clock::now();
    a.run();
    for(auto& item:histograms) item.second.GetValue();
    const auto finished=Clock::now();
    std::ofstream out(argv[2]);out<<std::setprecision(17)<<"{\"backend\":\"core\",\"counts\":{\"input\":"<<input.GetValue()<<",\"selected\":"<<selected.GetValue()<<",\"permutation_rows\":"<<rows.GetValue();
    if(systematic) for(auto& item:selectionCounts)out<<",\"selected/"<<item.first<<"\":"<<item.second.GetValue();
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
    out<<"},\"bookkeeping\":{";
    if(genweights)out<<"\"genweight_sum\":"<<genweights->GetValue()<<",\"genweight_sign_sum\":"<<signs->GetValue();
    out<<"}";
    if(audit)out<<",\"dependency_audit\":{\"feature_calls\":"<<agcml::featureCalls.load()<<",\"one_lepton_events\":"<<oneLeptonCount.GetValue()
      <<",\"feature_definitions\":"<<(systematic && mode!="weights" && mode!="nominal" ? 3:1)<<"}";
    const auto seconds=[](auto x,auto y){return std::chrono::duration<double>(y-x).count();};
    out<<",\"setup_s\":"<<seconds(start,booked)<<",\"execute_s\":"<<seconds(booked,finished)
       <<",\"event_loops\":"<<node.GetNRuns()<<",\"cpu_s\":"<<u.ru_utime.tv_sec+u.ru_stime.tv_sec+(u.ru_utime.tv_usec+u.ru_stime.tv_usec)/1.e6
       <<",\"peak_rss_mib\":"<<u.ru_maxrss/1024.<<"}\n";
    if(!out)throw std::runtime_error("cannot write result");
  }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
