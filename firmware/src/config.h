#pragma once
#include <Arduino.h>

// ---------------------------------------------------------------
// PIN HARİTASI (ÖNERİ, ESP32 DevKit) - henüz onaylanmadı
// ---------------------------------------------------------------
constexpr uint8_t STEP_PIN[3]  = {25, 27, 32};   // J1, J2, J3
constexpr uint8_t DIR_PIN[3]   = {26, 14, 33};
constexpr uint8_t EN_PIN       = 13;             // ortak, aktif LOW
constexpr uint8_t SERVO_PIN[3] = {18, 19, 21};   // J4, J5, Gripper
constexpr uint8_t JOY_X        = 34;             // (şimdilik kullanılmıyor)
constexpr uint8_t JOY_Y        = 35;
constexpr uint8_t JOY_SW       = 23;
constexpr uint8_t ESTOP_PIN    = 4;              // NC buton -> GND, INPUT_PULLUP (ÖNERİ)

// Donanım E-Stop butonu bağlı değilse false bırak (açık pin = acil durum sayılır)
constexpr bool HW_ESTOP_ENABLED = false;

// ---------------------------------------------------------------
// MEKANİK
// ---------------------------------------------------------------
constexpr float STEPS_PER_REV  = 200.0f;
constexpr float MICROSTEP      = 16.0f;          // MS1=MS2=VIO
constexpr float GEAR_RATIO     = 38.4f;          // J1..J3 toplam oran
constexpr float STEPS_PER_DEG  = STEPS_PER_REV * MICROSTEP * GEAR_RATIO / 360.0f; // 341.333

// Dönüş yönü ters ise true yap
constexpr bool DIR_INVERT[3] = {false, false, false};

// ---------------------------------------------------------------
// LİMİTLER (ÖNERİ - gerçek mekanik aralıkla değiştir)
// Açılar ZERO komutu verilen poza göre, derece
// ---------------------------------------------------------------
constexpr float MIN_DEG[3]     = {-170.0f, -90.0f, -135.0f};
constexpr float MAX_DEG[3]     = { 170.0f,  90.0f,  135.0f};
constexpr float MAX_VEL_DEG_S[3] = {30.0f, 15.0f, 20.0f};   // %100 hızda
constexpr float MAX_ACC_DEG_S2[3] = {60.0f, 30.0f, 40.0f};

// Servolar J4, J5, Gripper (derece)
constexpr float SERVO_MIN_DEG[3]  = {0.0f, 0.0f, 0.0f};
constexpr float SERVO_MAX_DEG[3]  = {180.0f, 180.0f, 180.0f};
constexpr float SERVO_INIT_DEG[3] = {90.0f, 90.0f, 90.0f};
constexpr float SERVO_MAX_RATE_DEG_S = 60.0f;   // akım sıçramasını azaltmak için hız sınırı
constexpr int   SERVO_US_MIN = 500;
constexpr int   SERVO_US_MAX = 2400;

// ---------------------------------------------------------------
// GÜVENLİK ZAMANLAMALARI
// ---------------------------------------------------------------
constexpr uint32_t HB_TIMEOUT_MS   = 600;   // ilk HB alındıktan sonra aktif
constexpr uint32_t JOG_TTL_MAX_MS  = 300;   // gelen ttl bu değere kırpılır
constexpr uint32_t JOG_TTL_DEFAULT = 150;
constexpr uint8_t  SPEED_MIN_PCT   = 10;
constexpr uint8_t  SPEED_MAX_PCT   = 100;

// Joystick
constexpr int JOY_DEADZONE = 300;           // 12 bit ADC (0..4095)
