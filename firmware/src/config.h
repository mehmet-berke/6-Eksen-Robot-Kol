#pragma once
#include <Arduino.h>

// PROTOTİP 1: yalnızca J1..J3 (NEMA17 + TMC2209). Gripper altyapısı hazır, varsayılan derlemede KAPALI (fw0.11).

// ---------------------------------------------------------------
// PIN HARİTASI (ESP32 DevKit) - kullanıcının kablolaması, 13 Aralık 2026 (fw0.9)
// ---------------------------------------------------------------
constexpr uint8_t STEP_PIN[3]  = {25, 14, 18};   // J1, J2, J3 (GPIO14 açılışta kısa PWM verir: EN pull-up şart)
constexpr uint8_t DIR_PIN[3]   = {26, 13, 19};
constexpr uint8_t EN_PIN[3]    = {27, 33, 21};   // her sürücüye ayrı, aktif LOW, 10 kΩ pull-up 3V3'e
constexpr uint8_t ESTOP_PIN    = 34;             // NC buton -> GND, DIŞ pull-up 3V3'e (fw0.17; 34 yalnız giriş, iç pull-up yok)

// Dijital girişler (fw0.18, fark analizi #11, arayüzde I/O sayfası): boş kalan yalnız-giriş pinleri.
// 34–39'da iç pull-up/down yok: sensör ya da buton dış pull-up (10 kΩ 3V3'e) veya pull-down ile bağlanmalı,
// boştaki pin rastgele okunur. GPIO36 kart v0.4'te Limit 1 için ayrıldı. Boş çıkış pini yok.
// Profil değiştirebilir: build_flags = -D 'IO_IN_PINS={35,39}'
#ifndef IO_IN_PINS
#define IO_IN_PINS {35, 36, 39}
#endif
constexpr uint8_t IO_IN_PIN[] = IO_IN_PINS;
constexpr int IO_IN_COUNT = sizeof(IO_IN_PIN) / sizeof(IO_IN_PIN[0]);
static_assert(IO_IN_COUNT <= 8, "en fazla 8 dijital giriş");

// Donanım E-Stop butonu bağlı değilse false bırak (açık pin = acil durum sayılır).
// Buton bağlanınca kaynağı değiştirmeye gerek yok: `pio run -e esp32dev-estop -t upload`.
#ifndef HW_ESTOP_ENABLED
#define HW_ESTOP_ENABLED false
#endif

// Joystick 17 Aralık 2026'da donanımdan çıkarıldı (fw0.13); GPIO32 artık gripper servosunun.

// ---------------------------------------------------------------
// MEKANİK
// ---------------------------------------------------------------
constexpr float STEPS_PER_REV  = 200.0f;
constexpr float MICROSTEP      = 16.0f;          // MS1=MS2=VIO
// MakerWorld 95265, en büyük boy (20 hatveli helisel dişli, NEMA17): 38.4:1.
// Bir ekleme ek dişli kademesi konursa yalnızca o eklemin değerini çarp (ör. J1: 38.4 * 45 / 14).
constexpr float GEAR_RATIO[3]  = {38.4f, 38.4f, 38.4f};
constexpr float stepsPerDeg(int i) { return STEPS_PER_REV * MICROSTEP * GEAR_RATIO[i] / 360.0f; } // 341.333

// Dönüş yönü ters ise true yap
constexpr bool DIR_INVERT[3] = {false, false, false};

// ---------------------------------------------------------------
// LİMİTLER (ÖNERİ - gerçek mekanik aralıkla değiştir)
// Açılar ZERO komutu verilen poza göre, derece
// ---------------------------------------------------------------
constexpr float MIN_DEG[3]        = {-170.0f, -90.0f, -135.0f};
constexpr float MAX_DEG[3]        = { 170.0f,  90.0f,  135.0f};
constexpr float MAX_VEL_DEG_S[3]  = {30.0f, 15.0f, 20.0f};   // %100 hızda
// fw0.14: ivme yarıya indirildi (eski 60 / 30 / 40), kalkış ve duruştaki titreşim azalsın.
constexpr float MAX_ACC_DEG_S2[3] = {30.0f, 15.0f, 20.0f};
// S eğrisi (jerk sınırı, fw0.14): kalkışta ivme 0'dan tam değere, duruşta tam değerden 0'a bu sürede
// doğrusal değişir (FastAccelStepper setLinearAcceleration). HMI config.py ACC_RISE_S ile aynı.
constexpr float ACC_RISE_S        = 0.15f;

// ---------------------------------------------------------------
// GÜVENLİK ZAMANLAMALARI
// ---------------------------------------------------------------
constexpr uint32_t HB_TIMEOUT_MS   = 1500;  // ilk HB alındıktan sonra aktif; USB gecikme sıçramalarına karşı geniş
constexpr uint32_t JOG_TTL_MAX_MS  = 300;   // gelen ttl bu değere kırpılır
constexpr uint32_t JOG_TTL_DEFAULT = 150;
constexpr uint8_t  SPEED_MIN_PCT   = 10;
constexpr uint8_t  SPEED_MAX_PCT   = 100;

// ---------------------------------------------------------------
// YÖRÜNGE (MoveL: HMI noktaları önce yükler, TRUN ile başlar)
// ---------------------------------------------------------------
constexpr int      TRAJ_MAX        = 1200;  // nokta (14.4 KB RAM)
constexpr uint32_t TRAJ_SLICE_MS   = 20;    // motor kuyruğuna verilen dilim
constexpr uint32_t TRAJ_AHEAD_MS   = 60;    // kuyrukta tutulan ileri plan
constexpr float    TRAJ_HOLD_RATE  = 2.0f;  // STOP: zaman çarpanı 1→0, 0.5 s (fw0.13 ivmesine göre seçildi, fw0.14'te değişmedi)


// ---------------------------------------------------------------
// LİMİT KORUMASI VE HATA İZLEME (fw0.7)
// ---------------------------------------------------------------
// Limite yaklaşırken hız kısılır: kullanıcı duvara çarpar gibi değil, yavaşlayarak durur.
constexpr float LIMIT_SLOW_DEG[3] = {3.0f, 3.0f, 3.0f};   // limitin bu kadar içinde yavaşlama bandı
constexpr float LIMIT_SLOW_MIN    = 0.15f;                // banttaki en düşük hız çarpanı
// Limit bu kadar aşılırsa konum artık güvenilmez (adım kaybı, elle zorlama, yanlış ZERO).
constexpr float LIMIT_TRIP_DEG    = 1.5f;
// MOVEJ bitince hedefe bu kadar uzaktaysa adım kaybı sayılır.
constexpr float POS_ERR_TRIP_DEG  = 1.0f;
// Hareket beklenen sürenin bu katı + payı içinde bitmezse sürücü/motor arızası sayılır.
constexpr float    MOVE_TIMEOUT_FACTOR   = 2.0f;
constexpr uint32_t MOVE_TIMEOUT_EXTRA_MS = 1500;

// TMC2209 DIAG çıkışı (arıza/aşırı sıcaklıkta HIGH). Pinler bağlanmadı: profil kapalı.
// Bağlanınca DIAG_PIN değerlerini yaz ve `pio run -e esp32dev-diag -t upload`.
#ifndef DRIVER_DIAG_ENABLED
#define DRIVER_DIAG_ENABLED false
#endif
#ifndef DIAG_PINS
#define DIAG_PINS {255, 255, 255}                         // ÖNERİ YOK: gerçek GPIO'lar kullanıcıdan
#endif
constexpr uint8_t  DIAG_PIN[3]      = DIAG_PINS;
#if DRIVER_DIAG_ENABLED
// Profil, pinler yazılmadan yüklenirse derleme burada durur (yüzen pin sürekli alarm verirdi).
static_assert(DIAG_PIN[0] < 48 && DIAG_PIN[1] < 48 && DIAG_PIN[2] < 48,
              "DRIVER_DIAG_ENABLED acik: config.h icinde DIAG_PINS degerlerini yaz");
#endif
constexpr uint32_t DIAG_DEBOUNCE_MS = 20;

// ---------------------------------------------------------------
// BOŞTA SÜRÜCÜ BIRAKMA (fw0.10)
// ---------------------------------------------------------------
// TMC2209 PDN pini 3V3'te: sürücünün kendi duruş akımı düşürmesi kapalı, UART da yok. Bu yüzden
// firmware akımı azaltamaz; yapabildiği tek şey boşta kalan eklemin EN'ini bırakmak (akım 0,
// cızırtı ve ısınma durur, tutma torku da sıfır). Hareket komutu gelince EN önce açılır, sonra adım.
// Sürücü EN kapalıyken mikroadım sayacını korur: açılınca rotor aynı konumda enerjilenir,
// referans silinmez (en kötü ±1 tam adım = 0.05° çıkış).
// J2 ve J3 yerçekimi yükü taşır: bırakılırsa kol düşebilir ve referans bozulur. Varsayılan KAPALI.
// Kalıcı çözüm donanımda: PDN'i GND'ye bağla (duruşta akım ~yarıya iner, üç eklem de tutar).
// Varsayılan firmware'de KAPALI (eski davranış aynen). "Akım test yazılımı" profili açar:
// `pio run -e esp32dev-akim-test -t upload` (IDLE_RELEASE_MS=2000).
#ifndef IDLE_RELEASE_MS
#define IDLE_RELEASE_MS 0                     // hareketsiz bu kadar ms sonra bırak; 0 = özellik kapalı
#endif
#ifndef IDLE_RELEASE_MASK
#define IDLE_RELEASE_MASK 0b001               // bit0 = J1, bit1 = J2, bit2 = J3 (ÖNERİ: yalnız J1)
#endif
constexpr uint32_t IDLE_WAKE_MS = 2;          // EN açıldıktan sonra ilk adıma kadar bekleme

// ---------------------------------------------------------------
// GÜÇ KESİNTİSİ SONRASI (NVS'e son poz)
// ---------------------------------------------------------------
constexpr uint32_t POSE_SAVE_MS  = 5000;   // duruşta en sık bu aralıkla yazılır (flash ömrü)
constexpr float    POSE_SAVE_DEG = 0.5f;   // bu kadar değişmeden yazılmaz

// ---------------------------------------------------------------
// GRIPPER (fw0.11) - varsayılan derlemede KAPALI, `esp32dev-gripper` profilinde açık
// ---------------------------------------------------------------
// Varsayılan firmware gripper'sız derlenir: komutlar ERR NO_GRIPPER döner, telemetri eskisiyle aynıdır.
// Gripper profili: `pio run -e esp32dev-gripper -t upload` (kaynakta değişiklik gerekmez).
// Konum = açıklık yüzdesi: 0 = tam kapalı, 100 = tam açık. Ayrıntı: CLAUDE.md "Gripper" bölümü.
//
// Mekanizma (Berke, 16 Ara 2026): MakerWorld "Robotic gripper with MG90S", kremayer-pinyon,
// tek MG90S servo, pinyon 24 diş (dış çap 18.2 mm, modül ~0.7). Arduino Leonardo'da
// Servo.attach(pin, 500, 2400) ile ölçüldü: 40° tam açık, 180° tam kapalı. Kapalı uç 175° alındı:
// 180°'de mekanizma dayanır, servo boşuna zorlanır ve ısınır.
#define GRIPPER_NONE    0
#define GRIPPER_SERVO   1                     // hobi servo (MG90S), 50 Hz PWM
#define GRIPPER_STEPPER 2                     // yer ayrıldı, sürücüsü henüz yazılmadı
#ifndef GRIPPER_TYPE
#define GRIPPER_TYPE GRIPPER_NONE
#endif
static_assert(GRIPPER_TYPE == GRIPPER_NONE || GRIPPER_TYPE == GRIPPER_SERVO,
              "GRIPPER_TYPE: yalnizca NONE (0) ve SERVO (1) yazildi; STEPPER surucusu henuz yok");
constexpr bool GRIPPER_ENABLED = GRIPPER_TYPE != GRIPPER_NONE;

// Sinyal pini: GPIO32 (joystick sökülünce boşaldı; Berke'nin kartında GPIO16/22 yok, 17 Ara 2026). Açılış
// (strapping) pini değil, çıkış verebilir (34-39 yalnız giriş). Servo beslemesi AYRI 5 V regülatörden,
// GND'ler ortak. ESP32'nin 3.3 V sinyali MG90S için yeterli.
#ifndef GRIPPER_PIN
#define GRIPPER_PIN 32
#endif
// Servo açısı -> darbe: Arduino Servo.attach(pin, 500, 2400) ile aynı eşleme (0° = 500 µs, 180° = 2400 µs),
// böylece Leonardo'da bulunan açılar ESP32'de aynen geçerli.
constexpr float GRIPPER_SERVO_US_0DEG   = 500.0f;
constexpr float GRIPPER_SERVO_US_180DEG = 2400.0f;
constexpr uint16_t gripperDegToUs(float deg) {
  return (uint16_t)(GRIPPER_SERVO_US_0DEG + deg * (GRIPPER_SERVO_US_180DEG - GRIPPER_SERVO_US_0DEG) / 180.0f + 0.5f);
}
// Uç açılar (derece). HMI Ayarlar > Gripper'dan çalışırken de değişir (GRIPCAL, µs; RAM'de, açılışta
// HMI tekrar gönderir). Kapalı > açık olabilir (bu mekanizmada öyle: açık 40°, kapalı 175°).
#ifndef GRIPPER_OPEN_DEG
#define GRIPPER_OPEN_DEG 40
#endif
#ifndef GRIPPER_CLOSED_DEG
#define GRIPPER_CLOSED_DEG 175
#endif
static_assert(GRIPPER_OPEN_DEG >= 0 && GRIPPER_OPEN_DEG <= 180 && GRIPPER_CLOSED_DEG >= 0 &&
              GRIPPER_CLOSED_DEG <= 180, "GRIPPER_OPEN_DEG / GRIPPER_CLOSED_DEG 0..180 olmali");
constexpr uint16_t GRIPPER_CLOSED_US    = gripperDegToUs(GRIPPER_CLOSED_DEG);   // 2347
constexpr uint16_t GRIPPER_OPEN_US      = gripperDegToUs(GRIPPER_OPEN_DEG);     // 922
constexpr uint16_t GRIPPER_US_MIN       = 500;    // GRIPCAL kabul aralığı = servonun 0..180°'si
constexpr uint16_t GRIPPER_US_MAX       = 2400;
constexpr uint16_t GRIPPER_US_MIN_SPAN  = 200;    // kapalı-açık en az bu kadar ayrı (~19°)
static_assert(GRIPPER_CLOSED_US > GRIPPER_OPEN_US ? GRIPPER_CLOSED_US - GRIPPER_OPEN_US >= GRIPPER_US_MIN_SPAN
                                                  : GRIPPER_OPEN_US - GRIPPER_CLOSED_US >= GRIPPER_US_MIN_SPAN,
              "GRIPPER_OPEN_DEG ile GRIPPER_CLOSED_DEG en az ~19 derece ayri olmali");
constexpr uint32_t GRIPPER_PWM_HZ       = 50;
constexpr uint8_t  GRIPPER_LEDC_CH      = 0;      // FastAccelStepper LEDC kullanmaz (MCPWM/PCNT + RMT)
constexpr uint8_t  GRIPPER_LEDC_BITS    = 16;
// Servo darbesi (gripper ve J4) en fazla PWM çerçevesi başına bir kez güncellenir (fw0.15). Eskiden her loop'ta
// (~1 ms) ledcWrite çağrılıyordu: servo bir çerçevede ancak bir darbe görür, sık güncelleme yalnız yük getirir.
constexpr uint32_t SERVO_FRAME_MS       = 1000 / GRIPPER_PWM_HZ;   // 20 ms
// Hız sınırı (%/s). fw0.15: 100 -> 400 (tam strok 0.25 sn, MG90S'nin kendi hızına yakın). Eski 100 %/s'de
// darbe her 20 ms'de yalnız ~28 µs, son %20'de ~7 µs ilerliyordu: servo ölü bandında takılıp yavaş ve kesik
// gidiyordu (Berke, 18 Ara: "tak tak" kapanmıyor).
#ifndef GRIPPER_SPEED_PCT_S
#define GRIPPER_SPEED_PCT_S 400.0f            // tam açma/kapama 0.25 sn
#endif
// Yavaş temas: GRIP p v ile tam hızdan YAVAŞ bir hız istenince (ör. "Tut"), kapanırken hedefe son
// GRIPPER_SLOW_ZONE_PCT kala hız GRIPPER_SLOW_PCT_S'ye düşer. Hızsız GRIP p (Aç/Kapat) tam hızda, yavaşlamadan gider.
constexpr float GRIPPER_SLOW_ZONE_PCT   = 20.0f;
constexpr float GRIPPER_SLOW_PCT_S      = 25.0f;
constexpr float GRIPPER_SPEED_MIN_PCT_S = 5.0f;   // GRIP p v: v bu ile GRIPPER_SPEED_PCT_S arası

// ---------------------------------------------------------------
// J4 BİLEK SERVOSU (fw0.12) - varsayılan derlemede KAPALI, `esp32dev-gripper` profilinde açık
// ---------------------------------------------------------------
// Montaj (Berke, 16 Ara 2026, Montaj1.STEP): MG996R, J3'ten çıkan ön kolun ucunda; J4 ön kolun KENDİ
// ekseni etrafında döner (roll) ve gripper'ı çevirir. Ekseni J3 eksenini keser; J3 ekseninden servo mil
// ucuna ~256 mm. Uç konumu J4'e bağlı değildir, yalnız gripper'ın yönü değişir.
// Konum = derece; 0 = servonun orta noktası (1500 µs). Açı -> darbe: J4_US_CENTER + açı * J4_US_PER_DEG.
// MG996R ~180° döner: 500..2500 µs ≈ -90..+90°. Sınırlar ÖNERİ (kablo ve gripper çarpmasına göre daralt).
#ifndef J4_SERVO
#define J4_SERVO 0                            // 1 = MG996R J4 servosu sürülür
#endif
constexpr bool J4_ENABLED = J4_SERVO != 0;
// Sinyal pini: GPIO23 (Berke'nin kartında GPIO16 yok, 17 Ara 2026); boşta ve açılış (strapping) pini değil. Servo beslemesi AYRI 5-6 V regülatörden
// (MG996R kalkışta ~2.5 A çeker; gripper ile aynı hat olabilir), GND'ler ortak.
#ifndef J4_PIN
#define J4_PIN 23
#endif
#ifndef J4_MIN_DEG
#define J4_MIN_DEG -90
#endif
#ifndef J4_MAX_DEG
#define J4_MAX_DEG 90
#endif
constexpr float    J4_US_CENTER_DEFAULT = 1500.0f;  // 0° darbesi; J4CAL ile kaydırılır (servo kolu dişe denk gelmezse)
constexpr float    J4_US_PER_DEG        = 2000.0f / 180.0f;   // 11.11 µs/° (500..2500 µs = 180°)
constexpr uint16_t J4_US_MIN            = 500;     // servoya giden darbe hiçbir ayarda bunun dışına çıkmaz
constexpr uint16_t J4_US_MAX            = 2500;
constexpr uint16_t J4_CENTER_MIN        = 1200;    // J4CAL kabul aralığı (orta nokta ±300 µs ≈ ±27°)
constexpr uint16_t J4_CENTER_MAX        = 1800;
constexpr float    J4_SPAN_MIN_DEG      = 10.0f;   // J4CAL: min-max en az bu kadar ayrı
static_assert(J4_MIN_DEG < J4_MAX_DEG && J4_MIN_DEG >= -90 && J4_MAX_DEG <= 90, "J4_MIN_DEG/J4_MAX_DEG -90..90");
// Hız sınırı (°/s, %100 hızda; SPEED çarpanıyla ölçeklenir). MG996R yüksüz ~0.17 s/60° (350 °/s):
// sınır olmasa gripper ve tutulan nesne savrulur.
#ifndef J4_MAX_VEL_DEG_S
#define J4_MAX_VEL_DEG_S 180.0f               // fw0.15: 60 -> 180 (60'ta darbe 20 ms'de 13 µs, servo kesik gidiyordu)
#endif
constexpr float    J4_VEL_MIN_DEG_S = 1.0f;         // J4 a v: v aralığı 1..J4_MAX_VEL_DEG_S
constexpr uint8_t  J4_LEDC_CH       = 1;            // kanal 0 gripper'da; ikisi de 50 Hz, 16 bit (aynı zamanlayıcı)

// ---------------------------------------------------------------
// J5 / J6 BİLEK SERVOLARI (fw0.16) - bilek modülü v3.1, `esp32dev-6eksen` profilinde açık
// ---------------------------------------------------------------
// Bilek modülü v3.1 (Berke, 22 Ara 2026; robot-kol/bilek-modulu/v3.1): J4 kornasına bağlı J5 gövdesinde J5
// (eğilme) MG996R'si, J5 kornasına bağlı J6 gövdesinde J6 (dönme) MG996R'si. J5 ekseni J4 servo üstünden
// 41 mm yukarıda J4 eksenini keser; J6 ekseni J5 ekseni boyunca 66.25 mm kaçık, J5'i keser. Kinematik HMI'de
// (hmi/robot_hmi/kinematics.py); firmware yalnız açıları sürer. Açı, darbe, hız, CAL ve güvenlik J4 ile aynı.
// J5 ±180° mekanik olarak çarpmıyor; sınır servonun 180°'si. J56_SERVO için J4_SERVO de açık olmalı.
#ifndef J56_SERVO
#define J56_SERVO 0                           // 1 = J5 ve J6 servoları da sürülür
#endif
static_assert(!(J56_SERVO && !J4_SERVO), "J56_SERVO=1 icin J4_SERVO=1 gerekir");
constexpr bool J56_ENABLED = J56_SERVO != 0;
// J5: kontrol kartı v0.3'teki J5 servo başlığı (GPIO17). J6: GPIO4 (fw0.17, kart v0.4'te J6 başlığı; eskiden
// GPIO5'ti: strapping pini açılışta kısa PWM verip servoyu seğirtebiliyordu, E-STOP GPIO34'e taşındı). Başka pin: -DJ6_PIN=..
#ifndef J5_PIN
#define J5_PIN 17
#endif
#ifndef J6_PIN
#define J6_PIN 4
#endif
#ifndef J5_MIN_DEG
#define J5_MIN_DEG -90
#endif
#ifndef J5_MAX_DEG
#define J5_MAX_DEG 90
#endif
#ifndef J6_MIN_DEG
#define J6_MIN_DEG -90
#endif
#ifndef J6_MAX_DEG
#define J6_MAX_DEG 90
#endif
static_assert(J5_MIN_DEG < J5_MAX_DEG && J5_MIN_DEG >= -90 && J5_MAX_DEG <= 90, "J5_MIN_DEG/J5_MAX_DEG -90..90");
static_assert(J6_MIN_DEG < J6_MAX_DEG && J6_MIN_DEG >= -90 && J6_MAX_DEG <= 90, "J6_MIN_DEG/J6_MAX_DEG -90..90");
constexpr uint8_t J5_LEDC_CH = 2;             // kanal 2-3 ikinci LEDC zamanlayıcısı; yine 50 Hz, 16 bit
constexpr uint8_t J6_LEDC_CH = 3;
// Sürülen bilek servosu sayısı: 0 (yok), 1 (J4), 3 (J4, J5, J6). Dizilerde sıra J4, J5, J6.
constexpr int WRIST_SERVOS = J56_ENABLED ? 3 : (J4_ENABLED ? 1 : 0);
