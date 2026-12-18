// Masaüstü test düzeneği: FastAccelStepper davranış modeli (rampa, moveTo, runForward, stopMove, forceStop).
// setLinearAcceleration (fw0.14): kalkışta ve duruşta ivme ilk/son s_h adımda doğrusal değişir (S eğrisi),
// kütüphanedeki gibi geçiş hızı v_h = sqrt(1.5 * a * s_h).
// Gerçek kütüphane gibi hız/ivme değişikliği bir sonraki move/run çağrısında devreye girer.
#pragma once
#include <cmath>
#include <cstdint>
#include <deque>
#include <vector>

#define TICKS_PER_S 16000000L

// Gerçek kütüphanedeki (v0.33.5, fas_arch/result_codes.h) tiple birebir aynı: enum class.
// int8_t'ye kendiliğinden çevrilmemesi, firmware'in yanlış tip kullanmasını burada da yakalar.
enum class MoveTimedResultCode : int8_t {
  OK = 0, QueueFull = 1, DirPinIsBusy = 2, WaitForEnablePinActive = 3, DeviceNotReady = 4,
  ErrorTicksTooLow = -1, ErrorEmptyQueueToStart = -2, ErrorNoDirPinToToggle = -3,
  MoveBusy = 5, MoveEmpty = 6, ErrorMoveTooLarge = -4,
};
#define MOVE_TIMED_OK MoveTimedResultCode::OK
#define MOVE_TIMED_BUSY MoveTimedResultCode::MoveBusy
#define MOVE_TIMED_EMPTY MoveTimedResultCode::MoveEmpty
#define MOVE_TIMED_TOO_LARGE_ERROR MoveTimedResultCode::ErrorMoveTooLarge

class FastAccelStepper {
 public:
  enum Mode { IDLE, RUN, TARGET, STOPPING };
  void setDirectionPin(uint8_t, bool = true) {}
  void setAutoEnable(bool) {}
  int8_t setSpeedInHz(uint32_t hz) { pendV_ = hz; return 0; }
  int8_t setSpeedInMilliHz(uint32_t mhz) { pendV_ = mhz / 1000.0; return 0; }
  int8_t setAcceleration(int32_t a) { pendA_ = a; return 0; }
  void setLinearAcceleration(uint32_t steps) { pendS_ = steps; }
  int32_t getCurrentPosition() { return (int32_t)std::lround(pos_); }
  void setCurrentPosition(int32_t p) { pos_ = p; }
  int32_t getPositionAfterCommandsCompleted() {
    double p = pos_; for (auto& s : q_) p += s.steps * (s.left / s.total); return (int32_t)std::lround(p);
  }
  bool hasTicksInQueue(uint32_t t) { double n = 0; for (auto& s : q_) n += s.left; return n * TICKS_PER_S >= t; }
  // Gerçek kütüphane gibi: forceStop sonrası, rampa yeniden çalışana dek komutlar sessizce yok sayılır.
  MoveTimedResultCode moveTimed(int16_t steps, uint32_t dur, uint32_t* actual, bool start = true) {
    MoveTimedResultCode ok = q_.empty() ? MOVE_TIMED_EMPTY : MOVE_TIMED_OK;
    if (steps == 0 && dur == 0) { if (start && !q_.empty()) qrun_ = true; return ok; }
    int n = std::abs((int)steps), cost;
    if (n == 0) cost = dur / 65536 + 1;
    else if (dur / n > 65535) cost = n * (int)((dur / n >> 16) + 1);
    else cost = n / 255 + 1;
    if (cost >= 32) return MOVE_TIMED_TOO_LARGE_ERROR;
    int used = 0; for (auto& s : q_) used += s.cost;
    if (used + cost > 32) return MOVE_TIMED_BUSY;
    if (actual) *actual = dur;
    if (ignore_) return ok;
    double t = (double)dur / TICKS_PER_S;
    q_.push_back({(double)steps, t, t, cost});
    if (start) qrun_ = true;
    return ok;
  }
  void forceStopAndNewPosition(int32_t p) { q_.clear(); qrun_ = false; mode_ = IDLE; vel_ = 0; pos_ = p; ignore_ = true; }
  int8_t moveTo(int32_t p, bool = false) { if (drop_) return 0; apply(); mode_ = TARGET; target_ = p; return 0; }
  int8_t runForward() { apply(); mode_ = RUN; dir_ = 1; return 0; }
  int8_t runBackward() { apply(); mode_ = RUN; dir_ = -1; return 0; }
  void stopMove() { if (mode_ != IDLE) mode_ = STOPPING; }
  void forceStop() { mode_ = IDLE; vel_ = 0; ignore_ = true; }      // zamanlı kuyruğu boşaltmaz
  bool isRunning() { return mode_ != IDLE || !q_.empty(); }
  double velocity() const { return vel_; }

  // Yalnızca test düzeneği: motor sıkıştı / adım kayboldu (firmware bunu bilmez).
  void freeze(bool on) { frozen_ = on; }
  void dropCommands(bool on) { drop_ = on; }   // moveTo sessizce yok sayılır (kütüphane tuzağı)
  void losePosition(double steps) { pos_ += steps; }

  void step(double dt) {
    if (mode_ != IDLE) ignore_ = false;
    if (frozen_) return;
    if (qrun_) {
      double left = dt;
      while (left > 1e-12 && !q_.empty()) {
        Seg& s = q_.front();
        double d = std::fmin(left, s.left);
        pos_ += s.steps * d / s.total; s.left -= d; left -= d;
        if (s.left <= 1e-12) q_.pop_front();
      }
      if (q_.empty()) { qrun_ = false; pos_ = std::lround(pos_); }
    }
    if (mode_ == IDLE) return;
    double vd = 0;
    if (mode_ == RUN) vd = dir_ * v_;
    if (mode_ == TARGET) {
      double rem = target_ - pos_;
      vd = std::copysign(std::fmin(v_, brakeSpeed(std::fabs(rem))), rem);
    }
    double dv = vd - vel_, lim = a_ * dt;
    if (T_ <= 0) {
      vel_ += dv > lim ? lim : (dv < -lim ? -lim : dv);
    } else {                                   // S eğrisi: sıfır hız çevresinde ivme doğrusal değişir
      double m = std::fabs(vel_);
      bool same = vel_ == 0 || (vel_ > 0) == (vd > 0);
      if (same && std::fabs(vd) > m) {
        double sg = vel_ != 0 ? (vel_ > 0 ? 1 : -1) : (vd > 0 ? 1 : -1);
        vel_ = sg * std::fmin(std::fabs(vd), rampV(rampT(m) + dt));
      } else {
        double floor = same ? std::fabs(vd) : 0.0;
        // TARGET'ta vd zaten duruş eğrisinin kendisi: üstüne binilir (kütüphane rampayı önceden planlar).
        double nm = mode_ == TARGET && same ? floor : std::fmax(floor, rampV(std::fmax(0.0, rampT(m) - dt)));
        vel_ = std::copysign(nm, vel_);
        if (nm == 0) vel_ = 0;
      }
    }
    pos_ += vel_ * dt;
    if (mode_ == TARGET && std::fabs(target_ - pos_) < 1.0 && std::fabs(vel_) < a_ * dt * 4 + 50) {
      pos_ = target_; vel_ = 0; mode_ = IDLE;
    }
    if (mode_ == STOPPING && vel_ == 0) mode_ = IDLE;
  }

 private:
  struct Seg { double steps, left, total; int cost; };
  std::deque<Seg> q_;
  bool qrun_ = false, ignore_ = false, frozen_ = false, drop_ = false;
  void apply() {
    v_ = pendV_; a_ = pendA_; s_ = pendS_;
    T_ = s_ > 0 ? std::sqrt(6.0 * s_ / a_) : 0.0;   // ivmenin tam değere çıkma süresi
    vh_ = a_ * T_ / 2;                               // = sqrt(1.5 * a * s_h)
  }
  // Duruştan itibaren t sürede ulaşılan hız ve tersi (rampa zamanı).
  double rampV(double t) const { return t <= T_ ? a_ * t * t / (2 * T_) : vh_ + a_ * (t - T_); }
  double rampT(double v) const { return v <= vh_ ? std::sqrt(2 * T_ * v / a_) : T_ + (v - vh_) / a_; }
  // Kalan mesafede tam durabilmek için olabilecek en yüksek hız.
  double brakeSpeed(double rem) const {
    if (T_ <= 0) return std::sqrt(2 * a_ * rem);
    if (rem <= s_) return rampV(std::cbrt(6 * T_ * rem / a_));
    return std::sqrt(vh_ * vh_ + 2 * a_ * (rem - s_));
  }
  Mode mode_ = IDLE;
  double pos_ = 0, vel_ = 0, v_ = 1, a_ = 1, s_ = 0, T_ = 0, vh_ = 0;
  double pendV_ = 1; int32_t pendA_ = 1; uint32_t pendS_ = 0;
  int dir_ = 1;
  int32_t target_ = 0;
};

class FastAccelStepperEngine {
 public:
  void init() {}
  FastAccelStepper* stepperConnectToPin(uint8_t) { all().push_back(new FastAccelStepper()); return all().back(); }
  static std::vector<FastAccelStepper*>& all() { static std::vector<FastAccelStepper*> v; return v; }
};
