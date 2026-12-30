# Carrier Infinity Control — v0.1.0

Local control and monitoring of communicating Carrier Infinity and Bryant Evolution
HVAC systems from Universal Devices IoX (eisy or Polisy), through a separately
installed ESP32 running InfinitESP. No Carrier cloud account or Home Assistant
is necessary. This is an initial development release, not a claim of compatibility
with every Carrier or Bryant model.

## Getting started

1. Install and configure an ESP32 with an appropriate RS485 interface and
   [InfinitESP](https://github.com/nebulous/infinitesp). Follow its hardware and
   commissioning instructions for your equipment. Configure one climate entity
   per actual zone; this plugin recognizes standard InfinitESP English entity names.
   Use SAM emulation only when there is no other SAM at the same bus address.
   Do not enable raw register writes, zone-controller emulation, or experimental
   heat-source/NIM controls for this plugin.
2. Reserve the ESP32's private IPv4 address in DHCP. From eisy/Polisy, allow TCP
   **6053** (ESPHome native API) and optionally **23** (SAM ASCII). Restrict both
   ports to trusted hosts, particularly the unencrypted SAM port. There is no need
   for broadcast discovery across VLANs or for port 2373. Restrict OTA and
   administration ports separately; never expose them to the internet.
3. Install the plugin. The first install on FreeBSD can take several minutes
   or longer while Python dependencies build. **IoX API Access is not required**.
4. Open the plugin Overview and click the HTTPS dashboard link in the first-time
   setup notice. Enter its single-use setup code (expires in 15 minutes), create a
   password, then sign in as **admin**. A self-signed certificate is generated
   locally on first start. Verify you are connecting to your trusted local device.
5. Under **Systems & settings**, add a system name and the ESP32 IP. Leave API
   port 6053 and SAM port 23 unless your firmware uses different ports.
   Enable API encryption and supply the key only if configured on the ESP32.
   A blank key on an existing encrypted system keeps its saved key.
6. Save and allow time for discovery and bus data. The plugin connects automatically.
   Subsequent visits use the clickable dashboard link in Configuration Help
   (HTTPS port **8782** on the eisy/Polisy). No restart is required for normal
   system edits. Up to 12 independent bridges may be configured, each with up to
   eight declared climate zones.

## IoX nodes and dashboard

- Controller: online count and configured-system count.
- Each HVAC system: connection and bus status, system mode, outdoor temperature,
  WiFi level, vacation duration/min/max, displayed zone, and last command result.
- Each discovered thermostat zone: temperature, humidity, dual setpoints,
  mode, action, fan mode, hold status and duration, hold end in minutes after
  midnight (only during a timed hold), thermostat occupancy flag, Away,
  comfort preset, and reported damper position.
- Indoor equipment: airflow, blower RPM, static pressure, heat stage/source,
  humidifier state, operating hours/cycles.
- Outdoor equipment: outside/coil temperatures, voltage, stage and raw operating
  mode, compressor state/RPM/target, requested airflow, runtime/cycles and defrost,
  available pressure/temperature/refrigerant/expansion valve readings.
- Maintenance: filter, humidifier pad, UV lamp and ventilation levels.
- Bus diagnostics: counters and fault timestamp; dashboard also shows fault
  history, clock sync result, comfort profile text, manufacture dates and firmware.
  Raw codes whose meaning is not verified are deliberately left numeric.
- The dashboard lists all recognized, non-sensitive native entities, including
  currently unavailable data. Private dealer/network details and raw bus
  registers are not published. Device addresses and keys are stored locally.

Nodes are created when the corresponding equipment group first provides usable
data. Advanced equipment nodes can be disabled in each system's settings.
Node addresses are derived from the persistent system identity and zone/group;
editing an IP does not change them. Disable a system to preserve its node
addresses without making a connection. There is no automatic node deletion.

## Controls

Set heat/cool setpoints (whole degrees Fahrenheit, within the thermostat's
range), system mode (heat/cool/auto/off), fan mode, a timed or permanent hold,
resume schedule, Away state, comfort preset, hold end time, and vacation hours.
Setpoints and standard hold commands use the SAM ASCII interface if enabled;
other actions use ESPHome native commands. If SAM TCP is disabled, the plugin
uses the native API for controls and does not collect SAM counters; the ESP32
firmware must still be in an appropriate control-capable mode.

Some controls differ across thermostat generations. Vacation durations below
a day, displayed-zone changes, Away, and mode Off can be ignored or altered
by the wall control. The thermostat ultimately owns its settings and timed
holds. A command marked Sent only means the request was accepted for transport;
confirm the independently reported value before using it in automation.
No commands are sent merely by opening the dashboard.

Hold intervals are quarter-hour increments; an end time is interpreted by the
thermostat. A preset can affect other hold or vacation settings. Review and test
the behavior on your unit before connecting IoX automation programs. The bridge
restart and manual clock sync actions require explicit confirmation in the
dashboard. Damper position is monitored only and is not proof a physical damper
exists. Occupancy reflects the thermostat's Away/occupied scheduling state,
not physical presence. There are no raw register writes, experimental mode
commands, firmware updates or direct equipment/relay controls.

## Data validity and automation

Numeric unavailable values in IoX use **-9999**, and enum unknown values use
**Unknown** (0). A group data status of Unavailable/Partial/Valid describes
whether its readings are present; Partial may have missing individual values.
Do not interpret an unavailable value as a real reading. Gate programs on the
system and node validity states and the specific driver. A genuine zero
(0 RPM, e.g., when idle) is preserved. Most native temperature readings are
converted to Fahrenheit. The dashboard labels raw mode/stage values and
unavailable readings explicitly. Missing advanced readings on older equipment
are expected; the plugin does not manufacture them. A fault timestamp/history
is a recorded event, not proof of a currently active fault or absence of one.

## Local security

The HTTPS dashboard uses a local password, salted PBKDF2, short-lived setup code,
session cookies, throttled setup/login and CSRF protection. Existing passwords
are retained on restart and the setup notice disappears after creation.
Reset the web password as the plugin owner from the installed directory:

    python3.12 carrier_web.py set-password

The native ESPHome API's optional encryption protects that connection only.
The SAM ASCII interface is plain TCP; keep it on a restricted local network.
No reverse proxy or internet exposure is recommended. Private settings reside
under persist/ (not in the distributed source archive). Do not share that
directory or unreviewed raw bus captures.

## Validation and limitations

The ESPHome discovery and readbacks were verified outside the plugin against
a legacy system with a 2008 Carrier wall control. A SAM heat setpoint change
and return to schedule were also verified directly. The plugin itself is an
initial offline-tested implementation. Native control methods, live IoX
profile display, actual plugin installation, multi-zone and multiple real
HVAC systems still require live validation. Missing metrics or custom entity
names may require a firmware-specific update. InfinitESP is an independent
reverse-engineered implementation, not a Carrier-supported interface.

Run source tests with:

    python3.12 -m unittest discover -s tests -v

## References

- [InfinitESP project](https://github.com/nebulous/infinitesp) — separate open-source firmware.
- [InfinitESP SAM commands](https://github.com/nebulous/infinitesp/blob/main/docs/sam-ascii.md)
- [InfinitESP entity reference](https://github.com/nebulous/infinitesp/blob/main/docs/entity-reference.md)
- [aioesphomeapi](https://github.com/esphome/aioesphomeapi) — native ESPHome client.

The firmware and external Python dependencies are not bundled with this plugin.
