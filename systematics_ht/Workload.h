#ifndef AGC_SYSTEMATICS_HT_WORKLOAD_H
#define AGC_SYSTEMATICS_HT_WORKLOAD_H

// This deliberately implements only the frozen HT benchmark contract. It never
// calls summarize()/trijet helpers or constructs jet four-vectors.
#include "../src/AgcWorkload.h"
#include <array>
#include <cmath>
#include <stdexcept>
#include <string>

namespace agcht {
using Floats = ROOT::VecOps::RVec<Float_t>;
using Ints = ROOT::VecOps::RVec<Int_t>;
using Summary = std::array<double, 6>; // pass, HT, first four nominal/varied pts

// Fixed benchmark numbers mirror bamboo/systematics/contract.py. Changing a
// cut requires changing that contract and regenerating ContractIdentity.h.
inline Summary summarize(const Floats& pt, const Floats& eta,
                         const Floats& tags, const Ints& ids) {
  if (pt.size() != eta.size() || pt.size() != tags.size() || pt.size() != ids.size())
    throw std::invalid_argument("AGC HT: jet inputs do not align");
  Summary result{};
  std::size_t selected = 0;
  unsigned tagged = 0;
  for (std::size_t index = 0; index < pt.size(); ++index) {
    if (!(pt[index] > 30.f) || !(std::abs(eta[index]) < 2.4f) || !(ids[index] & 4)) continue;
    if (selected < 4) result[selected + 2] = double(pt[index]);
    ++selected;
    tagged += tags[index] > .5f;
    result[1] += double(pt[index]);
  }
  result[0] = selected >= 4 && tagged == 1;
  return result;
}

inline Floats scalePt(const Floats& pt) {
  Floats shifted(pt.size());
  for (std::size_t index = 0; index < pt.size(); ++index)
    shifted[index] = Float_t(pt[index] * 1.03f);
  return shifted;
}

inline double weight(const Summary& nominal, std::size_t index, int direction) {
  if (index >= 4 || (direction != 1 && direction != -1))
    throw std::invalid_argument("AGC HT: invalid weight index/direction");
  return 1. + double(direction) * .075 * nominal[index + 2] / 50.;
}

inline std::array<std::string, 10> labels() {
  return {"nominal", "pt_scale_up", "btag_var_0_up", "btag_var_0_down",
      "btag_var_1_up", "btag_var_1_down", "btag_var_2_up", "btag_var_2_down",
      "btag_var_3_up", "btag_var_3_down"};
}

inline const std::vector<std::string>& leptonColumns() {
  static const std::vector<std::string> columns{
      "Electron_pt", "Electron_eta", "Electron_cutBased", "Electron_sip3d",
      "Muon_pt", "Muon_eta", "Muon_tightId", "Muon_sip3d", "Muon_pfRelIso04_all"};
  return columns;
}
} // namespace agcht
#endif
