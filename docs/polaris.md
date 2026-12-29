# Polaris 5X

Tecnosystemi Polaris 5X HVAC zone controllers (CU), controlled over your local network (TCP), with an optional cloud fallback.

## Network Requirements

- Home Assistant and the Polaris CU must be on the same network.
- Allow TCP from Home Assistant to the CU on port **1235**.
- Give the CU a static or reserved IP: the integration connects to the IP entered at setup.

## Setup

### Manual

| Field | Default | Description |
|-------|---------|-------------|
| IP | — | Device LAN IP address |
| PIN | — | Device PIN |
| Name | — | Friendly name |

Local polling is fixed at **90 seconds**. Firmware 5.0.17 postpones cloud-report scheduling for approximately 62 seconds after local commands; sustained faster polling can trigger network recovery and potentially watchdog resets. Follow-up field testing on a five-zone 5XL in December 2026 supported retaining this interval, although isolated firmware-side failures remain possible. Avoid frequent forced refreshes or additional local pollers. See [TCP polling and watchdog findings](polaris-tcp-polling-and-watchdog.md) for the evidence and limitations.

### Scan
1. Enter your subnet (e.g. `192.168.1.0/24`) and the PIN.
2. The integration probes TCP port 1235 on every host, sending the PIN, and lists the Polaris CUs that answer.
3. Already-configured devices are left out.
4. Pick a device and give it a name. The PIN is tested at this step.

### Cloud
Use it only when the CU is not reachable on your local network.
1. Enter your Tecnosystemi account email and password.
2. Pick the CU, then enter its PIN and a name.

The state is polled every 30 s by default (10-300 s at setup). After a command the integration waits 3 s by default (0-30 s) before refreshing. The vendor backend queues commands: a CU with firmware older than 4.x can take up to 10 minutes to apply them. Raise the delay if the state flips back after a command. Both values can be changed later with **Configure**. The account email and password are stored in the config entry.

Damper (swing) control works in cloud mode only on zones that report the damper through `shu` (Stealth2X). MiniDiscovery2X zones get no swing mode, because the cloud does not send their damper setpoint.

The Tecnosystemi backend allows one session per account at a time: while the integration is running, the official app shows an alert and stops working.

### Changing settings
- **Configure** (cloud entries only): polling interval (5-300 s) and command delay (0-30 s).
- **Reconfigure** (entry menu ⋮): PIN, plus the IP address (local) or the account email and password (cloud). The new values are tested first.
- The name cannot be changed: remove the entry and add it again.

---

## Entities

### Climate — Main (`climate.<name>`)
One per Polaris CU. Controls the whole machine.

| Feature | Supported |
|---------|-----------|
| Turn on / off | ✅ |
| HVAC modes | ✅ |
| Target temperature | ✅ (18–30 °C, step 1) |

**HVAC modes:**

| HA mode | Tecnosystemi name |
|---------|-------------------|
| `heat` | Riscaldamento (heating) |
| `cool` | Raffrescamento (cooling) |
| `dry` | Deumidificazione (dehumidification) |
| `fan_only` | Ventilazione (ventilation) |
| `off` | Machine off |

The target temperature is the CU setpoint (`t_can`), not a measured temperature.
No current temperature is reported by the main climate entity. Controls use 1 °C
increments, matching the official app, but fractional targets reported by the CU
are preserved. New target commands are rounded to the nearest whole degree, with
half degrees rounded up (e.g. decrementing 23.5 °C requests 22.5 °C and sets 23 °C).
Setting the target does not change power, HVAC mode, or zone targets.

---

### Climate — Zone (`climate.<name>_<zone_name>`)
One per zone reported by the CU, named after the zone name stored on the device.

| Feature | Supported |
|---------|-----------|
| Turn on / off (zone only) | ✅ |
| Target temperature | ✅ (10–35 °C, step 0.5) |
| HVAC mode | `off` / `auto` only |
| Swing mode (damper / serranda) | ✅ `Auto`, `A1`, `A2`, `A3`, only for zones with a damper |

Zone targets use the official app's 10–35 °C range. Home Assistant allows
0.5 °C increments even though the official app only allows whole degrees.

Turning a zone off does not affect the other zones or the CU.
`auto` means the zone is active; a zone also shows `off` while the whole machine is off. The machine mode is set on the main climate entity.

The integration reads damper details for every healthy zone in one serialized local TCP session per poll, with 300 ms between reads. Zones that report an error are skipped until the error clears. If a detail read fails, the remaining detail requests are skipped and previously cached values are retained; missing details can become available on a later successful poll.

---

### Sensors

| Entity | Description |
|--------|-------------|
| `sensor.<name>_operating_mode` | CU mode: `heating`, `cooling`, `dehumidification`, `ventilation` |
| `sensor.<name>_<zone_name>_temperature` | Zone temperature (°C) |
| `sensor.<name>_<zone_name>_humidity` | Zone humidity (%) |
| `sensor.<name>_<zone_name>_damper` | Read-only reported damper opening (%) |

Each climate zone has a damper sensor. Reported levels `0`, `1`, `2`, and `3`
are displayed as **0%, 33%, 67%, and 100%**, including while the damper is in
Auto mode. These percentages are a convenience based on the Polaris 5X CU's
default configuration, not measured physical openings: if the installer or user
has changed the configured levels, the actual openings may differ. The sensor
does not change the damper or its configuration. Icons distinguish closed,
partially open, fully open, and unknown readings.

The sensor uses the existing zone data and does not add polling requests. Local
zone details are refreshed on each successful detail read. If a detail batch is
interrupted, cached readings can be stale until a later poll. Missing or
unsupported positions are shown as unknown, not closed.
MiniDiscovery2X uses `EV` only when `EV_set` identifies it as a damper; the cloud
does not provide this identification, so those cloud zones remain unknown.

`sensor.<name>_operating_mode` also has these attributes: `operating_mode_id`, `is_cooling`, `is_off`, `firmware`, `serial`.

---

### CU diagnostics (local only)

The coordinator reads `read_stato_r` on every local poll, including initial
setup and command-triggered refreshes, using the same serialized TCP session
and inter-command pacing as the CU status and zone reads. Diagnostics are the
final request and are skipped if a preceding request fails.

| Diagnostic entity | Field | Enabled by default |
|---|---|---|
| Wi-Fi signal strength (dBm) | `w_rssi` | Yes |
| Wi-Fi connection duration (minutes) | `ONLINE` | Yes |
| IP address | `ip` | Yes |
| MQTT Tx (count) | `MQTTtx` | No |
| MQTT Rx (count) | `MQTTrx` | No |
| Last reset reason | `reset` | No |
| IR present (binary sensor) | `ir_present` | No |

The IP address is normalized to standard dotted-decimal notation when the
firmware sends zero-padded octets (e.g. `192.168.213.033` becomes
`192.168.213.33`).

---

### Binary Sensors

| Entity | Description |
|--------|-------------|
| `binary_sensor.<name>_device_error` | The CU has at least one active error. The `active_errors` attribute lists them. |
| `binary_sensor.<name>_<zone_name>_error` | The zone has at least one active error. The `active_errors` attribute lists them. |

---

## Device
All entities of a CU are grouped under one device: manufacturer Tecnosystemi, model Polaris 5X, firmware from the CU.

## Connection Problems
- Local requests use a 20-second timeout, one attempt per request, and a one-second minimum gap between serialized exchanges. After an established coordinator's status timeout, it retries once after 15 seconds; other status errors are not immediately retried.
- If a CU status update fails after applicable recovery, its coordinator entities become unavailable until a successful update. An isolated zone-detail failure after valid CU status does not by itself fail the whole update; existing details are retained until refreshed. Separate diagnostic entities, where present, may have independent availability behavior.
- If the CU cannot be reached when Home Assistant starts, the entry is retried automatically.
- If the IP address changed, update it with **Reconfigure**.
- Cloud: wrong email, password or PIN stops the entry with an error. Enter the new ones with **Reconfigure**.
