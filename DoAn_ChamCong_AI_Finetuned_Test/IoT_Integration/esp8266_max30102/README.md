# ESP8266 + MAX30102 + LCD 1602

This firmware performs a local sensor measurement only after the clone returns a server-issued session from a Fine-tuned AI recognition of the shared camera.

## Private configuration

1. Copy `local_config.h.example` to `local_config.h` (ignored by Git).
2. Set this device's Wi-Fi SSID/password, the clone PC's **private LAN IPv4** API URL (format `http://<PC-LAN-IP>:8082`), and the same high-entropy device token configured in the clone `.env`. Do not enter a Cloudflare/Tunnel URL.
3. Configure the ESP32-CAM Wi-Fi independently. Wi-Fi credentials are no longer broadcast over unencrypted ESP-NOW, and the former open emergency AP was removed.
4. Build: `pio run -e nodemcuv2`.

The launcher provides an API-only listener on port 8082 for exactly `/api/iot/start`, `/api/iot/biometrics`, and `/api/iot/abort`. The listener accepts private-network requests only, rejects Cloudflare proxy headers, and requires `X-Device-Token`. `start` performs Fine-tuned recognition and returns an opaque session; the device may submit only sensor values with that session, never a `MaNV`. Health is written to the clone only when PHP confirms persistence.

The firmware discards invalid optical samples and never substitutes a default BPM/SpO2 value when measurement fails. Its SpO2 calculation is an unvalidated sensor estimate, not a medical measurement. Physical sensor behavior has not been tested in this software-only integration.
