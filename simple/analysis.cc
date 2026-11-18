// Minimal nominal AGC 4j1b HT analysis. No public framework API changes.
#include "../src/AgcWorkload.h"
#include <analyzer.h>
#include <TH1D.h>
#include <chrono>
#include <fstream>
#include <iomanip>
#include <iostream>

int main(int argc,char** argv) {
  try {
    if(argc!=3)throw std::runtime_error("usage: rdf-agc-simple config result.json");
    using Clock=std::chrono::steady_clock;
    auto start=Clock::now();Analyzer a(argv[1]);
    auto input=a.getDataFrameProvider().getDataFrame().Count();
    a.DefineNominal("simple_genweight",[](float value){return double(value);},{"genWeight"});
    a.DefineNominal("simple_sign",[](float value){return double((value>0)-(value<0));},{"genWeight"});
    auto all=a.getDataFrameProvider().getDataFrame();
    auto gen=all.Sum<double>("simple_genweight"),sign=all.Sum<double>("simple_sign");
    a.Filter("one_lepton",rdfbench::oneLepton,{"Electron_pt","Electron_eta","Electron_cutBased","Electron_sip3d",
      "Muon_pt","Muon_eta","Muon_tightId","Muon_sip3d","Muon_pfRelIso04_all"});
    a.Define("simple_summary",[](const rdfbench::Floats& pt,const rdfbench::Floats& eta,
                                const rdfbench::Floats& tags,const rdfbench::Ints& ids){
      int n=0,b=0;double ht=0.;
      for(size_t i=0;i<pt.size();++i)if(pt[i]>30.f && std::abs(eta[i])<2.4f && (ids[i]&4)){
        ++n;b+=tags[i]>.5f;ht+=double(pt[i]);
      }
      return std::array<double,2>{double(n>=4 && b==1),ht};
    },{"Jet_pt","Jet_eta","Jet_btagCSVV2","Jet_jetId"});
    a.Filter("4j1b",[](const std::array<double,2>& value){return bool(value[0]);},{"simple_summary"});
    a.Define("simple_ht",[](const std::array<double,2>& value){return value[1];},{"simple_summary"});
    auto node=a.getDataFrameProvider().getDataFrame();auto selected=node.Count();
    auto histogram=node.Histo1D<double>({"ht","",25,50,550},"simple_ht");
    auto ready=Clock::now();a.run();auto end=Clock::now();
    const auto& h=histogram.GetValue();
    std::ofstream out(argv[2]);out<<std::setprecision(17);
    out<<"{\"counts\":{\"input\":"<<input.GetValue()<<",\"selected\":"<<selected.GetValue()<<"},\"histograms\":{\"ht\":{\"sumw\":[";
    for(int i=0;i<=26;++i)out<<(i ? ",":"")<<h.GetBinContent(i);
    out<<"],\"sumw2\":[";for(int i=0;i<=26;++i){auto e=h.GetBinError(i);out<<(i ? ",":"")<<e*e;}
    out<<"]}},\"bookkeeping\":{\"genweight_sum\":"<<gen.GetValue()<<",\"genweight_sign_sum\":"<<sign.GetValue()<<"},"
       <<"\"setup_s\":"<<std::chrono::duration<double>(ready-start).count()<<",\"execute_s\":"<<std::chrono::duration<double>(end-ready).count()
       <<",\"event_loops\":"<<node.GetNRuns()<<"}";
    return 0;
  }catch(const std::exception& error){std::cerr<<error.what()<<'\n';return 1;}
}
