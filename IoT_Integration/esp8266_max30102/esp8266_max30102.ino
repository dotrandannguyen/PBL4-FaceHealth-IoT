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
#include <math.h>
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

// Mã file giọng nói tương ứng trong E:\mp3\0001.mp3 .. 0010.mp3
#define AUDIO_TOUCH_START       1     // Xin chào, vui lòng giữ yên tay.
#define AUDIO_CHECKIN_OK        2     // Chấm công vào thành công. Chúc ngày mới tốt lành.
#define AUDIO_CHECKOUT_OK       3     // Chấm công ra thành công. Hẹn gặp lại.
#define AUDIO_HEALTH_ALERT      4     // Sức khỏe chưa ổn định, vui lòng nghỉ ngơi nhiều hơn.
#define AUDIO_EARLY_RELEASE     5     // Nhấc tay quá sớm, vui lòng đặt lại.
#define AUDIO_FACE_NOT_FOUND    6     // Chưa nhận diện được khuôn mặt, vui lòng thử lại.
#define AUDIO_NO_SHIFT          7     // Chưa có ca làm việc phù hợp, vui lòng kiểm tra lại.
#define AUDIO_ALREADY_RECORDED  8     // Lượt chấm công đã được ghi nhận trước đó.
#define AUDIO_SERVER_ERROR      9     // Lỗi kết nối, vui lòng thử lại sau.
#define AUDIO_SYSTEM_READY     10     // Hệ thống đã sẵn sàng.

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
const int     DEBOUNCE_OFF_SAMPLES = 25;   // 0.5s ở 50 Hz (chống nhấc tay giả)

// Thông số bộ xử lý PPG 50 Hz tự chủ (Reset 100% mỗi lượt, không dùng static heartRate.h)
const int   PPG_SAMPLE_RATE_HZ   = 50;
const int   PPG_SAMPLE_MS        = 20;     // 1000 / 50 Hz
const int   PPG_WARMUP_SAMPLES   = 50;     // 1.0s bỏ quá độ áp lực tay
const int   PPG_RETRY_WARMUP     = 25;     // 0.5s ổn định lại cho lượt thử 2
const int   PPG_WINDOW_SAMPLES   = 250;    // 5.0s thu mẫu sạch @ 50 Hz
const int   PPG_DC_HALF_WIN      = 20;     // Cửa sổ khử DC/trôi nền 41 mẫu (0.82s)
const int   PPG_MAX_ATTEMPTS     = 2;
const float SPO2_CAL_OFFSET      = 0.0f;   // Hệ số tinh chỉnh đối chiếu máy kẹp y tế nếu cần

// Ngưỡng đánh giá sức khỏe đồng bộ với Backend DeviceApiController
const int   HEALTH_BPM_MIN       = 55;
const int   HEALTH_BPM_MAX       = 115;
const float HEALTH_SPO2_MIN      = 94.0f;

// Trạng thái máy hữu hạn (FSM)
enum SystemState {
    STATE_IDLE,          // Chờ nhân viên đặt tay (đã có Wi-Fi)
    STATE_WAIT_WIFI_SYNC,// Chưa có Wi-Fi, chờ tín hiệu ESP-NOW
    STATE_STARTING,      // Vừa chạm tay, kích hoạt nhận diện AI
    STATE_MEASURING,     // Đang giữ tay đo nhịp tim & SpO2 (50 Hz liên tục)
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

// Bộ đệm tĩnh cho DSP PPG 50 Hz (~5 KB DRAM, không cấp phát động)
static uint32_t irBuf[PPG_WINDOW_SAMPLES];
static uint32_t redBuf[PPG_WINDOW_SAMPLES];
static float    irAC[PPG_WINDOW_SAMPLES];
static float    redAC[PPG_WINDOW_SAMPLES];
static float    irSmooth[PPG_WINDOW_SAMPLES];
static float    redSmooth[PPG_WINDOW_SAMPLES];

int   warmupCount    = 0;
int   warmupTarget   = PPG_WARMUP_SAMPLES;
int   bufIdx         = 0;
int   measureAttempt = 0;
int   measuredBpm    = 0;
float measuredSpo2   = 0.0f;
unsigned long stateTimer = 0;

struct PpgResult {
    bool  ok;
    const char* reason;
    int   bpm;
    float spo2;
    float dcIR;
    float dcRed;
    float piIR;
    float corr;
    float ratioR;
    int   peaks;
    int   validIBI;
};

void resetMeasurementBuffers(int nextWarmupTarget = PPG_WARMUP_SAMPLES) {
    warmupCount  = 0;
    warmupTarget = nextWarmupTarget;
    bufIdx       = 0;
}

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

String sanitizeAscii(const String& input, int maxLen = 16) {
    String out = "";
    for (unsigned int i = 0; i < input.length() && (int)out.length() < maxLen; i++) {
        char c = input[i];
        if (c >= 0x20 && c <= 0x7E) {
            out += c;
        }
    }
    out.trim();
    return out;
}

void showLcd(const String& line1, const String& line2) {
    selectLcdI2C();
    lcd.clear();
    lcd.setCursor(0, 0);
    lcd.print(sanitizeAscii(line1, 16));
    lcd.setCursor(0, 1);
    lcd.print(sanitizeAscii(line2, 16));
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

// Đọc lệnh test loa từ Serial ('1'..'9', '0'=10, '+', '-') dùng chung cho cả setup() và loop()
void handleAudioSerialTest() {
    while (Serial.available()) {
        char c = Serial.read();
        if (c >= '1' && c <= '9') {
            playVoice((uint16_t)(c - '0'));
        } else if (c == '0') {
            playVoice(10);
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
// BỘ XỬ LÝ TÍN HIỆU PPG 50 Hz (KHỬ TRÔI NỀN + CHỐNG CHIA ĐÔI BPM + SPO2 MAXIM)
// =========================================================================
static float computeMedianFloat(const float arr[], int n) {
    float temp[20];
    if (n <= 0) return 0.0f;
    if (n > 20) n = 20;
    memcpy(temp, arr, (size_t)n * sizeof(float));
    for (int i = 0; i < n - 1; i++) {
        for (int j = i + 1; j < n; j++) {
            if (temp[i] > temp[j]) {
                float t = temp[i];
                temp[i] = temp[j];
                temp[j] = t;
            }
        }
    }
    if (n % 2 == 1) return temp[n / 2];
    return 0.5f * (temp[n / 2 - 1] + temp[n / 2]);
}

static bool analyzePpgWindow(PpgResult& out, int attemptNumber) {
    memset(&out, 0, sizeof(out));
    out.ok = false;
    out.reason = "UNKNOWN";

    const int iStart = PPG_DC_HALF_WIN;                        // 20
    const int iEnd   = PPG_WINDOW_SAMPLES - PPG_DC_HALF_WIN;   // 230 (exclusive -> 20..229 = 210 mẫu = 4.20s)
    const int dcWin  = 2 * PPG_DC_HALF_WIN + 1;                // 41 mẫu = 0.82s

    // 1. Khử DC & khử trôi nền cục bộ không lệch pha (zero-phase centered moving average)
    double sumDcIR = 0.0, sumDcRed = 0.0;
    for (int i = iStart; i < iEnd; i++) {
        double winIR = 0.0, winRed = 0.0;
        for (int k = i - PPG_DC_HALF_WIN; k <= i + PPG_DC_HALF_WIN; k++) {
            winIR  += (double)irBuf[k];
            winRed += (double)redBuf[k];
        }
        float localDcIR  = (float)(winIR / dcWin);
        float localDcRed = (float)(winRed / dcWin);
        irAC[i]  = (float)irBuf[i]  - localDcIR;
        redAC[i] = (float)redBuf[i] - localDcRed;
        sumDcIR  += (double)irBuf[i];
        sumDcRed += (double)redBuf[i];
    }

    const int interiorN = iEnd - iStart;
    out.dcIR  = (float)(sumDcIR / interiorN);
    out.dcRed = (float)(sumDcRed / interiorN);

    // 2. Lọc mượt 4-tap đồng nhất trên cả 2 kênh IR & Red (nội vùng 22..227 = 206 mẫu = 4.12s)
    const int sStart = iStart + 2; // 22
    const int sEnd   = iEnd - 2;   // 228 (exclusive)
    double sumSqIR = 0.0;
    for (int i = sStart; i < sEnd; i++) {
        irSmooth[i]  = 0.25f * (irAC[i - 2]  + irAC[i - 1]  + irAC[i]  + irAC[i + 1]);
        redSmooth[i] = 0.25f * (redAC[i - 2] + redAC[i - 1] + redAC[i] + redAC[i + 1]);
        sumSqIR += (double)irSmooth[i] * (double)irSmooth[i];
    }
    const int smoothN = sEnd - sStart;
    float rmsIRAll = sqrtf((float)(sumSqIR / smoothN));
    out.piIR = (out.dcIR > 1.0f) ? (2.8284f * rmsIRAll / out.dcIR * 100.0f) : 0.0f;

    // 3. Kiểm tra chất lượng tín hiệu (bão hòa / ấn quá mạnh / rung tay)
    if (out.dcIR > 250000.0f || out.dcRed > 250000.0f) {
        out.reason = "SATURATED";
        Serial.printf("[PPG] try=%d ok=0 reason=%s dcIR=%.0f dcRed=%.0f piIR=%.2f%%\n",
                      attemptNumber, out.reason, out.dcIR, out.dcRed, out.piIR);
        return false;
    }
    if (out.dcIR < 20000.0f || out.piIR < 0.08f) {
        out.reason = "WEAK_SIGNAL";
        Serial.printf("[PPG] try=%d ok=0 reason=%s dcIR=%.0f dcRed=%.0f piIR=%.2f%%\n",
                      attemptNumber, out.reason, out.dcIR, out.dcRed, out.piIR);
        return false;
    }
    if (out.piIR > 15.0f) {
        out.reason = "MOTION_NOISE";
        Serial.printf("[PPG] try=%d ok=0 reason=%s dcIR=%.0f dcRed=%.0f piIR=%.2f%%\n",
                      attemptNumber, out.reason, out.dcIR, out.dcRed, out.piIR);
        return false;
    }

    // 4. Phát hiện đỉnh tâm thu thích nghi trên tín hiệu đảo dấu (-irSmooth)
    const float peakThresh = 0.25f * rmsIRAll;
    const int   minPeakDist = 18; // 360ms -> tối đa ~166 BPM, loại bỏ dicrotic notch
    const int   localRadius = 6;  // ±120ms
    int peakIdx[20];
    int peakCount = 0;

    for (int i = sStart + localRadius; i < sEnd - localRadius; i++) {
        float v = -irSmooth[i];
        if (v < peakThresh) continue;
        bool isLocalMax = true;
        for (int k = i - localRadius; k <= i + localRadius; k++) {
            if (k == i) continue;
            if (-irSmooth[k] > v) {
                isLocalMax = false;
                break;
            }
        }
        if (!isLocalMax) continue;

        if (peakCount > 0 && (i - peakIdx[peakCount - 1]) < minPeakDist) {
            // Nếu gặp đỉnh cao hơn trong vùng kháng cự, thay thế đỉnh trước
            if (v > -irSmooth[peakIdx[peakCount - 1]]) {
                peakIdx[peakCount - 1] = i;
            }
        } else if (peakCount < 20) {
            peakIdx[peakCount++] = i;
        }
    }
    out.peaks = peakCount;

    if (peakCount < 3) {
        out.reason = "FEW_PEAKS";
        Serial.printf("[PPG] try=%d ok=0 reason=%s dcIR=%.0f piIR=%.2f%% peaks=%d\n",
                      attemptNumber, out.reason, out.dcIR, out.piIR, out.peaks);
        return false;
    }

    // 5. Tính IBI & chống hụt nhịp / chia đôi BPM
    float rawIBI[20];
    int rawCount = 0;
    for (int i = 1; i < peakCount; i++) {
        float ibi = (float)((peakIdx[i] - peakIdx[i - 1]) * PPG_SAMPLE_MS);
        if (ibi >= 360.0f && ibi <= 1300.0f && rawCount < 20) {
            rawIBI[rawCount++] = ibi;
        }
    }
    if (rawCount < 2) {
        out.reason = "BAD_IBI_RANGE";
        Serial.printf("[PPG] try=%d ok=0 reason=%s dcIR=%.0f piIR=%.2f%% peaks=%d rawIBI=%d\n",
                      attemptNumber, out.reason, out.dcIR, out.piIR, out.peaks, rawCount);
        return false;
    }

    float medIBI = computeMedianFloat(rawIBI, rawCount);

    // Phát hiện hiện tượng lỡ 1 đỉnh khiến trung vị IBI bị gấp đôi (ví dụ 90 BPM -> 45 BPM)
    if (medIBI > 1050.0f) {
        float halfMed = 0.5f * medIBI;
        for (int i = 0; i < rawCount; i++) {
            if (rawIBI[i] >= 420.0f && fabsf(rawIBI[i] - halfMed) <= 0.22f * halfMed) {
                out.reason = "MISSED_BEAT";
                Serial.printf("[PPG] try=%d ok=0 reason=%s dcIR=%.0f piIR=%.2f%% peaks=%d medIBI=%.0fms\n",
                              attemptNumber, out.reason, out.dcIR, out.piIR, out.peaks, medIBI);
                return false;
            }
        }
    }

    float validIBI[20];
    int validCount = 0;
    for (int i = 0; i < rawCount; i++) {
        if (fabsf(rawIBI[i] - medIBI) <= 0.25f * medIBI) {
            validIBI[validCount++] = rawIBI[i];
        }
    }
    out.validIBI = validCount;

    bool enoughIBI = (validCount >= 3) ||
                     (validCount == 2 && medIBI >= 850.0f &&
                      fabsf(validIBI[0] - validIBI[1]) <= 0.12f * medIBI);
    if (!enoughIBI) {
        out.reason = "UNSTABLE_HR";
        Serial.printf("[PPG] try=%d ok=0 reason=%s dcIR=%.0f piIR=%.2f%% peaks=%d validIBI=%d medIBI=%.0fms\n",
                      attemptNumber, out.reason, out.dcIR, out.piIR, out.peaks, validCount, medIBI);
        return false;
    }

    float finalIBI = computeMedianFloat(validIBI, validCount);
    int bpm = (int)lroundf(60000.0f / finalIBI);
    if (bpm < 48 || bpm > 160) {
        out.reason = "HR_OUT_OF_RANGE";
        Serial.printf("[PPG] try=%d ok=0 reason=%s bpm=%d peaks=%d validIBI=%d\n",
                      attemptNumber, out.reason, bpm, out.peaks, validCount);
        return false;
    }
    out.bpm = bpm;

    // 6. Tính SpO2 chuẩn Maxim (AN6409) bằng RMS trên đúng số chu kỳ tim nguyên vẹn
    const int cStart = peakIdx[0];
    const int cEnd   = peakIdx[peakCount - 1];
    const int cLen   = cEnd - cStart + 1;
    if (cLen < 30) {
        out.reason = "SHORT_CYCLE";
        return false;
    }

    double cSumDcIR = 0.0, cSumDcRed = 0.0;
    double cSumSqIR = 0.0, cSumSqRed = 0.0, cSumCross = 0.0;
    for (int i = cStart; i <= cEnd; i++) {
        cSumDcIR  += (double)irBuf[i];
        cSumDcRed += (double)redBuf[i];
        double aIR  = (double)irSmooth[i];
        double aRed = (double)redSmooth[i];
        cSumSqIR  += aIR * aIR;
        cSumSqRed += aRed * aRed;
        cSumCross += aIR * aRed;
    }

    double denom = sqrt(cSumSqIR * cSumSqRed);
    out.corr = (denom > 1e-6) ? (float)(cSumCross / denom) : 0.0f;
    if (out.corr < 0.55f) {
        out.reason = "LOW_CORR";
        Serial.printf("[PPG] try=%d ok=0 reason=%s dcIR=%.0f dcRed=%.0f piIR=%.2f%% corr=%.2f peaks=%d bpm=%d\n",
                      attemptNumber, out.reason, out.dcIR, out.dcRed, out.piIR, out.corr, out.peaks, out.bpm);
        return false;
    }

    double meanDcIR  = cSumDcIR  / cLen;
    double meanDcRed = cSumDcRed / cLen;
    double rmsIR     = sqrt(cSumSqIR  / cLen);
    double rmsRed    = sqrt(cSumSqRed / cLen);
    if (meanDcIR <= 1.0 || meanDcRed <= 1.0 || rmsIR <= 1e-3) {
        out.reason = "ZERO_AC";
        return false;
    }

    float R = (float)((rmsRed / meanDcRed) / (rmsIR / meanDcIR));
    out.ratioR = R;
    if (R < 0.25f || R > 1.25f) {
        out.reason = "BAD_RATIO";
        Serial.printf("[PPG] try=%d ok=0 reason=%s dcIR=%.0f dcRed=%.0f piIR=%.2f%% corr=%.2f R=%.3f bpm=%d\n",
                      attemptNumber, out.reason, out.dcIR, out.dcRed, out.piIR, out.corr, R, out.bpm);
        return false;
    }

    // Đường cong hiệu chuẩn bậc 2 Maxim AN6409
    float spo2 = -45.060f * R * R + 30.354f * R + 94.845f + SPO2_CAL_OFFSET;
    if (spo2 > 99.9f) spo2 = 99.9f;
    if (spo2 < 80.0f) spo2 = 80.0f;
    out.spo2 = floorf(spo2 * 10.0f + 0.5f) / 10.0f;
    out.ok = true;
    out.reason = "OK";

    Serial.printf("[PPG] try=%d ok=1 reason=OK dcIR=%.0f dcRed=%.0f piIR=%.2f%% corr=%.2f R=%.3f peaks=%d validIBI=%d bpm=%d spo2=%.1f%%\n",
                  attemptNumber, out.dcIR, out.dcRed, out.piIR, out.corr, out.ratioR,
                  out.peaks, out.validIBI, out.bpm, out.spo2);
    return true;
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

        int lcdNameIdx = payload.indexOf("\"lcd_name\":\"");
        if (lcdNameIdx != -1) {
            int lcdNameEnd = payload.indexOf("\"", lcdNameIdx + 12);
            if (lcdNameEnd > lcdNameIdx + 12) {
                currentUserName = sanitizeAscii(payload.substring(lcdNameIdx + 12, lcdNameEnd), 10);
            }
        }
        if (currentUserName.length() == 0) {
            int nameIdx = payload.indexOf("\"name\":\"");
            if (nameIdx != -1) {
                int nameEnd = payload.indexOf("\"", nameIdx + 8);
                if (nameEnd > nameIdx + 8) {
                    currentUserName = sanitizeAscii(payload.substring(nameIdx + 8, nameEnd), 10);
                }
            }
        }
        if (currentUserName.length() == 0) {
            currentUserName = "NHAN VIEN";
        }
        return true;
    }

    Serial.printf("[IoT] /api/iot/start that bai (HTTP %d)\n", httpCode);
    http.end();
    return false;
}

bool apiSubmitBiometrics(int bpm, float spo2, String& actionOut, String& messageOut, String& healthStatusOut, String& lcdLine1Out, int& httpCodeOut) {
    httpCodeOut = 0;
    healthStatusOut = "";
    lcdLine1Out = "";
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
        int hsIdx = payload.indexOf("\"health_status\":\"");
        if (hsIdx != -1) {
            int hsEnd = payload.indexOf("\"", hsIdx + 17);
            if (hsEnd > hsIdx + 17) healthStatusOut = payload.substring(hsIdx + 17, hsEnd);
        }
        int lcdIdx = payload.indexOf("\"lcd_line1\":\"");
        if (lcdIdx != -1) {
            int lcdEnd = payload.indexOf("\"", lcdIdx + 13);
            if (lcdEnd > lcdIdx + 13) lcdLine1Out = sanitizeAscii(payload.substring(lcdIdx + 13, lcdEnd), 16);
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
    // 50 Hz hiệu dụng (200 Hz / 4 avg), 18-bit (411us), adcRange=16384 (chống bão hòa), LED ~12 mA
    sensor.setup(0x3C, 4, 2, 200, 411, 16384);
    sensor.setPulseAmplitudeRed(0x3C);
    sensor.setPulseAmplitudeIR(0x3C);
    Serial.println("[IoT] MAX30102 (D1/D2, 50Hz, 0x3C, adcRange=16384) & LCD (D6/D7) da san sang!");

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

    // 4. Đọc toàn bộ mẫu sẵn có trong FIFO MAX30102 (không bỏ sót mẫu khi Wi-Fi/I2C bận)
    sensor.check();
    if (!sensor.available()) {
        delay(2);
        return;
    }

    static int fingerOffCount = 0;
    while (sensor.available()) {
        uint32_t irVal  = sensor.getFIFOIR();
        uint32_t redVal = sensor.getFIFORed();
        sensor.nextSample();

        // 5. Xử lý nhấc ngón tay (Debounce chống rung 0.5s ở 50 Hz)
        if ((int32_t)irVal < FINGER_OFF_THRESHOLD) {
            fingerOffCount++;
        } else {
            fingerOffCount = 0;
        }

        if (fingerOffCount >= DEBOUNCE_OFF_SAMPLES) {
            if (currentState == STATE_MEASURING || currentState == STATE_STARTING) {
                Serial.println("[IoT] Nhac tay qua som -> Huy phien do");
                apiAbortSession();
                showLcd("NHAC TAY QUA SOM", "GIU YEN 5-6 GIAY");
                playVoice(AUDIO_EARLY_RELEASE);
                delay(900);
                currentState = STATE_IDLE;
                showLcd("DAT TAY LEN CAM", "BIEN DE BAT DAU");
            } else if (currentState == STATE_WAIT_RELEASE) {
                currentState = STATE_IDLE;
                showLcd("DAT TAY LEN CAM", "BIEN DE BAT DAU");
            }
            fingerOffCount = 0;
            measureAttempt = 0;
            resetMeasurementBuffers(PPG_WARMUP_SAMPLES);
            sensor.clearFIFO();
            return;
        }

        // 6. Máy trạng thái (FSM)
        switch (currentState) {
            case STATE_IDLE: {
                if ((int32_t)irVal < FINGER_ON_THRESHOLD) break;

                Serial.println("\n[IoT] Phat hien cham ngon tay -> Kich hoat phien cham cong!");
                showLcd("DANG NHAN DIEN", "KHUON MAT...");
                playVoice(AUDIO_TOUCH_START);
                currentState = STATE_STARTING;
                stateTimer = millis();
                currentMaNV = 0;
                currentSessionId = "";
                faceMatched = false;
                currentUserName = "";

                if (apiStartSession()) {
                    Serial.printf("[IoT] Ket qua AI (:8082): Nhan vien '%s' (matched=%d)\n", currentUserName.c_str(), faceMatched);
                    if (faceMatched) {
                        // In LCD đúng 1 lần trước khi đo; KHÔNG chuyển bus I2C trong lúc thu 50 Hz!
                        showLcd("CHAO: " + currentUserName, "GIU YEN TAY 5-6s");
                    } else {
                        showLcd("CHUA NHAN DIEN", "NHIN THANG CAM!");
                        playVoice(AUDIO_FACE_NOT_FOUND);
                        currentState = STATE_WAIT_RELEASE;
                        sensor.clearFIFO();
                        return;
                    }
                } else {
                    Serial.println("[IoT] Khong ket noi duoc IoT API (:8082)!");
                    showLcd("LOI KET NOI", "KIEM TRA :8082");
                    playVoice(AUDIO_SERVER_ERROR);
                    currentState = STATE_WAIT_RELEASE;
                    sensor.clearFIFO();
                    return;
                }

                // Sửa Bug #1: luôn lấy millis() MỚI sau khi apiStartSession() kết thúc!
                measureAttempt = 0;
                measuredBpm = 0;
                measuredSpo2 = 0.0f;
                resetMeasurementBuffers(PPG_WARMUP_SAMPLES);
                sensor.clearFIFO();
                currentState = STATE_MEASURING;
                stateTimer = millis();
                return; // Thoát vòng while cũ vì FIFO vừa được clear
            }

            case STATE_MEASURING: {
                // Giai đoạn 1: Warm-up bỏ quá độ áp lực ngón tay
                if (warmupCount < warmupTarget) {
                    warmupCount++;
                    break;
                }

                // Giai đoạn 2: Thu liên tục 250 mẫu @ 50 Hz (5.0s) không ngắt I2C LCD
                if (bufIdx < PPG_WINDOW_SAMPLES) {
                    irBuf[bufIdx]  = irVal;
                    redBuf[bufIdx] = redVal;
                    bufIdx++;
                }

                if (bufIdx >= PPG_WINDOW_SAMPLES) {
                    PpgResult res;
                    if (analyzePpgWindow(res, measureAttempt + 1)) {
                        measuredBpm  = res.bpm;
                        measuredSpo2 = res.spo2;
                        currentState = STATE_SENDING;
                        stateTimer   = millis();
                        return;
                    }

                    // Nếu cửa sổ 1 nhiễu/ấn mạnh, tự nhắc LCD và đo lại lượt 2
                    if (measureAttempt + 1 < PPG_MAX_ATTEMPTS) {
                        measureAttempt++;
                        const char* hint = (strcmp(res.reason, "WEAK_SIGNAL") == 0)
                            ? "AN NHE NGON TAY"
                            : "GIU YEN NGON TAY";
                        showLcd(hint, "DO LAI LAN 2...");
                        resetMeasurementBuffers(PPG_RETRY_WARMUP);
                        sensor.clearFIFO();
                        stateTimer = millis();
                        return;
                    }

                    // Thất bại sau 2 lượt -> hủy phiên đo sạch sẽ và báo rõ lý do
                    Serial.printf("[IoT] Do that bai sau %d luot (ly do: %s) -> Huy phien!\n",
                                  PPG_MAX_ATTEMPTS, res.reason);
                    apiAbortSession();
                    const char* failHint = (strcmp(res.reason, "WEAK_SIGNAL") == 0)
                        ? "AN NHE & DAT DUNG"
                        : "GIU YEN NGON TAY";
                    showLcd("DO THAT BAI", failHint);
                    playVoice(AUDIO_EARLY_RELEASE);
                    currentState = STATE_WAIT_RELEASE;
                    sensor.clearFIFO();
                    return;
                }

                // Hard timeout an toàn (12s/lượt) phòng treo phần cứng I2C
                if (millis() - stateTimer > 12000UL) {
                    Serial.println("[IoT] Timeout thu mau MAX30102 (>12s) -> Huy phien do!");
                    apiAbortSession();
                    showLcd("DO THAT BAI", "DAT LAI NGON TAY");
                    playVoice(AUDIO_EARLY_RELEASE);
                    currentState = STATE_WAIT_RELEASE;
                    sensor.clearFIFO();
                    return;
                }
                break;
            }

            case STATE_SENDING: {
                showLcd("DANG DONG BO...", "LUU CSDL...");
                Serial.printf("\n[IoT] Gui ket qua sinh trac hoc: BPM=%d, SpO2=%.1f%%\n", measuredBpm, measuredSpo2);

                String action = "";
                String message = "";
                String healthStatus = "";
                String lcdLine1 = "";
                int httpCode = 0;
                bool ok = false;

                if (isValidHexSessionId(currentSessionId)) {
                    ok = apiSubmitBiometrics(measuredBpm, measuredSpo2, action, message, healthStatus, lcdLine1, httpCode);
                } else {
                    httpCode = 422;
                }

                if (ok) {
                    bool isWarning = (healthStatus == "WARNING") ||
                        (healthStatus.length() == 0 &&
                         (measuredBpm < HEALTH_BPM_MIN || measuredBpm > HEALTH_BPM_MAX || measuredSpo2 < HEALTH_SPO2_MIN));
                    if (lcdLine1.length() == 0) {
                        lcdLine1 = isWarning ? "CANH BAO SK!" : ("XONG: " + currentUserName);
                    }
                    Serial.printf("[IoT] Thanh cong! Action=%s, Status=%s, LCD='%s', Msg=%s\n",
                                  action.c_str(), isWarning ? "WARNING" : "NORMAL", lcdLine1.c_str(), message.c_str());
                    showLcd(lcdLine1, String(measuredBpm) + " BPM - " + String(measuredSpo2, 1) + "%");
                    if (isWarning) {
                        playVoice(AUDIO_HEALTH_ALERT);
                    } else if (action == "CHECK_OUT") {
                        playVoice(AUDIO_CHECKOUT_OK);
                    } else if (action == "NO_SHIFT") {
                        playVoice(AUDIO_NO_SHIFT);
                    } else if (action == "ALREADY_RECORDED") {
                        playVoice(AUDIO_ALREADY_RECORDED);
                    } else {
                        playVoice(AUDIO_CHECKIN_OK);
                    }
                } else if (httpCode == 422) {
                    Serial.println("[IoT] Chua co phien nhan dien khuon mat (HTTP 422)!");
                    showLcd("CHUA QUET MAT!", "QUET MAT TRUOC");
                    playVoice(AUDIO_FACE_NOT_FOUND);
                } else {
                    Serial.printf("[IoT] Loi khi luu len server (HTTP %d)!\n", httpCode);
                    showLcd("LUU CSDL LOI", String(measuredBpm) + "BPM " + String(measuredSpo2, 0) + "%");
                    playVoice(AUDIO_SERVER_ERROR);
                }

                currentState = STATE_WAIT_RELEASE;
                sensor.clearFIFO();
                return;
            }

            case STATE_WAIT_RELEASE:
            case STATE_STARTING:
            case STATE_RESULT:
            case STATE_WAIT_WIFI_SYNC:
                break;
        }
        yield();
    }
}
