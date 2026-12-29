---
name: pico
description: Expert agent for the Pico ventilation/air quality device integration. Use when working on the UDP protocol, the cloud fallback (PicoCloudClient), PicoClientManager, SharedTransportManager, MainCoordinator, or any Pico entities (fan, sensor, switch, select, button, binary_sensor).
---

# Pico Integration

Home Assistant custom integration for Tecnosystemi **Pico** ventilation/air quality devices. Integration lives in `custom_components/open_pico/`; the UDP client and models come from the `open-pico-local-api` package (pinned in `manifest.json`), not from this repo.  
Protocol: **local UDP**, listen port `40069`, send to device port `40070`. Optional **cloud fallback** (HTTPS, vendor backend) for devices not reachable on the LAN; see [Cloud fallback](#cloud-fallback-picocloudclient).

---

## Configuration (UI only)

No YAML. Every device is one config entry created in **Settings -> Devices & Services -> Add Integration -> Open Tecnosystemi** (`config_flow.py`). Steps: `user` (Pico/Polaris) -> `pico` (manual / scan / cloud) -> `pico_manual` | `pico_scan` -> `pico_scan_results` -> `pico_scan_confirm` | `pico_cloud` -> `pico_cloud_device`.

Local entry data: `device_type: "pico"`, `ip`, `pin`, `name`, `local_port` (40069), `verbose`. Cloud entry data: see [Entry data](#entry-data).

Config entry unique ID: `pico_<name_slug>` (`_abort_if_unique_id_configured` prevents duplicates). Every step that creates an entry validates connectivity first. For a local Pico that is `_check_pico_local`: `get_status()` and then `client.check_pin()`, because the device answers `stato_sync` whatever the PIN and only refuses commands (`res: 2`). A wrong PIN returns `invalid_pin`; a device that does not answer `check_pin` is accepted.

---

## Architecture

### Setup flow (`__init__.py -> async_setup_entry -> _setup_pico_entry`)
1. Local branch (`entry.data.get("connection", "local") == "local"`): under `hass.data[DOMAIN]["pico_manager_lock"]`, create the shared `PicoClientManager` once -> `initialize()` (binds UDP socket on `local_port`); failure -> `ConfigEntryNotReady`
2. `manager.create_client(ip, pin, device_id=f"pico_{name_slug}", timeout=5, retry_attempts=1, retry_delay=2.0)` -> `client.connect()` (30 s) -> `MainCoordinator(hass, client, name)`
3. Cloud branch (`entry.data["connection"] == "cloud"`): builds `PicoCloudClient` directly (HTTPS, no `PicoClientManager`), `PicoAuthError` -> `ConfigEntryError`, other connect errors -> `ConfigEntryNotReady`; coordinator gets `scan_interval` / `command_delay` from `entry_scan_interval(entry)` / `entry_command_delay(entry)` (options, then data, then default)
4. `coordinator.async_refresh()` (30 s); failure -> `client.disconnect()` + `ConfigEntryNotReady`
5. Store in `hass.data[DOMAIN][entry.entry_id]`, then `async_forward_entry_setups(entry, PICO_PLATFORMS)`
6. Unload (`async_unload_entry`): unload platforms, `coordinator.async_shutdown()`; cloud -> `client.disconnect()`; local -> when no other local Pico entry remains, `PicoClientManager.shutdown()` (disconnects every client, then `SharedTransportManager.shutdown()`) and drops `pico_manager` from `hass.data`

### hass.data layout
```python
hass.data[DOMAIN] = {
    "<entry_id>": {"coordinator": MainCoordinator | PolarisCoordinator, "device_type": "pico" | "polaris"},
    "pico_manager": PicoClientManager,   # shared UDP manager, local Pico entries only
    "pico_manager_lock": asyncio.Lock,
}
```

### Module map (`custom_components/open_pico/`)
| File | Role |
|------|------|
| `__init__.py` | Entry setup / unload, `PICO_PLATFORMS`, `POLARIS_PLATFORMS` |
| `const.py` | `DOMAIN`, intervals, `MODE_INT_TO_PRESET`/`MODE_PRESET_TO_INT`, `TARGET_HUMIDITY_OPTIONS`/`REVERSED_TARGET_HUMIDITY_OPTIONS`, `POLARIS_COOLING_MODES` |
| `config_flow.py` | UI config flow (Pico + Polaris) |
| `base.py` | `BaseEntity` (Pico entities only) |
| `coordinator.py` | `MainCoordinator` (Pico) |
| `polaris_coordinator.py` | `PolarisCoordinator`, `PolarisData` |
| `pico_manager.py` | `PicoClientManager` (shared UDP transport) |
| `fan.py`, `switch.py`, `select.py`, `button.py` | Pico entities |
| `sensor.py`, `binary_sensor.py` | Pico + Polaris entities |
| `climate.py` | Polaris main + zone climate |

### Platforms (`PICO_PLATFORMS` in `__init__.py`)
```python
[Platform.FAN, Platform.SWITCH, Platform.SELECT, Platform.SENSOR, Platform.BUTTON, Platform.BINARY_SENSOR]
```

---

## Transport

All Pico clients share **one UDP socket**, which avoids port conflicts when multiple devices are present.

### Key classes
| Class | File | Role |
|-------|------|------|
| `PicoClientManager` | `pico_manager.py` | Creates/manages clients; owns `SharedTransportManager` singleton |
| `SharedTransportManager` | `open-pico-local-api` pkg (`shared_transport_manager`) | Singleton; binds UDP socket; routes responses by IDP range |
| `PicoClient` | `open-pico-local-api` pkg (`pico_client`) | Per-device client; always uses the shared transport |

### IDP routing
Each device gets an allocated IDP range (`idp_range_start`, `idp_range_size=10000`).  
`SharedTransportManager.find_device_by_idp(idp)` routes responses to correct device queue.  
IDP counter wraps within allocated range. On IDP sync failure: reset counter, retry up to `retry_attempts` times.

### ACK handshake
- Device sends ACK: `{"res": 99, "frm": "mst", "idp": <int>}`
- Client must reply: `{"idp": <int>, "frm": "app", "res": 99}` then await status response
- `_wait_for_response()` handles this: detects ACK -> waits for real response -> sends ACK reply

---

## Protocol

All commands are `cmd: "upd_pico"` or `cmd: "stato_sync"`.

**Get status:**
```json
{"cmd": "stato_sync", "frm": "app", "pin": "<pin>", "idp": <int>}
```

**Turn on/off:**
```json
{"on_off": 1, "cmd": "upd_pico", "frm": "app", "pin": "<pin>", "idp": <int>}
```
`on_off: 1` = ON, `on_off: 2` = OFF

**Change mode:**
```json
{"mod": <int>, "on_off": 1, "cmd": "upd_pico", "frm": "app", "pin": "<pin>", "idp": <int>}
```

**Change fan speed:**
```json
{"spd_row": <percentage>, "speed": 0, "cmd": "upd_pico", "frm": "app", "pin": "<pin>", "idp": <int>}
```

**Night mode:**
```json
{"night_mod": 1, "cmd": "upd_pico", "frm": "app", "pin": "<pin>", "idp": <int>}
```
`night_mod: 1` = enable, `night_mod: 2` = disable

**LED:**
```json
{"led_on_off_breve": 1, "cmd": "upd_pico", "frm": "app", "pin": "<pin>", "idp": <int>}
```
`led_on_off_breve: 1` = ON, `2` = OFF

**Target humidity:**
```json
{"s_umd": <TargetHumidityEnum>, "cmd": "upd_pico", "frm": "app", "pin": "<pin>", "idp": <int>}
```

**Maintenance reset:**
```json
{"man_reset": [1, 0, ...], "cmd": "upd_pico", "frm": "app", "pin": "<pin>", "idp": <int>}
```
`man_reset[0] = 1` resets filter maintenance (index 0 only). Read current `man` array from status first.

---

## Data Models (`open-pico-local-api` package)

### `PicoDeviceModel` (from `stato_sync` response)
Fields parsed in `PicoDeviceModel.from_dict(data)`:

| Model | Fields |
|-------|--------|
| `DeviceInfoModel` | `ip`, `fw_ver`, `fw_note`, `vr`, `modello`, `BaseTop`, `Grd_DM`, `config_mod`, `id_slave`, `name`, `has_slave`, `bmp_slave`, `man[]` |
| `SensorReadingsModel` | `v_tmpr` (temp), `v_umd` (humidity), `v_AirQ`, `v_Tvoc`, `v_ECo2`, `umd_raw`, `s_umd` (humidity setpoint), `s_co2` |
| `OperatingParametersModel` | `mod` (mode), `step_mod`, `on_off`, `speed`, `spd_rich`, `spd_row`, `fan_dir`, `verso`, `Delta_tmprCiclo`, `Delta_umdCiclo`, `night_mod`, `led_on_off`, `led_on_off_breve`, `led_color`, `m_crono`, `tw_active` |
| `SystemInfoModel` | `cntr`, `memfree`, `up_time`, `date`, `time`, `week` |
| `ParameterArraysModel` | `par_rt`, `par_mm`, `par_amb`, `par_ext`, `err[]`, `man[]` |

**Key computed properties:**
- `PicoDeviceModel.is_on` -> `operating.on_off == OnOffStateEnum.ON`
- `PicoDeviceModel.support_fan_speed_control` -> `operating.mode in MODULAR_FAN_SPEED_PRESET_MODES`
- `PicoDeviceModel.support_target_humidity_selection` -> `operating.mode in HUMIDITY_SELECTOR_PRESET_MODES`
- `PicoDeviceModel.support_night_mode_toggle` -> same as fan speed
- `DeviceInfoModel.needs_clean_filters_maintenance` -> `man[0] == 1`

### Operating modes (`DeviceModeEnum` / `MODE_INT_TO_PRESET`)
| Int | Enum | Preset string |
|-----|------|---------------|
| 1 | `HEAT_RECOVERY` | `heat_recovery` |
| 2 | `EXTRACTION` | `extraction` |
| 3 | `IMMISSION` | `immission` |
| 4 | `HUMIDITY_RECOVERY` | `humidity_recovery` |
| 5 | `HUMIDITY_EXTRACTION` | `humidity_extraction` |
| 6 | `COMFORT_SUMMER` | `comfort_summer` |
| 7 | `COMFORT_WINTER` | `comfort_winter` |
| 8 | `CO2_RECOVERY` | `co2_recovery` |
| 9 | `CO2_EXTRACTION` | `co2_extraction` |
| 10 | `HUMIDITY_CO2_RECOVERY` | `humidity_co2_recovery` |
| 11 | `HUMIDITY_CO2_EXTRACTION` | `humidity_co2_extraction` |
| 12 | `NATURAL_VENTILATION` | `natural_ventilation` |

**Fan speed supported modes** (`MODULAR_FAN_SPEED_PRESET_MODES`):  
`HEAT_RECOVERY, EXTRACTION, IMMISSION, COMFORT_SUMMER, COMFORT_WINTER`

**Humidity setpoint supported modes** (`HUMIDITY_SELECTOR_PRESET_MODES`):  
`HUMIDITY_RECOVERY, HUMIDITY_EXTRACTION, HUMIDITY_CO2_RECOVERY, HUMIDITY_CO2_EXTRACTION`

### `TargetHumidityEnum` / `TARGET_HUMIDITY_OPTIONS`
`1` -> `"40%"`, `2` -> `"50%"`, `3` -> `"60%"`

---

## Client (`open-pico-local-api` package)

### `PicoClientManager.create_client()` defaults
```python
timeout=5, retry_attempts=1, retry_delay=2.0, poll_jitter=2.0, device_port=40070
device_id = f"pico_{ip.replace('.', '_')}"  # only when not passed; setup passes f"pico_{name_slug}"
```
Returns the existing client if `device_id` is already registered.

---

## Coordinator (`coordinator.py`)

### `MainCoordinator`
`coordinator.data` is `PicoDeviceModel | None`. `update_interval`: `entry_scan_interval(entry)`, default 5 s (`DEFAULT_SCAN_INTERVAL`) for local entries and 30 s for cloud ones. All control methods call the client then `_refresh_after_command()` (sleeps `command_delay`, 0 for local entries, then `async_refresh()`).

```python
coordinator.is_on          # bool
coordinator.current_mode   # DeviceModeEnum | None
coordinator.fan_speed      # int (operating.speed_requested, from spd_rich, %)
coordinator.night_mode_enabled  # bool
coordinator.soft_ap             # bool | None: own Wi-Fi access point, read with get_soft_ap() (pico_info) at most every SOFT_AP_READ_INTERVAL
coordinator.supports_fan_speed      # bool (mode-gated)
coordinator.supports_night_mode     # bool (mode-gated)
coordinator.supports_target_humidity  # bool (mode-gated)
```

### Control methods
```python
coordinator.async_turn_on()
coordinator.async_turn_off()
coordinator.async_set_mode(mode: DeviceModeEnum | int)
coordinator.async_set_fan_speed(percentage: int)   # raises if mode unsupported
coordinator.async_set_night_mode(enable: bool)     # raises if mode unsupported
coordinator.async_set_led_status(enable: bool)
coordinator.async_set_soft_ap(enable: bool)  # local only; a lost reply is an error only if the read-back does not confirm it
coordinator.async_set_target_humidity(target: int) # raises if mode unsupported
```

### Failure handling
`_consecutive_failures` tracked; after `_max_failures_before_reset = 3` failed polls the coordinator calls `client.reset_idp()`. If the client is not connected, the poll reconnects first.

---

## Cloud fallback (`PicoCloudClient`)

Used only for entries with `entry.data["connection"] == "cloud"` (entries without the key are local). Never make it automatic: local UDP stays the primary path.

### Entry data
`device_type: "pico"`, `connection: "cloud"`, `name`, `pin`, `email`, `password`, `serial` (upper-case), `android_id` (16 hex, generated once per entry), `scan_interval`, `command_delay`, `verbose`. Read both intervals with `entry_scan_interval(entry)` / `entry_command_delay(entry)`.

### Config flow (`config_flow.py`)
`pico` step `setup_method == "cloud"` -> `async_step_pico_cloud` (email/password, login + `get_devices()`, keeps `LVDV_Type == 1` not yet configured) -> `async_step_pico_cloud_device` (serial select, PIN, name; generates `android_id`, validates with a fresh client `connect()` + `get_status()`, wrong PIN -> `invalid_pin`). Client is always disconnected after validation.

### Setup (`__init__.py -> _setup_pico_entry`)
- `PicoCloudClient(email, password, serial, pin, name, device_id=android_id, timeout=15, retry_attempts=2, retry_delay=2.0, verbose)`. `device_id` is the `android_id` (AES key seed sent at login), not an HA id
- No `PicoClientManager` / UDP transport. `client.ip == "cloud"`, `coordinator.pico_ip` = serial in logs
- `connect()` (30 s): `PicoAuthError` -> `ConfigEntryError`, anything else -> `ConfigEntryNotReady`
- `MainCoordinator(..., scan_interval=entry_scan_interval(entry), command_delay=entry_command_delay(entry))`. Defaults 30 s / 3 s; the user sets both in the `pico_cloud_device` step (10-300 s step 5, 0-30 s) and can change them with **Configure** (5-300 s, 0-30 s)
- Unload: `client.disconnect()` (closes the aiohttp session); manager shutdown counts only local Pico entries

### Cloud behaviour (status and commands)
- `get_status()` -> `GET GetPICOState`. `ResDescr` = backend `frm:"db"` record (control fields only) + `lastpk` (JSON string of the device's last `stato_sync`). The library decodes `lastpk` and lets it win; flat fields only fill missing keys. Result is a normal `PicoDeviceModel`, same values as local: sensors, `par_rt`/`par_mm`, `memfree`, `is_led_state_on` are real
- The flat db fields alone give sensors at `0` and an off LED read as on (db encodes `led_on_off_breve` off as `0`, device sends `2`). Keep the `open-pico-local-api` pin on a version with the `lastpk` merge, and never add integration-side workarounds for these
- `data.device_info.name` is the name stored on the device (account name is in `raw_data["name"]`). Entities use `coordinator.device_name` (entry name), so this does not matter here
- Commands are inherited from `PicoClient` and return after the **cloud ack** only (no `res: 99`); the device applies them asynchronously, hence `command_delay` before `_refresh_after_command()` refreshes
- `reset_idp()` only resets the client counter; `bruteforce_idp()` raises `NotSupportedError`. Session re-login is automatic (55 min or HTTP 401)

### Debugging
- Bad credentials -> `PicoAuthError` (subclass of `PicoDeviceError`, import from `open_pico_local_api.cloud`). Wrong PIN -> `PicoDeviceError("Wrong PIN")`
- State flips back after a command: backend has not applied it yet; raise the entry's command delay (**Configure**, e.g. 6), do not drop the refresh
- `verbose: true` logs every HTTP request/response; logs contain email and PIN, redact before sharing

---

## Entities

### `BaseEntity` (`base.py`)
- Extends `CoordinatorEntity[MainCoordinator]`
- `_attr_has_entity_name = True`
- `available`: `coordinator.last_update_success and coordinator.data is not None`
- `device_info`: identifiers `(DOMAIN, coordinator.family_name)`, name `coordinator.device_name` (entry name, not `data.device_info.name`), manufacturer `"Tecnosystemi"`, model `f"Model {device_info.model}"`, sw_version `device_info.firmware_version`, serial_number `coordinator.serial` (read once at setup with `client.get_serial()`: `pico_info` locally, the configured serial in cloud; `None` if it failed, setup goes on)
- `unique_id` pattern: `f"{DOMAIN}_{entity_type}_{coordinator.family_name}"` (`family_name` = slug of the entry name, e.g. `living_room_pico`)

### Platform summary
| Platform | Entity class | `unique_id` suffix | Notes |
|----------|-------------|-------------------|-------|
| FAN | `PicoFan` | `fan_<family_name>` | Presets = all modes; speed% only when `supports_fan_speed` and not night mode. In night mode `percentage` is `None` and `SET_SPEED` is dropped from `supported_features` |
| SWITCH | `PicoNightModeSwitch` | `night_mode_<family_name>` | `available` gated by `supports_night_mode` |
| SWITCH | `PicoLEDStatusSwitch` | `led_status_<family_name>` | `led_on_off_breve: 1=ON, 2=OFF` |
| SWITCH | `PicoSoftApSwitch` | `wifi_access_point_<family_name>` | Local only, `CONFIG` category; state from `coordinator.soft_ap` |
| SELECT | `PicoTargetHumiditySelect` | `target_humidity_<family_name>` | `available` gated by `supports_target_humidity` |
| SELECT | `PicoPresetModeSelect` | `preset_mode_<family_name>` | All 12 modes |
| SENSOR | `PicoTemperatureSensor` etc. | see sensor.py | Temperature, humidity, CO2 (room values from `par_amb`, see below), TVOC, eCO2 |
| SENSOR | `PicoSupplyTemperatureSensor`, `PicoSupplyHumiditySensor`, `PicoSupplyCO2Sensor` | `supply_temperature_<family_name>` etc. | Supply air values from `par_ext`, see below |
| SENSOR | `PicoAirflowPhaseSensor` | `airflow_phase_<family_name>` | `ENUM`: `extraction` / `supply` from `operating.is_extracting` |
| SENSOR | `PicoFirmwareSensor` | `firmware_<family_name>` | Diagnostic: `fw_ver`, attribute `note` = `fw_note` when not empty |
| SENSOR | `PicoMemoryFreeSensor` | `memory_free_<family_name>` | Diagnostic, disabled by default: `system.memory_free`, bytes |
| SENSOR | `PicoLastBootSensor` | `last_boot_<family_name>` | Diagnostic, disabled by default: now - `system.uptime`, stable within 60 s |
| SENSOR | `PicoFanDriveSensor` | `fan_drive_<family_name>` | Diagnostic, disabled by default: `operating.speed_row` (`spd_row`), raw motor drive value, no unit, centred on 50 on two-direction fans |
| BUTTON | `PicoMaintenanceResetButton` | `reset_maintenance_<family_name>` | `available` only when `needs_clean_filters_maintenance` |
| BINARY_SENSOR | `PicoMaintenanceBinarySensor` | `filter_maintenance_<family_name>` | `PROBLEM` class; reads `man[0]` |
| BINARY_SENSOR | `PicoDeviceErrorBinarySensor` | `device_error_<family_name>` | `PROBLEM` class; attrs `error_codes`, `errors` (decoded with `PICO_ERROR_MESSAGES`) |
| BINARY_SENSOR | `PicoChronothermostatBinarySensor` | `chronothermostat_<family_name>` | `chrono_mode == 1` |
| BINARY_SENSOR | `PicoTimeSlotActiveBinarySensor` | `time_slot_active_<family_name>` | `chrono_mode == 1` and `timer_active > 0` |
| BINARY_SENSOR | `PicoSoftApBinarySensor` | `wifi_access_point_<family_name>` | Local only, diagnostic; `coordinator.soft_ap`, `None` when unknown |

### Room sensors (`par_amb`)
- The library (`open-pico-local-api` >= 2.8.0) parses `par_amb` on `data.parameters`: `room_temperature`, `room_humidity`, `room_co2`. Each is `None` without a valid value. Never parse the array in the integration
- The device refreshes `par_amb` while extracting room air and holds it while supplying outdoor air. `v_tmpr` / `v_umd` are the live readings and swing at every airflow reversal in the alternating modes, so the temperature and humidity entities read the room values and use the live readings only as a fallback
- The fallback matters after a reboot and in Comfort Winter, where `par_amb` is `-999` except for under a minute about once an hour
- CO2 entity (`PicoAirQualitySensor`, unique ID `air_quality_<family_name>` kept for history): `room_co2`, no fallback. `v_AirQ` is not ppm, do not use it for CO2

### Supply air sensors (`par_ext`) and airflow phase
- The library (`open-pico-local-api` >= 2.12.0) parses `par_ext` as `supply_temperature`, `supply_humidity`, `supply_co2`, with the same rules as the room values. No fallback to the live readings
- `par_ext` is measured on incoming air after the heat exchanger: name the entities "Supply Air", never "Outdoor"
- `operating.is_extracting` maps the phase from `fan_dir` and `verso` only (`verso` swaps the `fan_dir` numbering). Never read `fan_dir` directly in the integration

---

## Adding a New Platform

1. Create `custom_components/open_pico/<platform>.py` (or extend a shared one: `sensor.py` / `binary_sensor.py` branch on `device_type`)
2. `async_setup_entry(hass, entry, async_add_entities)`: skip unless `entry.data.get("device_type") == "pico"`, then read `hass.data[DOMAIN][entry.entry_id]["coordinator"]`
3. Entity class extends `BaseEntity`; `unique_id` = `f"{DOMAIN}_{type}_{coordinator.family_name}"`
4. Add to `PICO_PLATFORMS` list in `__init__.py`
5. Add translation keys to `translations/en.json` and `translations/it.json`

---

## Development & Testing

- Automated tests: `tests/` (pytest, `pytest.ini`, deps in `requirements_test.txt`). Add/extend the matching `tests/test_<module>.py` (Pico: `test_coordinator.py`, `test_pico_manager.py`, `test_<platform>.py`)
- Manual: install at `custom_components/open_pico/` (folder name = domain), restart HA, add the device via the UI, check logs (entries are created with `verbose: True`)
