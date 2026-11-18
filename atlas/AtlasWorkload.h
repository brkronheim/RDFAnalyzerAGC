#ifndef RDF_AGC_ATLAS_WORKLOAD_H
#define RDF_AGC_ATLAS_WORKLOAD_H
#include <ROOT/RVec.hxx>
#include <cmath>
#include <stdexcept>

namespace atlas {
using Floats = ROOT::VecOps::RVec<float>;
using Ints = ROOT::VecOps::RVec<int>;
using UInts = ROOT::VecOps::RVec<unsigned int>;
inline bool select(const Ints &charge, const UInts &type, int n, int q, int e, int mixed, int mu) {
  if (charge.size() != static_cast<size_t>(n) || type.size() != static_cast<size_t>(n)) return false;
  int totalQ = 0, totalType = 0;
  for (int i = 0; i < n; ++i) { totalQ += charge[i]; totalType += type[i]; }
  return totalQ == q && (totalType == e || totalType == mixed || totalType == mu);
}
inline double mass(const Floats &pt, const Floats &eta, const Floats &phi, const Floats &energy,
                  int unit, int n) {
  if (pt.size() != static_cast<size_t>(n) || eta.size() != pt.size() ||
      phi.size() != pt.size() || energy.size() != pt.size())
    throw std::runtime_error("ATLAS lepton arrays do not align");
  double x = double(pt[0])*std::cos(double(phi[0])), y = double(pt[0])*std::sin(double(phi[0]));
  double z = double(pt[0])*std::sinh(double(eta[0])), totalE = energy[0];
  for (int i = 1; i < n; ++i) {
    x += double(pt[i])*std::cos(double(phi[i])); y += double(pt[i])*std::sin(double(phi[i]));
    z += double(pt[i])*std::sinh(double(eta[i])); totalE += energy[i];
  }
  const double p2 = (x*x + y*y) + z*z;
  const double m2 = totalE*totalE - p2;
  return std::copysign(std::sqrt(std::abs(m2)), m2) / double(unit);
}
inline Floats weights(float mc, float e, float mu, float trigger, float pileup,
                      double norm, int up, int down, int den) {
  const float sf = ((e*mu)*trigger)*pileup;
  const float base = float(norm)*mc;
  return {base*sf, base*(sf*(float(up)/float(den))), base*(sf*(float(down)/float(den)))};
}
inline double scale(double x, int numerator, int denominator) { return x*(double(numerator)/double(denominator)); }
}
#endif
