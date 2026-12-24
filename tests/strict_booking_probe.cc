#include <HistogramVariations.h>
#include <analyzer.h>
#include <iostream>
#include <stdexcept>
#include <string>

template <class Check>
void expectRejection(const std::string &expected, Check check) {
  try {
    check();
  } catch (const std::invalid_argument &error) {
    if (std::string(error.what()).find(expected) == std::string::npos) throw;
    std::cout << error.what() << '\n';
    return;
  }
  throw std::runtime_error("expected rejection containing " + expected);
}

int main(int argc, char **argv) {
  if (argc != 3) return 2;
  Analyzer a(argv[1]);
  auto &sys = a.getSystematicManager();
  if (!sys.strictDefinitions()) throw std::runtime_error("strict configuration required");
  const std::string mode = argv[2];
  a.DefineNominal("x", [] { return 1.0; });
  a.DefineNominal("weight", [] { return 1.0; });
  a.DefineNominal("x_first", [] { return 2.0; });
  a.DefineNominal("x_second", [] { return 3.0; });
  if (mode == "definition") {
    expectRejection("already exists", [&] { a.DefineNominal("x", [] { return 4.0; }); });
    sys.registerVariationColumn("x", "customUp", "x_missing");
    expectRejection("unavailable physical column 'x_missing'", [&] {
      a.Define("dependent", [](double x) { return x; }, {"x"});
    });
    return 0;
  }
  sys.registerVariationColumn("x", "customUp", "x_first");
  if (mode == "helper") {
    auto booked = rdf::BookHistogramVariations<double>(a, {"probe", "", 5, 0, 5}, "x", "weight");
    expectRejection("after booking histogram 'probe'", [&] {
      sys.registerVariationColumn("x", "customUp", "x_second");
    });
    expectRejection("cannot add variation 'lateUp'", [&] {
      sys.registerVariationColumn("x", "lateUp", "x_second");
    });
  } else if (mode == "raw") {
    auto node = a.getDataFrameProvider().getDataFrame();
    auto old = node.Histo1D<double>({"old", "", 5, 0, 5}, sys.getVariationColumnName("x", "customUp"));
    sys.registerVariationColumn("x", "customUp", "x_second");
    auto changed = node.Histo1D<double>({"new", "", 5, 0, 5}, sys.getVariationColumnName("x", "customUp"));
    if (old->GetMean() != 2.0 || changed->GetMean() != 3.0)
      throw std::runtime_error("raw-action binding did not follow the expected example");
    std::cout << "Raw action kept x_first at 2; the later action bound x_second at 3.\n";
  } else {
    return 2;
  }
}
