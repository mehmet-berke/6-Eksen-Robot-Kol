// 6 Eksen Robot Kol - ESP32 firmware iskeleti
// PROTOTİP 1: 3x step (J1..J3, TMC2209 STEP/DIR). Servo yok.
// Haberleşme: USB seri, 115200, satır tabanlı ASCII (bkz. firmware/README.md)
#include <Arduino.h>
#include <FastAccelStepper.h>
#include "config.h"

enum State : uint8_t { ST_NEEDS_HOME, ST_READY, ST_MOVING, ST_FAULT_COMM, ST_ESTOP };
static const char* STATE_NAME[] = {"NEEDS_HOME", "READY", "MOVING", "FAULT_COMM", "ESTOP"};

static FastAccelStepperEngine engine;
static FastAccelStepper* st[3];

static State state = ST_NEEDS_HOME;
static bool homed = false;          // ZERO komutu alındı mı
static bool motorsEnabled = false;
static uint8_t speedPct = 100;
static uint32_t lastHbMs = 0;
static bool hbSeen = false;
static uint32_t tlmPeriodMs = 0;
static uint32_t lastTlmMs = 0;

static float jogVel[3] = {0};              // -1..1
static uint32_t jogEndMs[3] = {0};

static bool jogActive(uint32_t now) {
  for (int i = 0; i < 3; i++) if (jogVel[i] != 0 && (int32_t)(jogEndMs[i] - now) > 0) return true;
  return false;
}

static float stepDeg(int i) { return st[i]->getCurrentPosition() / STEPS_PER_DEG; }

static void setEnable(bool on) {
  motorsEnabled = on;
  digitalWrite(EN_PIN, on ? LOW : HIGH);   // aktif LOW
}

static void stopAll(bool hard) {
  for (int i = 0; i < 3; i++) {
    if (hard) st[i]->forceStop(); else st[i]->stopMove();
    jogVel[i] = 0;
  }
}

static void applySpeed(int i, float degPerSec, float accDegS2) {
  uint32_t hz = (uint32_t)max(1.0f, degPerSec * STEPS_PER_DEG);
  st[i]->setSpeedInHz(hz);
  st[i]->setAcceleration((uint32_t)max(1.0f, accDegS2 * STEPS_PER_DEG));
}

static void triggerEstop(const char* why) {
  stopAll(true);                 // P0: anında dur
  state = ST_ESTOP;
  Serial.printf("ALARM ESTOP %s\n", why);
}

static void triggerCommFault() {
  stopAll(false);                // kontrollü duruş, tork tutulur
  state = ST_FAULT_COMM;
  Serial.println("ALARM FAULT_COMM_TIMEOUT");
}

static bool latched() { return state == ST_ESTOP || state == ST_FAULT_COMM; }

// ---------------- Jog ----------------
static void setJog(int j, float v, uint32_t ttl, uint32_t now) {
  v = constrain(v, -1.0f, 1.0f);
  ttl = min(ttl, JOG_TTL_MAX_MS);
  jogVel[j] = v;
  jogEndMs[j] = now + ttl;
  if (v == 0) { st[j]->stopMove(); return; }
  float pct = speedPct / 100.0f;
  applySpeed(j, fabsf(v) * MAX_VEL_DEG_S[j] * pct, MAX_ACC_DEG_S2[j] * pct);
  if (v > 0) st[j]->runForward(); else st[j]->runBackward();
}

static void jogService(uint32_t now) {
  for (int j = 0; j < 3; j++) {
    if (jogVel[j] == 0) continue;
    if ((int32_t)(jogEndMs[j] - now) <= 0) { st[j]->stopMove(); jogVel[j] = 0; continue; }
    if (homed) {                                  // soft limit (konum ancak homing sonrası bilinir)
      float d = stepDeg(j);
      if ((jogVel[j] > 0 && d >= MAX_DEG[j]) || (jogVel[j] < 0 && d <= MIN_DEG[j])) {
        st[j]->stopMove(); jogVel[j] = 0;
      }
    }
  }
}

// ---------------- Joystick (elle jog / homing) ----------------
static int joySel = 0;                 // 0..2
static int joyCenter = 2048;
static bool joyLastSw = true;
static uint32_t joyDebounce = 0;

static void joystickService(uint32_t now) {
  bool sw = digitalRead(JOY_SW);
  if (!sw && joyLastSw && now - joyDebounce > 250) {
    joySel = (joySel + 1) % 3;
    joyDebounce = now;
    Serial.printf("JOY SEL J%d\n", joySel + 1);
  }
  joyLastSw = sw;
  if (latched() || jogActive(now) || !motorsEnabled) return;   // PC jog varsa joystick devre dışı
  int d = analogRead(JOY_Y) - joyCenter;
  if (abs(d) < JOY_DEADZONE) return;
  setJog(joySel, constrain(d / 2000.0f, -1.0f, 1.0f), JOG_TTL_DEFAULT, now);
}

// ---------------- Komutlar ----------------
static void reply(bool ok, const char* msg = "") {
  Serial.printf(ok ? "OK %s\n" : "ERR %s\n", msg);
}

static void doMoveJ(float* a, int n) {
  if (latched()) { reply(false, "LATCHED"); return; }
  if (!homed) { reply(false, "NOT_HOMED"); return; }
  if (!motorsEnabled) { reply(false, "DISABLED"); return; }
  if (n != 3) { reply(false, "ARGS"); return; }
  for (int i = 0; i < 3; i++)                      // SafetyValidator: soft limit
    if (a[i] < MIN_DEG[i] || a[i] > MAX_DEG[i]) { reply(false, "SOFT_LIMIT"); return; }

  float pct = speedPct / 100.0f, dist[3], tMax = 0;
  for (int i = 0; i < 3; i++) {
    dist[i] = fabsf(a[i] - stepDeg(i));
    tMax = max(tMax, dist[i] / (MAX_VEL_DEG_S[i] * pct));
  }
  for (int i = 0; i < 3; i++) {
    if (dist[i] < 0.01f) continue;
    float v = tMax > 0 ? dist[i] / tMax : MAX_VEL_DEG_S[i] * pct;   // aynı anda varış
    float scale = v / (MAX_VEL_DEG_S[i] * pct);
    applySpeed(i, v, MAX_ACC_DEG_S2[i] * pct * scale);
    st[i]->moveTo((int32_t)lroundf(a[i] * STEPS_PER_DEG));
  }
  reply(true, "MOVEJ");
}

static void handleLine(char* line) {
  uint32_t now = millis();
  char* cmd = strtok(line, " \t\r");
  if (!cmd) return;
  for (char* p = cmd; *p; p++) *p = toupper(*p);
  float arg[8]; int n = 0;
  while (n < 8) {
    char* t = strtok(nullptr, " \t\r");
    if (!t) break;
    arg[n++] = atof(t);
  }

  if (!strcmp(cmd, "HB")) { lastHbMs = now; hbSeen = true; return; }          // sessiz
  if (!strcmp(cmd, "ESTOP")) { triggerEstop("CMD"); return; }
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
  if (!strcmp(cmd, "TLM") && n >= 1) { tlmPeriodMs = (uint32_t)max(0.0f, arg[0]); reply(true, "TLM"); return; }
  if (!strcmp(cmd, "SPEED") && n >= 1) {
    speedPct = (uint8_t)constrain((int)arg[0], SPEED_MIN_PCT, SPEED_MAX_PCT);
    reply(true, "SPEED"); return;
  }

  // Aşağıdakiler kilitli alarmda bloklanır
  if (latched()) { reply(false, "LATCHED"); return; }

  if (!strcmp(cmd, "EN") && n >= 1) { setEnable(arg[0] != 0); reply(true, "EN"); return; }
  if (!strcmp(cmd, "ZERO")) {
    for (int i = 0; i < 3; i++) st[i]->setCurrentPosition(0);
    homed = true; state = ST_READY; reply(true, "ZERO"); return;
  }
  if (!strcmp(cmd, "JOG") && n >= 2) {
    int j = (int)arg[0] - 1;
    if (j < 0 || j > 2) { reply(false, "JOINT"); return; }
    if (!motorsEnabled) { reply(false, "DISABLED"); return; }
    setJog(j, arg[1], n >= 3 ? (uint32_t)arg[2] : JOG_TTL_DEFAULT, now);
    return;                                                              // jog tick'e yanıt verilmez
  }
  if (!strcmp(cmd, "MOVEJ")) { doMoveJ(arg, n); return; }
  reply(false, "UNKNOWN");
}

static void readSerial() {
  static char buf[96]; static uint8_t len = 0;
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') { buf[len] = 0; handleLine(buf); len = 0; }
    else if (len < sizeof(buf) - 1) buf[len++] = c;
    else len = 0;                                                        // taşma: satırı at
  }
}

// T,ms,durum,j1,j2,j3,en,homed
static void telemetry(uint32_t now) {
  if (!tlmPeriodMs || now - lastTlmMs < tlmPeriodMs) return;
  lastTlmMs = now;
  Serial.printf("T,%lu,%s,%.2f,%.2f,%.2f,%d,%d\n", (unsigned long)now, STATE_NAME[state],
                stepDeg(0), stepDeg(1), stepDeg(2), motorsEnabled, homed);
}

void setup() {
  Serial.begin(115200);
  pinMode(EN_PIN, OUTPUT); digitalWrite(EN_PIN, HIGH);                   // sürücüler kapalı başlar
  pinMode(JOY_SW, INPUT_PULLUP);
  pinMode(ESTOP_PIN, INPUT_PULLUP);
  analogReadResolution(12);
  joyCenter = analogRead(JOY_Y);

  engine.init();
  for (int i = 0; i < 3; i++) {
    st[i] = engine.stepperConnectToPin(STEP_PIN[i]);
    st[i]->setDirectionPin(DIR_PIN[i], !DIR_INVERT[i]);
    st[i]->setAutoEnable(false);                                         // EN pini elle yönetilir
    applySpeed(i, MAX_VEL_DEG_S[i] * 0.5f, MAX_ACC_DEG_S2[i]);
  }
  Serial.println("BOOT robot-kol fw0.2 NEEDS_HOME (EN 1, joystick/JOG ile homing, sonra ZERO)");
}

void loop() {
  uint32_t now = millis();

  readSerial();

  if (HW_ESTOP_ENABLED && state != ST_ESTOP && digitalRead(ESTOP_PIN) == HIGH) triggerEstop("HW");
  if (hbSeen && !latched() && now - lastHbMs > HB_TIMEOUT_MS) triggerCommFault();

  if (!latched()) joystickService(now);
  jogService(now);

  if (!latched()) {
    bool moving = jogActive(now);
    for (int i = 0; i < 3; i++) moving |= st[i]->isRunning();
    state = !homed && !moving ? ST_NEEDS_HOME : (moving ? ST_MOVING : ST_READY);
  }
  telemetry(now);
}
