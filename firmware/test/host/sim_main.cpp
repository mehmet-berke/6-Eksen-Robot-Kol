// Firmware'i (src/main.cpp) masaüstünde değiştirmeden çalıştırır.
//
// Toplu (varsayılan) kip - senaryo testleri:
//   stdin: her satır "<ms> <komut>" (komut boşsa yalnızca zaman ilerler). "<ms> !PIN <gpio> <değer>" pin seviyesi.
//   stdout: "<ms> <firmware satırı>" ve sonunda "END <ms> EN=<pin> ENP=<j1 j2 j3 EN pinleri> <j1 adım> <j2> <j3>".
//
// Etkileşimli kip ("-i") - gerçek HMI ile uçtan uca test:
//   Simülasyon zamanı duvar saatini takip eder; stdin bloklamadan okunur, stdout satır satır akıtılır.
//   Yani seri port gibi davranır: HMI'ın SerialTransport yerine bu süreç konulabilir (hmi/tests/fwsim.py).
//   "!PIN <gpio> <değer>" satırı burada da çalışır (fiziksel E-STOP butonunu taklit etmek için).
#include "Arduino.h"
#include "FastAccelStepper.h"
#include <iostream>
#include <sstream>
#include <vector>
#include <cstring>
#include <string>
#ifndef _WIN32
#include <poll.h>
#include <unistd.h>
#include <time.h>
#endif

namespace sim {
uint32_t now_ms = 0;
int pin_level[64] = {0};
int analog_level[64] = {0};
std::string rx, tx;
bool rx_tick = false;
int ledc_pin[16] = {-1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1};
uint32_t ledc_duty[16] = {0};
bool raw_out = false;          // etkileşimli kip: zaman öneki yok, hemen akıtılır
void emit(const std::string& s) {
  tx += s;
  size_t p;
  while ((p = tx.find('\n')) != std::string::npos) {
    if (raw_out) std::cout << tx.substr(0, p) << "\n" << std::flush;
    else std::cout << now_ms << " " << tx.substr(0, p) << "\n";
    tx.erase(0, p + 1);
  }
}

// "!PIN <gpio> <değer>" -> pin seviyesi; "!FREEZE <eksen> <0|1>" -> motor sıkıştı;
// "!DROP <eksen> <0|1>" -> moveTo komutları sessizce yok sayılır;
// "!LOSE <eksen> <adım>" -> adım kaybı (konum sıçraması);
// "!RXTICK <0|1>" -> satır sonu okununca saat 1 ms ilerler; "!LEDC <kanal>" -> "SIM LEDC <pin> <görev>".
// Başka satır -> firmware'in seri tamponuna.
bool feed(const std::string& c) {
  if (c.empty()) return false;
  if (c.rfind("!PIN", 0) == 0) { int pin, v; if (sscanf(c.c_str() + 4, "%d %d", &pin, &v) == 2) pin_level[pin] = v; return true; }
  if (c.rfind("!FREEZE", 0) == 0) {
    int j, v;
    if (sscanf(c.c_str() + 7, "%d %d", &j, &v) == 2 && j >= 0 && j < (int)FastAccelStepperEngine::all().size())
      FastAccelStepperEngine::all()[j]->freeze(v != 0);
    return true;
  }
  if (c.rfind("!DROP", 0) == 0) {
    int j, v;
    if (sscanf(c.c_str() + 5, "%d %d", &j, &v) == 2 && j >= 0 && j < (int)FastAccelStepperEngine::all().size())
      FastAccelStepperEngine::all()[j]->dropCommands(v != 0);
    return true;
  }
  if (c.rfind("!LOSE", 0) == 0) {
    int j; double d;
    if (sscanf(c.c_str() + 5, "%d %lf", &j, &d) == 2 && j >= 0 && j < (int)FastAccelStepperEngine::all().size())
      FastAccelStepperEngine::all()[j]->losePosition(d);
    return true;
  }
  if (c.rfind("!LEDC", 0) == 0) {
    int ch;
    if (sscanf(c.c_str() + 5, "%d", &ch) == 1 && ch >= 0 && ch < 16)
      emit("SIM LEDC " + std::to_string(ledc_pin[ch]) + " " + std::to_string(ledc_duty[ch]) + "\n");
    return true;
  }
  if (c.rfind("!RXTICK", 0) == 0) { int v; if (sscanf(c.c_str() + 7, "%d", &v) == 1) rx_tick = v != 0; return true; }
  rx += c + "\n";
  return false;
}
}
FakeSerial Serial;

#include "../../src/main.cpp"

#ifndef _WIN32
// Duvar saatini takip ederek 1 ms'lik adımlarla firmware'i sürer; stdin'i bloklamadan okur.
static int interactive() {
  sim::raw_out = true;
  std::ios::sync_with_stdio(false);
  setup();
  auto wall_ms = []() -> uint64_t {
    struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
  };
  const uint64_t t0 = wall_ms();
  std::string pending;
  for (;;) {
    struct pollfd pf = {0, POLLIN, 0};
    if (poll(&pf, 1, 1) > 0 && (pf.revents & (POLLIN | POLLHUP))) {
      char buf[512];
      ssize_t n = read(0, buf, sizeof buf);
      if (n <= 0) return 0;                                  // HMI portu kapattı
      pending.append(buf, (size_t)n);
      size_t p;
      while ((p = pending.find('\n')) != std::string::npos) {
        std::string line = pending.substr(0, p);
        pending.erase(0, p + 1);
        if (!line.empty() && line.back() == '\r') line.pop_back();
        sim::feed(line);
      }
    }
    uint64_t target = wall_ms() - t0;
    if (target - sim::now_ms > 500) sim::now_ms = (uint32_t)target;   // uzun duraklama: zamanı atla
    while (sim::now_ms < target) {
      sim::now_ms++;
      for (auto* s : FastAccelStepperEngine::all()) s->step(0.001);
      loop();
    }
  }
}
#endif

int main(int argc, char** argv) {
  for (int& a : sim::analog_level) a = 4095;   // joystick takılı değil: pin rayda/yüzüyor
  sim::pin_level[ESTOP_PIN] = HIGH;            // GPIO34'teki dış pull-up: buton bağlı değilken pin HIGH (fw0.17)
#ifndef _WIN32
  if (argc > 1 && !strcmp(argv[1], "-i")) return interactive();
#else
  (void)argc; (void)argv;
#endif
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
  bool step_off_warned[3] = {false, false, false};
  size_t k = 0;
  uint32_t end = ev.empty() ? 0 : ev.back().first;
  for (uint32_t t = 0; t <= end; t++) {
    sim::now_ms = t;
    for (; k < ev.size() && ev[k].first <= t; k++) sim::feed(ev[k].second);
    auto& all = FastAccelStepperEngine::all();
    for (size_t i = 0; i < all.size(); i++) {
      int32_t before = all[i]->getCurrentPosition();
      all[i]->step(0.001);
      // Sürücüsü kapalıyken (EN HIGH) adım verilirse gerçek motor dönmez: konum kaybolur. Testler bunu hata sayar.
      if (all[i]->getCurrentPosition() != before && sim::pin_level[EN_PIN[i]] == HIGH && !step_off_warned[i]) {
        step_off_warned[i] = true;
        sim::emit("SIMERR STEP_WHILE_DISABLED J" + std::to_string(i + 1) + "\n");
      }
    }
    loop();
  }
  // EN: üç sürücü aynı seviyedeyse o seviye, değilse 2 (boşta bırakma yoksa testler bunu hata sayar)
  int en = sim::pin_level[EN_PIN[0]];
  for (int i = 1; i < 3; i++) if (sim::pin_level[EN_PIN[i]] != en) en = 2;
  std::cout << "END " << end << " EN=" << en << " ENP=";
  for (int i = 0; i < 3; i++) std::cout << sim::pin_level[EN_PIN[i]];     // eklem başına (boşta bırakma)
  for (auto* s : FastAccelStepperEngine::all()) std::cout << " " << s->getCurrentPosition();
  std::cout << "\n";
  return 0;
}
