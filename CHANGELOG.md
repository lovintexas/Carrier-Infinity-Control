# Changelog

## 0.1.4
- Automatically opens Setup & systems for first-time users.
- Automatic local ESP32 bridge discovery and IP address detection.
- Connection testing for ESPHome and SAM interfaces.
- IP reservation reminders and network troubleshooting.
- Improved Add system manually and Edit navigation.
- Avoids mDNS port conflicts on eisy.
- Browser-based firmware installation remains a development preview.


## 0.1.3

- Native IoX thermostat drivers and device classification for UD Mobile.
- Standard thermostat commands with Carrier-specific controls retained.
- Browser-based ESP32 firmware installer preview linked from the dashboard.
- Simplified first-time installation instructions.

## 0.1.2
- Fixed shutdown timing that could cause internal server errors during restarts and reinstalls.

## 0.1.1
- Corrected IoX node hierarchy.
- Verified thermostat setpoints, schedule resumption, and fan control on legacy Carrier equipment.

## 0.1.0 — Initial development release
- Multi-system Carrier Infinity/Bryant Evolution integration using InfinitESP.
- Local thermostat controls, setpoints, holds, Away, fan and vacation settings.
- Indoor/outdoor, maintenance, runtime, refrigerant and bus diagnostics with named state labels and explicit unavailable values.
- Secure HTTPS dashboard, first-time setup code and clickable configuration link.
- Automatic node discovery, stable addresses and reconnection.
- Initial simulated tests; live deployment validation pending.
