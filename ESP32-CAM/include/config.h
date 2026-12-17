#ifndef CONFIG_H
#define CONFIG_H

#include <Arduino.h>
#include "camera_pins.h"
#if __has_include("local_config.h")
#include "local_config.h"
#endif

// =========================================================================
// 1. CẤU HÌNH KHO MẠNG WIFI (LƯU TRONG FLASH NVS - KHÔNG TỰ ĐỘNG KẾT NỐI)
// =========================================================================
#define MAX_WIFI_VAULT_SLOTS        5                   // Số lượng mạng tối đa lưu trong Flash NVS
#define STA_CONNECT_TIMEOUT_MS      15000               // Thời gian chờ kết nối tối đa khi người dùng bấm Kết nối

// =========================================================================
// 2. CẤU HÌNH MÁY CHỦ FLASK SERVER MẶC ĐỊNH (KHI CHƯA CẤU HÌNH RIÊNG)
// =========================================================================
#define DEFAULT_SERVER_URL          "http://192.168.137.1:5001"
#define HTTP_TIMEOUT_MS             5000                // Thời gian chờ phản hồi tối đa (ms)

// =========================================================================
// 3. THÔNG SỐ VẬN HÀNH STREAMING ON-DEMAND & mDNS (NODE 1)
// =========================================================================
#define MDNS_HOSTNAME               "esp32cam"          // Tên miền mạng cục bộ: http://esp32cam.local/
#define STREAM_SERVER_PORT          81                  // Cổng phát luồng video MJPEG & /capture
#define INDICATOR_LED_PIN           33                  // Đèn LED đỏ nhỏ sau lưng bo (Active LOW: LOW=Sáng, HIGH=Tắt)
#define FLASH_LED_PIN               4                   // Đèn Flash công suất cao (Active HIGH)

// =========================================================================
// 4. CẤU HÌNH AP WEB PORTAL THUẦN (WPA2-PSK + CAPTIVE PORTAL 192.168.4.1)
// =========================================================================
// Khi bật nguồn hoặc nhấn Ngắt/RST, ESP32 phát AP thuần có mật khẩu WPA2 trên 1 kênh cố định
#ifndef AP_SSID
#define AP_SSID                     "ESP32-CAM-CONFIG"
#endif
#ifndef AP_PASS
#define AP_PASS                     "pbl4config2026"    // WPA2-PSK (>= 8 ký tự); có thể ghi đè trong local_config.h
#endif
#define AP_CHANNEL                  6                   // Kênh cố định cho AP thuần (không nhảy kênh, không quét nền)

#endif // CONFIG_H
