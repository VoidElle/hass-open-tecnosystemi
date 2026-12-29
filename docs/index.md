# Open Tecnosystemi — Documentation

Home Assistant integration for **Tecnosystemi Pico** (ventilation/air quality) and **Polaris 5X** (HVAC zone controllers).

Both device families communicate **over the local network**. Both also have an optional cloud fallback for units not reachable on the LAN.

---

## Contents

| Page | Description |
|------|-------------|
| [Pico](pico.md) | Pico device setup, entities, and control |
| [Polaris](polaris.md) | Polaris 5X device setup, entities, and control |
| [Polaris TCP polling and watchdog](polaris-tcp-polling-and-watchdog.md) | Firmware analysis behind the fixed 90-second local polling |

---

## Quick Start

### Requirements
- Home Assistant 2026.11 or newer
- Devices on the same local network as Home Assistant, or a Tecnosystemi account for the cloud connection

### Installation
Via the Marketplace (recommended): **Settings → Marketplace**, search **Open Tecnosystemi**, select **Install**, restart HA if asked.

Home Assistant 2026.10 or older: only version 4.4.0 works, through HACS.

Manual: copy `custom_components/open_pico/` into your HA `custom_components/` directory, restart.

### Adding a Device
1. **Settings → Devices & Services → + Add Integration**
2. Search **Open Tecnosystemi**
3. Choose device family: **Pico** or **Polaris**
4. Choose setup method: **Manual** (enter IP/PIN/name), **Scan** (subnet discovery) or **Cloud** (Tecnosystemi account)

To change the PIN, IP address, account or polling interval later, see [Changing settings after setup](../README.md#changing-settings-after-setup).

---

## Tested Hardware

| Device | Model Number |
|--------|-------------|
| PICO PRO PLUS 30 | ACD100052 |
| PICO PRO PLUS 60 | ACD100054 |
| Polaris 5X | — |
