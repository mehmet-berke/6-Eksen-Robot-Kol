#pragma once
// output.h — Dual transport çıkış katmanı (Serial + WebSocket)
// main.cpp'deki tüm Serial.printf / Serial.println çağrıları bu dosya üzerinden yönlendirilir.
// Wi-Fi profili dışında yalnız seri çıkış kullanılır (sıfır ek yük).

#include <Arduino.h>

#if WIFI_ENABLED
#include <WebSocketsServer.h>
extern WebSocketsServer wsServer;

// Aktif kontrolcü: -1 = yok (seri), >=0 = WebSocket istemci numarası
extern int8_t wsActiveClient;
// Yalnızca izleyici (her zaman E-STOP gönderebilir, ama başka komut veremez)
extern bool wsViewerOnly;

static inline void outPrintf(const char* fmt, ...) __attribute__((format(printf, 1, 2)));
static inline void outPrintf(const char* fmt, ...) {
  char buf[256];
  va_list ap;
  va_start(ap, fmt);
  int len = vsnprintf(buf, sizeof(buf), fmt, ap);
  va_end(ap);
  if (len <= 0) return;
  if (len >= (int)sizeof(buf)) len = sizeof(buf) - 1;
  Serial.write((const uint8_t*)buf, len);
  // Bağlı tüm WebSocket istemcilerine yayınla (telemetri herkese gider)
  wsServer.broadcastTXT((const uint8_t*)buf, len);
}
#else
// Wi-Fi kapalıyken doğrudan Serial
static inline void outPrintf(const char* fmt, ...) __attribute__((format(printf, 1, 2)));
static inline void outPrintf(const char* fmt, ...) {
  char buf[256];
  va_list ap;
  va_start(ap, fmt);
  int len = vsnprintf(buf, sizeof(buf), fmt, ap);
  va_end(ap);
  if (len > 0) Serial.write((const uint8_t*)buf, len > (int)sizeof(buf) - 1 ? (int)sizeof(buf) - 1 : len);
}
#endif

static inline void outPrintln(const char* s) { outPrintf("%s\n", s); }
