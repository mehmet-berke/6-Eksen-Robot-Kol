#pragma once
// wifi_config.h — ESP32 Wi-Fi AP/STA ve WebSocket yapılandırması
// Yalnızca WIFI_ENABLED tanımlıyken (esp32dev-wifi profili) derlenir.

#include <Arduino.h>

// Wi-Fi modu: AP (kendi ağını aç) veya STA (ev ağına katıl)
// AP varsayılan; STA SSID ve şifre NVS'e kaydedilir.
#ifndef WIFI_AP_SSID
#define WIFI_AP_SSID "RobotKol"
#endif

// Cihaza özgü şifre: NVS'ten okunur, yoksa ilk açılışta esp_random() ile üretilir.
// MAC'ten üretmek güvenli değil: MAC = BSSID, Wi-Fi taramasında herkese görünür.
// Üretilen şifre NVS'e kaydedilir ve yalnızca seri porttan okunabilir.
// İlk kullanımda `WIFIAP <yeni-şifre>` ile değiştirilebilir.

// esp_random() ile rastgele 8 haneli alfanümerik şifre üretir: "RK_XXXXXXXX"
static inline void wifiGenerateRandomPassword(char* out, size_t len) {
  static const char charset[] = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789";
  char body[9];
  for (int i = 0; i < 8; i++) {
    body[i] = charset[esp_random() % (sizeof(charset) - 1)];
  }
  body[8] = 0;
  snprintf(out, len, "RK_%s", body);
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
