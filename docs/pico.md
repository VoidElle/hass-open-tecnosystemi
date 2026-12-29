# Pico

Tecnosystemi Pico ventilation and air quality units, controlled over your local network (UDP), with an optional cloud fallback.

## Network Requirements

- Home Assistant and the Pico must be on the same network.
- Allow UDP between them: the Pico listens on port **40070** and always replies to port **40069** on the Home Assistant host.
- Give the Pico a static or reserved IP: the integration connects to the IP entered at setup.

## Setup

### Manual

| Field | Description |
|-------|-------------|
| IP | Device LAN IP address |
| PIN | Device PIN |
| Name | Friendly name, used in entity IDs and the device registry |

### Scan
1. Enter your subnet (e.g. `192.168.1.0/24`) and the PIN.
2. The integration probes the network and lists the Pico devices that answer. They answer whatever the PIN, so the list can include units with a different one.
3. Already-configured devices are left out.
4. Pick a device and give it a name. The PIN is tested at this step.

### Cloud
Use it only when the Pico is not reachable on your local network.
1. Enter your Tecnosystemi account email and password.
2. Pick the device, then enter its PIN and a name.

The state is polled every 30 s by default (10-300 s at setup). After a command the integration waits 3 s by default (0-30 s) before refreshing, because the vendor backend applies commands with a short delay. Raise this delay if the state flips back after a command. Both values can be changed later with **Configure**. The account email and password are stored in the config entry.

The Tecnosystemi backend allows one session per account at a time: while the integration is running, the official app shows an alert and stops working.

### Changing settings
- **Configure**: polling interval (5-300 s) and, for cloud entries, the command delay (0-30 s).
- **Reconfigure** (entry menu ⋮): PIN, plus the IP address (local) or the account email and password (cloud). The new values are tested first.
- The name cannot be changed: remove the entry and add it again.

---

## Entities

### Fan — `fan.<name>_cmv`
Main control entity.

| Feature | Supported |
|---------|-----------|
| Turn on / off | ✅ |
| Preset modes | ✅ (12 operating modes) |
| Fan speed (%) | ✅ (when the mode supports it and night mode is off) |

**Preset modes:**

| Preset | Mode |
|--------|------|
| `heat_recovery` | Heat recovery |
| `extraction` | Extraction |
| `immission` | Immission |
| `humidity_recovery` | Humidity recovery |
| `humidity_extraction` | Humidity extraction |
| `comfort_summer` | Comfort summer |
| `comfort_winter` | Comfort winter |
| `co2_recovery` | CO2 recovery |
| `co2_extraction` | CO2 extraction |
| `humidity_co2_recovery` | Humidity/CO2 recovery |
| `humidity_co2_extraction` | Humidity/CO2 extraction |
| `natural_ventilation` | Natural ventilation |

Fan speed can be set in Heat Recovery, Extraction, Immission, Comfort Summer and Comfort Winter, while night mode is off. 100% is accepted in any mode outside night mode. In the other cases the fan entity shows only on/off.

Setting the speed to 0% turns the device off, as Home Assistant expects from a fan. The device itself treats a request of 0 as its minimum speed (the left end of the slider in the official app), so the slowest speed reachable from Home Assistant is 1%. The difference is negligible.

While night mode is on, the entity has no speed: `percentage` is empty and the speed slider is not shown, like the greyed-out slider in the official app. Night mode runs the fan slower than the minimum of the slider, so no percentage describes it. Turning the fan on and off and changing the preset mode keep working.

---

### Sensors

| Entity | Device Class | Unit | Notes |
|--------|-------------|------|-------|
| `sensor.<name>_temperature` | temperature | °C | Room value (`par_amb[0]`) |
| `sensor.<name>_humidity` | humidity | % | Room value (`par_amb[1]`) |
| `sensor.<name>_co2` | CO₂ | ppm | Room value (`par_amb[3]`), `unknown` without a valid reading |
| `sensor.<name>_tvoc` | VOC | ppm | Icon changes with level |
| `sensor.<name>_eco2` | CO₂ (eCO₂) | ppm | Icon changes with level |
| `sensor.<name>_supply_air_temperature` | temperature | °C | Supply air value (`par_ext`), see below |
| `sensor.<name>_supply_air_humidity` | humidity | % | Supply air value (`par_ext`), see below |
| `sensor.<name>_supply_air_co2` | CO₂ | ppm | Supply air value (`par_ext`), see below |
| `sensor.<name>_airflow_phase` | enum | n/a | `extraction` or `supply`, `unknown` when the unit does not report the direction |
| `sensor.<name>_firmware` | n/a | n/a | Diagnostic. Firmware version (`fw_ver`), `unknown` when the device does not report it. Attribute `note` holds `fw_note` when present |
| `sensor.<name>_free_memory` | data size | B | Diagnostic, disabled by default. `memfree` |
| `sensor.<name>_last_boot` | timestamp | n/a | Diagnostic, disabled by default. Time of the last restart, see below |
| `sensor.<name>_fan_drive_value` | n/a | n/a | Diagnostic, disabled by default. Raw value the device drives the fan motor with (`spd_row`), see below |

Temperature, humidity and CO2 are the room values the device stores in `par_amb` (the official app reads humidity and CO2 from the same array). The device refreshes them while it extracts room air and holds them while it supplies outdoor air, so they stay steady in the alternating modes (the live readings swing between room air and incoming air at every airflow reversal). The room values are the last extraction readings, so in the alternating modes they can be up to about two minutes old. When `par_amb` has no value, temperature and humidity fall back to the live readings. This happens right after a reboot, and most of the time in Comfort Winter.

**Supply air** is the air the unit blows into the room, measured after the heat recovery. It is not outdoor air: the temperature is already warmed (or cooled) by the unit, and the humidity is relative to it. The CO2 is close to the outdoor value. These entities have no fallback: they are `unknown` in Comfort Winter, after a reboot and for a couple of minutes after a mode change.

**Airflow phase** tells whether the unit is extracting room air or supplying outdoor air. It can lag a few seconds when the airflow reverses.

**Last boot** is computed from the uptime counter of the unit. It changes only when the computed time moves by more than a minute, so not at every poll. If the counter is 32-bit it wraps after about 49.7 days, and the sensor then shows a restart that did not happen.

**Fan drive value** is meant for debugging. It is not a percentage of airflow: the device derives it from the requested speed and from the airflow direction. On two-direction fans it is centred on 50: below 50 the unit supplies air, above 50 it extracts, and the distance from 50 grows with the speed. On a PICO PRO PLUS a request of 0% reads 34 while supplying and 70 while extracting, 50% reads 17 and 80, 100% reads 1 and 90, and night mode reads 44 and 58. After each airflow reversal the value restarts next to 50 and reaches its target in about 2 seconds. Other models may use different values.

CO2 is valid only when the raw value is between 30000 and 300000 (300 to 3000 ppm), the same rule as the official app. Outside that range, and on models without the CO2 sensor, the entity is `unknown`.

eCO2 and TVOC read 0 on models without the air quality sensor. They also read 0 on models with the sensor until a mode that turns it on is active (e.g. CO2 recovery). Disable these entities if you don't need them.

**TVOC icon thresholds** (ppm):
- < 220: `mdi:air-filter` (Excellent)
- 220–660: `mdi:chemical-weapon` (Good)
- 660–2200: `mdi:alert-circle-outline` (Moderate)
- 2200–5500: `mdi:alert` (Poor)
- > 5500: `mdi:alert-octagon` (Very Poor)

**eCO₂ icon thresholds** (ppm):
- < 600: Excellent
- 600–1000: Good
- 1000–1500: Moderate
- 1500–2000: Poor
- > 2000: Very Poor

---

### Switches

| Entity | Description | Condition |
|--------|-------------|-----------|
| `switch.<name>_night_mode` | Enables night mode | Available only in modes that support fan speed |
| `switch.<name>_led_status` | Controls the panel LED | Always available |
| `switch.<name>_wi_fi_access_point` | Turns the unit's own Wi-Fi network (`Pico_<serial>`) on or off, see below | Local connection only |

When night mode is on, fan speed control is disabled and the fan entity reports no speed.

#### Wi-Fi Access Point

A Pico on your home network also keeps broadcasting its own Wi-Fi network. Turning the switch off stops that network and leaves the unit on your home network.

- The unit restarts its Wi-Fi to apply the change: its entities can be unavailable for a few seconds.
- The unit does not store the setting: the access point is on again after a reboot. The automation below turns it off again.
- The command is refused if the unit is not set up on a home network, because the access point can be the only way to reach it.
- Slave units connect to the access point of their master. Do not turn it off on a master that has slaves.
- The state is read once a minute, and after each command.

The automation runs when the state changes to `on`, so turn the switch off by hand the first time. Create one automation per unit, and check the entity IDs: they depend on the language of Home Assistant.

```yaml
alias: Pico - keep the Wi-Fi access point off
triggers:
  - trigger: state
    entity_id: binary_sensor.<name>_wi_fi_access_point
    to: "on"
    for: "00:02:00"
actions:
  - action: switch.turn_off
    target:
      entity_id: switch.<name>_wi_fi_access_point
```

---

### Select Entities

| Entity | Options | Notes |
|--------|---------|-------|
| `select.<name>_preset_mode` | All 12 preset modes | Same as the fan preset |
| `select.<name>_target_humidity` | `40%`, `50%`, `60%` | Available only in Humidity Recovery, Humidity Extraction, Humidity/CO2 Recovery, Humidity/CO2 Extraction |

---

### Binary Sensors

| Entity | Device Class | Description |
|--------|-------------|-------------|
| `binary_sensor.<name>_filter_maintenance_required` | problem | `on` when the filters need cleaning |
| `binary_sensor.<name>_device_error` | problem | `on` when the unit reports at least one error. Attributes: `error_codes` (raw codes) and `errors` (messages of the official app, or the `ERRPICO…` id of an unknown error) |
| `binary_sensor.<name>_chronothermostat` | n/a | `on` when the chronothermostat (time slots) is enabled |
| `binary_sensor.<name>_time_slot_active` | n/a | `on` when a chronothermostat time slot is active now |
| `binary_sensor.<name>_wi_fi_access_point` | n/a | Diagnostic, local connection only. `on` while the unit broadcasts its own Wi-Fi network, `unknown` if the unit does not report it |

---

### Button

| Entity | Description | Condition |
|--------|-------------|-----------|
| `button.<name>_reset_filter_maintenance` | Resets the filter maintenance alert | Available only when the maintenance alert is on |

---

## Update Interval
Local: every **5 seconds** by default. Cloud: every **30 seconds** by default. Change it with **Configure** (5-300 s). The Wi-Fi access point state is read at most once a minute.

## Connection Problems
- If the Pico stops answering, the integration reconnects by itself on the next poll and the entities become unavailable until it answers again.
- If the Pico cannot be reached when Home Assistant starts, the entry is retried automatically.
- If the IP address or the PIN changed, update it with **Reconfigure**.
- Cloud: wrong email or password stops the entry with an error. Enter the new ones with **Reconfigure**.
