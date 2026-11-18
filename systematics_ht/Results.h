#ifndef AGC_SYSTEMATICS_HT_RESULTS_H
#define AGC_SYSTEMATICS_HT_RESULTS_H
#include "ContractIdentity.h"
#include <ROOT/RDataFrame.hxx>
#include <TH1D.h>
#include <chrono>
#include <cctype>
#include <fstream>
#include <iomanip>
#include <sstream>
#include <stdexcept>
#include <string>
#include <sys/resource.h>
#include <vector>

namespace agcht {
using Node = ROOT::RDF::RNode;
using Clock = std::chrono::steady_clock;
using Count = ROOT::RDF::RResultPtr<ULong64_t>;
using Sum = ROOT::RDF::RResultPtr<double>;
using Histogram = ROOT::RDF::RResultPtr<TH1D>;

struct Booked {
  Count input;
  Sum generatorWeight, generatorSign;
  std::vector<std::pair<std::string, Count>> counts;
  std::vector<std::pair<std::string, Histogram>> histograms;
};

inline std::string quote(const std::string& value) {
  std::ostringstream stream;
  stream << '"';
  for (unsigned char byte : value) {
    if (byte == '"' || byte == '\\') stream << '\\' << char(byte);
    else if (byte < 32) stream << "\\u00" << std::hex << std::setw(2) << std::setfill('0') << unsigned(byte) << std::dec;
    else stream << char(byte);
  }
  stream << '"';
  return stream.str();
}

inline void validateManifestToken(const std::string& value) {
  if (value.size() != 64 || value.find_first_not_of("0123456789abcdef") != std::string::npos)
    throw std::invalid_argument("AGC HT: manifest SHA256 must be64 lowercase hex characters");
}

inline std::vector<std::string> readFiles(const std::string& argument) {
  if (argument.empty() || argument[0] != '@')
    throw std::invalid_argument("AGC HT: explicit @newline-file-list required");
  std::ifstream stream(argument.substr(1));
  if (!stream) throw std::runtime_error("AGC HT: cannot open explicit file list");
  std::vector<std::string> files;
  for (std::string name; std::getline(stream, name);) {
    if (!name.empty() && name.back() == '\r') name.pop_back();
    if (name.empty() || name.find_first_of("\n\r,") != std::string::npos)
      throw std::invalid_argument("AGC HT: empty or unsupported input path");
    files.push_back(name);
  }
  if (files.empty()) throw std::invalid_argument("AGC HT: no input files");
  return files;
}

inline void book(Node node, const std::string& label, const std::string& ht,
                 const std::string& weight, Booked& result) {
  const auto key = "4j1b/" + label;
  if (label == "nominal" || label == "pt_scale_up") result.counts.emplace_back(key, node.Count());
  result.histograms.emplace_back(key, node.Histo1D<double, double>(
      {key.c_str(), "", 25, 50, 550}, ht, weight));
}

inline void force(Booked& result) {
  for (auto& item : result.histograms) item.second.GetValue();
  for (auto& item : result.counts) item.second.GetValue();
  result.input.GetValue();
  result.generatorWeight.GetValue();
  result.generatorSign.GetValue();
}

inline void write(const std::string& output, const std::string& backend,
                  const std::vector<std::string>& files, const std::string& manifest,
                  Booked& result, double setup, double execute, unsigned loops) {
  if (loops != 1) throw std::runtime_error("AGC HT: exactly one event loop required");
  if (result.histograms.size() != 10 || result.counts.size() != 2)
    throw std::runtime_error("AGC HT: incomplete booked output inventory");
  // Native workers require a fresh path; no silent replacement of evidence.
  { std::ifstream existing(output); if (existing.good()) throw std::runtime_error("AGC HT: output already exists"); }
  std::ofstream stream(output);
  if (!stream) throw std::runtime_error("AGC HT: cannot open output");
  stream << std::setprecision(17)
      << "{\"schema\":\"agc-4j1b-systematics-result-v1\",\"contract_sha256\":" << quote(contractSha256)
      << ",\"backend\":" << quote(backend) << ",\"input_manifest_sha256\":" << quote(manifest)
      << ",\"input_urls\":[";
  for (std::size_t i = 0; i < files.size(); ++i) stream << (i ? "," : "") << quote(files[i]);
  stream << "],\"counts\":{\"input\":" << result.input.GetValue();
  for (auto& item : result.counts) stream << ',' << quote(item.first) << ':' << item.second.GetValue();
  stream << "},\"histograms\":{";
  bool first = true;
  for (auto& item : result.histograms) {
    const auto& histogram = item.second.GetValue();
    stream << (first ? "" : ",") << quote(item.first) << ":{\"sumw\":[";
    first = false;
    for (int cell = 0; cell < 27; ++cell) stream << (cell ? "," : "") << histogram.GetBinContent(cell);
    stream << "],\"sumw2\":[";
    for (int cell = 0; cell < 27; ++cell) {
      const double variance = histogram.GetSumw2N() ? histogram.GetSumw2()->At(cell)
          : histogram.GetBinError(cell) * histogram.GetBinError(cell);
      stream << (cell ? "," : "") << variance;
    }
    stream << "]}";
  }
  rusage usage{};
  getrusage(RUSAGE_SELF, &usage);
  stream << "},\"bookkeeping\":{\"genweight_sum\":" << result.generatorWeight.GetValue()
      << ",\"genweight_sign_sum\":" << result.generatorSign.GetValue()
      << "},\"setup_s\":" << setup << ",\"execute_s\":" << execute
      << ",\"event_loops\":" << loops
      << ",\"cpu_s\":" << usage.ru_utime.tv_sec + usage.ru_stime.tv_sec + (usage.ru_utime.tv_usec + usage.ru_stime.tv_usec) / 1.e6
      << ",\"peak_rss_mib\":" << usage.ru_maxrss / 1024. << "}\n";
  if (!stream) throw std::runtime_error("AGC HT: writing result failed");
}
} // namespace agcht
#endif
