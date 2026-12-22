#include <Arduino.h>
#include <WiFi.h>
#include <DNSServer.h>
#include <HTTPClient.h>
#include <Preferences.h>
#include <WebServer.h>
#include <ESPmDNS.h>
#include <esp_camera.h>
#include <esp_now.h>
#include <esp_wifi.h>
#include "soc/soc.h"
#include "soc/rtc_cntl_reg.h"
#include "config.h"
#include "stream_server.h"
#include "wifi_sync.h"

// =========================================================================
// CẤU TRÚC LƯU TRỮ DANH SÁCH MẠNG TRONG FLASH NVS (BỘ 3: SSID + PASS + SERVER)
// =========================================================================
struct WifiProfile {
    String ssid;
    String pass;
    String server;
};

#define MAX_SAVED_WIFI MAX_WIFI_VAULT_SLOTS
#define WIFI_STOP_CMD  "__STOP__"

WifiProfile savedWifis[MAX_SAVED_WIFI];
int savedWifiCount = 0;

Preferences prefs;
String active_ssid = "";
String active_pass = "";
String active_server = DEFAULT_SERVER_URL;
String lastErrorMsg = "";

bool isCameraServerStarted = false;
WebServer server(80);
DNSServer dnsServer;

enum PortalMode {
    MODE_AP_CONFIG,
    MODE_STA_CONNECTING,
    MODE_STA_RUNNING
};

enum PendingAction {
    ACTION_NONE,
    ACTION_CONNECT,
    ACTION_STOP
};

PortalMode portalMode = MODE_AP_CONFIG;
PendingAction pendingAction = ACTION_NONE;
unsigned long pendingActionAt = 0;
String pendingSsid = "";
String pendingPass = "";
String pendingServer = DEFAULT_SERVER_URL;
int heartbeatFailCount = 0;

// =========================================================================
// TIỆN ÍCH CHUỖI & LƯU TRỮ NVS
// =========================================================================
String htmlEscape(const String& s) {
    String out;
    out.reserve(s.length() + 16);
    for (size_t i = 0; i < s.length(); i++) {
        char c = s[i];
        if (c == '&') out += "&amp;";
        else if (c == '<') out += "&lt;";
        else if (c == '>') out += "&gt;";
        else if (c == '"') out += "&quot;";
        else if (c == '\'') out += "&#39;";
        else out += c;
    }
    return out;
}

String normalizeServerUrl(String raw) {
    raw.trim();
    if (raw.length() == 0) return String(DEFAULT_SERVER_URL);
    if (!raw.startsWith("http://") && !raw.startsWith("https://")) {
        raw = "http://" + raw;
    }
    while (raw.endsWith("/")) {
        raw.remove(raw.length() - 1);
    }
    return raw;
}

void loadSavedWifis() {
    prefs.begin("wifi_vault", false);
    savedWifiCount = prefs.getInt("count", 0);
    if (savedWifiCount < 0) savedWifiCount = 0;
    if (savedWifiCount > MAX_SAVED_WIFI) savedWifiCount = MAX_SAVED_WIFI;

    String fallbackServer = prefs.isKey("server") ? prefs.getString("server", DEFAULT_SERVER_URL) : String(DEFAULT_SERVER_URL);
    for (int i = 0; i < savedWifiCount; i++) {
        String sKey = "s_" + String(i);
        String pKey = "p_" + String(i);
        String uKey = "u_" + String(i);
        savedWifis[i].ssid   = prefs.isKey(sKey.c_str()) ? prefs.getString(sKey.c_str(), "") : "";
        savedWifis[i].pass   = prefs.isKey(pKey.c_str()) ? prefs.getString(pKey.c_str(), "") : "";
        savedWifis[i].server = prefs.isKey(uKey.c_str()) ? prefs.getString(uKey.c_str(), fallbackServer) : fallbackServer;
        if (savedWifis[i].server.length() == 0) {
            savedWifis[i].server = fallbackServer;
        }
    }
    if (active_server.length() == 0) {
        active_server = fallbackServer;
    }
    prefs.end();
}

void persistVaultToNvs() {
    prefs.begin("wifi_vault", false);
    prefs.putInt("count", savedWifiCount);
    for (int i = 0; i < savedWifiCount; i++) {
        prefs.putString(String("s_" + String(i)).c_str(), savedWifis[i].ssid);
        prefs.putString(String("p_" + String(i)).c_str(), savedWifis[i].pass);
        prefs.putString(String("u_" + String(i)).c_str(), savedWifis[i].server);
    }
    for (int i = savedWifiCount; i < MAX_SAVED_WIFI; i++) {
        prefs.remove(String("s_" + String(i)).c_str());
        prefs.remove(String("p_" + String(i)).c_str());
        prefs.remove(String("u_" + String(i)).c_str());
    }
    if (active_server.length() > 0) {
        prefs.putString("server", active_server);
    }
    prefs.end();
}

void saveWifiToVault(const String& new_ssid, const String& new_pass, const String& new_server) {
    if (new_ssid.length() == 0) return;
    loadSavedWifis();
    String cleanServer = normalizeServerUrl(new_server);
    active_server = cleanServer;

    int foundIdx = -1;
    for (int i = 0; i < savedWifiCount; i++) {
        if (savedWifis[i].ssid == new_ssid) {
            foundIdx = i;
            break;
        }
    }

    if (foundIdx != -1) {
        savedWifis[foundIdx].pass = new_pass;
        savedWifis[foundIdx].server = cleanServer;
    } else {
        if (savedWifiCount < MAX_SAVED_WIFI) {
            savedWifis[savedWifiCount].ssid = new_ssid;
            savedWifis[savedWifiCount].pass = new_pass;
            savedWifis[savedWifiCount].server = cleanServer;
            savedWifiCount++;
        } else {
            // Đầy 5 mạng: xoay vòng FIFO bỏ slot 0 cũ nhất
            for (int i = 0; i < MAX_SAVED_WIFI - 1; i++) {
                savedWifis[i] = savedWifis[i + 1];
            }
            savedWifis[MAX_SAVED_WIFI - 1].ssid = new_ssid;
            savedWifis[MAX_SAVED_WIFI - 1].pass = new_pass;
            savedWifis[MAX_SAVED_WIFI - 1].server = cleanServer;
        }
    }

    persistVaultToNvs();
}

void deleteWifiFromVault(int idx) {
    loadSavedWifis();
    if (idx < 0 || idx >= savedWifiCount) return;

    for (int i = idx; i < savedWifiCount - 1; i++) {
        savedWifis[i] = savedWifis[i + 1];
    }
    savedWifiCount--;
    persistVaultToNvs();
}

// Khai báo trước các hàm
void startApConfigMode(const String& errorMsg = "");
bool connectTargetWifi(const String& targetSsid, const String& targetPass, const String& targetServer);
void baoDanhLenServer();
void broadcastWifiCredentials(const String& target_ssid, const String& target_pass, const String& target_server, int packetCount = 15);

// =========================================================================
// 1. KHỞI TẠO CAMERA OV2640 (AI-THINKER ESP32-CAM)
// =========================================================================
bool initCamera() {
    camera_config_t config;
    config.ledc_channel = LEDC_CHANNEL_0;
    config.ledc_timer   = LEDC_TIMER_0;
    config.pin_d0       = Y2_GPIO_NUM;
    config.pin_d1       = Y3_GPIO_NUM;
    config.pin_d2       = Y4_GPIO_NUM;
    config.pin_d3       = Y5_GPIO_NUM;
    config.pin_d4       = Y6_GPIO_NUM;
    config.pin_d5       = Y7_GPIO_NUM;
    config.pin_d6       = Y8_GPIO_NUM;
    config.pin_d7       = Y9_GPIO_NUM;
    config.pin_xclk     = XCLK_GPIO_NUM;
    config.pin_pclk     = PCLK_GPIO_NUM;
    config.pin_vsync    = VSYNC_GPIO_NUM;
    config.pin_href     = HREF_GPIO_NUM;
    config.pin_sccb_sda = SIOD_GPIO_NUM;
    config.pin_sccb_scl = SIOC_GPIO_NUM;
    config.pin_pwdn     = PWDN_GPIO_NUM;
    config.pin_reset    = RESET_GPIO_NUM;
    config.xclk_freq_hz = 20000000;
    config.pixel_format = PIXFORMAT_JPEG;

    if (psramFound()) {
        config.frame_size   = FRAMESIZE_VGA;  // 640x480
        config.jpeg_quality = 12;
        config.fb_count     = 2;
        config.grab_mode    = CAMERA_GRAB_LATEST; // Luon lay frame moi nhat, tranh frame cu dong bang trong DMA
    } else {
        config.frame_size   = FRAMESIZE_CIF;  // 400x296
        config.jpeg_quality = 15;
        config.fb_count     = 1;
    }

    esp_err_t err = esp_camera_init(&config);
    if (err != ESP_OK) {
        Serial.printf("[CAM] Khoi tao camera that bai! Ma loi: 0x%x\n", err);
        return false;
    }

    sensor_t *s = esp_camera_sensor_get();
    if (s != NULL) {
        s->set_brightness(s, 1);
        s->set_contrast(s, 1);
        s->set_saturation(s, 0);
    }

    Serial.println("[CAM] Khoi tao Camera OV2640 thanh cong!");
    return true;
}

// =========================================================================
// 2. GIAO DIỆN WEB CẤU HÌNH THỦ CÔNG (AP THUẦN 192.168.4.1 / IP STA)
// =========================================================================
const char PORTAL_HTML[] PROGMEM = R"rawliteral(
<!DOCTYPE html>
<html lang="vi">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>PBL4 WiFi Config</title>
    <style>
        * { box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
        body { background: #0f172a; color: #f8fafc; padding: 14px; display: flex; justify-content: center; }
        .card { background: #1e293b; border-radius: 14px; width: 100%; max-width: 460px; padding: 20px; box-shadow: 0 10px 25px rgba(0,0,0,0.45); border: 1px solid #334155; }
        .header { text-align: center; margin-bottom: 16px; }
        .header h1 { font-size: 1.25rem; color: #38bdf8; margin-top: 6px; }
        .header p { font-size: 0.82rem; color: #94a3b8; margin-top: 3px; }
        .badge { display: inline-block; background: #0284c7; color: #fff; padding: 3px 10px; border-radius: 20px; font-size: 0.74rem; font-weight: 600; }
        .status-box { background: #090d16; border: 1px solid #1e293b; border-radius: 8px; padding: 12px; margin-bottom: 14px; font-size: 0.84rem; }
        .status-row { display: flex; justify-content: space-between; gap: 8px; margin-bottom: 5px; }
        .status-row:last-child { margin-bottom: 0; }
        .status-val { font-weight: 600; color: #38bdf8; text-align: right; word-break: break-all; }
        .alert-err { background: #450a0a; border: 1px solid #dc2626; color: #fecaca; border-radius: 8px; padding: 10px 12px; margin-bottom: 14px; font-size: 0.84rem; line-height: 1.4; }
        .running-actions { display: flex; flex-direction: column; gap: 8px; margin-bottom: 16px; }
        .section-title { font-size: 0.9rem; font-weight: 600; color: #cbd5e1; margin: 14px 0 8px 0; }
        .vault-list { list-style: none; margin-bottom: 14px; }
        .vault-item { display: flex; justify-content: space-between; align-items: center; gap: 10px; background: #0f172a; border: 1px solid #334155; border-radius: 8px; padding: 10px 12px; margin-bottom: 8px; }
        .vault-info { min-width: 0; flex: 1; }
        .vault-ssid { font-size: 0.9rem; font-weight: 600; color: #f8fafc; word-break: break-word; }
        .vault-srv { font-size: 0.76rem; color: #94a3b8; margin-top: 2px; word-break: break-all; }
        .vault-btns { display: flex; gap: 6px; flex-shrink: 0; }
        .btn-conn { background: #16a34a; color: #fff; border: none; padding: 7px 11px; border-radius: 6px; font-size: 0.8rem; font-weight: 600; cursor: pointer; }
        .btn-conn:hover { background: #15803d; }
        .btn-del { background: #dc2626; color: #fff; border: none; padding: 7px 10px; border-radius: 6px; font-size: 0.8rem; font-weight: 600; cursor: pointer; }
        .btn-del:hover { background: #b91c1c; }
        .btn-stop { width: 100%; padding: 11px; background: #dc2626; color: #fff; border: none; border-radius: 8px; font-size: 0.92rem; font-weight: 600; cursor: pointer; }
        .btn-stop:hover { background: #b91c1c; }
        .btn-sync { width: 100%; padding: 10px; background: #0f766e; color: #fff; border: none; border-radius: 8px; font-size: 0.88rem; font-weight: 600; cursor: pointer; }
        .btn-sync:hover { background: #115e59; }
        label { font-size: 0.8rem; color: #94a3b8; display: block; margin-bottom: 4px; }
        input { width: 100%; padding: 10px 12px; border-radius: 7px; border: 1px solid #334155; background: #090d16; color: #fff; font-size: 0.92rem; margin-bottom: 11px; }
        input:focus { outline: none; border-color: #38bdf8; }
        .form-btns { display: flex; gap: 8px; margin-top: 4px; }
        .btn-save { flex: 1; padding: 11px 8px; background: #334155; color: #f8fafc; border: 1px solid #475569; border-radius: 8px; font-size: 0.86rem; font-weight: 600; cursor: pointer; }
        .btn-save:hover { background: #475569; }
        .btn-submit { flex: 1; padding: 11px 8px; background: #2563eb; color: #fff; border: none; border-radius: 8px; font-size: 0.86rem; font-weight: 600; cursor: pointer; }
        .btn-submit:hover { background: #1d4ed8; }
    </style>
</head>
<body>
    <div class="card">
        <div class="header">
            <span class="badge">Node 1: ESP32-CAM</span>
            <h1>📡 PBL4 WiFi & Server Config</h1>
            <p>Chế độ thủ công · AP thuần siêu ổn định · Không tự động nối</p>
        </div>

        <div class="status-box">
            <div class="status-row"><span>Trạng thái:</span><span class="status-val">{WIFI_STATUS}</span></div>
            <div class="status-row"><span>Mạng hiện tại:</span><span class="status-val">{CURRENT_SSID}</span></div>
            <div class="status-row"><span>Địa chỉ IP:</span><span class="status-val">{CURRENT_IP}</span></div>
            <div class="status-row"><span>Máy chủ AI:</span><span class="status-val">{CURRENT_SERVER}</span></div>
        </div>

        {ERROR_BOX}
        {RUNNING_CONTROLS}

        <div class="section-title">📂 Danh sách mạng đã lưu ({VAULT_COUNT}/5)</div>
        <ul class="vault-list">
            {VAULT_ITEMS}
        </ul>

        <div class="section-title">➕ Thêm / Cập nhật cấu hình mạng</div>
        <form action="/save" method="POST">
            <label>Tên Wi-Fi 2.4GHz (SSID):</label>
            <input type="text" name="ssid" value="{FORM_SSID}" placeholder="Ví dụ: PBL4_Station" required>

            <label>Mật khẩu Wi-Fi (để trống nếu mạng mở):</label>
            <input type="text" name="pass" value="" placeholder="Nhập mật khẩu Wi-Fi">

            <label>Địa chỉ Máy chủ AI (Flask Port 5001):</label>
            <input type="text" name="server" value="{FORM_SERVER}" placeholder="http://192.168.137.1:5001" required>

            <div class="form-btns">
                <button type="submit" name="mode" value="save" class="btn-save">💾 Lưu vào danh sách</button>
                <button type="submit" name="mode" value="connect" class="btn-submit">🚀 Lưu & Kết nối</button>
            </div>
        </form>
    </div>
</body>
</html>
)rawliteral";

void sendHtmlAndClose(int code, const String& html) {
    server.sendHeader("Cache-Control", "no-store, no-cache, must-revalidate");
    server.sendHeader("Connection", "close");
    server.send(code, "text/html; charset=utf-8", html);
}

void handleRoot() {
    loadSavedWifis();

    bool isConnected = (portalMode == MODE_STA_RUNNING && WiFi.status() == WL_CONNECTED);
    String statusText = isConnected ? "🟢 Đang chạy Wi-Fi" : "🟡 Chế độ AP cấu hình (Chờ bấm Kết nối)";
    String currentSsid = isConnected ? htmlEscape(WiFi.SSID()) : "(Chưa kết nối)";
    String currentIp = isConnected ? WiFi.localIP().toString() : WiFi.softAPIP().toString() + " (AP)";
    String currentServer = htmlEscape(active_server);

    String errorBox = "";
    if (lastErrorMsg.length() > 0) {
        errorBox = "<div class='alert-err'>⚠️ " + htmlEscape(lastErrorMsg) + "</div>";
    }

    String runningControls = "";
    if (isConnected) {
        runningControls =
            "<div class='running-actions'>"
            "<form action='/stop' method='POST'><button type='submit' class='btn-stop'>⏹ Ngắt kết nối & Bật lại AP cấu hình</button></form>"
            "<form action='/sync_now' method='POST'><button type='submit' class='btn-sync'>📡 Phát sóng đồng bộ lại sang ESP8266</button></form>"
            "</div>";
    }

    String vaultItems = "";
    if (savedWifiCount == 0) {
        vaultItems = "<li class='vault-item' style='justify-content:center;color:#94a3b8;font-size:0.84rem;'>Chưa có mạng nào được lưu. Hãy nhập ở ô bên dưới.</li>";
    } else {
        for (int i = 0; i < savedWifiCount; i++) {
            bool isActive = (isConnected && savedWifis[i].ssid == WiFi.SSID());
            String activeTag = isActive ? " <span style='color:#4ade80;font-size:0.74rem;'>(Đang chạy)</span>" : "";
            vaultItems += "<li class='vault-item'><div class='vault-info'>";
            vaultItems += "<div class='vault-ssid'>📶 " + htmlEscape(savedWifis[i].ssid) + activeTag + "</div>";
            vaultItems += "<div class='vault-srv'>AI: " + htmlEscape(savedWifis[i].server) + "</div>";
            vaultItems += "</div><div class='vault-btns'>";
            vaultItems += "<form action='/connect' method='POST' style='margin:0;'><input type='hidden' name='idx' value='" + String(i) + "'><button type='submit' class='btn-conn'>Kết nối</button></form>";
            vaultItems += "<form action='/delete' method='POST' style='margin:0;' onsubmit='return confirm(\"Xóa mạng này khỏi danh sách?\")'><input type='hidden' name='idx' value='" + String(i) + "'><button type='submit' class='btn-del'>Xóa</button></form>";
            vaultItems += "</div></li>";
        }
    }

    String html = FPSTR(PORTAL_HTML);
    html.replace("{WIFI_STATUS}", statusText);
    html.replace("{CURRENT_SSID}", currentSsid);
    html.replace("{CURRENT_IP}", currentIp);
    html.replace("{CURRENT_SERVER}", currentServer);
    html.replace("{ERROR_BOX}", errorBox);
    html.replace("{RUNNING_CONTROLS}", runningControls);
    html.replace("{VAULT_COUNT}", String(savedWifiCount));
    html.replace("{VAULT_ITEMS}", vaultItems);
    html.replace("{FORM_SSID}", "");
    html.replace("{FORM_SERVER}", htmlEscape(active_server));

    sendHtmlAndClose(200, html);
}

void handleCaptiveRedirect() {
    if (portalMode == MODE_AP_CONFIG) {
        server.sendHeader("Location", "http://192.168.4.1/", true);
        server.sendHeader("Cache-Control", "no-store");
        server.send(302, "text/plain", "");
    } else {
        handleRoot();
    }
}

void handleSave() {
    if (!server.hasArg("ssid")) {
        server.send(400, "text/plain; charset=utf-8", "Thieu ten WiFi!");
        return;
    }

    String inputSsid = server.arg("ssid");
    inputSsid.trim();
    String inputPass = server.hasArg("pass") ? server.arg("pass") : "";
    String inputServer = server.hasArg("server") ? normalizeServerUrl(server.arg("server")) : active_server;
    String mode = server.hasArg("mode") ? server.arg("mode") : "save";

    if (inputSsid.length() == 0) {
        server.send(400, "text/plain; charset=utf-8", "Ten WiFi khong duoc de trong!");
        return;
    }

    saveWifiToVault(inputSsid, inputPass, inputServer);
    lastErrorMsg = "";

    if (mode == "connect") {
        pendingSsid = inputSsid;
        pendingPass = inputPass;
        pendingServer = inputServer;
        pendingAction = ACTION_CONNECT;
        pendingActionAt = millis() + 300;

        String resp =
            "<!DOCTYPE html><html lang='vi'><head><meta charset='UTF-8'><meta name='viewport' content='width=device-width,initial-scale=1'></head>"
            "<body style='background:#0f172a;color:#f8fafc;padding:30px;text-align:center;font-family:sans-serif;'>"
            "<h2 style='color:#38bdf8;'>🚀 Đã lưu & Đang bắt đầu kết nối...</h2>"
            "<p style='color:#cbd5e1;margin-top:12px;'>Mạng: <b>" + htmlEscape(inputSsid) + "</b></p>"
            "<p style='color:#94a3b8;margin-top:6px;'>Máy chủ AI: <b>" + htmlEscape(inputServer) + "</b></p>"
            "<p style='color:#94a3b8;margin-top:14px;font-size:0.9rem;'>AP ESP32-CAM-CONFIG sẽ tắt khi kết nối thành công và tự đồng bộ sang ESP8266.<br>Nếu kết nối lỗi sau 15 giây, AP sẽ tự bật lại.</p>"
            "</body></html>";
        sendHtmlAndClose(200, resp);
    } else {
        server.sendHeader("Location", "/", true);
        server.send(303, "text/plain", "");
    }
}

void handleConnectFromList() {
    if (!server.hasArg("idx")) {
        server.send(400, "text/plain; charset=utf-8", "Thieu chi so mang!");
        return;
    }
    loadSavedWifis();
    int idx = server.arg("idx").toInt();
    if (idx < 0 || idx >= savedWifiCount) {
        server.sendHeader("Location", "/", true);
        server.send(303, "text/plain", "");
        return;
    }

    lastErrorMsg = "";
    pendingSsid = savedWifis[idx].ssid;
    pendingPass = savedWifis[idx].pass;
    pendingServer = savedWifis[idx].server;
    pendingAction = ACTION_CONNECT;
    pendingActionAt = millis() + 300;

    String resp =
        "<!DOCTYPE html><html lang='vi'><head><meta charset='UTF-8'><meta name='viewport' content='width=device-width,initial-scale=1'></head>"
        "<body style='background:#0f172a;color:#f8fafc;padding:30px;text-align:center;font-family:sans-serif;'>"
        "<h2 style='color:#4ade80;'>🔗 Đang kết nối vào mạng đã chọn...</h2>"
        "<p style='color:#cbd5e1;margin-top:12px;'>Mạng: <b>" + htmlEscape(pendingSsid) + "</b></p>"
        "<p style='color:#94a3b8;margin-top:6px;'>Máy chủ AI: <b>" + htmlEscape(pendingServer) + "</b></p>"
        "<p style='color:#94a3b8;margin-top:14px;font-size:0.9rem;'>ESP32-CAM sẽ kết nối và tự đồng bộ sang ESP8266.<br>Nếu sai mật khẩu hoặc Wi-Fi chưa bật, AP sẽ tự mở lại sau 15 giây.</p>"
        "</body></html>";
    sendHtmlAndClose(200, resp);
}

void handleDelete() {
    if (server.hasArg("idx")) {
        int idx = server.arg("idx").toInt();
        Serial.printf("[VAULT] Xoa mang slot %d\n", idx);
        deleteWifiFromVault(idx);
    }
    server.sendHeader("Location", "/", true);
    server.send(303, "text/plain", "");
}

void handleStop() {
    pendingAction = ACTION_STOP;
    pendingActionAt = millis() + 250;
    String resp =
        "<!DOCTYPE html><html lang='vi'><head><meta charset='UTF-8'><meta name='viewport' content='width=device-width,initial-scale=1'></head>"
        "<body style='background:#0f172a;color:#f8fafc;padding:30px;text-align:center;font-family:sans-serif;'>"
        "<h2 style='color:#f87171;'>⏹ Đang ngắt kết nối & Bật lại AP cấu hình...</h2>"
        "<p style='color:#cbd5e1;margin-top:12px;'>Cả ESP32-CAM và ESP8266 đang quay về chế độ chờ cấu hình.</p>"
        "<p style='color:#94a3b8;margin-top:8px;'>Hãy kết nối lại Wi-Fi <b>ESP32-CAM-CONFIG</b> và mở <b>http://192.168.4.1/</b>.</p>"
        "</body></html>";
    sendHtmlAndClose(200, resp);
}

void handleSyncNow() {
    if (portalMode == MODE_STA_RUNNING && WiFi.status() == WL_CONNECTED && active_ssid.length() > 0) {
        broadcastWifiCredentials(active_ssid, active_pass, active_server, 20);
        sendHtmlAndClose(200, "<script>alert('Đã phát sóng đồng bộ sang ESP8266 thành công!'); window.location.href='/';</script>");
    } else {
        sendHtmlAndClose(200, "<script>alert('Chưa kết nối Wi-Fi để đồng bộ!'); window.location.href='/';</script>");
    }
}

void setupWebRoutes() {
    server.on("/", HTTP_GET, handleRoot);
    server.on("/save", HTTP_POST, handleSave);
    server.on("/connect", HTTP_POST, handleConnectFromList);
    server.on("/delete", HTTP_POST, handleDelete);
    server.on("/delete", HTTP_GET, handleDelete);
    server.on("/stop", HTTP_POST, handleStop);
    server.on("/sync_now", HTTP_POST, handleSyncNow);

    // Captive Portal probes (Android, iOS/macOS, Windows) + favicon
    server.on("/generate_204", HTTP_GET, handleCaptiveRedirect);
    server.on("/gen_204", HTTP_GET, handleCaptiveRedirect);
    server.on("/hotspot-detect.html", HTTP_GET, handleCaptiveRedirect);
    server.on("/library/test/success.html", HTTP_GET, handleCaptiveRedirect);
    server.on("/connecttest.txt", HTTP_GET, handleCaptiveRedirect);
    server.on("/ncsi.txt", HTTP_GET, handleCaptiveRedirect);
    server.on("/fwlink", HTTP_GET, handleCaptiveRedirect);
    server.on("/favicon.ico", HTTP_GET, []() { server.send(204, "image/x-icon", ""); });
    server.onNotFound(handleCaptiveRedirect);
    server.begin();
}

// =========================================================================
// 3. ĐỒNG BỘ CẤU HÌNH WIFI SANG ESP8266 QUA SÓNG ESP-NOW (HT20, KHÔNG CHẶN AP)
// =========================================================================
void broadcastWifiCredentials(const String& target_ssid, const String& target_pass, const String& target_server, int packetCount) {
    if (target_ssid.length() == 0) return;
    if (WiFi.status() != WL_CONNECTED) return;

    Serial.println("\n[ESP-NOW] ===============================================");
    Serial.printf("[ESP-NOW] Dang phat dong bo (%d goi): SSID='%s', Server='%s'\n",
                  packetCount, target_ssid.c_str(), target_server.c_str());

    esp_wifi_set_ps(WIFI_PS_NONE);
    esp_wifi_set_bandwidth(WIFI_IF_STA, WIFI_BW_HT20);

    esp_now_deinit();
    if (esp_now_init() != ESP_OK) {
        Serial.println("[ESP-NOW] Loi khoi tao esp_now!");
        return;
    }

    esp_now_peer_info_t peerInfo = {};
    memset(&peerInfo, 0, sizeof(peerInfo));
    for (int i = 0; i < 6; i++) {
        peerInfo.peer_addr[i] = 0xFF;
    }
    peerInfo.encrypt = false;
    peerInfo.ifidx = WIFI_IF_STA;
    peerInfo.channel = WiFi.channel();

    esp_err_t addRes = esp_now_add_peer(&peerInfo);
    if (addRes != ESP_OK) {
        Serial.printf("[ESP-NOW] Add peer that bai (%d)!\n", addRes);
    }

    struct_wifi_sync pkt;
    memset(&pkt, 0, sizeof(pkt));
    memcpy(pkt.magic, WIFI_SYNC_MAGIC, WIFI_SYNC_MAGIC_LEN);
    strncpy(pkt.ssid, target_ssid.c_str(), sizeof(pkt.ssid) - 1);
    strncpy(pkt.pass, target_pass.c_str(), sizeof(pkt.pass) - 1);
    strncpy(pkt.server, target_server.c_str(), sizeof(pkt.server) - 1);

    int delayMs = (target_ssid == WIFI_STOP_CMD) ? 30 : ((packetCount <= 16) ? 70 : 65);
    int successCount = 0;
    for (int i = 0; i < packetCount; i++) {
        if (esp_now_send(peerInfo.peer_addr, (uint8_t*)&pkt, sizeof(pkt)) == ESP_OK) {
            successCount++;
        }
        delay(delayMs);
        yield();
    }

    if (WiFi.status() == WL_CONNECTED && portalMode == MODE_STA_RUNNING && !is_streaming_active) {
        esp_wifi_set_ps(WIFI_PS_MIN_MODEM);
    }
    Serial.printf("[ESP-NOW] Hoan tat phat song! %d/%d goi tren kenh %d.\n", successCount, packetCount, WiFi.channel());
    Serial.println("[ESP-NOW] ===============================================");
}

// =========================================================================
// 4. CHUYỂN CHẾ ĐỘ: AP THUẦN SIÊU ỔN ĐỊNH <-> STA CHẠY WIFI
// =========================================================================
void startApConfigMode(const String& errorMsg) {
    lastErrorMsg = errorMsg;
    portalMode = MODE_AP_CONFIG;

    if (WiFi.getMode() != WIFI_OFF) {
        MDNS.end();
        esp_now_deinit();
        WiFi.disconnect(true, true);
        delay(80);
    }

    WiFi.persistent(false);
    WiFi.setAutoReconnect(false);
    WiFi.mode(WIFI_AP);
    WiFi.setSleep(false);
    esp_wifi_set_ps(WIFI_PS_NONE);
    esp_wifi_set_bandwidth(WIFI_IF_AP, WIFI_BW_HT20);
    WiFi.softAPConfig(IPAddress(192, 168, 4, 1), IPAddress(192, 168, 4, 1), IPAddress(255, 255, 255, 0));

    bool apOk = WiFi.softAP(AP_SSID, AP_PASS, AP_CHANNEL, 0, 4);
    WiFi.setTxPower(WIFI_POWER_17dBm);
    delay(150);

    dnsServer.stop();
    dnsServer.setErrorReplyCode(DNSReplyCode::NoError);
    dnsServer.start(53, "*", IPAddress(192, 168, 4, 1));

    Serial.println("\n[PORTAL] ===================================================");
    Serial.printf("[PORTAL] %s AP '%s' DANG PHAT (WPA2-PSK, KENH %d, CAPTIVE PORTAL)!\n",
                  apOk ? "✅" : "⚠️", AP_SSID, AP_CHANNEL);
    Serial.printf("[PORTAL] IP cau hinh: http://%s/ | Khong quet nen, khong tu dong ket noi.\n",
                  WiFi.softAPIP().toString().c_str());
    if (errorMsg.length() > 0) {
        Serial.printf("[PORTAL] Ghi chu loi truoc do: %s\n", errorMsg.c_str());
    }
    Serial.println("[PORTAL] ===================================================");
}

bool connectTargetWifi(const String& targetSsid, const String& targetPass, const String& targetServer) {
    portalMode = MODE_STA_CONNECTING;
    dnsServer.stop();
    WiFi.softAPdisconnect(true);
    delay(100);

    WiFi.persistent(false);
    WiFi.setAutoReconnect(true);
    WiFi.mode(WIFI_STA);
    WiFi.setSleep(false);
    esp_wifi_set_ps(WIFI_PS_NONE);
    esp_wifi_set_bandwidth(WIFI_IF_STA, WIFI_BW_HT20);
    WiFi.setTxPower(WIFI_POWER_15dBm);
    WiFi.disconnect();
    delay(100);

    Serial.printf("\n[WIFI] 🔗 Dang ket noi thu cong den '%s' (Server: %s)...\n",
                  targetSsid.c_str(), targetServer.c_str());
    WiFi.begin(targetSsid.c_str(), targetPass.c_str());

    unsigned long startMs = millis();
    while (WiFi.status() != WL_CONNECTED && (millis() - startMs) < STA_CONNECT_TIMEOUT_MS) {
        if (WiFi.status() == WL_CONNECT_FAILED) {
            break;
        }
        digitalWrite(INDICATOR_LED_PIN, !digitalRead(INDICATOR_LED_PIN));
        delay(250);
        Serial.print(".");
        yield();
    }

    if (WiFi.status() == WL_CONNECTED) {
        digitalWrite(INDICATOR_LED_PIN, HIGH); // Tắt LED (Active LOW)
        active_ssid = WiFi.SSID();
        active_pass = targetPass;
        active_server = normalizeServerUrl(targetServer);
        lastErrorMsg = "";
        portalMode = MODE_STA_RUNNING;

        Serial.println("\n[WIFI] ✅ Ket noi WiFi thanh cong!");
        Serial.printf("[WIFI] SSID:   '%s'\n", active_ssid.c_str());
        Serial.printf("[WIFI] IP STA: %s (Kenh %d, %d dBm)\n",
                      WiFi.localIP().toString().c_str(), WiFi.channel(), WiFi.RSSI());
        Serial.printf("[WIFI] Server: %s\n", active_server.c_str());

        if (MDNS.begin(MDNS_HOSTNAME)) {
            MDNS.addService("http", "tcp", 80);
            MDNS.addService("http", "tcp", STREAM_SERVER_PORT);
            Serial.printf("[mDNS] ✅ Quan ly: http://%s.local/ | Stream: http://%s.local:%d/stream\n",
                          MDNS_HOSTNAME, MDNS_HOSTNAME, STREAM_SERVER_PORT);
        }

        if (!isCameraServerStarted) {
            isCameraServerStarted = startCameraServer(STREAM_SERVER_PORT);
        }

        heartbeatFailCount = 0;
        baoDanhLenServer();

        // Phát đồng bộ ESP-NOW kéo ESP8266 vào đúng mạng & đúng IP Server
        broadcastWifiCredentials(active_ssid, active_pass, active_server, 20);

        if (!is_streaming_active) {
            WiFi.setSleep(true);
            esp_wifi_set_ps(WIFI_PS_MIN_MODEM);
        }
        return true;
    }

    Serial.printf("\n[WIFI] ❌ Khong the ket noi den '%s' (status=%d)! Quay lai AP cau hinh.\n",
                  targetSsid.c_str(), (int)WiFi.status());
    startApConfigMode("Không thể kết nối mạng '" + targetSsid + "' (sai mật khẩu, mạng 5GHz hoặc chưa bật).");
    return false;
}

// =========================================================================
// 5. BÁO DANH IP LÊN MÁY CHỦ FLASK SERVER COORDINATOR
// =========================================================================
void baoDanhLenServer() {
    if (WiFi.status() != WL_CONNECTED || is_streaming_active) return;

    WiFiClient client;
    HTTPClient http;
    http.setTimeout(1500);

    String register_url = normalizeServerUrl(active_server) + "/api/register_camera";
    if (http.begin(client, register_url)) {
        http.addHeader("Content-Type", "application/json");
        String jsonPayload = String("{\"node\":\"node1\",\"ip\":\"") + WiFi.localIP().toString() +
                             String("\",\"port\":") + String(STREAM_SERVER_PORT) +
                             String(",\"stream_url\":\"http://") + WiFi.localIP().toString() +
                             String(":") + String(STREAM_SERVER_PORT) + String("/stream\"}");

        int httpCode = http.POST(jsonPayload);
        if (httpCode > 0) {
            heartbeatFailCount = 0;
            Serial.printf("[NODE 1] Da bao danh len Flask Server: HTTP %d (IP: %s, Port: %d)\n",
                          httpCode, WiFi.localIP().toString().c_str(), STREAM_SERVER_PORT);
        } else {
            heartbeatFailCount++;
            Serial.printf("[NODE 1] Khong the bao danh len Server (%d, fail=%d)\n", httpCode, heartbeatFailCount);
        }
        http.end();
    } else {
        heartbeatFailCount++;
    }
}

// =========================================================================
// SETUP & LOOP
// =========================================================================
void setup() {
    WRITE_PERI_REG(RTC_CNTL_BROWN_OUT_REG, 0);
    Serial.begin(115200);
    delay(400);

    Serial.println("\n========================================================");
    Serial.println("🤖 ESP32-CAM Node 1 — PBL4 FaceHealth IoT");
    Serial.println("📡 MANUAL WIFI PORTAL (PURE AP + CAPTIVE PORTAL)");
    Serial.println("========================================================");

    pinMode(INDICATOR_LED_PIN, OUTPUT);
    digitalWrite(INDICATOR_LED_PIN, HIGH);

    loadSavedWifis();
    Serial.printf("[VAULT] Da nap %d mang tu Flash NVS (khong tu dong ket noi).\n", savedWifiCount);

    if (!initCamera()) {
        Serial.println("[FATAL] Dung chuong trinh vi camera khong hoat dong!");
        while (true) {
            digitalWrite(INDICATOR_LED_PIN, LOW); delay(200);
            digitalWrite(INDICATOR_LED_PIN, HIGH); delay(200);
        }
    }

    // 1. Khởi tạo AP thuần trước để LwIP TCP/IP sẵn sàng (tránh Invalid mbox khi gọi server.begin)
    startApConfigMode();

    // 2. Đăng ký routes WebServer sau khi LwIP đã sẵn sàng
    setupWebRoutes();
}

void loop() {
    if (portalMode == MODE_AP_CONFIG) {
        dnsServer.processNextRequest();
    }
    server.handleClient();

    unsigned long now = millis();

    // 1. Thực thi hành động chuyển trạng thái sau khi HTTP response đã gửi xong
    if (pendingAction != ACTION_NONE && (long)(now - pendingActionAt) >= 0) {
        PendingAction act = pendingAction;
        pendingAction = ACTION_NONE;
        if (act == ACTION_CONNECT) {
            connectTargetWifi(pendingSsid, pendingPass, pendingServer);
            return;
        } else if (act == ACTION_STOP) {
            Serial.println("\n[CONTROL] Nguoi dung bam NGAT -> Gui lenh __STOP__ sang ESP8266 va ve AP...");
            if (WiFi.status() == WL_CONNECTED) {
                broadcastWifiCredentials(WIFI_STOP_CMD, "", "", 12);
            }
            startApConfigMode();
            return;
        }
    }

    // 2. Chế độ AP thuần: chỉ phục vụ AP + Captive Portal + nháy LED chậm (không quét nền!)
    if (portalMode == MODE_AP_CONFIG) {
        static unsigned long lastBlink = 0;
        if (now - lastBlink > 800) {
            lastBlink = now;
            digitalWrite(INDICATOR_LED_PIN, !digitalRead(INDICATOR_LED_PIN));
        }
        delay(2);
        return;
    }

    // 3. Chế độ đang chạy STA: theo dõi rớt mạng + phát nhịp đồng bộ ESP-NOW + heartbeat Flask
    if (portalMode == MODE_STA_RUNNING) {
        static unsigned long disconnectSince = 0;
        static unsigned long lastSyncBeacon = 0;
        static unsigned long lastHeartbeat = 0;

        if (WiFi.status() != WL_CONNECTED) {
            if (disconnectSince == 0) {
                disconnectSince = now;
                Serial.println("[WIFI] ⚠️ Tam thoi mat ket noi Wi-Fi, dang cho khoi phuc (15s)...");
            } else if (now - disconnectSince > 15000) {
                disconnectSince = 0;
                Serial.println("[WIFI] ❌ Mat ket noi Wi-Fi qua 15s -> Quay lai AP cau hinh!");
                startApConfigMode("Mất kết nối Wi-Fi '" + active_ssid + "', đã tự động bật lại AP cấu hình.");
                return;
            }
        } else {
            disconnectSince = 0;
            digitalWrite(INDICATOR_LED_PIN, HIGH);

            if (!is_streaming_active && now - lastSyncBeacon >= 20000) {
                lastSyncBeacon = now;
                broadcastWifiCredentials(active_ssid, active_pass, active_server, 16);
            }

            unsigned long heartbeatInterval = (heartbeatFailCount >= 2) ? 300000UL : 30000UL;
            if (!is_streaming_active && now - lastHeartbeat >= heartbeatInterval) {
                lastHeartbeat = now;
                baoDanhLenServer();
            }
        }
    }

    delay(5);
}
