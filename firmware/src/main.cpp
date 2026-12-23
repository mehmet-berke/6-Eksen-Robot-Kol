// 6 Eksen Robot Kol - ESP32 firmware iskeleti
// PROTOTİP 1: 3x step (J1..J3, TMC2209 STEP/DIR). Gripper: config.h GRIPPER_TYPE, J4 bilek servosu:
// config.h J4_SERVO (ikisi de varsayılan kapalı, `esp32dev-gripper` profilinde açık).
// Haberleşme: USB seri, 115200, satır tabanlı ASCII (bkz. CLAUDE.md)
#include <Arduino.h>
#include <FastAccelStepper.h>
#include <Preferences.h>
#include "config.h"
#include "gripper.h"
#include "j4.h"

// MOVING = MOVEJ sürüyor, JOGGING = jog veya jog sonrası yavaşlama
enum State : uint8_t { ST_NEEDS_HOME, ST_READY, ST_MOVING, ST_JOGGING, ST_FAULT_COMM, ST_FAULT_DRV, ST_ESTOP };
static const char* STATE_NAME[] = {"NEEDS_HOME", "READY", "MOVING", "JOGGING", "FAULT_COMM", "FAULT_DRV", "ESTOP"};

static FastAccelStepperEngine engine;
static FastAccelStepper* st[3];

static State state = ST_NEEDS_HOME;
static bool homed = false;          // ZERO komutu alındı mı
static bool motorsEnabled = false;
static bool moveActive = false;     // MOVEJ sürüyor
static uint8_t speedPct = 100;
static uint32_t lastHbMs = 0;
static bool hbSeen = false;
static uint32_t tlmPeriodMs = 0;
static uint32_t lastTlmMs = 0;

static float jogVel[3] = {0};              // -1..1
static uint32_t jogEndMs[3] = {0};
static bool limitWarned[3] = {false};      // yavaşlama bandı uyarısı bir kez verilir

// ---------------- Boşta sürücü bırakma (fw0.10, bkz. config.h) ----------------
// Akım test yazılımı BOOT satırında kendini belli eder (hangi imajın yüklü olduğu arayüzde görünsün).
#if IDLE_RELEASE_MS > 0
#define BOOT_TAG " akim-test"
#else
#define BOOT_TAG ""
#endif
static bool released[3] = {false};         // EN bırakıldı (motorsEnabled hâlâ 1: mantıksal olarak açık)
static uint32_t idleSince[3] = {0};

// ---------------- Hareket gözetimi (adım kaybı / sürücü arızası) ----------------
// Enkoder yok: tek ölçüt kütüphanenin kendi konumu ve hareketin beklenen süresi.
static bool moveWatch = false;             // MOVEJ hedefleri izleniyor
static int32_t moveTarget[3] = {0};
static uint32_t moveDeadlineMs = 0;
static uint32_t diagSince[3] = {0};
static bool diagSeen[3] = {false};

// ---------------- Güç kesintisi sonrası (NVS) ----------------
static Preferences nvs;
static float lastPose[3] = {0, 0, 0};      // NVS'teki poz (açılışta okunur)
static bool lastClean = true;              // düzgün duruşta mı kapandı
static bool lastHomed = false;
static float savedPose[3] = {0, 0, 0};
static bool savedClean = true, savedHomed = false;
static uint32_t nextPoseSaveMs = 0;

// ---------------- Gripper (fw0.11, bkz. config.h ve gripper.h) ----------------
// Konum = açıklık yüzdesi (0 kapalı, 100 açık). Hedefe hız sınırıyla gidilir (gripperService).
// Her duruş (STOP, ESTOP, arıza, EN 0, HB kesintisi) gripper'ı bulunduğu yerde dondurur ve TUTAR:
// nesne düşmez. Serbest bırakmak yalnızca açık GRIPOFF komutuyla (kilitliyken de çalışır).
// Nesneyi ezmeden tutmak (MG90S'de konum/akım geri bildirimi yok): kapanış hedefe yaklaşınca yavaşlar,
// GRIPHOLD gripper'ı o anki açıklıkta dondurur. HMI "Tut" butonu basılıyken yavaş kapatır, bırakınca
// GRIPHOLD gönderir; program adımı ise öğretilen açıklığa (nesne genişliği) kapanır, tam kapanmaz.
#if GRIPPER_TYPE == GRIPPER_SERVO
#define GRIP_TAG " gripper-servo"
#else
#define GRIP_TAG ""
#endif
static bool gripOn = false;                // darbe veriliyor (servo tutuyor)
static float gripPos = -1;                 // komut edilen anlık açıklık %; -1 = bilinmiyor (bırakılmış)
static float gripTarget = -1;
static uint32_t gripLastMs = 0;
static float gripSpeed = GRIPPER_SPEED_PCT_S;   // bu hareketin hızı (%/s)
static uint16_t gripClosedUs = GRIPPER_CLOSED_US, gripOpenUs = GRIPPER_OPEN_US;

static void gripperOut() {
  grip_hw::writeUs(gripClosedUs + (gripOpenUs - (float)gripClosedUs) * gripPos / 100.0f);
}

static void gripperSet(float pct, float speed) {
  gripSpeed = speed;
  if (!gripOn) {                           // bırakılmışken konum bilinmiyor: servo hedefe kendi hızıyla gider
    gripPos = pct;
    gripOn = true;
  }
  gripTarget = pct;
  gripLastMs = millis() - SERVO_FRAME_MS;  // ilk adım beklemeden: bir sonraki loop'ta yola çıkar
  gripperOut();
}

static void gripperHold() { if (gripOn) gripTarget = gripPos; }

static void gripperRelease() {
  grip_hw::release();
  gripOn = false;
  gripPos = gripTarget = -1;
}

static void gripperService(uint32_t now) {
  int32_t dt = (int32_t)(now - gripLastMs);
  if (!GRIPPER_ENABLED || !gripOn || gripPos == gripTarget || dt < (int32_t)SERVO_FRAME_MS) return;
  gripLastMs = now;
  float d = gripTarget - gripPos;
  bool slow = gripSpeed < GRIPPER_SPEED_PCT_S && d < 0 && -d <= GRIPPER_SLOW_ZONE_PCT;   // yalnız yavaş istenen kapanış
  float v = slow ? fminf(gripSpeed, GRIPPER_SLOW_PCT_S) : gripSpeed;
  float stepPct = v * dt / 1000.0f;
  gripPos = fabsf(d) <= stepPct ? gripTarget : gripPos + (d > 0 ? stepPct : -stepPct);
  gripperOut();
}

static char gripState() { return !gripOn ? 'R' : gripPos != gripTarget ? 'M' : 'H'; }

// ---------------- Bilek servoları J4 (fw0.12), J5 ve J6 (fw0.16) (bkz. config.h ve j4.h) ----------------
// Konum = derece (0 = servo ortası). Hedefe hız sınırıyla gidilir (wrService); servo kendi hızında
// (MG996R ~350 °/s) dönmez. Step eksenlerinden bağımsızdır: referans (ZERO) ve EN gerekmez, servo ayrı
// beslenir. Her duruş (STOP, ESTOP, arıza, EN 0, HB kesintisi) bilek servolarını bulundukları açıda
// dondurur ve TUTAR. Açılışta serbesttir (darbe yok); ilk komutta servo hedefe KENDİ hızıyla gider (konumu
// bilinmez). Serbest bırakmak yalnızca J4OFF / J5OFF / J6OFF ile (kilitliyken de çalışır).
// Dizilerde i = 0 J4, 1 J5, 2 J6; yalnız i < WRIST_SERVOS olanlar derlemededir.
#if J4_SERVO
#define J4_TAG " j4-servo"
#else
#define J4_TAG ""
#endif
#if J56_SERVO
#define J56_TAG " j56-servo"
#else
#define J56_TAG ""
#endif
struct WristServo {
  bool on;                 // darbe veriliyor (servo tutuyor)
  float pos, target;       // komut edilen anlık açı ve hedef (°); on değilse anlamsız
  uint32_t lastMs;
  float speed;             // bu hareketin hızı (°/s, çarpan uygulanmadan)
  float jogVel;            // JOG 4..6: -1..1 (dead-man)
  uint32_t jogEndMs;
  float centerUs, mn, mx;  // J?CAL ile değişir
};
static const float WR_MIN[3] = {J4_MIN_DEG, J5_MIN_DEG, J6_MIN_DEG};   // derleme sınırları (CAL bunların içinde)
static const float WR_MAX[3] = {J4_MAX_DEG, J5_MAX_DEG, J6_MAX_DEG};
static WristServo wr[3] = {
  {false, 0, 0, 0, J4_MAX_VEL_DEG_S, 0, 0, J4_US_CENTER_DEFAULT, J4_MIN_DEG, J4_MAX_DEG},
  {false, 0, 0, 0, J4_MAX_VEL_DEG_S, 0, 0, J4_US_CENTER_DEFAULT, J5_MIN_DEG, J5_MAX_DEG},
  {false, 0, 0, 0, J4_MAX_VEL_DEG_S, 0, 0, J4_US_CENTER_DEFAULT, J6_MIN_DEG, J6_MAX_DEG},
};

static void wrOut(int i) { j4_hw::writeUs(i, wr[i].centerUs + wr[i].pos * J4_US_PER_DEG); }

static void wrSet(int i, float deg, float speed) {
  WristServo &w = wr[i];
  w.speed = speed;
  w.jogVel = 0;
  if (!w.on) { w.pos = deg; w.on = true; }   // konum bilinmiyor: servo hedefe kendi hızıyla gider
  w.target = deg;
  w.lastMs = millis() - SERVO_FRAME_MS;      // ilk adım beklemeden
  wrOut(i);
}

static void wrHold(int i) { if (wr[i].on) wr[i].target = wr[i].pos; wr[i].jogVel = 0; }
static void wrHoldAll() { for (int i = 0; i < WRIST_SERVOS; i++) wrHold(i); }

static void wrRelease(int i) {
  j4_hw::release(i);
  wr[i].on = false;
  wr[i].jogVel = 0;
}

static void wrService(uint32_t now) {
  for (int i = 0; i < WRIST_SERVOS; i++) {
    WristServo &w = wr[i];
    if (!w.on) continue;
    if (w.jogVel != 0 && (int32_t)(w.jogEndMs - now) <= 0) wrHold(i);     // dead-man: tik gelmedi, dur
    int32_t dt = (int32_t)(now - w.lastMs);
    if (w.pos == w.target) { w.lastMs = now; continue; }
    if (dt < (int32_t)SERVO_FRAME_MS) continue;          // çerçevede bir güncelleme yeter
    w.lastMs = now;
    float d = w.target - w.pos;
    float stepDegs = w.speed * (speedPct / 100.0f) * dt / 1000.0f;
    w.pos = fabsf(d) <= stepDegs ? w.target : w.pos + (d > 0 ? stepDegs : -stepDegs);
    wrOut(i);
  }
}

// JOG 4..6 v [ttl]: hedef sınıra konur, hız |v| ile ölçeklenir; TTL dolunca olduğu yerde durur.
static void wrJog(int i, float v, uint32_t ttl, uint32_t now) {
  WristServo &w = wr[i];
  v = constrain(v, -1.0f, 1.0f);
  if (v == 0) { wrHold(i); return; }
  w.speed = fmaxf(J4_VEL_MIN_DEG_S, fabsf(v) * J4_MAX_VEL_DEG_S);
  w.target = v > 0 ? w.mx : w.mn;
  w.jogVel = v;
  w.jogEndMs = now + min(ttl, JOG_TTL_MAX_MS);
  if (w.lastMs == 0 || (int32_t)(now - w.lastMs) > 100) w.lastMs = now;
}

static char wrState(int i) { return !wr[i].on ? 'R' : wr[i].pos != wr[i].target ? 'M' : 'H'; }

// "J4" / "J5" / "J6" (+ son ek) -> 0..2, değilse -1. Derlemede olmayan eksen de tanınır (NO_J5 yanıtı için).
static int wrIndex(const char* cmd, const char* suffix) {
  if (cmd[0] != 'J' || cmd[1] < '4' || cmd[1] > '6' || strcmp(cmd + 2, suffix)) return -1;
  return cmd[1] - '4';
}

static void reply(bool ok, const char* msg);

static void wrErr(const char* what, int i) {
  char b[16];
  snprintf(b, sizeof(b), what, i + 4);
  reply(false, b);
}

static bool jogActive(uint32_t now) {
  for (int i = 0; i < 3; i++) if (jogVel[i] != 0 && (int32_t)(jogEndMs[i] - now) > 0) return true;
  return false;
}

// ---------------- Yörünge durumu ----------------
// Noktaların tamamı hareket başlamadan yüklenir ve denetlenir: yolda veri kesilmesi hareketi bozmaz.
enum TrajPhase : uint8_t { TR_IDLE, TR_LOADING, TR_PRIME, TR_RUN };
static TrajPhase trajPhase = TR_IDLE;
static float traj[TRAJ_MAX][3];
static int trajN = 0, trajCount = 0;
static float trajDt = 0.05f;               // s
static float trajT = 0, trajRate = 1;      // yörünge zamanı ve zaman çarpanı
static bool trajHold = false, trajKicked = false, trajLast = false;
static bool slicePending[3] = {false};
static int32_t sliceTarget[3] = {0};
static int32_t sliceDebt[3] = {0};
static int slicesQueued = 0;
static int primeStep = 0;
// FastAccelStepper, forceStop() sonrası rampa çalışana dek zamanlı komutları sessizce yok sayar.
static bool needPrime = false;

static bool trajActive() { return trajPhase == TR_PRIME || trajPhase == TR_RUN; }

static bool anyRunning() {
  if (trajActive()) return true;
  for (int i = 0; i < 3; i++) if (st[i]->isRunning()) return true;
  return false;
}

static float stepDeg(int i) { return st[i]->getCurrentPosition() / stepsPerDeg(i); }
static int32_t degToSteps(int i, float deg) { return (int32_t)lroundf(deg * stepsPerDeg(i)); }

static void stopAll(bool hard) {
  bool tr = trajActive();
  for (int i = 0; i < 3; i++) {
    if (hard && tr) st[i]->forceStopAndNewPosition(st[i]->getCurrentPosition());   // zamanlı kuyruğu da boşaltır
    else if (hard) st[i]->forceStop();
    else if (!tr) st[i]->stopMove();
    jogVel[i] = 0;
  }
  if (hard) needPrime = true;
  gripperHold();                                     // gripper bulunduğu yerde durur ve tutar
  wrHoldAll();                                       // bilek servoları da bulundukları açıda durur ve tutar
  moveWatch = false;                                 // iptal edilen hareket adım kaybı sayılmaz
  if (tr && !hard && trajPhase == TR_RUN) trajHold = true;   // yol üstünde kalarak yavaşla
  else trajPhase = TR_IDLE;
  moveActive = false;
}

// Enkoder yok: konumun güvenilmez olduğu her durumda referans düşürülür.
static void loseReference(const char* why) {
  if (!homed) return;
  homed = false;
  Serial.printf("WARN HOME_LOST %s\n", why);
}

// ---------------- Güç kesintisi sonrası güvenli başlatma ----------------
// Enkoder yok: poz yalnızca bilgi olarak saklanır, referans kendiliğinden geri GELMEZ.
// clean=1: kol duruyordu, poz güvenilir. clean=0: enerji hareket/tork sırasında kesildi (kol kaymış olabilir).
static void savePose(bool clean) {
  if (!clean) {                                      // hareket başladı: yalnızca bayrak, her turda yazma yok
    if (!savedClean) return;
    savedClean = false;
    nvs.putBool("clean", false);
    return;
  }
  float p[3] = {stepDeg(0), stepDeg(1), stepDeg(2)};
  bool changed = !savedClean || savedHomed != homed;
  for (int i = 0; i < 3; i++) if (fabsf(p[i] - savedPose[i]) > POSE_SAVE_DEG) changed = true;
  if (!changed) return;
  nvs.putBytes("pose", p, sizeof p);
  nvs.putBool("clean", true);
  nvs.putBool("homed", homed);
  for (int i = 0; i < 3; i++) savedPose[i] = p[i];
  savedClean = true;
  savedHomed = homed;
}

static void setEnable(bool on) {
  if (!on) {
    if (homed) savePose(false);                     // tork kalkıyor: saklı poz güvenilmez
    stopAll(true);
    if (motorsEnabled) loseReference("DISABLED");   // tork yok: kol kayabilir
  }
  motorsEnabled = on;
  uint32_t now = millis();
  for (int i = 0; i < 3; i++) {
    digitalWrite(EN_PIN[i], on ? LOW : HIGH);   // aktif LOW
    released[i] = false;
    idleSince[i] = now;
  }
}

// Hareket komutundan ÖNCE çağrılır: bırakılmış eklemin sürücüsü açılır, sonra adım gelir.
static void wakeJoint(int j) {
  idleSince[j] = millis();
  if (!released[j] || !motorsEnabled) return;
  released[j] = false;
  digitalWrite(EN_PIN[j], LOW);
  delay(IDLE_WAKE_MS);
}

static void wakeAll() { for (int i = 0; i < 3; i++) wakeJoint(i); }

// Boşta kalan (ve IDLE_RELEASE_MASK'ta açık) eklemin EN'i IDLE_RELEASE_MS sonra bırakılır.
static void idleService(uint32_t now) {
  bool busy = moveActive || trajActive();
  for (int j = 0; j < 3; j++) {
    if (!motorsEnabled || busy || st[j]->isRunning() || jogVel[j] != 0) { idleSince[j] = now; continue; }
    if (IDLE_RELEASE_MS == 0 || !((IDLE_RELEASE_MASK >> j) & 1) || released[j]) continue;
    if ((int32_t)(now - idleSince[j]) < (int32_t)IDLE_RELEASE_MS) continue;
    released[j] = true;
    digitalWrite(EN_PIN[j], HIGH);
  }
}

// Rampa: yamuk hız profili + kalkış ve duruşta S eğrisi. İvme ACC_RISE_S içinde 0'dan tam değere çıkar
// (duruşta tersi). FastAccelStepper bunu adım sayısıyla ister: s_h = a * T^2 / 6 (a adım/s², T = ACC_RISE_S).
static void applySpeed(int i, float degPerSec, float accDegS2) {
  // mHz: MoveJ'de az giden eksenin hızı birkaç adım/s olabilir; tam Hz'e kesmek (ör. 1,9 -> 1)
  // o ekseni yarı hızda yürütüp varışı ~2 kat geciktirir, MOTION_TIMEOUT'a kadar gidebilir.
  uint32_t mhz = (uint32_t)max(1000.0f, ceilf(degPerSec * stepsPerDeg(i) * 1000.0f));
  float acc = max(1.0f, ceilf(accDegS2 * stepsPerDeg(i)));
  st[i]->setSpeedInMilliHz(mhz);
  st[i]->setAcceleration((uint32_t)acc);
  st[i]->setLinearAcceleration((uint32_t)lroundf(acc * ACC_RISE_S * ACC_RISE_S / 6.0f));
}

static void triggerEstop(const char* why) {
  bool wasRunning = anyRunning();
  stopAll(true);                 // P0: anında dur (tork tutulur)
  state = ST_ESTOP;
  if (homed) savePose(false);            // rampasız duruş: saklı poz güvenilmez
  Serial.printf("ALARM ESTOP %s\n", why);
  if (wasRunning) loseReference("ESTOP");   // rampasız duruşta adım kaçabilir
}

// Fiziksel buton motorların 24 V'unu da keser: kol tutulmaz ve kayabilir. Dururken bile referans
// silinir; sürücüler kapatılır ki 24 V geri gelince kendiliğinden enerjilenmesinler.
static void triggerHwEstop() {
  stopAll(true);
  loseReference("HW_ESTOP");
  setEnable(false);
  state = ST_ESTOP;
  Serial.println("ALARM ESTOP HW");
}

static void triggerCommFault() {
  stopAll(false);                // kontrollü duruş, tork tutulur
  state = ST_FAULT_COMM;
  Serial.println("ALARM FAULT_COMM_TIMEOUT");
}

// Sürücü/motor arızası ve adım kaybı: kontrollü duruş, kilitli alarm, referans silinir.
static void triggerFault(const char* code, int joint) {
  stopAll(false);
  state = ST_FAULT_DRV;
  Serial.printf("ALARM %s J%d\n", code, joint + 1);
  loseReference(code);
}

static bool latched() { return state == ST_ESTOP || state == ST_FAULT_COMM || state == ST_FAULT_DRV; }

// ---------------- Jog ----------------
// Homing sonrası jog, limite giden bir konum hareketidir: rampa üreteci limitte tam durur, aşmaz.
static void setJog(int j, float v, uint32_t ttl, uint32_t now, float accScale = 1.0f) {
  v = constrain(v, -1.0f, 1.0f);
  if (homed && ((v > 0 && stepDeg(j) >= MAX_DEG[j]) || (v < 0 && stepDeg(j) <= MIN_DEG[j]))) {
    st[j]->stopMove(); jogVel[j] = 0; return;
  }
  ttl = min(ttl, JOG_TTL_MAX_MS);
  jogVel[j] = v;
  jogEndMs[j] = now + ttl;
  if (v == 0) { st[j]->stopMove(); return; }
  wakeJoint(j);
  float pct = speedPct / 100.0f;
  // Yavaşlama bandı: limitin son LIMIT_SLOW_DEG derecesinde hız kısılır (duvara dayanmak yerine süzülerek durur)
  float slow = 1.0f;
  if (homed) {
    float rem = v > 0 ? MAX_DEG[j] - stepDeg(j) : stepDeg(j) - MIN_DEG[j];
    if (rem < LIMIT_SLOW_DEG[j]) {
      slow = max(LIMIT_SLOW_MIN, rem / LIMIT_SLOW_DEG[j]);
      if (!limitWarned[j]) { limitWarned[j] = true; Serial.printf("WARN LIMIT_NEAR J%d\n", j + 1); }
    } else limitWarned[j] = false;
  }
  // İvme hız çarpanıyla küçülmez: düşük hızda bırakınca kısa mesafede durur (%25'te ~1°, fw0.13'te ~0.5°)
  applySpeed(j, fabsf(v) * MAX_VEL_DEG_S[j] * pct * slow, MAX_ACC_DEG_S2[j] * accScale);
  if (homed) st[j]->moveTo(degToSteps(j, v > 0 ? MAX_DEG[j] : MIN_DEG[j]));
  else if (v > 0) st[j]->runForward();
  else st[j]->runBackward();
}

static void jogService(uint32_t now) {
  for (int j = 0; j < 3; j++) {
    if (jogVel[j] == 0) continue;
    if ((int32_t)(jogEndMs[j] - now) <= 0) { st[j]->stopMove(); jogVel[j] = 0; }
  }
}

// XYZ jog: üç eklem birlikte. Biri limitteyse hepsi durur (uç çizgiden sapmasın).
static void setJogV(const float* v, uint32_t ttl, uint32_t now) {
  float peak = 0;
  for (int j = 0; j < 3; j++) {
    peak = max(peak, fabsf(v[j]));
    if ((v[j] > 0 && stepDeg(j) >= MAX_DEG[j]) || (v[j] < 0 && stepDeg(j) <= MIN_DEG[j])) { stopAll(false); return; }
  }
  for (int j = 0; j < 3; j++)                           // ivme hızla orantılı: eklemler birlikte hızlanır/durur
    setJog(j, v[j], ttl, now, peak > 0 ? max(0.02f, fabsf(v[j]) / peak) : 1.0f);
}

// ---------------- Hata izleme ----------------
// Limit aşımı: konum artık güvenilmez (adım kaybı, elle zorlama, yanlış ZERO).
static void limitService() {
  if (!homed || latched()) return;
  for (int i = 0; i < 3; i++) {
    float d = stepDeg(i);
    if (d > MAX_DEG[i] + LIMIT_TRIP_DEG || d < MIN_DEG[i] - LIMIT_TRIP_DEG) { triggerFault("SOFT_LIMIT_TRIP", i); return; }
  }
}

// MOVEJ gözetimi: süre aşımı (motor dönmüyor/sürücü arızalı) ve bitişte hedefe varamama (adım kaybı).
static void moveService(uint32_t now) {
  if (!moveWatch || latched()) return;
  if (moveActive) {
    if ((int32_t)(now - moveDeadlineMs) <= 0) return;
    int j = 0;
    for (int i = 0; i < 3; i++) if (st[i]->isRunning()) { j = i; break; }
    moveWatch = false;
    triggerFault("MOTION_TIMEOUT", j);
    return;
  }
  moveWatch = false;
  for (int i = 0; i < 3; i++)
    if (labs(st[i]->getCurrentPosition() - moveTarget[i]) > (int32_t)(POS_ERR_TRIP_DEG * stepsPerDeg(i))) {
      triggerFault("STEP_MISMATCH", i);
      return;
    }
}

// TMC2209 DIAG: arıza/aşırı sıcaklıkta HIGH. Pin bağlı değilken profil kapalı (bkz. config.h).
static void diagService(uint32_t now) {
  if (!DRIVER_DIAG_ENABLED || latched()) return;
  for (int i = 0; i < 3; i++) {
    if (digitalRead(DIAG_PIN[i]) != HIGH) { diagSeen[i] = false; continue; }
    if (!diagSeen[i]) { diagSeen[i] = true; diagSince[i] = now; continue; }
    if ((int32_t)(now - diagSince[i]) < (int32_t)DIAG_DEBOUNCE_MS) continue;   // loop 1 ms'den sık koşar: işaretsiz fark taşmasın
    diagSeen[i] = false;
    setEnable(false);                                 // sürücü arızası: enerjiyi kes
    state = ST_FAULT_DRV;
    Serial.printf("ALARM DRIVER_FAULT J%d\n", i + 1);
    return;
  }
}

static void poseService(uint32_t now) {
  static bool wasMoving = false;
  if (!homed) return;                                 // referans yok: saklı poz korunur, üzerine yazılmaz
  if (anyRunning() || jogActive(now)) { wasMoving = true; savePose(false); return; }
  if (wasMoving) { wasMoving = false; nextPoseSaveMs = now; }
  if ((int32_t)(now - nextPoseSaveMs) < 0) return;
  nextPoseSaveMs = now + POSE_SAVE_MS;
  savePose(true);
}

static void reportLast() {
  Serial.printf("LAST %d %.2f %.2f %.2f homed=%d\n", lastClean ? 1 : 0,
                lastPose[0], lastPose[1], lastPose[2], lastHomed);
}

// ---------------- Komutlar ----------------
static void reply(bool ok, const char* msg = "") {
  Serial.printf("%s %s\n", ok ? "OK" : "ERR", msg);
}

static void doMoveJ(float* a, int n) {
  if (latched()) { reply(false, "LATCHED"); return; }
  if (!homed) { reply(false, "NOT_HOMED"); return; }
  if (!motorsEnabled) { reply(false, "DISABLED"); return; }
  if (n != 3) { reply(false, "ARGS"); return; }
  if (anyRunning()) { reply(false, "BUSY"); return; }
  for (int i = 0; i < 3; i++)                      // SafetyValidator: soft limit
    if (a[i] < MIN_DEG[i] || a[i] > MAX_DEG[i]) { reply(false, "SOFT_LIMIT"); return; }

  float pct = speedPct / 100.0f, dist[3], tMax = 0;
  for (int i = 0; i < 3; i++) {
    dist[i] = fabsf(a[i] - stepDeg(i));
    tMax = max(tMax, dist[i] / (MAX_VEL_DEG_S[i] * pct));
  }
  for (int i = 0; i < 3; i++) {
    if (dist[i] < 0.005f) continue;
    wakeJoint(i);
    float v = tMax > 0 ? dist[i] / tMax : MAX_VEL_DEG_S[i] * pct;   // aynı anda varış
    float scale = v / (MAX_VEL_DEG_S[i] * pct);
    applySpeed(i, v, MAX_ACC_DEG_S2[i] * pct * scale);
    st[i]->moveTo(degToSteps(i, a[i]));
    moveActive = true;
  }
  for (int i = 0; i < 3; i++) moveTarget[i] = degToSteps(i, a[i]);
  moveWatch = moveActive;
  moveDeadlineMs = millis() + (uint32_t)(tMax * 1000.0f * MOVE_TIMEOUT_FACTOR) + MOVE_TIMEOUT_EXTRA_MS;
  reply(true, "MOVEJ");
}

// ---------------- Yörünge (MoveL) ----------------
static float hermite(int k, float u, int j) {
  float p0 = traj[k][j], p1 = traj[k + 1][j];
  float m0 = k > 0 ? (p1 - traj[k - 1][j]) * 0.5f : 0.0f;
  float m1 = k + 2 < trajN ? (traj[k + 2][j] - p0) * 0.5f : 0.0f;
  float u2 = u * u, u3 = u2 * u;
  return (2 * u3 - 3 * u2 + 1) * p0 + (u3 - 2 * u2 + u) * m0 + (3 * u2 - 2 * u3) * p1 + (u3 - u2) * m1;
}

static void trajBegin(float* a, int n) {
  if (!homed) { reply(false, "NOT_HOMED"); return; }
  if (!motorsEnabled) { reply(false, "DISABLED"); return; }
  if (anyRunning()) { reply(false, "BUSY"); return; }
  if (n != 2 || a[0] < 2 || a[0] > TRAJ_MAX || a[1] < 20 || a[1] > 200) { reply(false, "ARGS"); return; }
  trajN = (int)a[0]; trajDt = a[1] / 1000.0f; trajCount = 0;
  trajPhase = TR_LOADING;
  reply(true, "TRAJ");
}

static void trajPoint(float* a, int n) {                  // TP i j1 j2 j3 (yanıt yalnızca hatada)
  if (trajPhase != TR_LOADING) return;                    // iptal edilmiş yükleme: sessizce at
  if (n != 4 || (int)a[0] != trajCount || trajCount >= trajN) { trajPhase = TR_IDLE; reply(false, "TRAJ_DATA"); return; }
  for (int i = 0; i < 3; i++)
    if (a[i + 1] < MIN_DEG[i] || a[i + 1] > MAX_DEG[i]) { trajPhase = TR_IDLE; reply(false, "SOFT_LIMIT"); return; }
  for (int i = 0; i < 3; i++) traj[trajCount][i] = a[i + 1];
  trajCount++;
}

static void trajRun() {
  if (trajPhase != TR_LOADING || trajCount != trajN) { trajPhase = TR_IDLE; reply(false, "TRAJ_DATA"); return; }
  if (anyRunning()) { trajPhase = TR_IDLE; reply(false, "BUSY"); return; }
  for (int i = 0; i < 3; i++) {
    if (fabsf(traj[0][i] - stepDeg(i)) > 0.1f) { trajPhase = TR_IDLE; reply(false, "TRAJ_START"); return; }
    float prev = 0;
    for (int k = 1; k <= trajN; k++) {                    // hız ve ivme denetimi (baş ve son hız 0)
      float d = k < trajN ? traj[k][i] - traj[k - 1][i] : 0;
      if (fabsf(d) / trajDt > MAX_VEL_DEG_S[i] * 1.05f ||
          fabsf(d - prev) / (trajDt * trajDt) > MAX_ACC_DEG_S2[i] * 1.25f + 2.0f) {
        trajPhase = TR_IDLE; reply(false, "TRAJ_SPEED"); return;
      }
      prev = d;
    }
  }
  wakeAll();                                              // yol üç eklemi birlikte sürer
  trajT = 0; trajRate = 1; trajHold = trajKicked = trajLast = false;
  for (int i = 0; i < 3; i++) { slicePending[i] = false; sliceDebt[i] = 0; }
  slicesQueued = 0;
  primeStep = needPrime ? 0 : 3;
  trajPhase = TR_PRIME;
  moveActive = true;
  reply(true, "TRUN");
}

// Sert duruş sonrası 1 mikro adım ileri-geri (0.003°) rampa ile: kütüphane kuyruğu yeniden kabul eder.
static void trajPrime() {
  for (int i = 0; i < 3; i++) if (st[i]->isRunning()) return;
  if (primeStep >= 2) { needPrime = false; trajPhase = TR_RUN; return; }
  for (int i = 0; i < 3; i++) {
    applySpeed(i, 1.0f, MAX_ACC_DEG_S2[i]);
    st[i]->moveTo(st[i]->getCurrentPosition() + (primeStep == 0 ? 1 : -1));
  }
  primeStep++;
}

static void trajService() {
  if (trajPhase == TR_PRIME) { trajPrime(); return; }
  if (trajPhase != TR_RUN) return;
  const uint32_t tick = TRAJ_SLICE_MS * (TICKS_PER_S / 1000);
  for (int guard = 0; guard < 8; guard++) {
    bool pending = false;
    for (int i = 0; i < 3; i++) {
      if (!slicePending[i]) continue;
      int32_t steps = sliceTarget[i] - st[i]->getPositionAfterCommandsCompleted();
      uint32_t actual = 0;
      uint32_t dur = tick + sliceDebt[i];                 // tamsayı yuvarlama farkı sonraki dilime eklenir
      // Dönüş tipi kütüphanede `enum class MoveTimedResultCode : int8_t`: int8_t'ye kendiliğinden çevrilmez.
      auto r = st[i]->moveTimed((int16_t)steps, dur, &actual, trajKicked);
      if (r == MOVE_TIMED_OK || r == MOVE_TIMED_EMPTY) { slicePending[i] = false; sliceDebt[i] = (int32_t)(dur - actual); }
      else if ((int8_t)r < 0) { triggerEstop("TRAJ"); return; }
      else pending = true;                                // kuyruk dolu: sonraki turda
    }
    if (pending) return;
    if (!trajKicked && (slicesQueued >= 3 || trajLast)) {  // üç eksenin kuyruğu dolu: birlikte başlat
      for (int i = 0; i < 3; i++) st[i]->moveTimed(0, 0, nullptr, true);
      trajKicked = true;
    }
    if (trajLast) {
      for (int i = 0; i < 3; i++) if (st[i]->isRunning()) return;
      trajPhase = TR_IDLE;
      return;
    }
    if (trajKicked) {
      bool low = false;
      for (int i = 0; i < 3; i++) if (!st[i]->hasTicksInQueue(TRAJ_AHEAD_MS * (TICKS_PER_S / 1000))) low = true;
      if (!low) return;
    }
    // sonraki dilim
    const float dt = TRAJ_SLICE_MS / 1000.0f, tEnd = (trajN - 1) * trajDt;
    if (trajHold) trajRate = max(0.0f, trajRate - TRAJ_HOLD_RATE * dt);
    trajT = min(tEnd, trajT + trajRate * dt);
    int k = min((int)(trajT / trajDt), trajN - 2);
    float u = min(1.0f, trajT / trajDt - k);
    for (int i = 0; i < 3; i++) {
      sliceTarget[i] = degToSteps(i, hermite(k, u, i));
      slicePending[i] = true;
    }
    if (trajT >= tEnd || trajRate <= 0) trajLast = true;
    slicesQueued++;
  }
}

static void handleLine(char* line) {
  uint32_t now = millis();
  char* cmd = strtok(line, " \t\r");
  if (!cmd) return;
  for (char* p = cmd; *p; p++) *p = toupper(*p);
  float arg[8]; int n = 0; bool argsOk = true;
  while (n < 8) {
    char* t = strtok(nullptr, " \t\r");
    if (!t) break;
    char* end;
    arg[n] = strtof(t, &end);
    if (*end || !isfinite(arg[n])) argsOk = false;      // "1O", "nan", "inf" sessizce 0 sayılmaz
    n++;
  }

  if (!strcmp(cmd, "HB")) { lastHbMs = now; hbSeen = true; return; }          // sessiz
  if (!strcmp(cmd, "ESTOP")) { triggerEstop("CMD"); return; }
  if (!argsOk) { reply(false, "ARGS"); return; }
  if (!strcmp(cmd, "LAST")) { reportLast(); return; }
  if (!strcmp(cmd, "BYE")) {                           // HMI düzgün ayrılıyor: dur, watchdog'u bırak
    if (!latched()) stopAll(false);
    if (homed && !anyRunning()) savePose(true);
    hbSeen = false; tlmPeriodMs = 0; reply(true, "BYE"); return;
  }
  if (!strcmp(cmd, "STOP")) { stopAll(false); reply(true, "STOP"); return; }
  if (!strcmp(cmd, "CLEAR")) {
    if (HW_ESTOP_ENABLED && digitalRead(ESTOP_PIN) == HIGH) { reply(false, "HW_ESTOP_PRESSED"); return; }
    if (latched()) { state = homed ? ST_READY : ST_NEEDS_HOME; hbSeen = false; }
    reply(true, "CLEAR"); return;
  }
  if (!strcmp(cmd, "STAT")) {
    Serial.printf("STAT %s homed=%d en=%d speed=%u\n", STATE_NAME[state], homed, motorsEnabled, speedPct);
    return;
  }
  if (!strcmp(cmd, "IO")) {                            // fw0.18: dijital girişler (bit i = IO_IN_PIN[i] HIGH)
    unsigned bits = 0;
    for (int i = 0; i < IO_IN_COUNT; i++) if (digitalRead(IO_IN_PIN[i]) == HIGH) bits |= 1u << i;
    Serial.printf("IO di=%u n=%d estop=%d\n", bits, IO_IN_COUNT,
                  HW_ESTOP_ENABLED ? (digitalRead(ESTOP_PIN) == HIGH ? 1 : 0) : -1);
    return;
  }
  if (!strcmp(cmd, "TLM") && n >= 1) { tlmPeriodMs = (uint32_t)max(0.0f, arg[0]); reply(true, "TLM"); return; }
  if (!strcmp(cmd, "SPEED") && n >= 1) {
    speedPct = (uint8_t)constrain((int)arg[0], SPEED_MIN_PCT, SPEED_MAX_PCT);
    reply(true, "SPEED"); return;
  }

  // Gücü kesmek alarmda da serbest
  if (!strcmp(cmd, "EN") && n >= 1 && arg[0] == 0) { setEnable(false); reply(true, "EN"); return; }
  // Gripper'ı serbest bırakmak ve ayarını değiştirmek hareket sayılmaz: kilitliyken de kabul edilir
  // (ör. E-STOP sonrası sıkışan nesneyi/parmağı kurtarmak).
  if (!strcmp(cmd, "GRIPOFF")) {
    if (!GRIPPER_ENABLED) { reply(false, "NO_GRIPPER"); return; }
    gripperRelease(); reply(true, "GRIPOFF"); return;
  }
  if (!strcmp(cmd, "GRIPHOLD")) {                        // o anki açıklıkta dur ve tut (yalnız durdurur)
    if (!GRIPPER_ENABLED) { reply(false, "NO_GRIPPER"); return; }
    gripperHold(); reply(true, "GRIPHOLD"); return;
  }
  int wi = wrIndex(cmd, "OFF");
  if (wi >= 0) {
    int i = wi;             // J4OFF / J5OFF / J6OFF: darbeyi kes (serbest)
    if (i >= WRIST_SERVOS) { wrErr("NO_J%d", i); return; }
    wrRelease(i); reply(true, cmd); return;
  }
  wi = wrIndex(cmd, "CAL");
  if (wi >= 0) {
    int i = wi;             // J?CAL <orta_us> <min_derece> <max_derece>
    if (i >= WRIST_SERVOS) { wrErr("NO_J%d", i); return; }
    if (n != 3 || arg[0] < J4_CENTER_MIN || arg[0] > J4_CENTER_MAX || arg[1] < WR_MIN[i] || arg[2] > WR_MAX[i] ||
        arg[2] - arg[1] < J4_SPAN_MIN_DEG) { reply(false, "ARGS"); return; }
    if (wr[i].on) { wrErr("J%d_ACTIVE", i); return; }     // tutarken orta nokta değişirse bilek sıçrardı
    wr[i].centerUs = arg[0]; wr[i].mn = arg[1]; wr[i].mx = arg[2];
    reply(true, cmd); return;
  }
  if (!strcmp(cmd, "GRIPCAL")) {                         // GRIPCAL <kapalı_us> <açık_us>
    if (!GRIPPER_ENABLED) { reply(false, "NO_GRIPPER"); return; }
    if (n != 2 || arg[0] < GRIPPER_US_MIN || arg[0] > GRIPPER_US_MAX || arg[1] < GRIPPER_US_MIN ||
        arg[1] > GRIPPER_US_MAX || fabsf(arg[0] - arg[1]) < GRIPPER_US_MIN_SPAN) { reply(false, "ARGS"); return; }
    // fw0.15: tutarken de kabul edilir (eskiden GRIP_ACTIVE ile reddedilip Bırak'a kadar bekliyordu; arayüz
    // "uygulandı" dediği hâlde servo eski açılarda kalıyordu). Açıklık % aynı kalır, servo yeni darbeye gider.
    gripClosedUs = (uint16_t)lroundf(arg[0]);
    gripOpenUs = (uint16_t)lroundf(arg[1]);
    if (gripOn) gripperOut();
    reply(true, "GRIPCAL"); return;
  }

  if (trajPhase == TR_LOADING && strcmp(cmd, "TP") && strcmp(cmd, "TRUN")) trajPhase = TR_IDLE;   // araya giren komut yüklemeyi iptal eder

  // Aşağıdakiler kilitli alarmda bloklanır
  if (latched()) { reply(false, "LATCHED"); return; }

  if (!strcmp(cmd, "EN") && n >= 1) { setEnable(true); reply(true, "EN"); return; }
  if (!strcmp(cmd, "ZERO")) {
    if (!motorsEnabled) { reply(false, "DISABLED"); return; }
    if (anyRunning()) { reply(false, "BUSY"); return; }
    if (n != 0 && n != 3) { reply(false, "ARGS"); return; }
    // ZERO: kol dik sıfır pozunda. ZERO j1 j2 j3: kol şu an bu açılarda (ör. kayıtlı home pozu).
    for (int i = 0; i < 3; i++)
      if (n == 3 && (arg[i] < MIN_DEG[i] || arg[i] > MAX_DEG[i])) { reply(false, "SOFT_LIMIT"); return; }
    for (int i = 0; i < 3; i++) st[i]->setCurrentPosition(n == 3 ? degToSteps(i, arg[i]) : 0);
    homed = true; state = ST_READY; reply(true, "ZERO"); return;
  }
  if (!strcmp(cmd, "JOG") && n >= 2 && arg[0] >= 4 && arg[0] - 4 < WRIST_SERVOS && arg[0] == (int)arg[0]) {
    int i = (int)arg[0] - 4;                                   // J4..J6: servo, EN/referans gerekmez
    if (!wr[i].on) { wrErr("J%d_RELEASED", i); return; }      // konum bilinmeden jog yok: önce J? <açı>
    wrJog(i, arg[1], n >= 3 ? (uint32_t)constrain(arg[2], 0.0f, (float)JOG_TTL_MAX_MS) : JOG_TTL_DEFAULT, now);
    return;
  }
  if (!strcmp(cmd, "JOG") && n >= 2) {
    int j = (int)arg[0] - 1;
    if (j < 0 || j > 2) { reply(false, "JOINT"); return; }
    if (!motorsEnabled) { reply(false, "DISABLED"); return; }
    if (moveActive || trajActive()) { reply(false, "BUSY"); return; }
    setJog(j, arg[1], n >= 3 ? (uint32_t)constrain(arg[2], 0.0f, (float)JOG_TTL_MAX_MS) : JOG_TTL_DEFAULT, now);
    return;                                                              // jog tick'e yanıt verilmez
  }
  if (!strcmp(cmd, "JOGV") && n >= 3) {
    if (!homed) { reply(false, "NOT_HOMED"); return; }
    if (!motorsEnabled) { reply(false, "DISABLED"); return; }
    if (moveActive || trajActive()) { reply(false, "BUSY"); return; }
    setJogV(arg, n >= 4 ? (uint32_t)constrain(arg[3], 0.0f, (float)JOG_TTL_MAX_MS) : JOG_TTL_DEFAULT, now);
    return;
  }
  if (!strcmp(cmd, "MOVEJ")) { doMoveJ(arg, n); return; }
  if (!strcmp(cmd, "TRAJ")) { trajBegin(arg, n); return; }
  if (!strcmp(cmd, "TP")) { trajPoint(arg, n); return; }
  if (!strcmp(cmd, "TRUN")) { trajRun(); return; }
  if (!strcmp(cmd, "GRIP")) {                            // GRIP <açıklık %> [hız %/s]: 0 kapalı, 100 açık
    if (!GRIPPER_ENABLED) { reply(false, "NO_GRIPPER"); return; }
    if (n < 1 || n > 2 || !(arg[0] >= 0 && arg[0] <= 100) ||
        (n == 2 && !(arg[1] >= GRIPPER_SPEED_MIN_PCT_S && arg[1] <= GRIPPER_SPEED_PCT_S))) { reply(false, "ARGS"); return; }
    gripperSet(arg[0], n == 2 ? arg[1] : GRIPPER_SPEED_PCT_S); reply(true, "GRIP"); return;
  }
  wi = wrIndex(cmd, "");
  if (wi >= 0) {
    int i = wi;                // J4/J5/J6 <açı °> [hız °/s]: bilek (J4, J6 dönme; J5 eğilme)
    if (i >= WRIST_SERVOS) { wrErr("NO_J%d", i); return; }
    if (n < 1 || n > 2 || (n == 2 && !(arg[1] >= J4_VEL_MIN_DEG_S && arg[1] <= J4_MAX_VEL_DEG_S))) { reply(false, "ARGS"); return; }
    if (arg[0] < wr[i].mn || arg[0] > wr[i].mx) { reply(false, "SOFT_LIMIT"); return; }
    wrSet(i, arg[0], n == 2 ? arg[1] : J4_MAX_VEL_DEG_S); reply(true, cmd); return;
  }
  reply(false, "UNKNOWN");
}

static void readSerial() {
  static char buf[96]; static uint8_t len = 0; static bool overflow = false;
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') {
      buf[len] = 0;
      if (overflow) reply(false, "LINE_TOO_LONG"); else handleLine(buf);
      len = 0; overflow = false;
    }
    else if (len < sizeof(buf) - 1) buf[len++] = c;
    else overflow = true;                                                // taşan satırın tamamı atılır
  }
}

// T,ms,durum,j1,j2,j3,en,homed,speed[,gripper_%,gripper_durum[,j4_derece,j4_durum[,j5,j5_durum,j6,j6_durum]]]
// Gripper alanları gripper'lı ya da J4'lü derlemede gelir (gripper yoksa "-1,N"); J4 alanları yalnızca J4'lü,
// J5/J6 alanları yalnızca J56'lı derlemede. gripper_% -1 = bilinmiyor; durum R serbest / M gidiyor / H tutuyor /
// N gripper yok. Bilek açısı serbestken (R) anlamsızdır (0 yazılır).
static void telemetry(uint32_t now) {
  if (!tlmPeriodMs || now - lastTlmMs < tlmPeriodMs) return;
  lastTlmMs = now;
  Serial.printf("T,%lu,%s,%.2f,%.2f,%.2f,%d,%d,%u", (unsigned long)now, STATE_NAME[state],
                stepDeg(0), stepDeg(1), stepDeg(2), motorsEnabled, homed, speedPct);
  if (GRIPPER_ENABLED) Serial.printf(",%ld,%c", gripOn ? (long)lroundf(gripPos) : -1L, gripState());
  else if (J4_ENABLED) Serial.printf(",-1,N");
  for (int i = 0; i < WRIST_SERVOS; i++) Serial.printf(",%.1f,%c", wr[i].on ? wr[i].pos : 0.0f, wrState(i));
  Serial.printf("\n");
}

void setup() {
  Serial.setRxBufferSize(2048);                                          // TP satırları peş peşe gelir
  Serial.begin(115200);
  for (int i = 0; i < 3; i++) {                                          // sürücüler kapalı başlar
    digitalWrite(EN_PIN[i], HIGH); pinMode(EN_PIN[i], OUTPUT);
    digitalWrite(EN_PIN[i], HIGH);   // sıra önemli: pinMode önce gelirse çıkış bir an LOW olur (sürücü anlık açılır)
  }
  pinMode(ESTOP_PIN, INPUT);                                             // GPIO34: iç pull-up yok, kartta dış pull-up
  for (int i = 0; i < IO_IN_COUNT; i++) pinMode(IO_IN_PIN[i], INPUT);   // dijital girişler (dış pull-up/down)
  if (DRIVER_DIAG_ENABLED) for (int i = 0; i < 3; i++) pinMode(DIAG_PIN[i], INPUT);
  grip_hw::begin();                                                      // gripper'sız derlemede boş
  j4_hw::begin();                                                        // bileksiz derlemede boş
  analogReadResolution(12);

  engine.init();
  for (int i = 0; i < 3; i++) {
    st[i] = engine.stepperConnectToPin(STEP_PIN[i]);
    if (!st[i]) {                                                        // sürücüler kapalı kalır
      for (;;) { Serial.printf("ALARM STEPPER_INIT J%d\n", i + 1); delay(1000); }
    }
    st[i]->setDirectionPin(DIR_PIN[i], !DIR_INVERT[i]);
    st[i]->setAutoEnable(false);                                         // EN pini elle yönetilir
    applySpeed(i, MAX_VEL_DEG_S[i] * 0.5f, MAX_ACC_DEG_S2[i]);
  }
  // Son poz NVS'ten: güç kesintisinden sonra kullanıcıya "kol kaymadıysa bu pozu referans al" denebilir.
  nvs.begin("robotkol", false);
  if (nvs.getBytes("pose", lastPose, sizeof lastPose) != sizeof lastPose) {
    lastPose[0] = lastPose[1] = lastPose[2] = 0.0f;
    lastClean = true;
    lastHomed = false;
  } else {
    lastClean = nvs.getBool("clean", true);
    lastHomed = nvs.getBool("homed", false);
  }
  for (int i = 0; i < 3; i++) savedPose[i] = lastPose[i];
  savedClean = lastClean;
  savedHomed = lastHomed;

  Serial.println("BOOT robot-kol fw0.18" BOOT_TAG GRIP_TAG J4_TAG J56_TAG " NEEDS_HOME (EN 1, JOG ile homing, sonra ZERO)");
  reportLast();
}

void loop() {
  uint32_t now = millis();

  // Yazılım ESTOP'u zaten kilitliyken de basılabilir: sürücüler açıksa yine işlenir.
  if (HW_ESTOP_ENABLED && (state != ST_ESTOP || motorsEnabled) && digitalRead(ESTOP_PIN) == HIGH) triggerHwEstop();
  readSerial();

  // millis() taze okunur ve fark işaretli alınır: HB, loop başındaki now'dan sonraki ms'de işlenmiş olabilir
  // (lastHbMs > now). İşaretsiz fark o zaman ~4e9'a taşar ve bekçi yersiz FAULT_COMM_TIMEOUT verirdi (fw0.7).
  if (hbSeen && !latched() && (int32_t)(millis() - lastHbMs) > (int32_t)HB_TIMEOUT_MS) triggerCommFault();

  jogService(now);
  trajService();
  diagService(now);
  limitService();
  idleService(now);
  gripperService(now);
  wrService(now);

  if (!latched()) {
    bool running = anyRunning();
    if (!running) moveActive = false;
    if (moveActive) state = ST_MOVING;
    else if (running || jogActive(now)) state = ST_JOGGING;
    else state = homed ? ST_READY : ST_NEEDS_HOME;
  }
  moveService(now);
  poseService(now);
  telemetry(now);
}
