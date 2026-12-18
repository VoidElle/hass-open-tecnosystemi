"""Sensor platform for Open Pico integration.

Supports both Pico device sensors and Polaris zone sensors.
"""
import logging
from collections.abc import Callable
from dataclasses import dataclass
from ipaddress import IPv4Address

from homeassistant.config_entries import ConfigEntry
from homeassistant.components.sensor import (
    SensorEntity,
    SensorEntityDescription,
    SensorDeviceClass,
    SensorStateClass,
)
from datetime import datetime, timedelta

from homeassistant.const import (
    EntityCategory,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    UnitOfTime,
    UnitOfInformation,
    UnitOfRatio,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util
from open_pico_local_api import ParameterArraysModel

from .const import DOMAIN, POLARIS_COOLING_MODES
from .base import BaseEntity, PolarisDiagnosticEntity, diagnostic_int
from .coordinator import MainCoordinator
from .polaris_coordinator import PolarisCoordinator

_LOGGER = logging.getLogger(__name__)


def _room_parameters(coordinator: MainCoordinator) -> ParameterArraysModel | None:
    """Return the model holding the room values (par_amb), or None without data.

    The device refreshes par_amb while extracting room air and holds it while
    supplying outdoor air, so the room values do not follow the alternating airflow.
    """
    return coordinator.data.parameters if coordinator.data else None


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up sensors from a config entry (Pico or Polaris)."""
    device_type = entry.data.get("device_type")
    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]

    if device_type == "pico":
        async_add_entities([
            PicoTemperatureSensor(coordinator, 0),
            PicoHumiditySensor(coordinator, 0),
            PicoAirQualitySensor(coordinator, 0),
            PicoTVOCSensor(coordinator, 0),
            PicoECO2Sensor(coordinator, 0),
            PicoSupplyTemperatureSensor(coordinator, 0),
            PicoSupplyHumiditySensor(coordinator, 0),
            PicoSupplyCO2Sensor(coordinator, 0),
            PicoAirflowPhaseSensor(coordinator, 0),
            PicoFirmwareSensor(coordinator, 0),
            PicoMemoryFreeSensor(coordinator, 0),
            PicoLastBootSensor(coordinator, 0),
            PicoFanDriveSensor(coordinator, 0),
        ])
    elif device_type == "polaris":
        zones = coordinator.data.zones if coordinator.data else []
        entities = [PolarisOperatingModeSensor(coordinator)]
        if entry.data.get("connection", "local") == "local":
            entities.extend(
                PolarisDiagnosticSensor(coordinator, description)
                for description in POLARIS_DIAGNOSTIC_SENSORS
            )
        for zone in zones:
            entities.append(PolarisZoneTemperatureSensor(coordinator, zone.zone_id))
            entities.append(PolarisZoneHumiditySensor(coordinator, zone.zone_id))
            entities.append(PolarisZoneDamperSensor(coordinator, zone.zone_id))
        async_add_entities(entities)


class PicoTemperatureSensor(BaseEntity, SensorEntity):
    """Representation of a Pico Temperature Sensor."""

    _attr_translation_key = "temperature"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_suggested_display_precision = 1

    def __init__(self, coordinator: MainCoordinator, device_index: int):
        """Initialize the sensor."""
        super().__init__(coordinator, device_index)

        self._attr_unique_id = f"{DOMAIN}_temperature_{coordinator.family_name}"

    @property
    def native_value(self) -> float | None:
        """Return the room temperature (par_amb), or the live reading if there is none."""
        parameters = _room_parameters(self.coordinator)
        if parameters is not None and parameters.room_temperature is not None:
            return parameters.room_temperature
        if not self.coordinator.data or not self.coordinator.data.sensors or self.coordinator.data.sensors.temperature is None:
            return None
        return self.coordinator.data.sensors.temperature_celsius


class PicoHumiditySensor(BaseEntity, SensorEntity):
    """Representation of a Pico Humidity Sensor."""

    _attr_translation_key = "humidity"
    _attr_device_class = SensorDeviceClass.HUMIDITY
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfRatio.PERCENTAGE
    _attr_suggested_display_precision = 1

    def __init__(self, coordinator: MainCoordinator, device_index: int):
        """Initialize the sensor."""
        super().__init__(coordinator, device_index)

        self._attr_unique_id = f"{DOMAIN}_humidity_{coordinator.family_name}"

    @property
    def native_value(self) -> float | None:
        """Return the room humidity (par_amb), or the live reading if there is none."""
        parameters = _room_parameters(self.coordinator)
        if parameters is not None and parameters.room_humidity is not None:
            return parameters.room_humidity
        if not self.coordinator.data or not self.coordinator.data.sensors or self.coordinator.data.sensors.humidity is None:
            return None
        return self.coordinator.data.sensors.humidity_percent


class PicoAirQualitySensor(BaseEntity, SensorEntity):
    """Representation of a Pico CO2 Sensor.

    The class name, translation key and unique ID still say "air quality"
    so existing entities keep their ID and history.
    """

    _attr_translation_key = "air_quality"
    _attr_device_class = SensorDeviceClass.CO2
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfRatio.PARTS_PER_MILLION
    _attr_suggested_display_precision = 0

    def __init__(self, coordinator: MainCoordinator, device_index: int):
        """Initialize the sensor."""
        super().__init__(coordinator, device_index)

        self._attr_unique_id = f"{DOMAIN}_air_quality_{coordinator.family_name}"

    @property
    def native_value(self) -> int | None:
        """Return the room CO2 in ppm, or None while the device has no valid reading."""
        parameters = _room_parameters(self.coordinator)
        return parameters.room_co2 if parameters is not None else None


class PicoTVOCSensor(BaseEntity, SensorEntity):
    """Representation of a Pico TVOC (Total Volatile Organic Compounds) Sensor."""

    _attr_translation_key = "tvoc"
    _attr_device_class = SensorDeviceClass.VOLATILE_ORGANIC_COMPOUNDS_PARTS
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfRatio.PARTS_PER_MILLION
    _attr_suggested_display_precision = 0

    def __init__(self, coordinator: MainCoordinator, device_index: int):
        """Initialize the sensor."""
        super().__init__(coordinator, device_index)

        self._attr_unique_id = f"{DOMAIN}_tvoc_{coordinator.family_name}"

    @property
    def native_value(self) -> int | None:
        """Return the state of the sensor."""
        if not self.coordinator.data or not self.coordinator.data.sensors or self.coordinator.data.sensors.tvoc is None:
            return None
        return self.coordinator.data.sensors.tvoc

    @property
    def icon(self) -> str:
        """Return the icon based on TVOC level."""
        if not self.coordinator.data or not self.coordinator.data.sensors or self.coordinator.data.sensors.tvoc is None:
            return "mdi:chemical-weapon"

        tvoc = self.coordinator.data.sensors.tvoc

        # TVOC level thresholds (ppb or µg/m³)
        # < 220: Excellent
        # 220-660: Good
        # 660-2200: Moderate
        # 2200-5500: Poor
        # > 5500: Very Poor

        if tvoc < 220:
            return "mdi:air-filter"
        elif tvoc < 660:
            return "mdi:chemical-weapon"
        elif tvoc < 2200:
            return "mdi:alert-circle-outline"
        elif tvoc < 5500:
            return "mdi:alert"
        else:
            return "mdi:alert-octagon"


class PicoECO2Sensor(BaseEntity, SensorEntity):
    """Representation of a Pico eCO2 (equivalent CO2) Sensor."""

    _attr_translation_key = "eco2"
    _attr_device_class = SensorDeviceClass.CO2
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfRatio.PARTS_PER_MILLION
    _attr_suggested_display_precision = 0

    def __init__(self, coordinator: MainCoordinator, device_index: int):
        """Initialize the sensor."""
        super().__init__(coordinator, device_index)

        self._attr_unique_id = f"{DOMAIN}_eco2_{coordinator.family_name}"

    @property
    def native_value(self) -> int | None:
        """Return the state of the sensor."""
        if not self.coordinator.data or not self.coordinator.data.sensors or self.coordinator.data.sensors.eco2 is None:
            return None
        return self.coordinator.data.sensors.eco2

    @property
    def icon(self) -> str:
        """Return the icon based on eCO2 level."""
        if not self.coordinator.data or not self.coordinator.data.sensors or self.coordinator.data.sensors.eco2 is None:
            return "mdi:molecule-co2"

        eco2 = self.coordinator.data.sensors.eco2

        # eCO2 level thresholds (ppm) - similar to CO2
        # < 600: Excellent
        # 600-1000: Good
        # 1000-1500: Moderate
        # 1500-2000: Poor
        # > 2000: Very Poor

        if eco2 < 600:
            return "mdi:air-filter"
        elif eco2 < 1000:
            return "mdi:molecule-co2"
        elif eco2 < 1500:
            return "mdi:alert-circle-outline"
        elif eco2 < 2000:
            return "mdi:alert"
        else:
            return "mdi:alert-octagon"


class _PicoSupplySensor(BaseEntity, SensorEntity):
    """Base for the supply air sensors (par_ext).

    par_ext is measured on incoming air after the heat exchanger: it is not
    outdoor air. No fallback: there is no other supply air value.
    """

    _attr_state_class = SensorStateClass.MEASUREMENT
    _value_attr: str

    def __init__(self, coordinator: MainCoordinator, device_index: int):
        """Initialize the sensor."""
        super().__init__(coordinator, device_index)

        self._attr_unique_id = f"{DOMAIN}_{self._attr_translation_key}_{coordinator.family_name}"

    @property
    def native_value(self) -> float | int | None:
        """Return the supply air value, or None while the device has none."""
        parameters = self.coordinator.data.parameters if self.coordinator.data else None
        return getattr(parameters, self._value_attr) if parameters is not None else None


class PicoSupplyTemperatureSensor(_PicoSupplySensor):
    """Supply air temperature: outdoor air after heat recovery, not the outdoor temperature."""

    _attr_translation_key = "supply_temperature"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_suggested_display_precision = 1
    _value_attr = "supply_temperature"


class PicoSupplyHumiditySensor(_PicoSupplySensor):
    """Supply air relative humidity, relative to the supply air temperature."""

    _attr_translation_key = "supply_humidity"
    _attr_device_class = SensorDeviceClass.HUMIDITY
    _attr_native_unit_of_measurement = UnitOfRatio.PERCENTAGE
    _attr_suggested_display_precision = 1
    _value_attr = "supply_humidity"


class PicoSupplyCO2Sensor(_PicoSupplySensor):
    """Supply air CO2, close to outdoor CO2."""

    _attr_translation_key = "supply_co2"
    _attr_device_class = SensorDeviceClass.CO2
    _attr_native_unit_of_measurement = UnitOfRatio.PARTS_PER_MILLION
    _attr_suggested_display_precision = 0
    _value_attr = "supply_co2"


class PicoAirflowPhaseSensor(BaseEntity, SensorEntity):
    """Airflow phase: extraction of room air or supply of outdoor air.

    The library reads it from fan_dir and verso (installation direction).
    """

    _attr_translation_key = "airflow_phase"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["extraction", "supply"]
    _attr_icon = "mdi:swap-horizontal"

    def __init__(self, coordinator: MainCoordinator, device_index: int):
        """Initialize the sensor."""
        super().__init__(coordinator, device_index)

        self._attr_unique_id = f"{DOMAIN}_airflow_phase_{coordinator.family_name}"

    @property
    def native_value(self) -> str | None:
        """Return the current phase, or None when fan_dir or verso is unknown."""
        operating = self.coordinator.data.operating if self.coordinator.data else None
        extracting = operating.is_extracting if operating is not None else None
        if extracting is None:
            return None
        return "extraction" if extracting else "supply"


class PicoFirmwareSensor(BaseEntity, SensorEntity):
    """Representation of the firmware version reported by a Pico."""

    _attr_translation_key = "firmware"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:chip"

    def __init__(self, coordinator: MainCoordinator, device_index: int):
        """Initialize the sensor."""
        super().__init__(coordinator, device_index)

        self._attr_unique_id = f"{DOMAIN}_firmware_{coordinator.family_name}"

    @property
    def native_value(self) -> str | None:
        """Return the firmware version, or None when the device does not report it."""
        if not self.coordinator.data or not self.coordinator.data.device_info:
            return None
        return self.coordinator.data.device_info.firmware_version or None

    @property
    def extra_state_attributes(self) -> dict[str, str]:
        """Return the firmware note (fw_note, e.g. a release candidate tag) when present."""
        if not self.coordinator.data or not self.coordinator.data.device_info:
            return {}
        note = self.coordinator.data.device_info.firmware_note
        return {"note": note} if note else {}


class PicoMemoryFreeSensor(BaseEntity, SensorEntity):
    """Free memory reported by a Pico (memfree), in bytes."""

    _attr_translation_key = "memory_free"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False
    _attr_device_class = SensorDeviceClass.DATA_SIZE
    _attr_native_unit_of_measurement = UnitOfInformation.BYTES
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:memory"

    def __init__(self, coordinator: MainCoordinator, device_index: int):
        """Initialize the sensor."""
        super().__init__(coordinator, device_index)

        self._attr_unique_id = f"{DOMAIN}_memory_free_{coordinator.family_name}"

    @property
    def native_value(self) -> int | None:
        """Return free memory, or None when the device does not report it."""
        if not self.coordinator.data or not self.coordinator.data.system:
            return None
        # The library defaults a missing memfree to 0
        return self.coordinator.data.system.memory_free or None


class PicoLastBootSensor(BaseEntity, SensorEntity):
    """Last boot time of a Pico, computed from up_time (milliseconds)."""

    _attr_translation_key = "last_boot"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    # Poll latency moves the computed boot time by about a second at every poll
    _JITTER = timedelta(seconds=60)

    def __init__(self, coordinator: MainCoordinator, device_index: int):
        """Initialize the sensor."""
        super().__init__(coordinator, device_index)

        self._attr_unique_id = f"{DOMAIN}_last_boot_{coordinator.family_name}"
        self._boot: datetime | None = None

    @property
    def native_value(self) -> datetime | None:
        """Return the boot time, kept stable until it moves by more than a minute.

        A 32-bit up_time counter would wrap after about 49.7 days and show up as a new boot.
        """
        if not self.coordinator.data or not self.coordinator.data.system:
            return None
        # The library defaults a missing up_time to 0
        uptime = self.coordinator.data.system.uptime
        if not uptime:
            return None
        boot = (dt_util.utcnow() - timedelta(milliseconds=uptime)).replace(microsecond=0)
        if self._boot is None or abs(boot - self._boot) > self._JITTER:
            self._boot = boot
        return self._boot


class PicoFanDriveSensor(BaseEntity, SensorEntity):
    """Value the Pico drives its fan motor with (spd_row), for debugging.

    It is not a percentage of airflow. The device derives it from the
    requested speed and from the airflow direction. On two-direction fans it
    is centred on 50: below 50 the unit supplies air, above 50 it extracts,
    and the distance from 50 grows with the speed.
    """

    _attr_translation_key = "fan_drive"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:fan"

    def __init__(self, coordinator: MainCoordinator, device_index: int):
        """Initialize the sensor."""
        super().__init__(coordinator, device_index)

        self._attr_unique_id = f"{DOMAIN}_fan_drive_{coordinator.family_name}"

    @property
    def native_value(self) -> int | None:
        """Return the raw drive value, or None without data."""
        if not self.coordinator.data or not self.coordinator.data.operating:
            return None
        return self.coordinator.data.operating.speed_row


# ═══════════════════════════════════════════════════════════════════════
# Polaris sensors
# ═══════════════════════════════════════════════════════════════════════


class PolarisZoneTemperatureSensor(CoordinatorEntity, SensorEntity):
    """Temperature sensor for a Polaris zone."""

    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_suggested_display_precision = 1
    _attr_has_entity_name = True

    def __init__(self, coordinator, zone_id: int):
        super().__init__(coordinator)
        self._zone_id = zone_id
        self._coordinator = coordinator
        self._attr_unique_id = f"polaris_{coordinator.serial}_zone_{zone_id}_temp"

    @property
    def _zone(self):
        if not self.coordinator.data:
            return None
        for z in self.coordinator.data.zones:
            if z.zone_id == self._zone_id:
                return z
        return None

    @property
    def available(self) -> bool:
        return super().available and self._zone is not None

    @property
    def name(self) -> str:
        zone = self._zone
        zone_name = zone.name.strip() if zone else f"Zone {self._zone_id}"
        return f"{zone_name} Temperature"

    @property
    def native_value(self) -> float | None:
        zone = self._zone
        return zone.current_temp if zone else None

    @property
    def device_info(self):
        dev = self.coordinator.data.device if self.coordinator.data else None
        return {
            "identifiers": {(DOMAIN, f"polaris_{self._coordinator.serial}")},
            "name": dev.name if dev else f"Polaris {self._coordinator.serial}",
            "manufacturer": "Tecnosystemi",
            "model": "Polaris 5X",
        }

    @callback
    def _handle_coordinator_update(self) -> None:
        self.async_write_ha_state()


class PolarisZoneHumiditySensor(CoordinatorEntity, SensorEntity):
    """Humidity sensor for a Polaris zone."""

    _attr_device_class = SensorDeviceClass.HUMIDITY
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfRatio.PERCENTAGE
    _attr_suggested_display_precision = 0
    _attr_has_entity_name = True

    def __init__(self, coordinator, zone_id: int):
        super().__init__(coordinator)
        self._zone_id = zone_id
        self._coordinator = coordinator
        self._attr_unique_id = f"polaris_{coordinator.serial}_zone_{zone_id}_humidity"

    @property
    def _zone(self):
        if not self.coordinator.data:
            return None
        for z in self.coordinator.data.zones:
            if z.zone_id == self._zone_id:
                return z
        return None

    @property
    def available(self) -> bool:
        return super().available and self._zone is not None

    @property
    def name(self) -> str:
        zone = self._zone
        zone_name = zone.name.strip() if zone else f"Zone {self._zone_id}"
        return f"{zone_name} Humidity"

    @property
    def native_value(self) -> float | None:
        zone = self._zone
        return zone.humidity if zone else None

    @property
    def device_info(self):
        dev = self.coordinator.data.device if self.coordinator.data else None
        return {
            "identifiers": {(DOMAIN, f"polaris_{self._coordinator.serial}")},
            "name": dev.name if dev else f"Polaris {self._coordinator.serial}",
            "manufacturer": "Tecnosystemi",
            "model": "Polaris 5X",
        }

    @callback
    def _handle_coordinator_update(self) -> None:
        self.async_write_ha_state()


class PolarisZoneDamperSensor(CoordinatorEntity, SensorEntity):
    """Read-only damper opening, estimated using the Polaris default levels."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfRatio.PERCENTAGE
    _attr_suggested_display_precision = 0
    _attr_has_entity_name = True

    def __init__(self, coordinator: PolarisCoordinator, zone_id: int) -> None:
        """Initialize a sensor for each climate zone, even before details arrive."""
        super().__init__(coordinator)
        self._zone_id = zone_id
        self._attr_unique_id = f"polaris_{coordinator.serial}_zone_{zone_id}_damper"

    @property
    def _zone(self):
        if not self.coordinator.data:
            return None
        return next(
            (zone for zone in self.coordinator.data.zones if zone.zone_id == self._zone_id),
            None,
        )

    @property
    def available(self) -> bool:
        return super().available and self._zone is not None

    @property
    def name(self) -> str:
        zone = self._zone
        zone_name = zone.name.strip() if zone else f"Zone {self._zone_id}"
        return f"{zone_name} Damper"

    @property
    def native_value(self) -> int | None:
        """Return the reported opening, not the requested or automatic setpoint.

        The low nibble holds the position; higher bits include the Auto flag.
        Percentages assume factory settings, not a measured physical angle.
        """
        zone = self._zone
        if zone is None:
            return None
        detail = self.coordinator.zone_details.get(self._zone_id, {})
        value = detail.get("shu", zone.serranda)
        if value == -1 and detail.get("EV_set", -1) >= 0:
            # MiniDiscovery uses EV for the damper. Without EV_set, EV may
            # instead describe an ordinary valve, so do not infer an opening.
            value = detail.get("EV", -1)
        if value is None or value < 0:
            return None
        return {0: 0, 1: 33, 2: 67, 3: 100}.get(value & 0x0F)

    @property
    def icon(self) -> str:
        """Distinguish closed, partially open, fully open and unknown states."""
        value = self.native_value
        if value is None:
            return "mdi:help-circle-outline"
        if value == 0:
            return "mdi:valve-closed"
        if value == 100:
            return "mdi:valve-open"
        return "mdi:valve"

    @property
    def device_info(self):
        dev = self.coordinator.data.device if self.coordinator.data else None
        return {
            "identifiers": {(DOMAIN, f"polaris_{self.coordinator.serial}")},
            "name": dev.name if dev else f"Polaris {self.coordinator.serial}",
            "manufacturer": "Tecnosystemi",
            "model": "Polaris 5X",
        }

    @callback
    def _handle_coordinator_update(self) -> None:
        self.async_write_ha_state()


class PolarisOperatingModeSensor(CoordinatorEntity, SensorEntity):
    """Sensor showing the Polaris CU operating mode (heating/cooling type)."""

    _attr_translation_key = "polaris_operating_mode"
    _attr_has_entity_name = True
    _attr_icon = "mdi:thermostat"

    def __init__(self, coordinator):
        super().__init__(coordinator)
        self._coordinator = coordinator
        self._attr_unique_id = f"polaris_{coordinator.serial}_operating_mode"

    @property
    def native_value(self) -> str | None:
        dev = self.coordinator.data.device if self.coordinator.data else None
        if not dev:
            return None
        return POLARIS_COOLING_MODES.get(dev.operating_mode, "unknown")

    @property
    def extra_state_attributes(self):
        dev = self.coordinator.data.device if self.coordinator.data else None
        if not dev:
            return {}
        return {
            "operating_mode_id": dev.operating_mode,
            "is_cooling": dev.is_cooling,
            "is_off": dev.is_off,
            "firmware": self.coordinator.data.firmware_version,
            "serial": dev.serial,
        }

    @property
    def device_info(self):
        dev = self.coordinator.data.device if self.coordinator.data else None
        return {
            "identifiers": {(DOMAIN, f"polaris_{self._coordinator.serial}")},
            "name": dev.name if dev else f"Polaris {self._coordinator.serial}",
            "manufacturer": "Tecnosystemi",
            "model": "Polaris 5X",
            "sw_version": self.coordinator.data.firmware_version if dev else None,
        }

    @callback
    def _handle_coordinator_update(self) -> None:
        self.async_write_ha_state()


def _nonnegative_int(value: object) -> int | None:
    result = diagnostic_int(value)
    return result if result is not None and result >= 0 else None


def _ip_address(value: object) -> str | None:
    """Normalize the CU's possibly zero-padded decimal IPv4 address."""
    if not isinstance(value, str):
        return None
    octets = value.split(".")
    if len(octets) != 4 or any(
        not (1 <= len(octet) <= 3 and octet.isascii() and octet.isdecimal())
        for octet in octets
    ):
        return None
    try:
        # The CU may send 033 for decimal 33; never interpret it as octal.
        return str(IPv4Address(".".join(str(int(octet, 10)) for octet in octets)))
    except ValueError:
        return None


def _diagnostic_text(value: object) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


@dataclass(frozen=True, kw_only=True)
class PolarisDiagnosticSensorDescription(SensorEntityDescription):
    """Describe a field in the read_stato_r response."""

    field: str
    value_fn: Callable[[object], int | str | None]


POLARIS_DIAGNOSTIC_SENSORS = (
    PolarisDiagnosticSensorDescription(
        key="wifi_signal_strength",
        translation_key="polaris_wifi_signal_strength",
        field="w_rssi",
        value_fn=diagnostic_int,
        device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    PolarisDiagnosticSensorDescription(
        key="wifi_connection_duration",
        translation_key="polaris_wifi_connection_duration",
        field="ONLINE",
        value_fn=_nonnegative_int,
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        icon="mdi:timer-outline",
    ),
    PolarisDiagnosticSensorDescription(
        key="ip_address",
        translation_key="polaris_ip_address",
        field="ip",
        value_fn=_ip_address,
        icon="mdi:ip-network",
    ),
    PolarisDiagnosticSensorDescription(
        key="mqtt_tx",
        translation_key="polaris_mqtt_tx",
        field="MQTTtx",
        value_fn=_nonnegative_int,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="count",
        suggested_display_precision=0,
        entity_registry_enabled_default=False,
        icon="mdi:upload-network",
    ),
    PolarisDiagnosticSensorDescription(
        key="mqtt_rx",
        translation_key="polaris_mqtt_rx",
        field="MQTTrx",
        value_fn=_nonnegative_int,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="count",
        suggested_display_precision=0,
        entity_registry_enabled_default=False,
        icon="mdi:download-network",
    ),
    PolarisDiagnosticSensorDescription(
        key="last_reset_reason",
        translation_key="polaris_last_reset_reason",
        field="reset",
        value_fn=_diagnostic_text,
        entity_registry_enabled_default=False,
        icon="mdi:restart",
    ),
)


class PolarisDiagnosticSensor(PolarisDiagnosticEntity, SensorEntity):
    """A read-only diagnostic sensor for a local Polaris CU."""

    entity_description: PolarisDiagnosticSensorDescription

    def __init__(
        self, coordinator: PolarisCoordinator, description: PolarisDiagnosticSensorDescription
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"polaris_{coordinator.serial}_{description.key}"

    @property
    def native_value(self) -> int | str | None:
        return self.entity_description.value_fn(
            self.diagnostic_value(self.entity_description.field)
        )
