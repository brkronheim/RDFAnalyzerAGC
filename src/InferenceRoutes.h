#ifndef RDF_AGC_INFERENCE_ROUTES_H
#define RDF_AGC_INFERENCE_ROUTES_H
#include <fastforest.h>
#include <RtypesCore.h>
#include <cmath>
#include <memory>
#include <utility>
namespace agcinference {
template <size_t> using FloatRef = const float &;
template <size_t... I>
auto scalarRoute(std::shared_ptr<const fastforest::FastForest> even,
                 std::shared_ptr<const fastforest::FastForest> odd, std::index_sequence<I...>) {
  return [even, odd](FloatRef<I>... feature, ULong64_t event) -> float {
    const float input[] = {feature...};
    const auto &model = event % 2 ? even : odd;
    return 1. / (1. + std::exp(-(*model)(input)));
  };
}
}
#endif
