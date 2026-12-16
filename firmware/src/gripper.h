#pragma once
// Gripper sürücü katmanı (fw0.11): yalnızca donanım. Komutlar, hız sınırı ve güvenlik main.cpp'de.
// Yeni bir tip (ör. step motorlu gripper) = bu dosyaya bir dal + config.h'de GRIPPER_TYPE değeri.
// Gripper'sız derlemede (GRIPPER_TYPE = NONE) hiçbir fonksiyon pine dokunmaz.
#include <Arduino.h>
#include "config.h"

namespace grip_hw {

// Darbe genişliği (µs) -> LEDC görev değeri. 16 bit, 50 Hz: 1000 µs = 3277, 2000 µs = 6554.
inline uint32_t dutyForUs(float us) {
  return (uint32_t)lroundf(us * (float)(1UL << GRIPPER_LEDC_BITS) * (float)GRIPPER_PWM_HZ / 1e6f);
}

static bool attached = false;

// Açılış: pin LOW, darbe yok. Servo ilk GRIP komutuna kadar serbest kalır (kendiliğinden hareket etmez).
inline void begin() {
  if (GRIPPER_TYPE != GRIPPER_SERVO) return;
  digitalWrite(GRIPPER_PIN, LOW);
  pinMode(GRIPPER_PIN, OUTPUT);
  ledcSetup(GRIPPER_LEDC_CH, GRIPPER_PWM_HZ, GRIPPER_LEDC_BITS);
}

inline void writeUs(float us) {
  if (GRIPPER_TYPE != GRIPPER_SERVO) return;
  ledcWrite(GRIPPER_LEDC_CH, dutyForUs(us));          // önce görev değeri: ilk darbe doğru genişlikte çıkar
  if (!attached) { ledcAttachPin(GRIPPER_PIN, GRIPPER_LEDC_CH); attached = true; }
}

// Darbeleri keser: servo tork vermez, elle açılabilir (tutulan nesne düşebilir).
inline void release() {
  if (GRIPPER_TYPE != GRIPPER_SERVO || !attached) return;
  ledcWrite(GRIPPER_LEDC_CH, 0);
  ledcDetachPin(GRIPPER_PIN);
  digitalWrite(GRIPPER_PIN, LOW);
  pinMode(GRIPPER_PIN, OUTPUT);
  attached = false;
}

}  // namespace grip_hw
