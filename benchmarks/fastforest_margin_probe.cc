#include <fastforest.h>

#include <array>
#include <iomanip>
#include <iostream>
#include <string>
#include <vector>

int main(int argc, char **argv) {
  if (argc != 2) {
    std::cerr << "usage: fastforest-margin-probe MODEL.txt < rows-of-20-floats\n";
    return 2;
  }
  std::vector<std::string> names;
  for (int i = 0; i < 20; ++i) names.emplace_back("f" + std::to_string(i));
  const auto forest = fastforest::load_txt(argv[1], names);
  std::array<float, 20> features;
  std::cout << std::setprecision(9);
  while (std::cin >> features[0]) {
    for (std::size_t i = 1; i < features.size(); ++i) {
      if (!(std::cin >> features[i])) return 1;
    }
    std::cout << forest(features.data()) << '\n';
  }
  return std::cin.eof() ? 0 : 1;
}
