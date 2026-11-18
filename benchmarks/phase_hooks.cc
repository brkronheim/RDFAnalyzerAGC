// AGC diagnostic-only ROOT phase timers. Build separately and preload only the
// benchmark child. No ROOT installation or physics computation is changed.
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <ctime>
#include <dlfcn.h>
namespace {
thread_local unsigned runDepth=0;
struct Timer {
  const char *phase;
  std::chrono::steady_clock::time_point start = std::chrono::steady_clock::now();
  std::clock_t cpu = std::clock();
  ~Timer() {
    std::fprintf(stderr, "rdf phase: %s wall_s=%.9f cpu_s=%.9f\n", phase,
                 std::chrono::duration<double>(std::chrono::steady_clock::now()-start).count(),
                 double(std::clock()-cpu)/CLOCKS_PER_SEC);
  }
};
void *original(const char *symbol) {
  auto result = dlsym(RTLD_NEXT, symbol);
  if (!result) { std::fprintf(stderr, "missing ROOT timer symbol: %s\n", symbol); std::abort(); }
  return result;
}
}
extern "C" void timedJit(void *self) asm("_ZN4ROOT6Detail3RDF12RLoopManager3JitEv");
extern "C" void timedJit(void *self) {
  static auto call = reinterpret_cast<void (*)(void*)>(original("_ZN4ROOT6Detail3RDF12RLoopManager3JitEv"));
  const bool detailed=std::getenv("RDF_BENCH_DETAILED_PHASES")!=nullptr;
  Timer timer{detailed ? (runDepth ? "jit_during_run":"jit_during_booking"):"jit"};
  call(self);
}
extern "C" void timedRun(void *self, bool jit) asm("_ZN4ROOT6Detail3RDF12RLoopManager3RunEb");
extern "C" void timedRun(void *self, bool jit) {
  static auto call = reinterpret_cast<void (*)(void*,bool)>(original("_ZN4ROOT6Detail3RDF12RLoopManager3RunEb"));
  Timer timer{"run_including_jit"};
  struct Depth { Depth(){++runDepth;} ~Depth(){--runDepth;} } depth;
  call(self, jit);
}
