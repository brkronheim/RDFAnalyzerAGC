#ifndef RDF_BENCHMARK_AGC_WORKLOAD_H
#define RDF_BENCHMARK_AGC_WORKLOAD_H

// Task-2 histogram-processing subset of IRIS-HEP AGC v2.0.0 (ML disabled).
// Specification/provenance and exclusions: ../agc-reference.json and README.md.
#include <ROOT/RVec.hxx>
#include <array>
#include <cmath>
#include <stdexcept>
#include <vector>

namespace rdfbench {
using Floats = ROOT::VecOps::RVec<float>;
using Ints = ROOT::VecOps::RVec<int>;
using Bools = ROOT::VecOps::RVec<bool>;
struct AgcResult {
  int region = -1;
  double observable = 0;
  std::array<float, 4> jetPt{};
};
inline bool oneLepton(const Floats &electronPt, const Floats &electronEta,
                      const Ints &electronCutBased, const Floats &electronSip3d,
                      const Floats &muonPt, const Floats &muonEta,
                      const Bools &muonTightId, const Floats &muonSip3d,
                      const Floats &muonRelIso) {
  if (electronPt.size() != electronEta.size() || electronPt.size() != electronCutBased.size() ||
      electronPt.size() != electronSip3d.size() || muonPt.size() != muonEta.size() ||
      muonPt.size() != muonTightId.size() || muonPt.size() != muonSip3d.size() ||
      muonPt.size() != muonRelIso.size())
    throw std::runtime_error("AGC: lepton arrays do not align");
  int count = 0;
  // Use float32 cut boundaries, matching these NanoAOD columns in Awkward.
  for (std::size_t i = 0; i < electronPt.size(); ++i)
    count += electronPt[i] > 30.f && std::abs(electronEta[i]) < 2.1f &&
             electronCutBased[i] == 4 && electronSip3d[i] < 4.;
  for (std::size_t i = 0; i < muonPt.size(); ++i)
    count += muonPt[i] > 30.f && std::abs(muonEta[i]) < 2.1f &&
             muonTightId[i] && muonSip3d[i] < 4.f && muonRelIso[i] < .15f;
  return count == 1;
}
inline Floats scaleJets(const Floats &pt) { return pt * 1.03f; }
inline AgcResult summarize(const Floats &pt, const Floats &eta,
                           const Floats &phi, const Floats &mass,
                           const Floats &btag, const Ints &jetId) {
  if (pt.size() != eta.size() || pt.size() != phi.size() ||
      pt.size() != mass.size() || pt.size() != btag.size() || pt.size() != jetId.size())
    throw std::runtime_error("AGC: jet arrays do not align");
  std::vector<std::size_t> selected;
  int tags = 0;
  double ht = 0;
  for (std::size_t i = 0; i < pt.size(); ++i) {
    // Coffea Jet.isTightLeptonVeto tests bit 2, rather than equality to 6.
    if (!(pt[i] > 30.f) || !(std::abs(eta[i]) < 2.4f) || !(jetId[i] & 4)) continue;
    selected.push_back(i);
    tags += btag[i] > 0.5f;
    ht += double(pt[i]);
  }
  AgcResult result;
  if (selected.size() < 4 || tags == 0) return result;
  result.region = tags == 1 ? 0 : 1;
  for (int i = 0; i < 4; ++i) result.jetPt[i] = pt[selected[i]];
  if (tags == 1) {
    result.observable = ht;
    return result;
  }
  // Construct each Cartesian four-vector once, rather than reevaluating
  // trigonometry/energy for every occurrence in the O(n^3) candidate loop.
  std::vector<std::array<double, 4>> vectors(selected.size());
  for (std::size_t a = 0; a < selected.size(); ++a) {
    const auto i = selected[a];
    const double p = double(pt[i]) * std::cosh(double(eta[i]));
    vectors[a] = {double(pt[i]) * std::cos(double(phi[i])),
                  double(pt[i]) * std::sin(double(phi[i])),
                  double(pt[i]) * std::sinh(double(eta[i])),
                  std::sqrt(p * p + double(mass[i]) * double(mass[i]))};
  }
  double bestPt2 = -1;
  for (std::size_t a = 0; a < selected.size(); ++a)
    for (std::size_t b = a + 1; b < selected.size(); ++b)
      for (std::size_t c = b + 1; c < selected.size(); ++c) {
        const auto i = selected[a], j = selected[b], k = selected[c];
        if (std::isnan(btag[i]) || std::isnan(btag[j]) || std::isnan(btag[k]) ||
            !(btag[i] > .5f || btag[j] > .5f || btag[k] > .5f)) continue;
        const double x = vectors[a][0] + vectors[b][0] + vectors[c][0];
        const double y = vectors[a][1] + vectors[b][1] + vectors[c][1];
        const double pt2 = x * x + y * y;
        if (pt2 > bestPt2) {
          bestPt2 = pt2;
          const double z = vectors[a][2] + vectors[b][2] + vectors[c][2];
          const double energy = vectors[a][3] + vectors[b][3] + vectors[c][3];
          const double m2 = energy * energy - (pt2 + z * z);
          result.observable = m2 >= 0 ? std::sqrt(m2) : -std::sqrt(-m2);
        }
      }
  return result;
}
inline double btagWeight(const AgcResult &r, int index, int direction) {
  return 1. + double(direction) * .075 * double(r.jetPt[index]) / 50.;
}
} // namespace rdfbench
#endif
