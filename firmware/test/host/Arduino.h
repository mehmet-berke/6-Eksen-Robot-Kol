// Masaüstü test düzeneği: ESP32 Arduino çekirdeğinin firmware'in kullandığı alt kümesi.
#pragma once
#include <algorithm>
#include <cctype>
#include <cmath>
#include <cstdarg>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>

using std::max;
using std::min;
using std::isfinite;

#define HIGH 1
#define LOW 0
#define INPUT 0
#define OUTPUT 1
#define INPUT_PULLUP 2
#define constrain(x, lo, hi) ((x) < (lo) ? (lo) : ((x) > (hi) ? (hi) : (x)))

namespace sim {
extern uint32_t now_ms;
extern int pin_level[64];
extern int analog_level[64];
extern std::string rx;
extern bool rx_tick;           // "!RXTICK 1": satır sonu okununca saat 1 ms ilerler (loop ortasında ms sınırı)
void emit(const std::string& s);
}

inline uint32_t millis() { return sim::now_ms; }
inline void delay(uint32_t) {}
inline void pinMode(uint8_t pin, uint8_t mode) { if (mode == INPUT_PULLUP) sim::pin_level[pin] = HIGH; }
inline void digitalWrite(uint8_t pin, int v) { sim::pin_level[pin] = v; }
inline int digitalRead(uint8_t pin) { return sim::pin_level[pin]; }
inline int analogRead(uint8_t pin) { return sim::analog_level[pin]; }
inline void analogReadResolution(int) {}

struct FakeSerial {
  void begin(unsigned long) {}
  size_t setRxBufferSize(size_t n) { return n; }
  int available() { return (int)sim::rx.size(); }
  int read() {
    if (sim::rx.empty()) return -1;
    char c = sim::rx[0]; sim::rx.erase(0, 1);
    if (c == '\n' && sim::rx_tick) sim::now_ms++;
    return c;
  }
  void println(const char* s) { sim::emit(std::string(s) + "\n"); }
  int printf(const char* fmt, ...) {
    char buf[256]; va_list ap; va_start(ap, fmt);
    int n = vsnprintf(buf, sizeof buf, fmt, ap); va_end(ap);
    sim::emit(buf); return n;
  }
};
extern FakeSerial Serial;
