#include "AgcWorkload.h"
#include "AgcSplitWorkload.h"
#include <Math/Vector4D.h>
#include <gtest/gtest.h>
#include <limits>
#include <random>

TEST(AgcWorkload, ThresholdsAndNonfinitePtMatchSelectionDefinition) {
  rdfbench::Floats pt{30, 40, 50, 60}, eta(4, 0), phi(4, 0), mass(4, 5), tag(4, .9);
  rdfbench::Ints id{4, 6, 7, 4};
  EXPECT_EQ(rdfbench::summarize(pt, eta, phi, mass, tag, id).region, -1);
  pt[0] = std::numeric_limits<float>::quiet_NaN();
  EXPECT_EQ(rdfbench::summarize(pt, eta, phi, mass, tag, id).region, -1);
  pt[0] = 31;
  tag = {.9, .1, .1, .1};
  const auto result = rdfbench::summarize(pt, eta, phi, mass, tag, id);
  EXPECT_EQ(result.region, 0);
  EXPECT_DOUBLE_EQ(result.observable, 181);
  eta[0] = 2.4f;
  EXPECT_EQ(rdfbench::summarize(pt, eta, phi, mass, tag, id).region, -1);
  eta[0] = 0;
  id[0] = 2;
  EXPECT_EQ(rdfbench::summarize(pt, eta, phi, mass, tag, id).region, -1);
}

TEST(AgcWorkload, VersionTwoLeptonQualityAndStrictBoundaries) {
  rdfbench::Floats ept{31}, eeta{0}, esip{0}, mpt{}, meta{}, msip{}, iso{};
  rdfbench::Ints cut{4};
  rdfbench::Bools tight{};
  const auto passes = [&] { return rdfbench::oneLepton(ept, eeta, cut, esip, mpt, meta, tight, msip, iso); };
  EXPECT_TRUE(passes());
  ept[0] = 30; EXPECT_FALSE(passes());
  ept[0] = 31; eeta[0] = 2.1f; EXPECT_FALSE(passes());
  eeta[0] = 0; cut[0] = 3; EXPECT_FALSE(passes());
  cut[0] = 4; esip[0] = 4; EXPECT_FALSE(passes());
  esip[0] = 0;
  mpt = {32}; meta = {0}; tight = {true}; msip = {0}; iso = {.1f};
  EXPECT_FALSE(passes());  // two selected leptons
  ept.clear(); eeta.clear(); esip.clear(); cut.clear();
  EXPECT_TRUE(passes());
  iso[0] = .15f; EXPECT_FALSE(passes());
  iso[0] = .1f; tight[0] = false; EXPECT_FALSE(passes());
}

TEST(AgcWorkload, CachedCartesianReconstructionMatchesOriginalVectorAlgorithm) {
  std::mt19937 generator(1741);
  std::uniform_real_distribution<float> ptGenerator(30.001f, 200.f);
  std::uniform_real_distribution<float> etaGenerator(-2.4f, 2.4f);
  std::uniform_real_distribution<float> phiGenerator(-3.14f, 3.14f);
  for (int count = 4; count <= 12; ++count) {
    for (int event = 0; event < 25; ++event) {
      rdfbench::Floats pt(count), eta(count), phi(count), mass(count, 5), tag(count);
      rdfbench::Ints id(count, 6);
      for (int i = 0; i < count; ++i) {
        pt[i] = ptGenerator(generator);
        eta[i] = etaGenerator(generator);
        phi[i] = phiGenerator(generator);
        tag[i] = i < 2 ? .9f : .1f;
      }
      using P4 = ROOT::Math::PtEtaPhiMVector;
      double largestPt = -1, expectedMass = 0;
      for (int a = 0; a < count; ++a)
        for (int b = a + 1; b < count; ++b)
          for (int c = b + 1; c < count; ++c) {
            if (!(tag[a] > .5 || tag[b] > .5 || tag[c] > .5)) continue;
            const auto p = P4(pt[a], eta[a], phi[a], mass[a]) +
                           P4(pt[b], eta[b], phi[b], mass[b]) +
                           P4(pt[c], eta[c], phi[c], mass[c]);
            if (p.Pt() > largestPt) { largestPt = p.Pt(); expectedMass = p.M(); }
          }
      const auto result = rdfbench::summarize(pt, eta, phi, mass, tag, id);
      ASSERT_EQ(result.region, 1);
      EXPECT_NEAR(result.observable, expectedMass, 1e-9 * expectedMass);
    }
  }
}

TEST(AgcWorkload, SplitAndFactoredKernelsPreserveAllResultsAndThresholdMigrations) {
  std::mt19937 generator(1783);
  std::uniform_real_distribution<float> ptGenerator(20.f, 120.f), etaGenerator(-2.6f, 2.6f), phiGenerator(-3.14f, 3.14f);
  for (int count = 0; count < 15; ++count) for (int event = 0; event < 40; ++event) {
    rdfbench::Floats pt(count), eta(count), phi(count), mass(count, 5.f), tags(count);
    rdfbench::Ints ids(count);
    for (int i = 0; i < count; ++i) {
      pt[i] = ptGenerator(generator); eta[i] = etaGenerator(generator); phi[i] = phiGenerator(generator);
      tags[i] = (i+event)%3 ? .1f : .9f;
      ids[i] = (i+event)%4 ? 6 : 2;
    }
    if (count) pt[0] = event%2 ? 29.5f : std::numeric_limits<float>::quiet_NaN();
    const auto quality = rdfbench::split::quality(eta, ids);
    const auto geometry = rdfbench::split::geometry(eta, phi, mass, quality);
    for (const auto &pts : {pt, rdfbench::scaleJets(pt)}) {
      const auto expected = rdfbench::summarize(pts, eta, phi, mass, tags, ids);
      const auto fused = rdfbench::split::fused(pts, eta, phi, mass, tags, ids);
      EXPECT_EQ(fused.region, expected.region);
      EXPECT_DOUBLE_EQ(fused.observable, expected.observable);
      const auto selected = rdfbench::split::selected(pts, quality);
      const auto region = rdfbench::split::region(selected, tags);
      const auto ht = rdfbench::split::ht(pts, selected, region);
      const auto first = rdfbench::split::firstFour(pts, selected, region);
      for (const auto trijet : {rdfbench::split::trijet(pts, eta, phi, mass, tags, selected, region),
                                rdfbench::split::trijetFactored(pts, geometry, tags, selected, region)}) {
        const auto actual = rdfbench::split::assemble(region, ht, trijet, first);
        EXPECT_EQ(actual.region, expected.region);
        EXPECT_DOUBLE_EQ(actual.observable, expected.observable);
        for (int i = 0; i < 4; ++i) EXPECT_FLOAT_EQ(actual.jetPt[i], expected.jetPt[i]);
      }
    }
  }
}
