// Synthetic NDHistogramManager occupancy and variation fan-out diagnostic.
#include <analyzer.h>
#include <NDHistogramManager.h>
#include <THnSparse.h>
#include <chrono>
#include <fstream>
#include <iomanip>
#include <iostream>
#if __has_include(<valgrind/callgrind.h>)
#include <valgrind/callgrind.h>
#endif

int main(int argc,char** argv) {
  try {
    if(argc!=3)throw std::runtime_error("usage: rdf-agc-hist-stress config result.json");
    using Clock=std::chrono::steady_clock;auto start=Clock::now();Analyzer a(argv[1]);
    const auto& cfg=a.getConfigurationProvider();
    const int bins=std::stoi(cfg.get("stressBins")),regions=std::stoi(cfg.get("stressRegions")),categories=std::stoi(cfg.get("stressCategories"));
    const int weights=std::stoi(cfg.get("stressWeights")),shapes=std::stoi(cfg.get("stressShapes"));
    const ULong64_t active=std::stoull(cfg.get("stressActiveCells"));
    if(bins<1 || regions<1 || categories<1 || active<1 || active>ULong64_t(bins)*regions*categories || weights<0 || shapes<0)
      throw std::runtime_error("invalid stress dimensions");
    std::string entryColumn="entry";
    if(cfg.getConfigMap().count("stressCallgrind") && cfg.get("stressCallgrind")=="true"){
#if __has_include(<valgrind/callgrind.h>)
      a.DefineNominal("stress_profile_entry",[](ULong64_t entry){
        if(entry==1000){CALLGRIND_START_INSTRUMENTATION;CALLGRIND_ZERO_STATS;}
        if(entry==2000){CALLGRIND_DUMP_STATS;CALLGRIND_STOP_INSTRUMENTATION;}
        return entry;
      },{"entry"});
      entryColumn="stress_profile_entry";
#else
      throw std::runtime_error("Callgrind headers unavailable in this build");
#endif
    }
    a.DefineNominal("stress_coordinate",[active](ULong64_t entry){return entry%active;},{entryColumn});
    a.Define("stress_obs",[bins](ULong64_t cell,ULong64_t entry){
      return entry%97==0 ? -1.f : (entry%101==0 ? float(bins+1):float(cell%bins)+.5f);
    },{"stress_coordinate",entryColumn});
    a.DefineNominal("stress_region",[bins,regions](ULong64_t cell){return float((cell/bins)%regions)+.5f;},{"stress_coordinate"});
    a.DefineNominal("stress_category",[bins,regions,categories](ULong64_t cell){return float((cell/(ULong64_t(bins)*regions))%categories)+.5f;},{"stress_coordinate"});
    a.DefineNominal("stress_channel",[](){return .5f;});
    a.DefineNominal("stress_weight",[](ULong64_t entry){return entry%3==0 ? -1.f:1.f;},{entryColumn});
    auto& sys=a.getSystematicManager();
    for(int i=0;i<weights;++i){
      const std::string name="weight"+std::to_string(i),up="stress_"+name+"Up",down="stress_"+name+"Down";
      const float delta=float(i+1)/16.f;
      a.DefineNominal(up,[delta](float value){return value*(1.f+delta);},{"stress_weight"});
      a.DefineNominal(down,[delta](float value){return value*(1.f-delta);},{"stress_weight"});
      sys.registerVariationColumns("stress_weight",name,up,down);
    }
    for(int i=0;i<shapes;++i){
      const auto name="shape"+std::to_string(i),column="stress_"+name;
      a.DefineNominal(column,[i](float value){return value+float(i+1);},{"stress_obs"});
      sys.registerVariationColumn("stress_obs",name,column);
    }
    auto manager=NDHistogramManager::create(a);manager->setupFromConfigFile();
    std::vector<histInfo> infos{histInfo("occupancy","stress_obs","","stress_weight",bins,0,bins)};
    std::vector<selectionInfo> selections{selectionInfo("stress_channel",1,0,1),selectionInfo("stress_region",regions,0,regions),selectionInfo("stress_category",categories,0,categories)};
    std::vector<std::vector<std::string>> labels{{"channel"},{"region"},{"category"}};
    manager->bookND(infos,selections,"",labels);
    auto node=a.getDataFrameProvider().getDataFrame();auto entries=node.Count();auto ready=Clock::now();
    a.run();auto executed=Clock::now();const auto& histogram=manager->GetHistos().front().GetValue();
    std::ofstream out(argv[2]);out<<std::setprecision(17)<<"{\"input\":"<<entries.GetValue()<<",\"cells\":{";
    bool first=true;int coordinates[5];
    for(Long64_t bin=0;bin<histogram.GetNbins();++bin){
      const auto value=histogram.GetBinContent(bin,coordinates),variance=histogram.GetBinError2(bin);
      if(value==0. && variance==0.)continue;
      const int systematic=coordinates[3]-1;
      if(systematic<0 || systematic>=int(labels.back().size()))throw std::runtime_error("unexpected systematic flow");
      out<<(first ? "":",")<<'"'<<labels.back()[systematic]<<'/'<<coordinates[1]-1<<'/'<<coordinates[2]-1<<'/'<<coordinates[4]<<"\":["<<value<<','<<variance<<']';first=false;
    }
    out<<"},\"setup_s\":"<<std::chrono::duration<double>(ready-start).count()<<",\"execute_s\":"<<std::chrono::duration<double>(executed-ready).count()
       <<",\"json_serialization_s\":"<<std::chrono::duration<double>(Clock::now()-executed).count()
       <<",\"event_loops\":"<<node.GetNRuns()<<",\"systematic_slices\":"<<labels.back().size()<<"}";
    return 0;
  }catch(const std::exception& error){std::cerr<<error.what()<<'\n';return 1;}
}
