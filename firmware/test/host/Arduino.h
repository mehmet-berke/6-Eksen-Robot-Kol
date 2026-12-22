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
extern bool rx_tick;
extern int ledc_pin[16];       // kanala bağlı pin, -1 = bağlı değil
extern uint32_t ledc_duty[16];           // "!RXTICK 1": satır sonu okununca saat 1 ms ilerler (loop ortasında ms sınırı)
void emit(const std::string& s);
}

inline uint32_t millis() { return sim::now_ms; }
inline void delay(uint32_t) {}
inline void pinMode(uint8_t pin, uint8_t mode) { if (mode == INPUT_PULLUP) sim::pin_level[pin] = HIGH; }
inline void digitalWrite(uint8_t pin, int v) { sim::pin_level[pin] = v; }
inline int digitalRead(uint8_t pin) { return sim::pin_level[pin]; }
inline int analogRead(uint8_t pin) { return sim::analog_level[pin]; }
inline void analogReadResolution(int) {}
// LEDC (gripper servo PWM). "!LEDC <kanal>" satırı durumu "SIM LEDC <pin> <görev>" olarak yazar.
inline double ledcSetup(uint8_t, double freq, uint8_t) { return freq; }
inline void ledcAttachPin(uint8_t pin, uint8_t ch) { sim::ledc_pin[ch] = pin; }
inline void ledcDetachPin(uint8_t pin) { for (int &p : sim::ledc_pin) if (p == pin) p = -1; }
inline void ledcWrite(uint8_t ch, uint32_t duty) { sim::ledc_duty[ch] = duty; }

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
  size_t write(const uint8_t* buf, size_t len) { sim::emit(std::string((const char*)buf, len)); return len; }
  int printf(const char* fmt, ...) {
    char buf[256]; va_list ap; va_start(ap, fmt);
    int n = vsnprintf(buf, sizeof buf, fmt, ap); va_end(ap);
    sim::emit(buf); return n;
  }
};
extern FakeSerial Serial;
