#pragma once
// J4 bilek servosu sürücü katmanı (fw0.12): yalnızca donanım. Komutlar, hız sınırı ve güvenlik main.cpp'de.
// J4'süz derlemede (J4_SERVO = 0) hiçbir fonksiyon pine dokunmaz. PWM ayarı gripper ile aynı (50 Hz, 16 bit).
#include <Arduino.h>
#include "config.h"

namespace j4_hw {

inline uint32_t dutyForUs(float us) {
  return (uint32_t)lroundf(us * (float)(1UL << GRIPPER_LEDC_BITS) * (float)GRIPPER_PWM_HZ / 1e6f);
}

static bool attached = false;

// Açılış: pin LOW, darbe yok. Servo ilk J4 komutuna kadar serbest kalır (kendiliğinden dönmez).
inline void begin() {
  if (!J4_ENABLED) return;
  digitalWrite(J4_PIN, LOW);
  pinMode(J4_PIN, OUTPUT);
  ledcSetup(J4_LEDC_CH, GRIPPER_PWM_HZ, GRIPPER_LEDC_BITS);
}

inline void writeUs(float us) {
  if (!J4_ENABLED) return;
  us = constrain(us, (float)J4_US_MIN, (float)J4_US_MAX);
  ledcWrite(J4_LEDC_CH, dutyForUs(us));               // önce görev değeri: ilk darbe doğru genişlikte çıkar
  if (!attached) { ledcAttachPin(J4_PIN, J4_LEDC_CH); attached = true; }
}

// Darbeleri keser: servo tork vermez, bilek elle çevrilebilir.
inline void release() {
  if (!J4_ENABLED || !attached) return;
  ledcWrite(J4_LEDC_CH, 0);
  ledcDetachPin(J4_PIN);
  digitalWrite(J4_PIN, LOW);
  pinMode(J4_PIN, OUTPUT);
  attached = false;
}

}  // namespace j4_hw
