// AGC branch recipes: read every element and reduce identical payload moments.
#include <analyzer.h>
#include <ConfigurationManager.h>
#include <ROOT/RDataFrame.hxx>
#include <TFile.h>
#include <chrono>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <memory>
#include <sys/resource.h>

using Node = ROOT::RDF::RNode;
using Vec = ROOT::VecOps::RVec<double>;

template<class T> Vec moments(const ROOT::VecOps::RVec<T>& values) {
  double sum=0, squares=0, absolute=0;
  for (const auto value: values) {
    const double x=value;
    if (!std::isfinite(x)) throw std::runtime_error("nonfinite I/O payload");
    sum+=x; squares+=x*x; absolute+=std::abs(x);
  }
  return {static_cast<double>(values.size()), sum, squares, absolute};
}

int main(int argc, char** argv) {
  try {
    if (argc!=4) throw std::runtime_error("usage: rdf-agc-io core|bare config result.json");
    const auto started=std::chrono::steady_clock::now();
    ConfigurationManager config(argv[2]);
    std::unique_ptr<Analyzer> analyzer;
    std::unique_ptr<ROOT::RDataFrame> frame;
    const std::string backend=argv[1];
    if (backend=="core") analyzer=std::make_unique<Analyzer>(argv[2]);
    else if (backend=="bare") {
      const int threads=std::stoi(config.get("threads"));
      if (threads>1) ROOT::EnableImplicitMT(threads);
      frame=std::make_unique<ROOT::RDataFrame>("Events", config.getList("fileList"));
    } else throw std::runtime_error("unknown backend");
    Node node=analyzer ? analyzer->getDataFrameProvider().getDataFrame() : Node(*frame);
    auto count=node.Count();
    std::vector<ROOT::RDF::RResultPtr<double>> sums;
    const auto branches=config.getList("agcIoBranches");
    for (std::size_t b=0;b<branches.size();++b) {
      const auto& branch=branches[b];
      const auto column="__io_m"+std::to_string(b);
      const auto type=node.GetColumnType(branch);
      if ((type=="ROOT::VecOps::RVec<float>" || type=="ROOT::VecOps::RVec<Float_t>")) node=node.Define(column,moments<float>,{branch});
      else if ((type=="ROOT::VecOps::RVec<int>" || type=="ROOT::VecOps::RVec<Int_t>")) node=node.Define(column,moments<int>,{branch});
      else if ((type=="ROOT::VecOps::RVec<unsigned char>" || type=="ROOT::VecOps::RVec<UChar_t>")) node=node.Define(column,moments<unsigned char>,{branch});
      else if ((type=="ROOT::VecOps::RVec<unsigned short>" || type=="ROOT::VecOps::RVec<UShort_t>")) node=node.Define(column,moments<unsigned short>,{branch});
      else throw std::runtime_error("unsupported branch type "+branch+": "+type);
      for (int k=0;k<4;++k) {
        const auto name=column+"_"+std::to_string(k);
        node=node.Define(name,[k](const Vec& m){return m[k];},{column});
        sums.push_back(node.Sum<double>(name));
      }
    }
    if (analyzer) analyzer->getDataFrameProvider().setDataFrame(node);
    const auto booked=std::chrono::steady_clock::now();
    if (analyzer) analyzer->run();
    for (auto& sum:sums) sum.GetValue();
    const auto executed=std::chrono::steady_clock::now();
    std::ofstream out(argv[3]);
    out<<std::setprecision(17)<<"{\"counts\":{\"input\":"<<count.GetValue()<<"},\"moments\":{";
    for (std::size_t b=0;b<branches.size();++b) {
      out<<(b ? "," : "")<<'"'<<branches[b]<<"\":[";
      for (int k=0;k<4;++k) out<<(k ? "," : "")<<sums[b*4+k].GetValue();
      out<<']';
    }
    const auto seconds=[](auto a,auto b){return std::chrono::duration<double>(b-a).count();};
    rusage usage{};getrusage(RUSAGE_SELF,&usage);
    out<<"},\"setup_s\":"<<seconds(started,booked)<<",\"execute_s\":"<<seconds(booked,executed)
       <<",\"cpu_s\":"<<usage.ru_utime.tv_sec+usage.ru_stime.tv_sec+(usage.ru_utime.tv_usec+usage.ru_stime.tv_usec)/1.e6
       <<",\"peak_rss_mib\":"<<usage.ru_maxrss/1024.<<",\"event_loops\":"<<node.GetNRuns()
       <<",\"root_file_bytes_read\":"<<TFile::GetFileBytesRead()<<",\"root_file_read_calls\":"<<TFile::GetFileReadCalls()<<"}\n";
    if (!out) throw std::runtime_error("cannot write result");
  } catch (const std::exception& e) {std::cerr<<e.what()<<'\n';return 1;}
}
