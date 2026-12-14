# ESP32-CAM firmware — PBL4 Fine-tuned

Firmware for the team's AI-Thinker ESP32-CAM. Its only application role is to provide an MJPEG stream; the clone's existing camera relay owns that stream and AI1 consumes frames from the relay.

## Local setup

1. Copy `include/local_config.h.example` to `include/local_config.h`.
2. Fill the device Wi-Fi values locally. For the optional setup AP, also set a WPA2 password of at least 8 characters and portal credentials (portal password at least 12 characters). Never commit `local_config.h`.
3. Build: `pio run -e esp32cam_node1`.
4. The stream is `http://esp32cam.local:81/stream` on the same LAN. If mDNS is unavailable, use the board's private IPv4 address.
5. Start the clone with `scripts/start_test_clone.ps1 -ModelProfile finetuned -CameraSource esp32 -Esp32StreamUrl http://<ESP32-LAN-IP>:81/stream`.

The setup AP is disabled unless strong local credentials are configured. The camera firmware does not register against the member's legacy Flask service, transmit Wi-Fi credentials over ESP-NOW, or expose a cloud URL. Webcam mode remains the default.
