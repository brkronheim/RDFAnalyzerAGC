// AGC v2 inference on canonical upstream permutation features.
#include <analyzer.h>
#include <BDTManager.h>
#include <RVersion.h>
#include <chrono>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <sys/resource.h>
#include "InferenceRoutes.h"

int main(int argc, char **argv) {
  try {
    if (argc != 3) throw std::runtime_error("usage: rdf-agc-inference config.txt result.json");
    using Clock = std::chrono::steady_clock;
    const auto start = Clock::now();
    Analyzer analysis(argv[1]);
    auto manager = BDTManager::create(analysis);
    const auto loaded = Clock::now();
    const auto &settings = analysis.getConfigurationProvider().getConfigMap();
    const auto option = [&](const char *key, const char *fallback) {
      const auto found = settings.find(key);
      return found == settings.end() ? std::string(fallback) : found->second;
    };
    const auto mode = option("agcInferenceMode", "plugin");
    const auto sink = option("agcInferenceSink", "snapshot");
    if (sink != "snapshot" && sink != "checksum") throw std::runtime_error("unknown agcInferenceSink");
    if (mode == "plugin" || mode == "combined" || mode == "plugin-prepacked") {
    analysis.DefineNominal("run_even_model", [](ULong64_t event) { return event % 2 == 1; }, {"event"});
    analysis.DefineNominal("run_odd_model", [](ULong64_t event) { return event % 2 == 0; }, {"event"});
    manager->applyAllBDTs();
    analysis.DefineNominal("score", [](float even, float odd) { return even >= 0 ? even : odd; },
                            {"score_even", "score_odd"});
    } else if (mode == "routed" || mode == "routed-vector" || mode == "routed-prepacked") {
      auto features = manager->getBDTFeatures("score_even");
      if (features != manager->getBDTFeatures("score_odd") || features.size() != 20)
        throw std::runtime_error("routed diagnostic expects identical twenty-feature folds");
      const auto even = manager->getBDT("score_even"), odd = manager->getBDT("score_odd");
      if (mode == "routed") {
        features.push_back("event");
        analysis.DefineNominal("score", agcinference::scalarRoute(even, odd, std::make_index_sequence<20>{}), features);
      } else {
        const auto input = mode == "routed-prepacked" ? "features" : "agc_input";
        if (mode != "routed-prepacked")
          analysis.getDataFrameProvider().DefineVector(input, features, "Float_t", analysis.getSystematicManager());
        analysis.DefineNominal("score", [even, odd](const ROOT::VecOps::RVec<float> &input, ULong64_t event) -> float {
          const auto &model = event % 2 ? even : odd;
          return 1. / (1. + std::exp(-(*model)(input.data())));
        }, {input, "event"});
      }
    } else throw std::runtime_error("unknown agcInferenceMode");
    auto df = analysis.getDataFrameProvider().getDataFrame();
    auto count = df.Count();
    ROOT::RDF::RResultPtr<double> sum, squares;
    if (sink == "checksum") {
      if (option("enableSkim", "false") != "false") throw std::runtime_error("checksum requires enableSkim=false");
      df = df.Define("agc_score_double", [](float score) { return double(score); }, {"score"})
             .Define("agc_score_square", [](float score) { return double(score)*double(score); }, {"score"});
      sum = df.Sum<double>("agc_score_double");
      squares = df.Sum<double>("agc_score_square");
    }
    const auto booked = Clock::now();
    analysis.run();
    if (sink == "checksum") { sum.GetValue(); squares.GetValue(); }
    const auto finished = Clock::now();
    rusage usage{}; getrusage(RUSAGE_SELF, &usage);
    const auto seconds = [](auto a, auto b) { return std::chrono::duration<double>(b-a).count(); };
    std::ofstream output(argv[2]);
    output << std::setprecision(17) << "{\"backend\":\"core\",\"mode\":\"" << mode << "\",\"sink\":\"" << sink << "\",\"rows\":" << count.GetValue()
           << ",\"setup_s\":" << seconds(start, booked)
           << ",\"model_load_s\":" << seconds(start, loaded)
           << ",\"execute_s\":" << seconds(booked, finished)
           << ",\"cpu_s\":" << usage.ru_utime.tv_sec + usage.ru_stime.tv_sec +
                 (usage.ru_utime.tv_usec + usage.ru_stime.tv_usec) / 1.e6
           << ",\"peak_rss_mib\":" << usage.ru_maxrss / 1024.
           << ",\"event_loops\":" << df.GetNRuns()
           << ",\"root_version\":\"" << ROOT_RELEASE << "\"";
    if (sink == "checksum") output << ",\"score_sum\":" << sum.GetValue() << ",\"score_square_sum\":" << squares.GetValue();
    output << "}\n";
    if (!output) throw std::runtime_error("cannot write result");
  } catch (const std::exception &error) { std::cerr << error.what() << '\n'; return 1; }
}
