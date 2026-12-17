/**
 * =========================================================================
 * PBL4 FaceHealth IoT — Firmware Cảm Biến Sức Khỏe & Hiển Thị LCD 1602
 * Bo mạch: ESP8266 (NodeMCU v2/v3 hoặc WeMos D1 Mini)
 * Cảm biến: MAX30102 (đo Nhịp tim & SpO2)
 * Màn hình: LCD 1602 giao tiếp I2C (PCF8574)
 * =========================================================================
 * TÍNH NĂNG MULTI-WIFI VAULT (5 SLOTS) & ĐỒNG BỘ ESP-NOW 0% HARDCODE:
 * - Lưu tối đa 5 mạng Wi-Fi độc lập trong bộ nhớ EEPROM 1024 bytes.
 * - Nhận đồng bộ không dây an toàn qua ESP-NOW từ ESP32-CAM.
 * - Tự động kết nối lại mềm on-the-fly, KHÔNG khởi động lại chip,
 *   triệt tiêu hoàn toàn vòng lặp reboot ("đồng bộ liên tục").
 * - Bộ đếm Grace Period 15s chống ngắt mạng oan khi sóng chập chờn.
 * =========================================================================
 */

#include <Wire.h>
#include <ESP8266WiFi.h>
#include <ESP8266HTTPClient.h>
#include <WiFiClient.h>
#include <espnow.h>
#include <EEPROM.h>
#include "MAX30105.h"
#include "heartRate.h"
#include <time.h>
#include <LiquidCrystal_I2C.h>
#include <SoftwareSerial.h>
#if __has_include("local_config.h")
#include "local_config.h"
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
#define AUDIO_SUCCESS       2         // Chấm công thành công, xin cảm ơn
#define AUDIO_EARLY_RELEASE 3         // Nhấc tay quá sớm, vui lòng đặt lại tay
#define AUDIO_HEALTH_ALERT  4         // Cảnh báo, chỉ số sức khỏe bất thường
#define AUDIO_SERVER_ERROR  5         // Lỗi kết nối máy chủ, vui lòng thử lại
#define AUDIO_SYSTEM_READY  6         // Hệ thống đã sẵn sàng, mời đặt tay lên cảm biến

// =========================================================================
// 2. CẤU TRÚC MULTI-WIFI VAULT & ESP-NOW (0% HARDCODE)
// =========================================================================
#define EEPROM_SIZE         1024
#define EEPROM_VAULT_MAGIC  0x50424C34 // "PBL4"
#define MAX_VAULT_SLOTS     5
#define WIFI_SYNC_MAGIC     "PBL4"
#define WIFI_SYNC_MAGIC_LEN 4
#define WIFI_STOP_CMD       "__STOP__"

// Gói tin ESP-NOW đồng bộ từ ESP32-CAM
typedef struct __attribute__((packed)) struct_wifi_sync {
    char magic[4];     // "PBL4"
    char ssid[33];     // Tên WiFi
    char pass[65];     // Mật khẩu WiFi
    char server[65];   // IP máy chủ hoặc http://IP:PORT
} struct_wifi_sync;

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
String wifi_ssid        = "";
String wifi_pass        = "";
String serverHost         = "192.168.137.1";
const int iotApiPort      = 8082;
const char* deviceApiToken = PBL4_DEVICE_TOKEN;

LiquidCrystal_I2C lcd(LCD_I2C_ADDR, 16, 2);
MAX30105 sensor;
SoftwareSerial dfpSerial(-1, PIN_DFP_TX); // TX-only trên D5 (không bật ngắt RX)

const int32_t FINGER_ON_THRESHOLD  = 35000;
const int32_t FINGER_OFF_THRESHOLD = 20000;
const int     DEBOUNCE_OFF_SAMPLES = 20;

// Trạng thái máy hữu hạn (FSM)
enum SystemState {
    STATE_IDLE,          // Chờ nhân viên đặt tay (đã có Wi-Fi)
    STATE_WAIT_WIFI_SYNC,// Chưa có Wi-Fi, chờ tín hiệu ESP-NOW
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

// Đệm an toàn cho ngắt ESP-NOW (Chống WDT và chống crash ngắt)
volatile bool hasNewSyncPacket = false;
struct_wifi_sync pendingSyncPkt;

// Bộ lọc tín hiệu đỉnh nhịp tim & SpO2
float prevW_IR = 0;
float minIR = 999999, maxIR = 0;
float minRed = 999999, maxRed = 0;
double sumIR = 0, sumRed = 0;
long sampleCount = 0;
unsigned long lastPeakTime = 0;
int beatCount = 0;
int bpmHistory[5] = {75, 75, 75, 75, 75};
float spo2History[5] = {98.0, 98.0, 98.0, 98.0, 98.0};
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
        strncpy(vaultData.server, "192.168.1.182", sizeof(vaultData.server) - 1);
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

// =========================================================================
// KHỞI TẠO & CALLBACK ESP-NOW (ĐỒNG BỘ THEO LỆNH THỦ CÔNG TỪ ESP32-CAM)
// =========================================================================
void onDataRecv(uint8_t *mac, uint8_t *incomingData, uint8_t len) {
    if (len != sizeof(struct_wifi_sync)) return;

    struct_wifi_sync pkt;
    memcpy(&pkt, incomingData, sizeof(struct_wifi_sync));

    if (memcmp(pkt.magic, WIFI_SYNC_MAGIC, WIFI_SYNC_MAGIC_LEN) != 0) return;

    // Chống flood: nếu đã có gói chờ xử lý trong loop thì bỏ qua
    if (hasNewSyncPacket) return;

    memcpy((void*)&pendingSyncPkt, &pkt, sizeof(struct_wifi_sync));
    hasNewSyncPacket = true;
}

void initEspNow(bool disconnectSta) {
    WiFi.persistent(false);
    WiFi.setAutoConnect(false);
    WiFi.setAutoReconnect(!disconnectSta);
    WiFi.mode(WIFI_STA);
    if (disconnectSta) {
        wifi_station_disconnect();
    }
    esp_now_deinit();
    delay(20);
    if (esp_now_init() == 0) {
        esp_now_set_self_role(ESP_NOW_ROLE_COMBO);
        esp_now_register_recv_cb(onDataRecv);
        // Thêm địa chỉ broadcast làm peer để SDK ESP8266 chấp nhận khung broadcast từ ESP32
        uint8_t bcastMac[6] = {0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF};
        esp_now_add_peer(bcastMac, ESP_NOW_ROLE_COMBO, 0, NULL, 0);
        Serial.println("[ESP-NOW] San sang nhan lenh dong bo WiFi tu ESP32-CAM!");
    } else {
        Serial.println("[ESP-NOW] Khoi tao ESP-NOW that bai!");
    }
}

void enterWaitForEsp32Sync(const char* line1 = "CHO LENH WIFI", const char* line2 = "MO ESP32-CAM...") {
    WiFi.disconnect();
    delay(50);
    initEspNow(true);
    currentState = STATE_WAIT_WIFI_SYNC;
    showLcd(line1, line2);
}

// Xử lý gói tin đồng bộ an toàn trong loop() (KHÔNG gọi restart, kết nối mềm on-the-fly)
void handleSyncPacket() {
    String newSsid = String(pendingSyncPkt.ssid);
    String newPass = String(pendingSyncPkt.pass);

    // Nếu nhận lệnh NGẮT từ nút "Ngắt & Về AP" trên ESP32-CAM
    if (newSsid == WIFI_STOP_CMD) {
        Serial.println("\n[ESP-NOW] Nhan lenh __STOP__ tu ESP32-CAM -> Ngat Wi-Fi & cho lenh moi!");
        showLcd("DA NGAT WIFI", "VE CHE DO CHO");
        delay(800);
        enterWaitForEsp32Sync();
        return;
    }

    // Chuẩn hóa server host
    String newServer = String(pendingSyncPkt.server);
    if (newServer.startsWith("http://")) newServer = newServer.substring(7);
    if (newServer.startsWith("https://")) newServer = newServer.substring(8);
    int colon = newServer.indexOf(':');
    if (colon > 0) newServer = newServer.substring(0, colon);
    int slash = newServer.indexOf('/');
    if (slash > 0) newServer = newServer.substring(0, slash);

    Serial.println("\n[ESP-NOW] ===============================================");
    Serial.printf("[ESP-NOW] Nhan goi tin dong bo: SSID='%s', Server='%s'\n", newSsid.c_str(), newServer.c_str());

    // 1. KIỂM TRA CHỐNG LẶP (IDEMPOTENCE CHECK)
    if (WiFi.status() == WL_CONNECTED && WiFi.SSID() == newSsid && getCleanHost() == newServer) {
        Serial.println("[ESP-NOW] ✅ Bo qua goi tin vi dang ket noi on dinh mang nay!");
        Serial.println("[ESP-NOW] ===============================================");
        return;
    }

    Serial.println("[ESP-NOW] 🔄 Dang cap nhat cau hinh & ket noi theo lenh ESP32-CAM...");
    Serial.println("[ESP-NOW] ===============================================");

    showLcd("DONG BO TU ESP32", newSsid.substring(0, 16));

    // 2. Lưu vào EEPROM Vault (để tra cứu/log)
    addWifiToVault(newSsid.c_str(), newPass.c_str(), newServer.c_str());
    wifi_ssid = newSsid;
    wifi_pass = newPass;

    // Nếu đã kết nối đúng SSID này rồi (chỉ cập nhật IP Server mới) thì giữ nguyên kết nối
    if (WiFi.status() == WL_CONNECTED && WiFi.SSID() == newSsid) {
        Serial.printf("[ESP-NOW] ✅ Da cap nhat Server moi '%s' tren mang '%s'!\n", newServer.c_str(), newSsid.c_str());
        showLcd("CAP NHAT SERVER!", newServer.substring(0, 16));
        delay(1000);
        currentState = STATE_IDLE;
        showLcd("DAT TAY LEN CAM", "BIEN DE BAT DAU");
        return;
    }

    // 3. Kết nối trực tiếp vào mạng nhận từ ESP32-CAM
    WiFi.disconnect();
    delay(100);

    showLcd("DANG KET NOI...", newSsid.substring(0, 16));
    WiFi.begin(newSsid.c_str(), newPass.c_str());
    int retries = 0;
    while (WiFi.status() != WL_CONNECTED && retries < 48) { // Tối đa 12 giây (48 x 250ms)
        delay(250);
        Serial.print(".");
        retries++;
        yield();
    }

    if (WiFi.status() == WL_CONNECTED) {
        Serial.printf("\n[WiFi] Ket noi thanh cong den '%s'! IP: %s\n", WiFi.SSID().c_str(), WiFi.localIP().toString().c_str());
        // Giữ ESP-NOW lắng nghe lệnh __STOP__ hoặc đổi mạng mới mà KHÔNG ngắt Wi-Fi STA
        initEspNow(false);
        showLcd("WIFI KET NOI OK!", WiFi.localIP().toString());
        delay(1200);
        currentState = STATE_IDLE;
        showLcd("DAT TAY LEN CAM", "BIEN DE BAT DAU");
        playVoice(AUDIO_SYSTEM_READY);
    } else {
        Serial.println("\n[WiFi] Khong the ket noi mang moi, quay lai cho lenh ESP32-CAM...");
        enterWaitForEsp32Sync();
    }
}

// =========================================================================
// BỘ LỌC TRUNG VỊ (MEDIAN FILTER)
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
// GIAO TIẾP MẠNG VỚI CỔNG IOT API CHUYÊN BIỆT (:8082 — X-Device-Token)
// =========================================================================
static bool isValidHexSessionId(const String& s) {
    if (s.length() != 32) return false;
    for (unsigned int i = 0; i < 32; i++) {
        char c = s[i];
        if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) return false;
    }
    return true;
}

bool apiStartSession() {
    if (WiFi.status() != WL_CONNECTED || strlen(deviceApiToken) < 32) return false;

    WiFiClient client;
    HTTPClient http;
    String cleanHost = getCleanHost();
    String url = String("http://") + cleanHost + ":" + String(iotApiPort) + "/api/iot/start";

    if (!http.begin(client, url)) return false;
    http.setTimeout(22000);
    http.addHeader("Content-Type", "application/json");
    http.addHeader("X-Device-Token", deviceApiToken);

    int httpCode = http.POST("{}");
    if (httpCode == 200) {
        String payload = http.getString();
        http.end();

        bool okFlag = (payload.indexOf("\"ok\":true") != -1);
        bool matchFlag = (payload.indexOf("\"matched\":true") != -1);
        if (!okFlag || !matchFlag) {
            faceMatched = false;
            currentSessionId = "";
            return true; // Kết nối server OK nhưng chưa nhận ra khuôn mặt
        }

        int idIdx = payload.indexOf("\"session_id\":\"");
        if (idIdx != -1) {
            int idEnd = payload.indexOf("\"", idIdx + 14);
            if (idEnd > idIdx + 14) {
                String parsedSession = payload.substring(idIdx + 14, idEnd);
                parsedSession.toLowerCase();
                if (isValidHexSessionId(parsedSession)) {
                    currentSessionId = parsedSession;
                    faceMatched = true;
                }
            }
        }

        int nameIdx = payload.indexOf("\"name\":\"");
        if (nameIdx != -1) {
            int nameEnd = payload.indexOf("\"", nameIdx + 8);
            if (nameEnd > nameIdx + 8) {
                currentUserName = payload.substring(nameIdx + 8, nameEnd);
            }
        }
        if (currentUserName.length() == 0) {
            currentUserName = "Nhan Vien";
        }
        return true;
    }

    Serial.printf("[IoT] /api/iot/start that bai (HTTP %d)\n", httpCode);
    http.end();
    return false;
}

bool apiSubmitBiometrics(int bpm, float spo2, String& actionOut, String& messageOut, int& httpCodeOut) {
    httpCodeOut = 0;
    if (WiFi.status() != WL_CONNECTED || !isValidHexSessionId(currentSessionId) || strlen(deviceApiToken) < 32) return false;

    WiFiClient client;
    HTTPClient http;
    String cleanHost = getCleanHost();
    String url = String("http://") + cleanHost + ":" + String(iotApiPort) + "/api/iot/biometrics";

    if (!http.begin(client, url)) return false;
    http.setTimeout(8000);
    http.addHeader("Content-Type", "application/json");
    http.addHeader("X-Device-Token", deviceApiToken);

    String json = "{";
    json += "\"session_id\":\"" + currentSessionId + "\",";
    json += "\"bpm\":" + String(bpm) + ",";
    json += "\"spo2\":" + String(spo2, 1);
    json += "}";

    int httpCode = http.POST(json);
    httpCodeOut = httpCode;
    if (httpCode == 200 || httpCode == 201) {
        String payload = http.getString();
        http.end();
        bool persisted = (payload.indexOf("\"ok\":true") != -1 && payload.indexOf("\"persisted\":true") != -1);
        if (!persisted) return false;

        int actIdx = payload.indexOf("\"action\":\"");
        if (actIdx != -1) {
            int actEnd = payload.indexOf("\"", actIdx + 10);
            if (actEnd > actIdx + 10) actionOut = payload.substring(actIdx + 10, actEnd);
        }
        int msgIdx = payload.indexOf("\"message\":\"");
        if (msgIdx != -1) {
            int msgEnd = payload.indexOf("\"", msgIdx + 11);
            if (msgEnd > msgIdx + 11) messageOut = payload.substring(msgIdx + 11, msgEnd);
        }
        currentSessionId = "";
        return true;
    }

    http.end();
    return false;
}

void apiAbortSession() {
    if (WiFi.status() != WL_CONNECTED || !isValidHexSessionId(currentSessionId) || strlen(deviceApiToken) < 32) return;

    WiFiClient client;
    HTTPClient http;
    String cleanHost = getCleanHost();
    String url = String("http://") + cleanHost + ":" + String(iotApiPort) + "/api/iot/abort";

    if (!http.begin(client, url)) return;
    http.setTimeout(3000);
    http.addHeader("Content-Type", "application/json");
    http.addHeader("X-Device-Token", deviceApiToken);

    String json = "{\"session_id\":\"" + currentSessionId + "\"}";
    http.POST(json);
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

    // 5. Vào thẳng chế độ chờ lệnh đồng bộ ESP-NOW từ ESP32-CAM
    Serial.println("[ESP-NOW] Che do thu cong: cho lenh ket noi Wi-Fi tu ESP32-CAM...");
    enterWaitForEsp32Sync();
}

// =========================================================================
// VÒNG LẶP CHÍNH (LOOP)
// =========================================================================
void loop() {
    yield();
    unsigned long now = millis();

    // Tiện ích test nhanh loa qua Serial (gửi ký tự '1'..'6', '+', '-')
    handleAudioSerialTest();

    // 1. Xử lý gói tin đồng bộ ESP-NOW nếu có (an toàn ngoài ngữ cảnh ngắt)
    if (hasNewSyncPacket) {
        hasNewSyncPacket = false;
        handleSyncPacket();
    }

    // 2. Chế độ chờ lệnh từ ESP32-CAM: nhảy kênh 1..13 liên tục để bắt trọn gói ESP-NOW
    if (currentState == STATE_WAIT_WIFI_SYNC) {
        static unsigned long lastHopTime = 0;
        static int hopChannel = 1;
        if (now - lastHopTime > 80) {
            lastHopTime = now;
            wifi_set_channel(hopChannel);
            hopChannel++;
            if (hopChannel > 13) hopChannel = 1;
        }
        delay(10);
        return;
    }

    // 3. Grace Period 15 giây khi rớt mạng tạm thời -> quay về chờ lệnh ESP32-CAM
    static unsigned long disconnectStartTime = 0;
    if (WiFi.status() != WL_CONNECTED && currentState == STATE_IDLE) {
        if (disconnectStartTime == 0) {
            disconnectStartTime = now;
            Serial.println("[WiFi] ⚠️ Tam thoi mat ket noi Wi-Fi, cho 15s...");
        }

        if (now - disconnectStartTime > 15000) {
            Serial.println("[WiFi] ❌ Mat ket noi qua 15 giay! Quay ve cho lenh tu ESP32-CAM...");
            disconnectStartTime = 0;
            enterWaitForEsp32Sync();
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
            currentMaNV = 0;
            currentSessionId = "";
            faceMatched = false;
            currentUserName = "";

            if (apiStartSession()) {
                Serial.printf("[IoT] Ket qua AI (:8082): Nhan vien '%s' (matched=%d)\n", currentUserName.c_str(), faceMatched);
                if (faceMatched) {
                    showLcd("CHAO: " + currentUserName.substring(0, 10), "GIU TAY DO 3-5s");
                } else {
                    showLcd("CHUA RO MAT", "NHIN THANG CAM!");
                    playVoice(AUDIO_EARLY_RELEASE);
                    currentState = STATE_WAIT_RELEASE;
                    break;
                }
            } else {
                Serial.println("[IoT] Khong ket noi duoc IoT API (:8082)!");
                showLcd("LOI KET NOI", "KIEM TRA :8082");
                playVoice(AUDIO_SERVER_ERROR);
                currentState = STATE_WAIT_RELEASE;
                break;
            }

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
                    if (ibi >= 300 && ibi <= 1500) {
                        int bpm = 60000 / ibi;

                        if (bpm >= 45 && bpm <= 140) {
                            float dcIR  = sumIR / (sampleCount > 0 ? sampleCount : 1);
                            float dcRed = sumRed / (sampleCount > 0 ? sampleCount : 1);
                            float acIR  = (maxIR - minIR) / 2.0;
                            float acRed = (maxRed - minRed) / 2.0;

                            float spo2 = 98.0;
                            if (dcIR > 0 && acIR > 0 && dcRed > 0) {
                                float R = (acRed / dcRed) / (acIR / dcIR);
                                spo2 = 110.0 - 25.0 * R;
                                if (spo2 > 100.0) spo2 = 99.0;
                                if (spo2 < 85.0)  spo2 = 88.0;
                            }

                            bpmHistory[beatCount] = bpm;
                            spo2History[beatCount] = spo2;
                            beatCount++;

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
                }
                lastPeakTime = now;
            }

            if (now - stateTimer > 7000) {
                if (beatCount == 0) {
                    Serial.println("[IoT] Khong bat duoc nhip tim sau 7 giay -> Huy phien do!");
                    apiAbortSession();
                    showLcd("DO THAT BAI", "DAT LAI NGON TAY");
                    playVoice(AUDIO_EARLY_RELEASE);
                    currentState = STATE_WAIT_RELEASE;
                    break;
                }
                Serial.println("[IoT] Hoan tat do sau thoi gian giu tay on dinh.");
                currentState = STATE_SENDING;
                stateTimer = now;
                break;
            }
            break;
        }

        case STATE_SENDING: {
            int finalBpm = getMedianInt(bpmHistory, (beatCount >= 3 ? 3 : beatCount));
            float finalSpo2 = getMedianFloat(spo2History, (beatCount >= 3 ? 3 : beatCount));

            showLcd("DANG DONG BO...", "LUU CSDL...");
            Serial.printf("\n[IoT] Gui ket qua sinh trac hoc: BPM=%d, SpO2=%.1f%%\n", finalBpm, finalSpo2);

            String action = "";
            String message = "";
            int httpCode = 0;
            bool ok = false;

            if (isValidHexSessionId(currentSessionId)) {
                ok = apiSubmitBiometrics(finalBpm, finalSpo2, action, message, httpCode);
            } else {
                httpCode = 422;
            }

            if (ok) {
                Serial.printf("[IoT] Thanh cong! Action: %s, Msg: %s\n", action.c_str(), message.c_str());
                showLcd("XONG: " + (action.length() > 0 ? action : "CHAM CONG"), 
                        String(finalBpm) + " BPM - " + String(finalSpo2, 1) + "%");
                if (finalBpm < 55 || finalBpm > 110 || finalSpo2 < 94.0) {
                    playVoice(AUDIO_HEALTH_ALERT);
                } else {
                    playVoice(AUDIO_SUCCESS);
                }
            } else if (httpCode == 422) {
                Serial.println("[IoT] Chua co phien nhan dien khuon mat (HTTP 422)!");
                showLcd("CHUA QUET MAT!", "QUET MAT TRUOC");
                playVoice(AUDIO_SERVER_ERROR);
            } else {
                Serial.printf("[IoT] Loi khi luu len server (HTTP %d)!\n", httpCode);
                showLcd("LUU CSDL LOI", String(finalBpm) + "BPM " + String(finalSpo2, 0) + "%");
                playVoice(AUDIO_SERVER_ERROR);
            }

            currentState = STATE_WAIT_RELEASE;
            break;
        }

        case STATE_WAIT_RELEASE:
            break;
    }
}
