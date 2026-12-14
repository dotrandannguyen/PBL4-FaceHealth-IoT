/**
 * =========================================================================
 * PBL4 FaceHealth IoT — Firmware Cảm Biến Sức Khỏe & Hiển Thị LCD 1602
 * Bo mạch: ESP8266 (NodeMCU v2/v3 hoặc WeMos D1 Mini)
 * Cảm biến: MAX30102 (đo Nhịp tim & SpO2)
 * Màn hình: LCD 1602 giao tiếp I2C (PCF8574)
 * =========================================================================
 * Wi-Fi được cấu hình riêng trên từng bo; hồ sơ cũ vẫn được giữ trong EEPROM.
 * - Lưu tối đa 5 mạng Wi-Fi độc lập trong bộ nhớ EEPROM 1024 bytes.
 * - Không phát tán thông tin Wi-Fi qua ESP-NOW.
 * - Tự động kết nối lại mềm on-the-fly, KHÔNG khởi động lại chip,
 *   triệt tiêu hoàn toàn vòng lặp reboot ("đồng bộ liên tục").
 * - Bộ đếm Grace Period 15s chống ngắt mạng oan khi sóng chập chờn.
 * =========================================================================
 */

#include <Wire.h>
#include <ESP8266WiFi.h>
#include <ESP8266HTTPClient.h>
#include <WiFiClient.h>
#include <EEPROM.h>
#include "MAX30105.h"
#include "heartRate.h"
#include <time.h>
#include <LiquidCrystal_I2C.h>
#include <SoftwareSerial.h>
#include <ArduinoJson.h>
#include <math.h>
#if __has_include("local_config.h")
#include "local_config.h"
#endif
#ifndef PBL4_WIFI_SSID
#define PBL4_WIFI_SSID ""
#endif
#ifndef PBL4_WIFI_PASSWORD
#define PBL4_WIFI_PASSWORD ""
#endif
#ifndef PBL4_API_BASE_URL
#define PBL4_API_BASE_URL ""
#endif
#ifndef PBL4_DEVICE_TOKEN
#define PBL4_DEVICE_TOKEN ""
#endif

// =========================================================================
// 1. CẤU HÌNH CHÂN NỐI PHẦN CỨNG (PIN CONFIGURATION)
//    - Bus I2C riêng cho MAX30102: D1 (SCL), D2 (SDA) [3.3V thuần]
//    - Bus I2C riêng cho LCD 1602: D6 (SCL), D7 (SDA)
//    - Loa thông báo DFPlayer Mini: D5 (GPIO 14 -> trở 1kΩ -> RX DFPlayer)
// =========================================================================
#define PIN_MAX_SDA         D2        // GPIO 4  -> SDA của MAX30102
#define PIN_MAX_SCL         D1        // GPIO 5  -> SCL của MAX30102
#define PIN_LCD_SDA         D7        // GPIO 13 -> SDA của LCD 1602 I2C
#define PIN_LCD_SCL         D6        // GPIO 12 -> SCL của LCD 1602 I2C
#define LCD_I2C_ADDR        0x27      // Địa chỉ I2C của LCD 1602 (0x27 hoặc 0x3F)
#define PIN_DFP_TX          D5        // GPIO 14 -> qua điện trở 1kΩ nối vào RX của DFPlayer Mini
#define DFP_DEFAULT_VOLUME  20        // Âm lượng 0..30 (20 vừa to rõ vừa an toàn nguồn USB)

// Mã file giọng nói tương ứng trong E:\mp3\0001.mp3 .. 0006.mp3
#define AUDIO_TOUCH_START   1         // Xin chào, vui lòng giữ yên tay để đo sức khỏe
#define AUDIO_SUCCESS       2         // File âm thanh cũ; không phát cho thao tác lưu sức khỏe
#define AUDIO_EARLY_RELEASE 3         // Nhấc tay quá sớm, vui lòng đặt lại tay
#define AUDIO_HEALTH_ALERT  4         // Cảnh báo, chỉ số sức khỏe bất thường
#define AUDIO_SERVER_ERROR  5         // Lỗi kết nối máy chủ, vui lòng thử lại
#define AUDIO_SYSTEM_READY  6         // Hệ thống đã sẵn sàng, mời đặt tay lên cảm biến

// =========================================================================
// 2. CẤU TRÚC WIFI VAULT TRONG EEPROM
// =========================================================================
#define EEPROM_SIZE         1024
#define EEPROM_VAULT_MAGIC  0x50424C34 // "PBL4"
#define MAX_VAULT_SLOTS     5

// Hồ sơ Wi-Fi được nạp cục bộ hoặc đọc từ EEPROM
// Cấu trúc slot lưu trữ mạng trong Vault
struct WifiVaultSlot {
    char ssid[33];
    char pass[65];
};

// Cấu trúc toàn bộ Vault lưu trong EEPROM
struct EEPROMVaultData {
    uint32_t magic;
    uint8_t  count;
    WifiVaultSlot slots[MAX_VAULT_SLOTS];
    char     server[65];
    uint32_t checksum;
};

// =========================================================================
// 3. BIẾN MẠNG & THÔNG SỐ VẬN HÀNH (0% HARDCODE)
// =========================================================================
EEPROMVaultData vaultData;
String wifi_ssid = PBL4_WIFI_SSID;
String wifi_pass = PBL4_WIFI_PASSWORD;
String serverHost = PBL4_API_BASE_URL;
const int aiServicePort = 5001;
const char* deviceToken = PBL4_DEVICE_TOKEN;
const int apiPort = 8082;

LiquidCrystal_I2C lcd(LCD_I2C_ADDR, 16, 2);
MAX30105 sensor;
SoftwareSerial dfpSerial(-1, PIN_DFP_TX); // TX-only trên D5 (không bật ngắt RX)

const int32_t FINGER_ON_THRESHOLD  = 35000;
const int32_t FINGER_OFF_THRESHOLD = 20000;
const int     DEBOUNCE_OFF_SAMPLES = 20;

// Trạng thái máy hữu hạn (FSM)
enum SystemState {
    STATE_IDLE,          // Chờ nhân viên đặt tay (đã có Wi-Fi)
    STATE_WAIT_WIFI,    // Đang kết nối hoặc chờ cấu hình Wi-Fi
    STATE_STARTING,      // Vừa chạm tay, kích hoạt nhận diện AI
    STATE_MEASURING,     // Đang giữ tay đo nhịp tim & SpO2
    STATE_SENDING,       // Gửi kết quả sinh trắc học lên server
    STATE_RESULT,        // Hiển thị kết quả chấm công
    STATE_WAIT_RELEASE   // Chờ nhân viên nhấc tay ra
};

SystemState currentState = STATE_IDLE;
String currentSessionId = "";
String currentUserName = "";
int    currentMaNV = 0;
bool   faceMatched = false;

// Bộ lọc tín hiệu nhịp tim và SpO2
// Bộ lọc tín hiệu đỉnh nhịp tim & SpO2
float prevW_IR = 0;
float minIR = 999999, maxIR = 0;
float minRed = 999999, maxRed = 0;
double sumIR = 0, sumRed = 0;
long sampleCount = 0;
unsigned long lastPeakTime = 0;
int beatCount = 0;
int bpmHistory[5] = {0, 0, 0, 0, 0};
float spo2History[5] = {0, 0, 0, 0, 0};
unsigned long stateTimer = 0;

// =========================================================================
// TIỆN ÍCH CHUYỂN BUS I2C, LCD & CHUỖI
// =========================================================================
void selectMaxI2C() {
    Wire.begin(PIN_MAX_SDA, PIN_MAX_SCL);
    Wire.setClock(100000);
}

void selectLcdI2C() {
    Wire.begin(PIN_LCD_SDA, PIN_LCD_SCL);
    Wire.setClock(100000);
}

void showLcd(const String& line1, const String& line2) {
    selectLcdI2C();
    lcd.clear();
    lcd.setCursor(0, 0);
    lcd.print(line1);
    lcd.setCursor(0, 1);
    lcd.print(line2);
    selectMaxI2C(); // Luôn trả bus về MAX30102 ngay sau khi in LCD
}

String getCleanHost() {
    String cleanHost = serverHost;
    if (cleanHost.startsWith("http://")) cleanHost = cleanHost.substring(7);
    if (cleanHost.startsWith("https://")) cleanHost = cleanHost.substring(8);
    int colonIdx = cleanHost.indexOf(':');
    if (colonIdx > 0) cleanHost = cleanHost.substring(0, colonIdx);
    int slashIdx = cleanHost.indexOf('/');
    if (slashIdx > 0) cleanHost = cleanHost.substring(0, slashIdx);
    return cleanHost;
}

// =========================================================================
// ĐIỀU KHIỂN LOA DFPLAYER MINI (MP3-TF-16P V3.0) QUA D5 (TX-ONLY 9600 BAUD)
// =========================================================================
void dfpSendCmd(uint8_t cmd, uint8_t paramH, uint8_t paramL) {
    uint16_t sum = 0xFF + 0x06 + cmd + 0x00 + paramH + paramL;
    uint16_t checksum = (uint16_t)(0x10000UL - sum);
    uint8_t frame[10] = {
        0x7E, 0xFF, 0x06, cmd, 0x00,
        paramH, paramL,
        (uint8_t)((checksum >> 8) & 0xFF),
        (uint8_t)(checksum & 0xFF),
        0xEF
    };
    dfpSerial.write(frame, 10);
    dfpSerial.flush();
    delay(50);
}

void initDFPlayer() {
    dfpSerial.begin(9600);
    delay(800);                               // Chờ MP3-TF-16P V3.0 khởi động & quét thẻ SD
    dfpSendCmd(0x09, 0x00, 0x02);             // Chọn nguồn thẻ nhớ TF/MicroSD
    delay(300);                               // Bản V3.0 cần trễ >= 250ms giữa các lệnh
    dfpSendCmd(0x06, 0x00, DFP_DEFAULT_VOLUME); // Chỉnh âm lượng mặc định
    delay(250);
    Serial.printf("[AUDIO] DFPlayer Mini (D5 TX-only, vol=%d/30) da san sang!\n", DFP_DEFAULT_VOLUME);
}

void playVoice(uint16_t trackNumber) {
    Serial.printf("[AUDIO] Phat thong bao #%u\n", trackNumber);
    // CMD 0x03: phát theo thứ tự bài 1..6 trên thẻ (tương thích 100% mọi bản MP3-TF-16P V3.0)
    dfpSendCmd(0x03, (trackNumber >> 8) & 0xFF, trackNumber & 0xFF);
}

// Đọc lệnh test loa từ Serial ('1'..'6', '+', '-') dùng chung cho cả setup() và loop()
void handleAudioSerialTest() {
    while (Serial.available()) {
        char c = Serial.read();
        if (c >= '1' && c <= '6') {
            playVoice((uint16_t)(c - '0'));
        } else if (c == '+') {
            dfpSendCmd(0x06, 0x00, 25);
            Serial.println("[AUDIO] Tang am luong -> 25/30");
        } else if (c == '-') {
            dfpSendCmd(0x06, 0x00, 15);
            Serial.println("[AUDIO] Giam am luong -> 15/30");
        }
    }
}

// Kiểm tra xem chân có được kéo lên bởi điện trở pull-up ngoài (trên module MAX30102) hay hở mạch
static int checkExternalPullup(uint8_t pin) {
    pinMode(pin, OUTPUT);
    digitalWrite(pin, LOW);
    delayMicroseconds(50);
    pinMode(pin, INPUT); // Tắt pull-up nội của ESP8266
    delayMicroseconds(200);
    return digitalRead(pin);
}

static void scanI2CBus(const char* label) {
    Serial.printf("[I2C-DIAG] Quet toan bo dia chi tren %s: ", label);
    int found = 0;
    for (uint8_t addr = 0x03; addr <= 0x77; addr++) {
        Wire.beginTransmission(addr);
        if (Wire.endTransmission() == 0) {
            Serial.printf("0x%02X ", addr);
            found++;
        }
        yield();
    }
    if (found == 0) Serial.print("(KHONG THAY THIET BI NAO)");
    Serial.println();
}

// Chẩn đoán chi tiết bus I2C của MAX30102 trên D1(SCL)/D2(SDA)
void diagnoseMaxI2C() {
    int puD1 = checkExternalPullup(PIN_MAX_SCL);
    int puD2 = checkExternalPullup(PIN_MAX_SDA);
    Serial.printf("[I2C-DIAG] Pull-up ngoai (khong pullup noi): puD1=%d, puD2=%d (1=co noi MAX, 0=ho mach)\n", puD1, puD2);

    selectMaxI2C();
    Serial.printf("[I2C-DIAG] Muc dien ap chan D1(SCL)=%d, D2(SDA)=%d (chuan la 1/1)\n",
                  digitalRead(PIN_MAX_SCL), digitalRead(PIN_MAX_SDA));

    Wire.beginTransmission(0x57);
    uint8_t err57 = Wire.endTransmission();
    Serial.printf("[I2C-DIAG] Probe 0x57 (chuan D1=SCL, D2=SDA) -> err=%d (0=OK, 2=NACK/mat ket noi, 4=bus treo)\n", err57);

    // Thử đảo chéo SCL/SDA để phát hiện trường hợp cắm ngược 2 dây D1 <-> D2
    Wire.begin(PIN_MAX_SCL, PIN_MAX_SDA);
    Wire.setClock(100000);
    Wire.beginTransmission(0x57);
    uint8_t errSwapped = Wire.endTransmission();
    Serial.printf("[I2C-DIAG] Probe 0x57 DAO CHEO (D2=SCL, D1=SDA) -> err=%d\n", errSwapped);

    selectMaxI2C();
    scanI2CBus("D1/D2");

    selectLcdI2C();
    scanI2CBus("LCD D6/D7");

    selectMaxI2C();
}

// =========================================================================
// QUẢN LÝ MULTI-WIFI VAULT (EEPROM 1024 BYTES)
// =========================================================================
uint32_t calculateChecksum(const EEPROMVaultData& data) {
    uint32_t sum = 0x12345678;
    const uint8_t* p = (const uint8_t*)&data;
    size_t len = offsetof(EEPROMVaultData, checksum);
    for (size_t i = 0; i < len; i++) {
        sum = ((sum << 5) + sum) ^ p[i];
    }
    return sum;
}

void saveVault() {
    vaultData.magic = EEPROM_VAULT_MAGIC;
    vaultData.checksum = calculateChecksum(vaultData);
    EEPROM.begin(EEPROM_SIZE);
    EEPROM.put(0, vaultData);
    EEPROM.commit();
    EEPROM.end();
    Serial.printf("[VAULT] Da luu kho mang vao EEPROM (%d mang, Server: %s)\n", vaultData.count, vaultData.server);
}

void loadVault() {
    EEPROM.begin(EEPROM_SIZE);
    EEPROM.get(0, vaultData);
    EEPROM.end();

    if (vaultData.magic != EEPROM_VAULT_MAGIC || vaultData.checksum != calculateChecksum(vaultData)) {
        Serial.println("[VAULT] Khoi tao EEPROM Vault moi (0 mang, magic mismatch)...");
        vaultData.magic = EEPROM_VAULT_MAGIC;
        vaultData.count = 0;
        memset(vaultData.slots, 0, sizeof(vaultData.slots));
        strncpy(vaultData.server, PBL4_API_BASE_URL, sizeof(vaultData.server) - 1);
        saveVault();
    } else {
        if (vaultData.count > MAX_VAULT_SLOTS) vaultData.count = MAX_VAULT_SLOTS;
        serverHost = String(vaultData.server);
        Serial.printf("[VAULT] Doc thanh cong tu EEPROM: %d mang da luu. Server: '%s'\n", vaultData.count, serverHost.c_str());
        for (int i = 0; i < vaultData.count; i++) {
            Serial.printf("[VAULT]   Slot %d: '%s'\n", i, vaultData.slots[i].ssid);
        }
    }

    if (vaultData.count > 0) {
        wifi_ssid = String(vaultData.slots[0].ssid);
        wifi_pass = String(vaultData.slots[0].pass);
    }
}

void addWifiToVault(const char* s_ssid, const char* s_pass, const char* s_server) {
    if (strlen(s_ssid) == 0) return;

    int foundIdx = -1;
    for (int i = 0; i < vaultData.count; i++) {
        if (strcmp(vaultData.slots[i].ssid, s_ssid) == 0) {
            foundIdx = i;
            break;
        }
    }

    if (foundIdx != -1) {
        strncpy(vaultData.slots[foundIdx].pass, s_pass, sizeof(vaultData.slots[foundIdx].pass) - 1);
        Serial.printf("[VAULT] Cap nhat mat khau cho mang '%s' tai slot %d\n", s_ssid, foundIdx);
    } else {
        if (vaultData.count < MAX_VAULT_SLOTS) {
            int idx = vaultData.count++;
            strncpy(vaultData.slots[idx].ssid, s_ssid, sizeof(vaultData.slots[idx].ssid) - 1);
            strncpy(vaultData.slots[idx].pass, s_pass, sizeof(vaultData.slots[idx].pass) - 1);
            Serial.printf("[VAULT] Them mang moi '%s' vao slot %d\n", s_ssid, idx);
        } else {
            // FIFO: Shift 1..4 xuống 0..3, gán slot 4
            for (int i = 0; i < MAX_VAULT_SLOTS - 1; i++) {
                vaultData.slots[i] = vaultData.slots[i + 1];
            }
            strncpy(vaultData.slots[MAX_VAULT_SLOTS - 1].ssid, s_ssid, sizeof(vaultData.slots[MAX_VAULT_SLOTS - 1].ssid) - 1);
            strncpy(vaultData.slots[MAX_VAULT_SLOTS - 1].pass, s_pass, sizeof(vaultData.slots[MAX_VAULT_SLOTS - 1].pass) - 1);
            Serial.printf("[VAULT] Kho day (5 mang), xoay vong FIFO slot cu nhat -> Mang moi: '%s'\n", s_ssid);
        }
    }

    if (s_server != NULL && strlen(s_server) > 0) {
        strncpy(vaultData.server, s_server, sizeof(vaultData.server) - 1);
        serverHost = String(s_server);
    }

    saveVault();
}

// 3. BỘ LỌC TRUNG VỊ (MEDIAN FILTER)
// =========================================================================
int getMedianInt(int arr[], int n) {
    int temp[5];
    memcpy(temp, arr, n * sizeof(int));
    for (int i = 0; i < n - 1; i++) {
        for (int j = i + 1; j < n; j++) {
            if (temp[i] > temp[j]) { int t = temp[i]; temp[i] = temp[j]; temp[j] = t; }
        }
    }
    return temp[n / 2];
}

float getMedianFloat(float arr[], int n) {
    float temp[5];
    memcpy(temp, arr, n * sizeof(float));
    for (int i = 0; i < n - 1; i++) {
        for (int j = i + 1; j < n; j++) {
            if (temp[i] > temp[j]) { float t = temp[i]; temp[i] = temp[j]; temp[j] = t; }
        }
    }
    return temp[n / 2];
}

// =========================================================================
// GIAO TIẾP MẠNG VỚI BACKEND IOT (PORT 8082)
// =========================================================================
bool isPrivateApiBase(const String& raw, String& normalized) {
    String value = raw;
    value.trim();
    if (!value.startsWith("http://") || value.indexOf('@') >= 0 || value.indexOf('#') >= 0 || value.indexOf('?') >= 0) return false;
    while (value.endsWith("/")) value.remove(value.length() - 1);
    String authority = value.substring(7);
    if (authority.indexOf('/') >= 0) return false;
    int colon = authority.lastIndexOf(':');
    if (colon <= 0 || authority.substring(colon + 1) != String(apiPort)) return false;
    IPAddress address;
    if (!address.fromString(authority.substring(0, colon))) return false;
    uint8_t a = address[0], b = address[1];
    bool local = a == 10 || (a == 172 && b >= 16 && b <= 31) || (a == 192 && b == 168) ;
    if (!local) return false;
    normalized = value;
    return true;
}

String apiUrl(const char* path) {
    String base;
    if (!isPrivateApiBase(serverHost, base)) return "";
    return base + path;
}

bool apiStartSession() {
    if (WiFi.status() != WL_CONNECTED || strlen(deviceToken) < 32) return false;
    String url = apiUrl("/api/iot/start");
    if (url.length() == 0) return false;
    WiFiClient client;
    HTTPClient http;
    if (!http.begin(client, url)) return false;
    http.setTimeout(25000);
    http.addHeader("Content-Type", "application/json");
    http.addHeader("X-Device-Token", deviceToken);
    int httpCode = http.POST("{}");
    String response = httpCode > 0 ? http.getString() : "";
    http.end();
    if (httpCode != 200 || response.length() > 4096) return false;
    JsonDocument doc;
    if (deserializeJson(doc, response) || !doc["ok"].as<bool>() || !doc["matched"].as<bool>()) return false;
    String session = doc["session_id"] | "";
    if (session.length() != 32) return false;
    for (unsigned int i = 0; i < session.length(); i++) {
        char c = session[i];
        if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) return false;
    }
    currentSessionId = session;
    currentUserName = doc["name"] | "Nhan vien";
    faceMatched = true;
    return true;
}

bool apiSubmitBiometrics(int bpm, float spo2, String& actionOut, String& messageOut, int& httpCodeOut) {
    httpCodeOut = 0;
    if (WiFi.status() != WL_CONNECTED || currentSessionId.length() != 32 || strlen(deviceToken) < 32) return false;
    String url = apiUrl("/api/iot/biometrics");
    if (url.length() == 0) return false;
    WiFiClient client;
    HTTPClient http;
    if (!http.begin(client, url)) return false;
    http.setTimeout(8000);
    http.addHeader("Content-Type", "application/json");
    http.addHeader("X-Device-Token", deviceToken);
    JsonDocument request;
    request["session_id"] = currentSessionId;
    request["bpm"] = bpm;
    request["spo2"] = spo2;
    String body;
    serializeJson(request, body);
    int httpCode = http.POST(body);
    httpCodeOut = httpCode;
    String response = httpCode > 0 ? http.getString() : "";
    http.end();
    if ((httpCode != 200 && httpCode != 201) || response.length() > 4096) return false;
    JsonDocument doc;
    if (deserializeJson(doc, response) || !doc["ok"].as<bool>() || !doc["persisted"].as<bool>()) return false;
    actionOut = doc["action"] | "HEALTH_SAVED";
    messageOut = doc["message"] | "Da luu so do suc khoe.";
    currentSessionId = "";
    return true;
}

void apiAbortSession() {
    if (WiFi.status() != WL_CONNECTED || currentSessionId.length() != 32 || strlen(deviceToken) < 32) return;
    String url = apiUrl("/api/iot/abort");
    if (url.length() == 0) return;
    WiFiClient client;
    HTTPClient http;
    if (!http.begin(client, url)) return;
    http.setTimeout(3000);
    http.addHeader("Content-Type", "application/json");
    http.addHeader("X-Device-Token", deviceToken);
    JsonDocument request;
    request["session_id"] = currentSessionId;
    String body;
    serializeJson(request, body);
    http.POST(body);
    http.end();
    currentSessionId = "";
}

// =========================================================================
// SETUP
// =========================================================================
void setup() {
    Serial.begin(115200);
    delay(300);

    // 1. Khởi tạo LCD 1602 trên bus I2C riêng (D7=SDA, D6=SCL)
    selectLcdI2C();
    lcd.init();
    lcd.backlight();
    showLcd("DANG KHOI DONG..", "VUI LONG DOI !");

    // 2. Khởi tạo loa DFPlayer Mini trên D5 trước để test loa độc lập kể cả khi MAX chưa nhận
    initDFPlayer();

    // 3. Khởi tạo cảm biến MAX30102 trên bus I2C riêng (D2=SDA, D1=SCL), thử lại tối đa 3 lần
    selectMaxI2C();
    Serial.println("\n[IoT] Khoi dong cam bien MAX30102 tren D1(SCL)/D2(SDA)...");
    bool sensorOk = false;
    for (int attempt = 1; attempt <= 3; attempt++) {
        if (sensor.begin(Wire, I2C_SPEED_STANDARD)) {
            sensorOk = true;
            break;
        }
        Serial.printf("[IoT] Thu lan %d/3 khong thay MAX30102, cho 150ms...\n", attempt);
        delay(150);
    }
    if (!sensorOk) {
        Serial.println("[IoT] KHONG TIM THAY MAX30102! Kiem tra day noi D1/D2.");
        diagnoseMaxI2C();
        showLcd("LOI PHAN CUNG!", "CHECK MAX30102");
        while (1) {
            handleAudioSerialTest();
            delay(50);
            yield();
        }
    }
    sensor.setup(0x24, 4, 2, 100, 411, 4096);
    Serial.println("[IoT] MAX30102 (D1/D2) & LCD (D6/D7) da san sang!");

    // 4. Đọc cấu hình từ EEPROM Vault (chỉ nạp thông tin tham khảo, KHÔNG tự kết nối mạng cũ)
    loadVault();
    if (vaultData.count == 0 && strlen(PBL4_WIFI_SSID) > 0) {
        addWifiToVault(PBL4_WIFI_SSID, PBL4_WIFI_PASSWORD, PBL4_API_BASE_URL);
    }
    if (strlen(PBL4_WIFI_SSID) > 0) {
        wifi_ssid = PBL4_WIFI_SSID;
        wifi_pass = PBL4_WIFI_PASSWORD;
    } else if (vaultData.count > 0) {
        wifi_ssid = String(vaultData.slots[0].ssid);
        wifi_pass = String(vaultData.slots[0].pass);
    }
    String configuredApiBase;
    if (isPrivateApiBase(PBL4_API_BASE_URL, configuredApiBase)) serverHost = configuredApiBase;
    else if (vaultData.server[0] != '\0') serverHost = String(vaultData.server);
    currentState = STATE_WAIT_WIFI;
    if (wifi_ssid.length() > 0) {
        WiFi.mode(WIFI_STA);
        WiFi.persistent(false);
        WiFi.setAutoReconnect(true);
        WiFi.begin(wifi_ssid.c_str(), wifi_pass.c_str());
    }

    // 5. Chờ kết nối Wi-Fi đã cấu hình trên thiết bị hoặc lưu trong EEPROM
    Serial.println("[WiFi] Dang cho ket noi mang da cau hinh...");
    currentState = STATE_WAIT_WIFI;
}

// =========================================================================
// VÒNG LẶP CHÍNH (LOOP)
// =========================================================================
void loop() {
    yield();
    unsigned long now = millis();

    // Tiện ích test nhanh loa qua Serial (gửi ký tự '1'..'6', '+', '-')
    handleAudioSerialTest();

    // 1. Kiểm tra kết nối Wi-Fi và thử kết nối lại nếu cần


    // 2. Chế độ chờ Wi-Fi: thử lại hồ sơ đã cấu hình mỗi 8 giây
    if (currentState == STATE_WAIT_WIFI) {
        static unsigned long lastWifiAttempt = 0;
        if (WiFi.status() == WL_CONNECTED) {
            currentState = STATE_IDLE;
            showLcd("Wi-Fi connected", WiFi.localIP().toString());
        } else if (wifi_ssid.length() > 0 && now - lastWifiAttempt >= 8000) {
            lastWifiAttempt = now;
            WiFi.begin(wifi_ssid.c_str(), wifi_pass.c_str());
        }
    }

    // 3. Grace Period 15 giây khi rớt mạng tạm thời -> quay về chờ Wi-Fi
    static unsigned long disconnectStartTime = 0;
    if (WiFi.status() != WL_CONNECTED && currentState == STATE_IDLE) {
        if (disconnectStartTime == 0) {
            disconnectStartTime = now;
            Serial.println("[WiFi] ⚠️ Tam thoi mat ket noi Wi-Fi, cho 15s...");
        }

        if (now - disconnectStartTime > 15000) {
            Serial.println("[WiFi] ❌ Mat ket noi qua 15 giay! Quay ve cho lenh tu ESP32-CAM...");
            disconnectStartTime = 0;
            currentState = STATE_WAIT_WIFI;
            return;
        }
        delay(20);
        return;
    } else {
        disconnectStartTime = 0;
    }

    // 4. Đọc cảm biến MAX30102
    sensor.check();
    if (!sensor.available()) {
        delay(5);
        return;
    }

    long irVal  = sensor.getFIFOIR();
    long redVal = sensor.getFIFORed();
    sensor.nextSample();

    // 5. Xử lý nhấc ngón tay (Debounce chống rung)
    static int fingerOffCount = 0;
    if (irVal < FINGER_OFF_THRESHOLD) {
        fingerOffCount++;
    } else {
        fingerOffCount = 0;
    }

    if (fingerOffCount >= DEBOUNCE_OFF_SAMPLES) {
        if (currentState == STATE_MEASURING || currentState == STATE_STARTING) {
            Serial.println("[IoT] Nhac tay qua som -> Huy phien do");
            apiAbortSession();
            showLcd("NHAC TAY QUA SOM", "GIU YEN 3-5 GIAY");
            playVoice(AUDIO_EARLY_RELEASE);
            currentState = STATE_IDLE;
            showLcd("DAT TAY LEN CAM", "BIEN DE BAT DAU");
        } else if (currentState == STATE_WAIT_RELEASE) {
            currentState = STATE_IDLE;
            showLcd("DAT TAY LEN CAM", "BIEN DE BAT DAU");
        }
        fingerOffCount = 0;
        beatCount = 0;
        minIR = 999999; maxIR = 0; minRed = 999999; maxRed = 0;
        sumIR = 0; sumRed = 0; sampleCount = 0;
        return;
    }

    // 6. Máy trạng thái (FSM)
    switch (currentState) {
        case STATE_IDLE: {
            if (irVal < FINGER_ON_THRESHOLD) break;

            Serial.println("\n[IoT] Phat hien cham ngon tay -> Kich hoat phien cham cong!");
            showLcd("DANG NHAN DIEN", "KHUON MAT...");
            playVoice(AUDIO_TOUCH_START);
            currentState = STATE_STARTING;
            stateTimer = now;

            if (!apiStartSession() || !faceMatched || currentSessionId.length() != 32) {
                Serial.println("[IoT] AI khong xac minh duoc danh tinh; huy do suc khoe, khong gui du lieu.");
                showLcd("CHUA XAC MINH", "THU LAI SAU");
                currentState = STATE_WAIT_RELEASE;
                stateTimer = now;
                playVoice(AUDIO_SERVER_ERROR);
                break;
            }

            Serial.printf("[IoT] AI da xac minh nhan vien '%s'\n", currentUserName.c_str());
            showLcd("CHAO: " + currentUserName.substring(0, 10), "GIU TAY DO 3-5s");

            sensor.clearFIFO();
            currentState = STATE_MEASURING;
            stateTimer = now;
            beatCount = 0;
            minIR = 999999; maxIR = 0; minRed = 999999; maxRed = 0;
            sumIR = 0; sumRed = 0; sampleCount = 0;
            lastPeakTime = 0;
            prevW_IR = 0;
            break;
        }

        case STATE_MEASURING: {
            if (irVal < minIR) minIR = irVal;
            if (irVal > maxIR) maxIR = irVal;
            if (redVal < minRed) minRed = redVal;
            if (redVal > maxRed) maxRed = redVal;
            sumIR += irVal;
            sumRed += redVal;
            sampleCount++;

            if (checkForBeat(irVal)) {
                if (lastPeakTime > 0) {
                    unsigned long ibi = now - lastPeakTime;
                    int bpm = 60000 / ibi;

                    if (bpm >= 45 && bpm <= 140) {
                        float dcIR  = sumIR / (sampleCount > 0 ? sampleCount : 1);
                        float dcRed = sumRed / (sampleCount > 0 ? sampleCount : 1);
                        float acIR  = (maxIR - minIR) / 2.0;
                        float acRed = (maxRed - minRed) / 2.0;

                        float R = NAN;
float spo2 = NAN;
if (dcIR > 0 && acIR > 0 && dcRed > 0 && acRed > 0) {
    R = (acRed / dcRed) / (acIR / dcIR);
    if (isfinite(R) && R > 0.0f) spo2 = 110.0f - 25.0f * R;
}
if (beatCount < 3 && isfinite(spo2) && spo2 >= 70.0f && spo2 <= 100.0f) {
    bpmHistory[beatCount] = bpm;
    spo2History[beatCount] = spo2;
    beatCount++;
}

                        Serial.printf("[IoT] Nhip %d/3: BPM=%d, SpO2=%.1f%%\n", beatCount, bpm, spo2);
                        showLcd((faceMatched ? currentUserName.substring(0, 10) : "DANG DO..."),
                                "NHIP: " + String(beatCount) + "/3 (" + String(bpm) + ")");

                        if (beatCount >= 3) {
                            currentState = STATE_SENDING;
                            stateTimer = now;
                            break;
                        }

                        minIR = 999999; maxIR = 0; minRed = 999999; maxRed = 0;
                        sumIR = 0; sumRed = 0; sampleCount = 0;
                    }
                }
                lastPeakTime = now;
            }

            if (now - stateTimer > 10000 && beatCount < 3) {
    Serial.println("Not enough valid sensor samples; no health data sent.");
    apiAbortSession();
    showLcd("Measurement failed", "Try again");
    currentState = STATE_WAIT_RELEASE;
    break;
}
            break;
        }

        case STATE_SENDING: {
if (beatCount != 3) { apiAbortSession(); currentState = STATE_WAIT_RELEASE; break; }
int finalBpm = getMedianInt(bpmHistory, (beatCount >= 3 ? 3 : beatCount));
            float finalSpo2 = getMedianFloat(spo2History, (beatCount >= 3 ? 3 : beatCount));

            showLcd("DANG DONG BO...", "LUU CSDL...");
            Serial.printf("\n[IoT] Gui ket qua sinh trac hoc: BPM=%d, SpO2=%.1f%%\n", finalBpm, finalSpo2);

            String action = "";
            String message = "";
            int httpCode = 0;
            bool ok = apiSubmitBiometrics(finalBpm, finalSpo2, action, message, httpCode);

            if (ok) {
                Serial.printf("[IoT] Thanh cong! Action: %s, Msg: %s\n", action.c_str(), message.c_str());
                showLcd("XONG: " + (action.length() > 0 ? action : "CHAM CONG"),
                        String(finalBpm) + " BPM - " + String(finalSpo2, 1) + "%");
                if (finalBpm < 55 || finalBpm > 110 || finalSpo2 < 94.0) {
                    playVoice(AUDIO_HEALTH_ALERT);
                }
            } else if (httpCode == 422) {
                Serial.println("[IoT] Chua nhan dien duoc khuon mat (HTTP 422)!");
                showLcd("CHUA NHAN RA MAT", "NHIN THANG CAM!");
                playVoice(AUDIO_SERVER_ERROR);
            } else {
                Serial.printf("[IoT] Loi khi luu len server (HTTP %d)!\n", httpCode);
                showLcd("LANCAP CSDL LOI", String(finalBpm) + "BPM " + String(finalSpo2, 0) + "%");
                playVoice(AUDIO_SERVER_ERROR);
            }

            currentState = STATE_WAIT_RELEASE;
            break;
        }

        case STATE_WAIT_WIFI:
        case STATE_STARTING:
        case STATE_RESULT:
            break;

        case STATE_WAIT_RELEASE:
            break;
    }
}
