#ifndef CONFIG_H
#define CONFIG_H

#include <Arduino.h>
#include "camera_pins.h"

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
#ifndef PBL4_CONFIG_AP_SSID
#define PBL4_CONFIG_AP_SSID "PBL4-Camera-Setup"
#endif
#ifndef PBL4_CONFIG_AP_PASSWORD
#define PBL4_CONFIG_AP_PASSWORD ""
#endif
#ifndef PBL4_CONFIG_USER
#define PBL4_CONFIG_USER ""
#endif
#ifndef PBL4_CONFIG_PASSWORD
#define PBL4_CONFIG_PASSWORD ""
#endif

#define MAX_WIFI_VAULT_SLOTS 5
#define STA_CONNECT_TIMEOUT_MS 15000
#define DEFAULT_SERVER_URL PBL4_API_BASE_URL
#define DEFAULT_WIFI_SSID PBL4_WIFI_SSID
#define DEFAULT_WIFI_PASS PBL4_WIFI_PASSWORD
#define HTTP_TIMEOUT_MS 5000
#define MDNS_HOSTNAME "esp32cam"
#define STREAM_SERVER_PORT 81
#define INDICATOR_LED_PIN 33
#define FLASH_LED_PIN 4
#define AP_SSID PBL4_CONFIG_AP_SSID
#define AP_PASS PBL4_CONFIG_AP_PASSWORD
#define AP_CHANNEL 6
#define PORTAL_USER PBL4_CONFIG_USER
#define PORTAL_PASSWORD PBL4_CONFIG_PASSWORD

#endif
