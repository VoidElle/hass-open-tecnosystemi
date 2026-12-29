"""Open Pico integration for Home Assistant.

Supports two device families:
  - Pico: Ventilation/air quality units (local UDP, ports 40069/40070)
  - Polaris 5: HVAC zone controllers (local TCP, port 1235)

Both families can fall back to the Tecnosystemi cloud when the device is not
reachable on the local network (entry data "connection": "cloud").

Devices are added via the UI (Settings -> Integrations -> Add Integration).
"""
from __future__ import annotations

import asyncio
import logging
import re

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError, ConfigEntryNotReady

from open_pico_local_api.cloud import PicoAuthError, PicoCloudClient
from open_polaris_local_api import PolarisApiError, PolarisLocalClient
from open_polaris_local_api.cloud import PolarisAuthError, PolarisCloudClient

from .const import DOMAIN, entry_command_delay, entry_scan_interval
from .coordinator import MainCoordinator
from .pico_manager import PicoClientManager
from .polaris_coordinator import PolarisCoordinator

_LOGGER = logging.getLogger(__name__)

PICO_PLATFORMS: list[Platform] = [
    Platform.FAN,
    Platform.SWITCH,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.BUTTON,
    Platform.BINARY_SENSOR,
]

POLARIS_PLATFORMS: list[Platform] = [
    Platform.CLIMATE,
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Open Pico from a UI config entry (one device per entry)."""
    hass.data.setdefault(DOMAIN, {})

    device_type = entry.data.get("device_type", "pico")

    if device_type == "pico":
        coordinator = await _setup_pico_entry(hass, entry)
        platforms = PICO_PLATFORMS
    elif device_type == "polaris":
        coordinator = await _setup_polaris_entry(hass, entry)
        platforms = POLARIS_PLATFORMS
    else:
        _LOGGER.error("Unknown device_type '%s' in config entry %s", device_type, entry.entry_id)
        return False

    hass.data[DOMAIN][entry.entry_id] = {
        "coordinator": coordinator,
        "device_type": device_type,
    }

    await hass.config_entries.async_forward_entry_setups(entry, platforms)
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    _LOGGER.info("Config entry set up: %s (%s)", entry.title, device_type)
    return True


async def _async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Apply a changed options-flow value."""
    await hass.config_entries.async_reload(entry.entry_id)


async def _setup_pico_entry(hass: HomeAssistant, entry: ConfigEntry) -> MainCoordinator:
    """Set up one Pico device from a config entry."""
    name: str = entry.data["name"]
    pin: str = entry.data["pin"]
    verbose: bool = entry.data.get("verbose", False)
    name_slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")

    if entry.data.get("connection", "local") == "cloud":
        # Cloud clients use HTTPS: no UDP transport, so PicoClientManager is not involved.
        ip = serial = entry.data["serial"]
        client = PicoCloudClient(
            email=entry.data["email"], password=entry.data["password"],
            serial=serial, pin=pin, name=name, device_id=entry.data["android_id"],
            timeout=15, retry_attempts=2, retry_delay=2.0, verbose=verbose,
        )
        try:
            await asyncio.wait_for(client.connect(), timeout=30)
        except PicoAuthError as err:
            raise ConfigEntryError(f"Invalid cloud credentials for Pico {serial}: {err}") from err
        except Exception as err:
            raise ConfigEntryNotReady(f"Cannot connect to Pico {serial}: {err}") from err

        coordinator = MainCoordinator(
            hass, client, name,
            scan_interval=entry_scan_interval(entry),
            command_delay=entry_command_delay(entry),
        )
    else:
        ip: str = entry.data["ip"]
        local_port: int = entry.data.get("local_port", 40069)

        # PicoClientManager is a singleton shared across all Pico config entries.
        # Guard with a lock: async_setup_entry runs concurrently for every config entry,
        # so without a lock all entries would see "pico_manager" missing and each create
        # their own PicoClientManager before any of them stores the result.
        hass.data[DOMAIN].setdefault("pico_manager_lock", asyncio.Lock())
        async with hass.data[DOMAIN]["pico_manager_lock"]:
            if "pico_manager" not in hass.data[DOMAIN]:
                manager = PicoClientManager(local_port=local_port, verbose=verbose)
                try:
                    await manager.initialize()
                except Exception as err:
                    raise ConfigEntryNotReady(f"Failed to initialize shared UDP transport: {err}") from err
                hass.data[DOMAIN]["pico_manager"] = manager
            else:
                manager: PicoClientManager = hass.data[DOMAIN]["pico_manager"]

        device_id = f"pico_{name_slug}"
        client = manager.create_client(
            ip=ip, pin=pin, device_id=device_id,
            timeout=5, retry_attempts=1, retry_delay=2.0,
        )

        try:
            await asyncio.wait_for(client.connect(), timeout=30)
        except Exception as err:
            raise ConfigEntryNotReady(f"Cannot connect to Pico {ip}: {err}") from err

        coordinator = MainCoordinator(
            hass, client, name, scan_interval=entry_scan_interval(entry), read_soft_ap=True,
        )

    try:
        async with asyncio.timeout(30):
            await coordinator.async_refresh()
    except Exception as err:
        await client.disconnect()
        raise ConfigEntryNotReady(f"Initial refresh failed for Pico {ip}: {err}") from err

    if not coordinator.last_update_success:
        await client.disconnect()
        raise ConfigEntryNotReady(
            f"Initial refresh failed for Pico {ip}: {coordinator.last_exception}"
        )

    # The serial never changes: read it once. Missing serial must not block setup.
    try:
        async with asyncio.timeout(15):
            coordinator.serial = await client.get_serial()
    except Exception as err:
        _LOGGER.warning("Could not read the serial number of Pico %s: %s", ip, err)

    return coordinator


async def _setup_polaris_entry(hass: HomeAssistant, entry: ConfigEntry) -> PolarisCoordinator:
    """Set up one Polaris device from a config entry."""
    pin: str = entry.data["pin"]
    name: str = entry.data["name"]
    verbose: bool = entry.data.get("verbose", False)
    name_slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")

    if entry.data.get("connection", "local") == "cloud":
        ip = serial = entry.data["serial"]  # "ip" only labels the log/error messages below
        client = PolarisCloudClient(
            email=entry.data["email"], password=entry.data["password"],
            serial=serial, pin=pin, name=name, android_id=entry.data["android_id"],
            timeout=15, retry_attempts=2, retry_delay=2.0, verbose=verbose,
        )
        try:
            await asyncio.wait_for(client.connect(), timeout=30)
        except PolarisAuthError as err:
            raise ConfigEntryError(f"Invalid cloud credentials for Polaris {serial}: {err}") from err
        except PolarisApiError as err:
            if "Wrong PIN" in str(err):  # retrying cannot fix a wrong PIN
                raise ConfigEntryError(f"Wrong PIN for Polaris {serial}") from err
            raise ConfigEntryNotReady(f"Cannot connect to Polaris {serial}: {err}") from err
        except Exception as err:
            raise ConfigEntryNotReady(f"Cannot connect to Polaris {serial}: {err}") from err

        coordinator = PolarisCoordinator(
            hass, client, name,
            scan_interval=entry_scan_interval(entry),
            command_delay=entry_command_delay(entry),
            cloud=True,
            config_entry=entry,
        )
    else:
        ip: str = entry.data["ip"]
        client = PolarisLocalClient(
            ip=ip, pin=pin, device_id=f"polaris_{name_slug}",
            port=1235, timeout=20.0, retry_attempts=1, verbose=verbose,
        )

        # connect() itself polls the CU. Let the coordinator's initial refresh
        # establish connectivity inside its paced TCP slot instead.
        coordinator = PolarisCoordinator(hass, client, name, config_entry=entry)

    try:
        # Local requests already have a per-command timeout. Do not cut a
        # multi-command poll short while the CU is still preparing a reply.
        async with asyncio.timeout(30 if entry.data.get("connection") == "cloud" else None):
            await coordinator.async_refresh()
    except Exception as err:
        await client.close()
        raise ConfigEntryNotReady(f"Initial refresh failed for Polaris {ip}: {err}") from err

    if not coordinator.last_update_success:
        await client.close()
        raise ConfigEntryNotReady(
            f"Initial refresh failed for Polaris {ip}: {coordinator.last_exception}"
        )

    return coordinator


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    device_type = entry.data.get("device_type", "pico")
    platforms = PICO_PLATFORMS if device_type == "pico" else POLARIS_PLATFORMS

    unloaded = await hass.config_entries.async_unload_platforms(entry, platforms)

    if unloaded:
        entry_data = hass.data[DOMAIN].pop(entry.entry_id, {})
        coordinator = entry_data.get("coordinator")
        if coordinator:
            try:
                await coordinator.async_shutdown()
            except Exception as err:
                _LOGGER.error("Error shutting down coordinator for %s: %s", entry.title, err)

        if device_type == "pico" and entry.data.get("connection", "local") == "cloud":
            try:
                await coordinator.client.disconnect()
            except Exception as err:
                _LOGGER.error("Error disconnecting cloud client for %s: %s", entry.title, err)
        elif device_type == "pico":
            remaining_pico = any(
                e.data.get("device_type") == "pico"
                and e.data.get("connection", "local") == "local"
                for e in hass.config_entries.async_entries(DOMAIN)
                if e.entry_id != entry.entry_id
            )
            manager = hass.data.get(DOMAIN, {}).get("pico_manager")
            if manager is not None and remaining_pico:
                # create_client returns a cached client: drop it so a reload uses the new IP/PIN.
                if coordinator:
                    await manager.remove_client(coordinator.client.device_id)
            elif manager is not None:
                try:
                    await manager.shutdown()
                except Exception as err:
                    _LOGGER.error("Error shutting down PicoClientManager: %s", err)
                hass.data[DOMAIN].pop("pico_manager", None)

    _LOGGER.info("Config entry unloaded: %s", entry.title)
    return unloaded


