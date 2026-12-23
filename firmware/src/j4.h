#pragma once
// Bilek servoları sürücü katmanı (J4 fw0.12, J5/J6 fw0.16): yalnızca donanım. Komutlar, hız sınırı ve güvenlik
// main.cpp'de. i = 0 J4, 1 J5, 2 J6; i >= WRIST_SERVOS olan servo derlemede yoktur ve hiçbir fonksiyon pinine
// dokunmaz. PWM ayarı gripper ile aynı (50 Hz, 16 bit).
#include <Arduino.h>
#include "config.h"

namespace j4_hw {

constexpr uint8_t PIN[3] = {J4_PIN, J5_PIN, J6_PIN};
constexpr uint8_t CH[3] = {J4_LEDC_CH, J5_LEDC_CH, J6_LEDC_CH};

inline uint32_t dutyForUs(float us) {
  return (uint32_t)lroundf(us * (float)(1UL << GRIPPER_LEDC_BITS) * (float)GRIPPER_PWM_HZ / 1e6f);
}

static bool attached[3] = {false, false, false};

// Açılış: pin LOW, darbe yok. Servo ilk komutuna kadar serbest kalır (kendiliğinden dönmez).
inline void begin() {
  for (int i = 0; i < WRIST_SERVOS; i++) {
    digitalWrite(PIN[i], LOW);
    pinMode(PIN[i], OUTPUT);
    ledcSetup(CH[i], GRIPPER_PWM_HZ, GRIPPER_LEDC_BITS);
  }
}

inline void writeUs(int i, float us) {
  if (i < 0 || i >= WRIST_SERVOS) return;
  us = constrain(us, (float)J4_US_MIN, (float)J4_US_MAX);
  ledcWrite(CH[i], dutyForUs(us));                    // önce görev değeri: ilk darbe doğru genişlikte çıkar
  if (!attached[i]) { ledcAttachPin(PIN[i], CH[i]); attached[i] = true; }
}

// Darbeleri keser: servo tork vermez, eklem elle çevrilebilir.
inline void release(int i) {
  if (i < 0 || i >= WRIST_SERVOS || !attached[i]) return;
  ledcWrite(CH[i], 0);
  ledcDetachPin(PIN[i]);
  digitalWrite(PIN[i], LOW);
  pinMode(PIN[i], OUTPUT);
  attached[i] = false;
}

}  // namespace j4_hw
