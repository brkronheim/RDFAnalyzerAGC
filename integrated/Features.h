#ifndef AGC_INTEGRATED_FEATURES_H
#define AGC_INTEGRATED_FEATURES_H
#include <ROOT/RVec.hxx>
#include <algorithm>
#include <array>
#include <atomic>
#include <cmath>
#include <stdexcept>
#include <vector>

namespace agcml {
using Floats = ROOT::VecOps::RVec<float>;
using Ints = ROOT::VecOps::RVec<int>;
using Bools = ROOT::VecOps::RVec<bool>;
using P4 = std::array<double,4>;
inline std::atomic<ULong64_t> featureCalls{0};
inline P4 add(const P4& a, const P4& b) {
  constexpr double pi=3.14159265358979323846;
  const double diff=b[2]-a[2], u=b[0]*std::cos(diff), v=b[0]*std::sin(diff);
  const double pt=std::sqrt((a[0]+u)*(a[0]+u)+v*v);
  double phi=std::fmod(a[2]+std::atan2(v,a[0]+u)+pi,2*pi);
  if (phi<0) phi+=2*pi;
  phi-=pi;
  const double z=a[0]*std::sinh(a[1])+b[0]*std::sinh(b[1]), eta=std::asinh(z/pt);
  const auto energy=[](const P4& p) {
    const double e=std::exp(-p[1]), i=.5*(1+e*e)/e;
    return std::sqrt(std::max(p[3]*std::abs(p[3])+p[0]*p[0]*i*i,0.));
  };
  const double e=std::exp(-eta), i=.5*(1+e*e)/e, t=energy(a)+energy(b);
  const double m2=t*t-pt*pt*i*i;
  return {pt,eta,phi,std::copysign(std::sqrt(std::abs(m2)),m2)};
}
inline double dr(double ae,double ap,double be,double bp) {
  return std::sqrt((ae-be)*(ae-be)+(ap-bp)*(ap-bp)); // intentionally unwrapped
}
inline bool oneLepton(const Floats& ept,const Floats& eeta,const Ints& eid,const Floats& esip,
    const Floats& mpt,const Floats& meta,const Bools& mid,const Floats& msip,const Floats& miso,
    float pt,float eta,float sip,float iso,int electronId) {
  int n=0;
  for(size_t i=0;i<ept.size();++i)n+=(ept[i]>pt && std::abs(eeta[i])<eta && eid[i]==electronId && esip[i]<sip);
  for(size_t i=0;i<mpt.size();++i)n+=(mpt[i]>pt && std::abs(meta[i])<eta && mid[i] && msip[i]<sip && miso[i]<iso);
  return n==1;
}
template<typename Pt>
inline ROOT::VecOps::RVec<double> reconstruct(const ROOT::VecOps::RVec<Pt>& pt,
    const Floats& eta,const Floats& phi,const Floats& mass,const Floats& btag,const Ints& id) {
  std::vector<size_t> selected;selected.reserve(pt.size());
  size_t tags=0;double ht=0.;
  for(size_t i=0;i<pt.size();++i) if(pt[i]>30 && std::abs(eta[i])<2.4f && (id[i]&4)) {
    selected.push_back(i);tags+=btag[i]>.5f;ht+=double(pt[i]);
  }
  if(selected.size()<4 || !tags)return {-1.,0.};
  if(tags==1)return {0.,ht};
  const auto p4=[&](size_t i){return P4{double(pt[i]),eta[i],phi[i],mass[i]};};
  double bestPt=-1.,bestMass=0.;
  for(size_t a=0;a<selected.size();++a)for(size_t b=a+1;b<selected.size();++b) {
    const auto ia=selected[a],ib=selected[b];const auto pair=add(p4(ia),p4(ib));
    for(size_t c=b+1;c<selected.size();++c) {
      const auto ic=selected[c];if(std::max({btag[ia],btag[ib],btag[ic]})<=.5f)continue;
      const auto top=add(pair,p4(ic));if(top[0]>bestPt){bestPt=top[0];bestMass=top[3];}
    }
  }
  return {1.,bestMass};
}
template <typename Pt, bool Audit = false>
inline Floats features(const ROOT::VecOps::RVec<Pt>& jpt,const Floats& je,const Floats& jp,const Floats& jm,
    const Floats& bt,const Floats& qg,const Ints& ji,
    const Floats& ept,const Floats& ee,const Floats& ep,const Floats& em,const Ints& ei,const Floats& es,
    const Floats& mpt,const Floats& me,const Floats& mp,const Floats& mm,const Bools& mi,const Floats& ms,const Floats& iso,
    float ptMin,float leptonEtaMax,float jetEtaMax,float sipMax,float isoMax,float btagMin,
    int electronId,int jetIdMask,int minJets,int minTags,int maxJets) {
  if constexpr(Audit) featureCalls.fetch_add(1,std::memory_order_relaxed);
  if (maxJets<4 || maxJets>6) throw std::runtime_error("AGC trained contract requires max jets in [4,6]");
  int leptons=0;
  P4 lepton{};
  for (size_t i=0;i<ept.size();++i) if(ept[i]>ptMin && std::abs(ee[i])<leptonEtaMax && ei[i]==electronId && es[i]<sipMax) {
    ++leptons; lepton={ept[i],ee[i],ep[i],em[i]};
  }
  for (size_t i=0;i<mpt.size();++i) if(mpt[i]>ptMin && std::abs(me[i])<leptonEtaMax && mi[i] && ms[i]<sipMax && iso[i]<isoMax) {
    ++leptons; lepton={mpt[i],me[i],mp[i],mm[i]};
  }
  if(leptons!=1) return {};
  std::array<size_t,6> selected{};
  int count=0,tags=0;
  for(size_t i=0;i<jpt.size();++i) if(jpt[i]>ptMin && std::abs(je[i])<jetEtaMax && (ji[i]&jetIdMask)) {
    if(count<maxJets) selected[count]=i;
    ++count; tags+=bt[i]>btagMin;
  }
  if(count<minJets || tags<minTags) return {};
  const auto n=std::min(size_t(count),size_t(maxJets));
  std::array<P4,6> p4{};
  std::array<std::array<double,8>,6> geometry{};
  for(size_t k=0;k<n;++k) {const auto i=selected[k];p4[k]={jpt[i],je[i],jp[i],jm[i]};}
  for(size_t i=0;i<n;++i) {
    geometry[i][0]=dr(lepton[1],lepton[2],p4[i][1],p4[i][2]);
    geometry[i][1]=add(lepton,p4[i])[3];
    for(size_t j=0;j<n;++j)geometry[i][j+2]=dr(p4[i][1],p4[i][2],p4[j][1],p4[j][2]);
  }
  Floats result; result.reserve(n*(n-1)*(n-2)*(n-3)/2*20);
  for(size_t a=0;a<n;++a) for(size_t b=0;b<a;++b) {
    const auto w=add(p4[a],p4[b]);
    for(size_t c=0;c<n;++c) if(c!=a && c!=b) {
      const auto top=add(w,p4[c]);
      for(size_t d=0;d<n;++d) if(d!=a && d!=b && d!=c) {
        result.push_back(geometry[d][0]);
        result.push_back(geometry[a][b+2]);
        result.push_back(geometry[a][c+2]);
        result.push_back(geometry[b][c+2]);
        result.push_back(geometry[d][1]); result.push_back(w[3]); result.push_back(top[3]); result.push_back(top[0]);
        for(auto i:{a,b,c,d}) result.push_back(jpt[selected[i]]);
        for(auto i:{a,b,c,d}) result.push_back(bt[selected[i]]);
        for(auto i:{a,b,c,d}) result.push_back(qg[selected[i]]);
      }
    }
  }
  return result;
}
inline Floats winner(const Floats& features,const Floats& scores) {
  if(scores.empty() || features.size()!=scores.size()*20) throw std::runtime_error("AGC feature/score dimensions differ");
  size_t best=0;
  for(size_t i=1;i<scores.size();++i) if(scores[i]>scores[best]) best=i;
  return {features.begin()+best*20,features.begin()+(best+1)*20};
}
}
#endif
