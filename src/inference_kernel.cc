// Diagnostic: the production FastForest objects on preloaded row-major inputs.
// No ROOT graph, feature construction, input/output or model loading in timers.
#include <fastforest.h>
#include <chrono>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

std::vector<float> read(const std::filesystem::path &path) {
  const auto bytes = std::filesystem::file_size(path);
  if (bytes % sizeof(float)) throw std::runtime_error("unaligned input");
  std::vector<float> result(bytes / sizeof(float));
  std::ifstream input(path, std::ios::binary);
  input.read(reinterpret_cast<char *>(result.data()), bytes);
  if (!input) throw std::runtime_error("cannot read input");
  return result;
}

int main(int argc, char **argv) {
  try {
    if (argc != 4) throw std::runtime_error("usage: inference-kernel dataset output repeats");
    const std::filesystem::path dataset(argv[1]), output(argv[2]);
    const int repeats = std::stoi(argv[3]);
    if (repeats < 1) throw std::runtime_error("positive repeats required");
    std::vector<fastforest::FastForest> models;
    std::vector<std::vector<float>> features, scores;
    for (const auto &fold : {"even", "odd"}) {
      std::vector<std::string> names;
      for (int i = 0; i < 20; ++i) names.push_back("f"+std::to_string(i));
      models.push_back(fastforest::load_txt((dataset / (std::string("model_")+fold+".txt")).string(), names));
      features.push_back(read(dataset / (std::string(fold)+".bin")));
      if (features.back().size()%20) throw std::runtime_error("expected twenty features");
      scores.emplace_back(features.back().size()/20);
    }
    std::vector<double> times;
    for (int pass = -1; pass < repeats; ++pass) {
      const auto start = std::chrono::steady_clock::now();
      for (size_t fold = 0; fold < models.size(); ++fold)
        for (size_t row = 0; row < scores[fold].size(); ++row)
          scores[fold][row] = 1. / (1. + std::exp(-models[fold](features[fold].data()+20*row)));
      const auto seconds = std::chrono::duration<double>(std::chrono::steady_clock::now()-start).count();
      if (pass >= 0) times.push_back(seconds); // one full untimed warmup
    }
    for (size_t fold = 0; fold < scores.size(); ++fold) {
      std::ofstream file(output.string()+"."+std::to_string(fold)+".bin", std::ios::binary);
      file.write(reinterpret_cast<const char *>(scores[fold].data()), scores[fold].size()*sizeof(float));
      if (!file) throw std::runtime_error("cannot write predictions");
    }
    std::ofstream json(output);
    json << std::setprecision(17) << "{\"backend\":\"fastforest\",\"rows\":"
         << scores[0].size()+scores[1].size() << ",\"evaluation_s\":[";
    for (size_t i = 0; i < times.size(); ++i) json << (i ? "," : "") << times[i];
    json << "]}\n";
    if (!json) throw std::runtime_error("cannot write metrics");
  } catch (const std::exception &error) { std::cerr << error.what() << '\n'; return 1; }
}
