#pragma once
// wifi_config.h — ESP32 Wi-Fi AP/STA ve WebSocket yapılandırması
// Yalnızca WIFI_ENABLED tanımlıyken (esp32dev-wifi profili) derlenir.

#include <Arduino.h>

// Wi-Fi modu: AP (kendi ağını aç) veya STA (ev ağına katıl)
// AP varsayılan; STA SSID ve şifre NVS'e kaydedilir.
#ifndef WIFI_AP_SSID
#define WIFI_AP_SSID "RobotKol"
#endif

// Cihaza özgü şifre: NVS'ten okunur, yoksa MAC adresinden üretilir.
// "robotkol123" tahmin edilebilir; her cihazda farklı olması gerekir.
// İlk kullanımda `WIFIAP <yeni-şifre>` ile değiştirin.
#ifndef WIFI_AP_PASS
#define WIFI_AP_PASS_FALLBACK "robotkol123"
#endif

// MAC'in son 4 hex'inden benzersiz varsayılan şifre üretir: "RK_XXXX"
// Çağrılmadan önce WiFi başlatılmış olmalı.
static inline void wifiDefaultPassword(char* out, size_t len) {
  uint64_t mac = ESP.getEfuseMac();
  uint16_t id = (uint16_t)((mac >> 24) ^ (mac >> 8) ^ mac);
  snprintf(out, len, "RK_%04X_%04X", (unsigned)(id & 0xFFFF),
           (unsigned)((mac >> 32) & 0xFFFF));
}

#ifndef WIFI_AP_CHANNEL
#define WIFI_AP_CHANNEL 6
#endif

// WebSocket portu
#define WIFI_WS_PORT 81
constexpr uint16_t WS_PORT = WIFI_WS_PORT;

// Web sunucu portu (LittleFS)
#define WIFI_HTTP_PORT 80
constexpr uint16_t HTTP_PORT = WIFI_HTTP_PORT;

// mDNS adı (uyumlu isim)
#define WIFI_MDNS_HOST MDNS_HOSTNAME

// WebSocket heartbeat timeout (ms)
#define HB_TIMEOUT_MS 1500

// Tek kontrolcü kuralı: aynı anda yalnız bir istemci (seri VEYA WS) komut gönderebilir.
// İkinci istemci izleyici olur: telemetri alır, yalnızca ESTOP gönderebilir.
// Seri her zaman öncelikli: seri bağlıyken (HMI açıksa) WS izleyicidir.

// mDNS adı
#ifndef MDNS_HOSTNAME
#define MDNS_HOSTNAME "robotkol"
#endif

// OTA şifresi (ileride)
#ifndef OTA_PASSWORD
#define OTA_PASSWORD ""
#endif

// NVS anahtarları
constexpr const char* NVS_WIFI_MODE = "wifi_mode";   // 0=AP, 1=STA
constexpr const char* NVS_STA_SSID = "sta_ssid";
constexpr const char* NVS_STA_PASS = "sta_pass";
constexpr const char* NVS_AP_PASS  = "ap_pass";
