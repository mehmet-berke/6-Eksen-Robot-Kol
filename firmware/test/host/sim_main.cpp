// Firmware'i (src/main.cpp) masaüstünde değiştirmeden çalıştırır.
// stdin: her satır "<ms> <komut>" (komut boşsa yalnızca zaman ilerler). "<ms> !PIN <gpio> <değer>" pin seviyesi.
// stdout: "<ms> <firmware satırı>" ve sonunda "END <ms> EN=<pin> <j1 adım> <j2> <j3>".
#include "Arduino.h"
#include "FastAccelStepper.h"
#include <iostream>
#include <sstream>
#include <vector>

namespace sim {
uint32_t now_ms = 0;
int pin_level[64] = {0};
int analog_level[64] = {0};
std::string rx, tx;
void emit(const std::string& s) {
  tx += s;
  size_t p;
  while ((p = tx.find('\n')) != std::string::npos) {
    std::cout << now_ms << " " << tx.substr(0, p) << "\n";
    tx.erase(0, p + 1);
  }
}
}
FakeSerial Serial;

#include "../../src/main.cpp"

int main() {
  for (int& a : sim::analog_level) a = 4095;   // joystick takılı değil: pin rayda/yüzüyor
  std::vector<std::pair<uint32_t, std::string>> ev;
  std::string line;
  while (std::getline(std::cin, line)) {
    if (line.empty()) continue;
    std::istringstream is(line);
    uint32_t t; is >> t;
    std::string rest; std::getline(is, rest);
    if (!rest.empty() && rest[0] == ' ') rest.erase(0, 1);
    ev.push_back({t, rest});
  }
  setup();
  size_t k = 0;
  uint32_t end = ev.empty() ? 0 : ev.back().first;
  for (uint32_t t = 0; t <= end; t++) {
    sim::now_ms = t;
    for (; k < ev.size() && ev[k].first <= t; k++) {
      const std::string& c = ev[k].second;
      if (c.rfind("!PIN", 0) == 0) { int pin, v; sscanf(c.c_str() + 4, "%d %d", &pin, &v); sim::pin_level[pin] = v; }
      else if (!c.empty()) sim::rx += c + "\n";
    }
    for (auto* s : FastAccelStepperEngine::all()) s->step(0.001);
    loop();
  }
  std::cout << "END " << end << " EN=" << sim::pin_level[EN_PIN];
  for (auto* s : FastAccelStepperEngine::all()) std::cout << " " << s->getCurrentPosition();
  std::cout << "\n";
  return 0;
}
