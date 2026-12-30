# Carrier Infinity Control — v0.1.4

Local control and monitoring of communicating Carrier Infinity and Bryant Evolution
HVAC systems from Universal Devices IoX (eisy or Polisy), through a separately
installed ESP32 running InfinitESP. No Carrier cloud account or Home Assistant
is necessary. This is an initial development release, not a claim of compatibility
with every Carrier or Bryant model.

## Getting started

1. Install Carrier Infinity Control from the plugin store.
   The first installation may take several minutes while Python
   dependencies build. IoX API Access is not required.
2. Open the plugin Overview and follow the one-time setup notice.
   Create your web password and sign in as admin.
3. Under **Setup & systems**, click **Install ESP32 firmware**.
   The [browser installer](https://lovintexas.github.io/Carrier-Infinity-Control/installer/)
   provides a single-zone Waveshare ESP32-S3-Relay-6CH development preview.
   USB flashing and Wi-Fi provisioning of this particular build are
   pending hardware validation. Existing InfinitESP users can skip this step.
4. Follow the [InfinitESP hardware instructions](https://github.com/nebulous/infinitesp)
   for wiring and commissioning. Do not install a second SAM on a bus
   with an existing SAM. Keep raw register writes and experimental
   equipment emulation disabled.
5. Reserve the bridge's private IPv4 address in your router. Allow eisy
   to reach TCP port 6053 and, if SAM is enabled, port 23. Restrict access
   to trusted hosts and never expose these ports to the internet.
6. Under **Setup & systems**, discover the bridge automatically or enter
   its IP address manually. Test connection and reserve the discovered IP
   in your router. Discovery uses mDNS; on routed VLANs manual IP entry
   may be necessary. The connectivity test checks the ESPHome API and SAM
   port from eisy/Polisy without sending HVAC commands.
   Enter a system name.
   Enable API encryption only if configured on the bridge.
7. Save and allow time for discovery and IoX node creation. Normal
   configuration changes do not require a plugin restart.

Up to 12 independent bridges are supported, each with up to eight
appropriately configured thermostat zones.

The HTML dashboard is available through the clickable link in
Configuration Help, using HTTPS port 8782.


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
