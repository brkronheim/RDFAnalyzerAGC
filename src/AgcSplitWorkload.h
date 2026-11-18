#ifndef RDF_AGC_SPLIT_WORKLOAD_H
#define RDF_AGC_SPLIT_WORKLOAD_H
#include "AgcWorkload.h"
#include <utility>

namespace rdfbench::split {
using Geometry = std::vector<std::array<double, 5>>;
template <size_t> using RegionArg = int;
template <size_t... I> auto anyTrijet(std::index_sequence<I...>) {
  return [](RegionArg<I>... region) { return ((region == 1) || ...); };
}

inline Ints quality(const Floats &eta, const Ints &id) {
  if (eta.size() != id.size()) throw std::runtime_error("AGC: quality arrays do not align");
  Ints indices;
  for (size_t i = 0; i < eta.size(); ++i)
    if (std::abs(eta[i]) < 2.4f && (id[i] & 4)) indices.push_back(i);
  return indices;
}
inline Ints selected(const Floats &pt, const Ints &quality) {
  Ints indices;
  for (const auto i : quality) if (pt.at(i) > 30.f) indices.push_back(i);
  return indices;
}
inline int region(const Ints &indices, const Floats &tags) {
  if (indices.size() < 4) return -1;
  int count = 0;
  for (auto i : indices) count += tags.at(i) > .5f;
  return count == 0 ? -1 : count == 1 ? 0 : 1;
}
inline double ht(const Floats &pt, const Ints &indices, int region) {
  double value = 0;
  if (region == 0) for (auto i : indices) value += double(pt.at(i));
  return value;
}
inline Floats firstFour(const Floats &pt, const Ints &indices, int region) {
  Floats result(4, 0.f);
  if (region >= 0) for (int i = 0; i < 4; ++i) result[i] = pt.at(indices.at(i));
  return result;
}
inline Geometry geometry(const Floats &eta, const Floats &phi, const Floats &mass, const Ints &quality) {
  if (eta.size() != phi.size() || eta.size() != mass.size()) throw std::runtime_error("AGC: geometry arrays do not align");
  Geometry result(eta.size());
  for (auto i : quality) result[i] = {std::cos(double(phi[i])), std::sin(double(phi[i])),
      std::sinh(double(eta[i])), std::cosh(double(eta[i])), double(mass[i])*double(mass[i])};
  return result;
}
inline Geometry guardedGeometry(const Floats &eta, const Floats &phi, const Floats &mass,
                                const Ints &quality, bool needed) {
  return needed ? geometry(eta, phi, mass, quality) : Geometry{};
}
inline double chooseTrijet(const std::vector<std::array<double, 4>> &vectors,
                          const Ints &indices, const Floats &tags) {
  double best = -1, result = 0;
  for (size_t a = 0; a < indices.size(); ++a)
    for (size_t b = a+1; b < indices.size(); ++b)
      for (size_t c = b+1; c < indices.size(); ++c) {
        const auto i = indices[a], j = indices[b], k = indices[c];
        if (std::isnan(tags[i]) || std::isnan(tags[j]) || std::isnan(tags[k]) ||
            !(tags[i] > .5f || tags[j] > .5f || tags[k] > .5f)) continue;
        const double x = vectors[a][0]+vectors[b][0]+vectors[c][0];
        const double y = vectors[a][1]+vectors[b][1]+vectors[c][1];
        const double pt2 = x*x+y*y;
        if (pt2 > best) {
          best = pt2;
          const double z = vectors[a][2]+vectors[b][2]+vectors[c][2];
          const double e = vectors[a][3]+vectors[b][3]+vectors[c][3];
          const double m2 = e*e-(pt2+z*z);
          result = m2 >= 0 ? std::sqrt(m2) : -std::sqrt(-m2);
        }
      }
  return result;
}
inline double trijet(const Floats &pt, const Floats &eta, const Floats &phi, const Floats &mass,
                     const Floats &tags, const Ints &indices, int region) {
  if (region != 1) return 0;
  std::vector<std::array<double, 4>> vectors(indices.size());
  for (size_t a = 0; a < indices.size(); ++a) {
    const auto i = indices[a];
    const double p = double(pt[i])*std::cosh(double(eta[i]));
    vectors[a] = {double(pt[i])*std::cos(double(phi[i])), double(pt[i])*std::sin(double(phi[i])),
                  double(pt[i])*std::sinh(double(eta[i])), std::sqrt(p*p+double(mass[i])*double(mass[i]))};
  }
  return chooseTrijet(vectors, indices, tags);
}
inline double trijetFactored(const Floats &pt, const Geometry &geometry, const Floats &tags,
                             const Ints &indices, int region) {
  if (region != 1) return 0;
  std::vector<std::array<double, 4>> vectors(indices.size());
  for (size_t a = 0; a < indices.size(); ++a) {
    const auto i = indices[a];
    const auto &g = geometry[i];
    const double p = double(pt[i])*g[3];
    vectors[a] = {double(pt[i])*g[0], double(pt[i])*g[1], double(pt[i])*g[2], std::sqrt(p*p+g[4])};
  }
  return chooseTrijet(vectors, indices, tags);
}
inline AgcResult assemble(int region, double ht, double trijet, const Floats &firstFour) {
  AgcResult result;
  result.region = region;
  if (region >= 0) {
    result.observable = region == 0 ? ht : trijet;
    for (int i = 0; i < 4; ++i) result.jetPt[i] = firstFour[i];
  }
  return result;
}
inline AgcResult fused(const Floats &pt, const Floats &eta, const Floats &phi, const Floats &mass,
                       const Floats &tags, const Ints &ids) {
  // Same subkernels in one Define: separates graph granularity from algorithm/
  // container changes in the split implementation.
  const auto q = quality(eta, ids), indices = selected(pt, q);
  const int r = region(indices, tags);
  return assemble(r, ht(pt, indices, r), trijet(pt, eta, phi, mass, tags, indices, r), firstFour(pt, indices, r));
}
}
#endif
