#ifndef AGC_INTEGRATED_SYSTEMATICS_H
#define AGC_INTEGRATED_SYSTEMATICS_H
#include "Features.h"
#include <cstdint>
namespace agcml {
using Doubles=ROOT::VecOps::RVec<double>;
inline uint64_t mix(uint64_t x) {
  x=(x^(x>>30))*UINT64_C(0xbf58476d1ce4e5b9);
  x=(x^(x>>27))*UINT64_C(0x94d049bb133111eb);
  return x^(x>>31);
}
inline Doubles nominalPt(const Floats& pt) {return {pt.begin(),pt.end()};}
inline Doubles scalePt(const Floats& pt) {
  Doubles result;result.reserve(pt.size());
  for(float p:pt) result.push_back(float(p*1.03f));
  return result;
}
inline Doubles resolutionPt(const Floats& pt,ULong64_t event,UInt_t run,UInt_t lumi) {
  const uint64_t key=uint64_t(event)^(uint64_t(run)<<32)^(uint64_t(lumi)<<16)^UINT64_C(1741);
  Doubles result;result.reserve(pt.size());
  for(size_t i=0;i<pt.size();++i) {
    const auto counter=key+uint64_t(2*i+1)*UINT64_C(0x9e3779b97f4a7c15);
    const double u=(double(mix(counter)>>11)+.5)/9007199254740992.;
    const double v=(double(mix(counter+UINT64_C(0x9e3779b97f4a7c15))>>11)+.5)/9007199254740992.;
    const double gaussian=std::sqrt(-2.*std::log(u))*std::cos(2.*3.14159265358979323846*v);
    result.push_back(double(pt[i])*(1.+.05*gaussian));
  }
  return result;
}
inline Doubles selectedWeightPts(const Floats& pt,const Floats& eta,const Ints& jetId) {
  Doubles result(4,0.);size_t count=0;
  for(size_t i=0;i<pt.size();++i) if(pt[i]>30.f && std::abs(eta[i])<2.4f && (jetId[i]&4)) {
    if(count<4) result[count]=pt[i];
    ++count;
  }
  return result;
}
}
#endif
