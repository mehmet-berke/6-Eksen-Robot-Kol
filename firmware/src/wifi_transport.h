#pragma once
// wifi_transport.h — ESP32 Wi-Fi AP/STA, WebSocket sunucu, mDNS, LittleFS web sunucu
// Yalnızca WIFI_ENABLED tanımlıyken (esp32dev-wifi profili) derlenir.

#if WIFI_ENABLED

#include <WiFi.h>
#include <WebSocketsServer.h>
#include <ESPmDNS.h>
#include <WebServer.h>
#include <LittleFS.h>
#include <Preferences.h>
#include "wifi_config.h"
#include "config.h"
#include "output.h"

WebSocketsServer wsServer(WS_PORT);
WebServer httpServer(HTTP_PORT);

int8_t wsActiveClient = -1;    // -1 = seri kontrolcü; >=0 = WS istemci no
bool wsViewerOnly = false;

// İstemci başına heartbeat
static uint32_t wsLastHb[WEBSOCKETS_SERVER_CLIENT_MAX];
static bool wsHbSeen[WEBSOCKETS_SERVER_CLIENT_MAX];

// Wi-Fi modu: 0=AP, 1=STA
static uint8_t wifiMode = 0;
static char staSSID[33] = "";
static char staPass[65] = "";
static char apPass[65] = "";
static bool wifiConnected = false;
static Preferences* wifiNvs = nullptr;

// Seri bağlantı kontrolü: seri tarafta HB geliyorsa seri aktif kontrolcüdür
extern bool hbSeen;

// handleLine main.cpp'de tanımlı
extern void handleLine(char* line);

// WebSocket satır tamponları (istemci başına)
static char wsBuf[WEBSOCKETS_SERVER_CLIENT_MAX][96];
static uint8_t wsLen[WEBSOCKETS_SERVER_CLIENT_MAX];
static bool wsOverflow[WEBSOCKETS_SERVER_CLIENT_MAX];

static void wsReply(uint8_t num, bool ok, const char* msg) {
  char buf[128];
  int len = snprintf(buf, sizeof(buf), "%s %s\n", ok ? "OK" : "ERR", msg);
  if (len > 0) wsServer.sendTXT(num, (uint8_t*)buf, len);
}

// Telefon komutu: izleyici yalnız ESTOP gönderebilir; ZERO, TRAJ, TP, TRUN telefona kapalı
static bool wsCommandAllowed(uint8_t num, const char* cmd) {
  // E-STOP her zaman kabul
  if (!strcmp(cmd, "ESTOP")) return true;
  // Seri aktifken (PC HMI bağlı) telefon izleyici
  if (hbSeen) {
    wsReply(num, false, "PC_ACTIVE");
    return false;
  }
  // Telefona kapalı komutlar: ZERO, TRAJ, TP, TRUN (MoveL ve referans yalnızca PC'den)
  if (!strcmp(cmd, "ZERO") || !strcmp(cmd, "TRAJ") || !strcmp(cmd, "TP") || !strcmp(cmd, "TRUN")) {
    wsReply(num, false, "PC_ONLY");
    return false;
  }
  // Aktif kontrolcü yoksa bu istemci alır
  if (wsActiveClient < 0) wsActiveClient = num;
  // Başka bir WS istemci aktifse, bu izleyici
  if (wsActiveClient != num) {
    wsReply(num, false, "VIEWER");
    return false;
  }
  return true;
}

static void wsProcessLine(uint8_t num, char* line) {
  // Komutu çıkar (büyük harfe çevir)
  char copy[96];
  strncpy(copy, line, sizeof(copy) - 1);
  copy[sizeof(copy) - 1] = 0;
  char* cmd = strtok(copy, " \t\r");
  if (!cmd) return;
  for (char* p = cmd; *p; p++) *p = toupper(*p);

  // HB özel: istemci heartbeat'i
  if (!strcmp(cmd, "HB")) {
    wsLastHb[num] = millis();
    wsHbSeen[num] = true;
    return;
  }

  if (!wsCommandAllowed(num, cmd)) return;

  // handleLine'a orijinal satırı gönder
  handleLine(line);
}

static void wsHandleData(uint8_t num, uint8_t* payload, size_t length) {
  for (size_t i = 0; i < length; i++) {
    char c = (char)payload[i];
    if (c == '\n') {
      wsBuf[num][wsLen[num]] = 0;
      if (wsOverflow[num]) wsReply(num, false, "LINE_TOO_LONG");
      else wsProcessLine(num, wsBuf[num]);
      wsLen[num] = 0;
      wsOverflow[num] = false;
    } else if (wsLen[num] < sizeof(wsBuf[0]) - 1) {
      wsBuf[num][wsLen[num]++] = c;
    } else {
      wsOverflow[num] = true;
    }
  }
}

static void wsEvent(uint8_t num, WStype_t type, uint8_t* payload, size_t length) {
  switch (type) {
    case WStype_CONNECTED:
      wsLen[num] = 0;
      wsOverflow[num] = false;
      wsHbSeen[num] = false;
      wsLastHb[num] = millis();
      {
        char msg[64];
        snprintf(msg, sizeof(msg), "HELLO robot-kol ws viewer=%d\n", hbSeen ? 1 : 0);
        wsServer.sendTXT(num, msg);
      }
      break;
    case WStype_DISCONNECTED:
      if (wsActiveClient == num) wsActiveClient = -1;
      wsHbSeen[num] = false;
      break;
    case WStype_TEXT:
      wsHandleData(num, payload, length);
      break;
    default: break;
  }
}

// LittleFS web sunucu: Content-Type dosya uzantısından
static const char* getMimeType(const String& path) {
  if (path.endsWith(".html") || path.endsWith(".htm")) return "text/html";
  if (path.endsWith(".css")) return "text/css";
  if (path.endsWith(".js")) return "application/javascript";
  if (path.endsWith(".json")) return "application/json";
  if (path.endsWith(".png")) return "image/png";
  if (path.endsWith(".svg")) return "image/svg+xml";
  if (path.endsWith(".ico")) return "image/x-icon";
  if (path.endsWith(".woff2")) return "font/woff2";
  if (path.endsWith(".gz")) return "application/gzip";
  return "text/plain";
}

static bool handleFileRead(String path) {
  if (path.endsWith("/")) path += "index.html";
  // gzip varsa onu sun
  String gzPath = path + ".gz";
  if (LittleFS.exists(gzPath)) {
    File f = LittleFS.open(gzPath, "r");
    httpServer.sendHeader("Content-Encoding", "gzip");
    httpServer.streamFile(f, getMimeType(path));
    f.close();
    return true;
  }
  if (!LittleFS.exists(path)) return false;
  File f = LittleFS.open(path, "r");
  httpServer.streamFile(f, getMimeType(path));
  f.close();
  return true;
}

// NVS'ten Wi-Fi ayarlarını oku
static void wifiLoadConfig(Preferences& nvs) {
  wifiMode = nvs.getUChar(NVS_WIFI_MODE, 0);
  String s = nvs.getString(NVS_STA_SSID, "");
  strncpy(staSSID, s.c_str(), sizeof(staSSID) - 1);
  s = nvs.getString(NVS_STA_PASS, "");
  strncpy(staPass, s.c_str(), sizeof(staPass) - 1);
  s = nvs.getString(NVS_AP_PASS, "");
  if (s.length() > 0) {
    strncpy(apPass, s.c_str(), sizeof(apPass) - 1);
  } else {
    // NVS'te şifre yok: rastgele şifre üret ve kaydet
    wifiGenerateRandomPassword(apPass, sizeof(apPass));
    nvs.putString(NVS_AP_PASS, apPass);
  }
}

static void wifiStartAP() {
  WiFi.mode(WIFI_AP);
  WiFi.softAP(WIFI_AP_SSID, apPass, WIFI_AP_CHANNEL);
  wifiConnected = true;
}

static void wifiStartSTA() {
  WiFi.mode(WIFI_STA);
  WiFi.begin(staSSID, staPass);
  uint32_t start = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - start < 10000) {
    delay(100);
  }
  if (WiFi.status() == WL_CONNECTED) {
    wifiConnected = true;
  } else {
    // STA bağlanamadı: AP'ye düş
    wifiStartAP();
    wifiMode = 0;
  }
}

void wifiSetup(Preferences& nvs) {
  wifiNvs = &nvs;
  wifiLoadConfig(nvs);

  if (wifiMode == 1 && staSSID[0]) wifiStartSTA();
  else wifiStartAP();

  // Şifreyi seri porttan göster (HMI'da da okunabilir)
  Serial.printf("WIFI_PASS %s\n", apPass);

  MDNS.begin(MDNS_HOSTNAME);
  MDNS.addService("http", "tcp", HTTP_PORT);
  MDNS.addService("ws", "tcp", WS_PORT);

  if (!LittleFS.begin(true)) {
    // LittleFS açılamadı: web sunucu olmadan devam et
  }

  httpServer.onNotFound([]() {
    if (!handleFileRead(httpServer.uri())) {
      // SPA: bilinmeyen yol → index.html
      if (!handleFileRead("/index.html")) {
        httpServer.send(404, "text/plain", "Not Found");
      }
    }
  });
  httpServer.begin();

  wsServer.begin();
  wsServer.onEvent(wsEvent);

  for (int i = 0; i < WEBSOCKETS_SERVER_CLIENT_MAX; i++) {
    wsLen[i] = 0;
    wsOverflow[i] = false;
    wsHbSeen[i] = false;
  }
}

void wifiLoop() {
  httpServer.handleClient();
  wsServer.loop();

  // STA bağlantı takibi: kopunca AP'ye geç
  if (wifiMode == 1 && WiFi.status() != WL_CONNECTED) {
    static uint32_t lastReconnect = 0;
    uint32_t now = millis();
    if (now - lastReconnect > 15000) {
      lastReconnect = now;
      WiFi.reconnect();
    }
  }
}

// WIFISTAT komutu: mod, IP, SSID, bağlı istemci sayısı
void wifiStat() {
  if (wifiMode == 0) {
    outPrintf("WIFISTAT AP %s %s clients=%d\n",
              WIFI_AP_SSID, WiFi.softAPIP().toString().c_str(),
              WiFi.softAPgetStationNum());
  } else {
    outPrintf("WIFISTAT STA %s %s rssi=%d\n",
              WiFi.SSID().c_str(), WiFi.localIP().toString().c_str(),
              WiFi.RSSI());
  }
}

// WIFISET <mode> [ssid] [pass] — mod: 0=AP, 1=STA
void wifiSet(char* line) {
  if (!wifiNvs) { outPrintf("ERR NVS\n"); return; }
  char* p = line;
  while (*p && *p != ' ') p++;
  while (*p == ' ') p++;
  int mode = atoi(p);
  if (mode == 1) {
    while (*p && *p != ' ') p++;
    while (*p == ' ') p++;
    char* ssid = p;
    while (*p && *p != ' ') p++;
    if (*p) { *p = 0; p++; }
    while (*p == ' ') p++;
    char* pass = p;
    char* end = pass + strlen(pass) - 1;
    while (end > pass && (*end == '\r' || *end == '\n' || *end == ' ')) *end-- = 0;
    if (!ssid[0] || !pass[0]) { outPrintf("ERR ARGS\n"); return; }
    wifiNvs->putUChar(NVS_WIFI_MODE, 1);
    wifiNvs->putString(NVS_STA_SSID, ssid);
    wifiNvs->putString(NVS_STA_PASS, pass);
  } else {
    wifiNvs->putUChar(NVS_WIFI_MODE, 0);
  }
  outPrintf("OK WIFISET\n");
  ESP.restart();
}

// WIFIAP <password> — AP şifresini değiştir
void wifiSetAP(char* line) {
  if (!wifiNvs) { outPrintf("ERR NVS\n"); return; }
  char* p = line;
  while (*p && *p != ' ') p++;
  while (*p == ' ') p++;
  char* pass = p;
  char* end = pass + strlen(pass) - 1;
  while (end > pass && (*end == '\r' || *end == '\n' || *end == ' ')) *end-- = 0;
  if (strlen(pass) < 8) { outPrintf("ERR PASS_SHORT\n"); return; }
  wifiNvs->putString(NVS_AP_PASS, pass);
  outPrintf("OK WIFIAP\n");
  ESP.restart();
}

// WebSocket istemci heartbeat kontrolü
void wsHeartbeatService(uint32_t now) {
  for (int i = 0; i < WEBSOCKETS_SERVER_CLIENT_MAX; i++) {
    if (!wsHbSeen[i]) continue;
    if ((int32_t)(now - wsLastHb[i]) > HB_TIMEOUT_MS) {
      wsHbSeen[i] = false;
      if (wsActiveClient == i) wsActiveClient = -1;
      wsServer.disconnect(i);
    }
  }
}

#endif // WIFI_ENABLED
