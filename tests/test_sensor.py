"""Tests for sensor entities (Pico + Polaris)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, PropertyMock

import pytest

import custom_components.open_pico.sensor as sensor_module
from custom_components.open_pico.sensor import (
    PicoTemperatureSensor,
    PicoHumiditySensor,
    PicoAirQualitySensor,
    PicoTVOCSensor,
    PicoECO2Sensor,
    PicoSupplyTemperatureSensor,
    PicoSupplyHumiditySensor,
    PicoSupplyCO2Sensor,
    PicoAirflowPhaseSensor,
    PicoFanDriveSensor,
    PicoFirmwareSensor,
    PicoLastBootSensor,
    PicoMemoryFreeSensor,
    PolarisZoneTemperatureSensor,
    PolarisZoneHumiditySensor,
    PolarisZoneDamperSensor,
    PolarisOperatingModeSensor,
    async_setup_entry,
)
from homeassistant.const import EntityCategory

from custom_components.open_pico.const import DOMAIN, POLARIS_COOLING_MODES
from tests.conftest import make_polaris_zone


# ─── Pico sensors ────────────────────────────────────────────────────────────

class TestPicoTemperatureSensor:
    @pytest.fixture
    def sensor(self, pico_coordinator):
        return PicoTemperatureSensor(pico_coordinator, 0)

    def test_unique_id(self, sensor, pico_coordinator):
        assert sensor.unique_id == f"{DOMAIN}_temperature_{pico_coordinator.family_name}"

    def test_native_value_reads_room_value(self, sensor, pico_coordinator):
        # The live reading follows the airflow; the room value does not.
        pico_coordinator.data.sensors.temperature_celsius = 9.5
        pico_coordinator.data.parameters.room_temperature = 19.1
        assert sensor.native_value == 19.1

    def test_native_value_zero_degrees_is_a_reading(self, sensor, pico_coordinator):
        pico_coordinator.data.sensors.temperature_celsius = 9.5
        pico_coordinator.data.parameters.room_temperature = 0.0
        assert sensor.native_value == 0.0

    def test_native_value_falls_back_to_live_reading(self, sensor, pico_coordinator):
        pico_coordinator.data.sensors.temperature = 22.5
        pico_coordinator.data.sensors.temperature_celsius = 22.5
        pico_coordinator.data.parameters.room_temperature = None
        assert sensor.native_value == 22.5

    def test_native_value_no_parameters(self, sensor, pico_coordinator):
        pico_coordinator.data.parameters = None
        pico_coordinator.data.sensors.temperature_celsius = 22.5
        assert sensor.native_value == 22.5

    def test_native_value_no_data(self, sensor, pico_coordinator):
        pico_coordinator.data = None
        assert sensor.native_value is None

    def test_native_value_no_sensors(self, sensor, pico_coordinator):
        pico_coordinator.data.parameters = None
        pico_coordinator.data.sensors = None
        assert sensor.native_value is None


class TestPicoHumiditySensor:
    @pytest.fixture
    def sensor(self, pico_coordinator):
        return PicoHumiditySensor(pico_coordinator, 0)

    def test_unique_id(self, sensor, pico_coordinator):
        assert sensor.unique_id == f"{DOMAIN}_humidity_{pico_coordinator.family_name}"

    def test_native_value_reads_room_value(self, sensor, pico_coordinator):
        pico_coordinator.data.sensors.humidity_percent = 37.2
        pico_coordinator.data.parameters.room_humidity = 50.4
        assert sensor.native_value == 50.4

    def test_native_value_falls_back_to_live_reading(self, sensor, pico_coordinator):
        pico_coordinator.data.sensors.humidity = 55.0
        pico_coordinator.data.sensors.humidity_percent = 55.0
        pico_coordinator.data.parameters.room_humidity = None
        assert sensor.native_value == 55.0

    def test_native_value_no_parameters(self, sensor, pico_coordinator):
        pico_coordinator.data.parameters = None
        pico_coordinator.data.sensors.humidity_percent = 55.0
        assert sensor.native_value == 55.0

    def test_native_value_no_data(self, sensor, pico_coordinator):
        pico_coordinator.data = None
        assert sensor.native_value is None


class TestPicoAirQualitySensor:
    """The CO2 entity (its unique ID keeps the historical "air_quality" name)."""

    @pytest.fixture
    def sensor(self, pico_coordinator):
        return PicoAirQualitySensor(pico_coordinator, 0)

    def test_unique_id(self, sensor, pico_coordinator):
        assert sensor.unique_id == f"{DOMAIN}_air_quality_{pico_coordinator.family_name}"

    def test_native_value_reads_room_co2(self, sensor, pico_coordinator):
        # v_AirQ is an air quality index, not ppm: it must not be used.
        pico_coordinator.data.sensors.air_quality = 2
        pico_coordinator.data.parameters.room_co2 = 923
        assert sensor.native_value == 923

    def test_native_value_no_valid_reading(self, sensor, pico_coordinator):
        # No fallback: there is no other CO2 value in ppm.
        pico_coordinator.data.sensors.air_quality = 850
        pico_coordinator.data.parameters.room_co2 = None
        assert sensor.native_value is None

    def test_native_value_no_parameters(self, sensor, pico_coordinator):
        pico_coordinator.data.parameters = None
        assert sensor.native_value is None

    def test_native_value_no_data(self, sensor, pico_coordinator):
        pico_coordinator.data = None
        assert sensor.native_value is None


class TestPicoTVOCSensor:
    @pytest.fixture
    def sensor(self, pico_coordinator):
        return PicoTVOCSensor(pico_coordinator, 0)

    def test_unique_id(self, sensor, pico_coordinator):
        assert sensor.unique_id == f"{DOMAIN}_tvoc_{pico_coordinator.family_name}"

    def test_native_value(self, sensor, pico_coordinator):
        pico_coordinator.data.sensors.tvoc = 300
        assert sensor.native_value == 300

    @pytest.mark.parametrize("tvoc,expected_icon", [
        (100, "mdi:air-filter"),
        (220, "mdi:chemical-weapon"),
        (700, "mdi:alert-circle-outline"),
        (3000, "mdi:alert"),
        (6000, "mdi:alert-octagon"),
    ])
    def test_icon_thresholds(self, sensor, pico_coordinator, tvoc, expected_icon):
        pico_coordinator.data.sensors.tvoc = tvoc
        assert sensor.icon == expected_icon

    def test_icon_no_data(self, sensor, pico_coordinator):
        pico_coordinator.data = None
        assert sensor.icon == "mdi:chemical-weapon"


class TestPicoECO2Sensor:
    @pytest.fixture
    def sensor(self, pico_coordinator):
        return PicoECO2Sensor(pico_coordinator, 0)

    def test_unique_id(self, sensor, pico_coordinator):
        assert sensor.unique_id == f"{DOMAIN}_eco2_{pico_coordinator.family_name}"

    def test_native_value(self, sensor, pico_coordinator):
        pico_coordinator.data.sensors.eco2 = 700
        assert sensor.native_value == 700

    @pytest.mark.parametrize("eco2,expected_icon", [
        (400, "mdi:air-filter"),
        (800, "mdi:molecule-co2"),
        (1200, "mdi:alert-circle-outline"),
        (1700, "mdi:alert"),
        (2500, "mdi:alert-octagon"),
    ])
    def test_icon_thresholds(self, sensor, pico_coordinator, eco2, expected_icon):
        pico_coordinator.data.sensors.eco2 = eco2
        assert sensor.icon == expected_icon


class TestPicoFirmwareSensor:
    @pytest.fixture
    def sensor(self, pico_coordinator):
        return PicoFirmwareSensor(pico_coordinator, 0)

    def test_unique_id(self, sensor, pico_coordinator):
        assert sensor.unique_id == f"{DOMAIN}_firmware_{pico_coordinator.family_name}"

    def test_is_diagnostic(self, sensor):
        assert sensor.entity_category == EntityCategory.DIAGNOSTIC

    def test_native_value(self, sensor, pico_coordinator):
        pico_coordinator.data.device_info.firmware_version = "1.0.12"
        assert sensor.native_value == "1.0.12"

    def test_native_value_follows_the_coordinator(self, sensor, pico_coordinator):
        pico_coordinator.data.device_info.firmware_version = "1.0.12"
        assert sensor.native_value == "1.0.12"
        pico_coordinator.data.device_info.firmware_version = "1.0.11"
        assert sensor.native_value == "1.0.11"

    def test_native_value_empty_version(self, sensor, pico_coordinator):
        # The device reports no version (empty fw_ver).
        pico_coordinator.data.device_info.firmware_version = ""
        assert sensor.native_value is None

    def test_native_value_no_data(self, sensor, pico_coordinator):
        pico_coordinator.data = None
        assert sensor.native_value is None
        assert sensor.extra_state_attributes == {}

    def test_native_value_no_device_info(self, sensor, pico_coordinator):
        pico_coordinator.data.device_info = None
        assert sensor.native_value is None
        assert sensor.extra_state_attributes == {}

    def test_note_attribute(self, sensor, pico_coordinator):
        pico_coordinator.data.device_info.firmware_note = "RC08"
        assert sensor.extra_state_attributes == {"note": "RC08"}

    def test_note_attribute_omitted_when_empty(self, sensor, pico_coordinator):
        pico_coordinator.data.device_info.firmware_note = ""
        assert sensor.extra_state_attributes == {}



class TestPicoMemoryFreeSensor:
    @pytest.fixture
    def sensor(self, pico_coordinator):
        pico_coordinator.data.system = MagicMock(memory_free=96996)
        return PicoMemoryFreeSensor(pico_coordinator, 0)

    def test_unique_id(self, sensor, pico_coordinator):
        assert sensor.unique_id == f"{DOMAIN}_memory_free_{pico_coordinator.family_name}"

    def test_is_diagnostic_and_disabled_by_default(self, sensor):
        assert sensor.entity_category == EntityCategory.DIAGNOSTIC
        assert sensor.entity_registry_enabled_default is False

    def test_native_value(self, sensor):
        assert sensor.native_value == 96996

    def test_native_value_missing_key(self, sensor, pico_coordinator):
        # The library defaults a missing memfree to 0.
        pico_coordinator.data.system.memory_free = 0
        assert sensor.native_value is None

    def test_native_value_no_data(self, sensor, pico_coordinator):
        pico_coordinator.data = None
        assert sensor.native_value is None


class TestPicoFanDriveSensor:
    @pytest.fixture
    def sensor(self, pico_coordinator):
        pico_coordinator.data.operating.speed_row = 33
        return PicoFanDriveSensor(pico_coordinator, 0)

    def test_unique_id(self, sensor, pico_coordinator):
        assert sensor.unique_id == f"{DOMAIN}_fan_drive_{pico_coordinator.family_name}"

    def test_is_diagnostic_and_disabled_by_default(self, sensor):
        assert sensor.entity_category == EntityCategory.DIAGNOSTIC
        assert sensor.entity_registry_enabled_default is False

    def test_is_a_raw_value_without_unit(self, sensor):
        assert sensor.native_unit_of_measurement is None
        assert sensor.device_class is None

    def test_native_value(self, sensor):
        assert sensor.native_value == 33

    def test_native_value_follows_the_airflow_direction(self, sensor, pico_coordinator):
        pico_coordinator.data.operating.speed_row = 70
        assert sensor.native_value == 70

    def test_native_value_no_data(self, sensor, pico_coordinator):
        pico_coordinator.data = None
        assert sensor.native_value is None


class TestPicoLastBootSensor:
    NOW = datetime(2026, 12, 9, 22, 20, 0, tzinfo=timezone.utc)

    @pytest.fixture
    def sensor(self, pico_coordinator, monkeypatch):
        monkeypatch.setattr(sensor_module.dt_util, "utcnow", lambda: self.NOW)
        # Real value: about 38.4 days of uptime
        pico_coordinator.data.system = MagicMock(uptime=3_318_984_505)
        return PicoLastBootSensor(pico_coordinator, 0)

    def test_unique_id(self, sensor, pico_coordinator):
        assert sensor.unique_id == f"{DOMAIN}_last_boot_{pico_coordinator.family_name}"

    def test_is_diagnostic_and_disabled_by_default(self, sensor):
        assert sensor.entity_category == EntityCategory.DIAGNOSTIC
        assert sensor.entity_registry_enabled_default is False

    def test_native_value_reads_milliseconds(self, sensor):
        assert sensor.native_value == (self.NOW - timedelta(milliseconds=3_318_984_505)).replace(microsecond=0)

    def test_native_value_stable_across_poll_jitter(self, sensor, pico_coordinator, monkeypatch):
        first = sensor.native_value
        # 5 s later the counter grew by 6 s: the computed boot moves by 1 s.
        monkeypatch.setattr(sensor_module.dt_util, "utcnow", lambda: self.NOW + timedelta(seconds=5))
        pico_coordinator.data.system.uptime = 3_318_984_505 + 6_000
        assert sensor.native_value == first

    def test_native_value_follows_a_reboot(self, sensor, pico_coordinator):
        sensor.native_value
        pico_coordinator.data.system.uptime = 30_000
        assert sensor.native_value == self.NOW - timedelta(seconds=30)

    def test_native_value_missing_key(self, sensor, pico_coordinator):
        # The library defaults a missing up_time to 0.
        pico_coordinator.data.system.uptime = 0
        assert sensor.native_value is None

    def test_native_value_no_data(self, sensor, pico_coordinator):
        pico_coordinator.data = None
        assert sensor.native_value is None

# ─── Polaris sensors ─────────────────────────────────────────────────────────

class TestPicoSupplySensors:
    """Supply air values (par_ext): no fallback to the live readings."""

    CASES = [
        (PicoSupplyTemperatureSensor, "supply_temperature", 16.0),
        (PicoSupplyHumiditySensor, "supply_humidity", 56.7),
        (PicoSupplyCO2Sensor, "supply_co2", 420),
    ]

    @pytest.mark.parametrize("cls,attr,value", CASES)
    def test_unique_id(self, pico_coordinator, cls, attr, value):
        sensor = cls(pico_coordinator, 0)
        assert sensor.unique_id == f"{DOMAIN}_{attr}_{pico_coordinator.family_name}"

    @pytest.mark.parametrize("cls,attr,value", CASES)
    def test_native_value(self, pico_coordinator, cls, attr, value):
        assert cls(pico_coordinator, 0).native_value == value

    @pytest.mark.parametrize("cls,attr,value", CASES)
    def test_native_value_not_available(self, pico_coordinator, cls, attr, value):
        pico_coordinator.data.sensors.temperature_celsius = 22.5
        setattr(pico_coordinator.data.parameters, attr, None)
        assert cls(pico_coordinator, 0).native_value is None

    @pytest.mark.parametrize("cls,attr,value", CASES)
    def test_native_value_no_parameters(self, pico_coordinator, cls, attr, value):
        pico_coordinator.data.parameters = None
        assert cls(pico_coordinator, 0).native_value is None

    @pytest.mark.parametrize("cls,attr,value", CASES)
    def test_native_value_no_data(self, pico_coordinator, cls, attr, value):
        pico_coordinator.data = None
        assert cls(pico_coordinator, 0).native_value is None


class TestPicoAirflowPhaseSensor:
    @pytest.fixture
    def sensor(self, pico_coordinator):
        return PicoAirflowPhaseSensor(pico_coordinator, 0)

    def test_unique_id(self, sensor, pico_coordinator):
        assert sensor.unique_id == f"{DOMAIN}_airflow_phase_{pico_coordinator.family_name}"

    @pytest.mark.parametrize("extracting,expected", [(True, "extraction"), (False, "supply"), (None, None)])
    def test_native_value(self, sensor, pico_coordinator, extracting, expected):
        pico_coordinator.data.operating.is_extracting = extracting
        assert sensor.native_value == expected
        assert expected is None or expected in sensor.options

    def test_native_value_no_data(self, sensor, pico_coordinator):
        pico_coordinator.data = None
        assert sensor.native_value is None


class TestPolarisZoneTemperatureSensor:
    @pytest.fixture
    def sensor(self, polaris_coordinator):
        return PolarisZoneTemperatureSensor(polaris_coordinator, 1)

    def test_unique_id(self, sensor, polaris_coordinator):
        assert sensor.unique_id == f"polaris_{polaris_coordinator.serial}_zone_1_temp"

    def test_name_from_zone(self, sensor, polaris_coordinator):
        assert "Temperature" in sensor.name

    def test_native_value(self, sensor, polaris_coordinator):
        zone = polaris_coordinator.data.zones[0]
        zone.current_temp = 20.5
        assert sensor.native_value == 20.5

    def test_native_value_no_data(self, sensor, polaris_coordinator):
        polaris_coordinator.data = None
        assert sensor.native_value is None

    def test_available_false_when_zone_missing(self, sensor, polaris_coordinator):
        polaris_coordinator.data.zones = []
        assert sensor.available is False

    def test_device_info_has_identifiers(self, sensor, polaris_coordinator):
        info = sensor.device_info
        assert (DOMAIN, f"polaris_{polaris_coordinator.serial}") in info["identifiers"]


class TestPolarisZoneHumiditySensor:
    @pytest.fixture
    def sensor(self, polaris_coordinator):
        return PolarisZoneHumiditySensor(polaris_coordinator, 1)

    def test_unique_id(self, sensor, polaris_coordinator):
        assert sensor.unique_id == f"polaris_{polaris_coordinator.serial}_zone_1_humidity"

    def test_native_value(self, sensor, polaris_coordinator):
        zone = polaris_coordinator.data.zones[0]
        zone.humidity = 48.0
        assert sensor.native_value == 48.0

    def test_native_value_missing_zone(self, sensor, polaris_coordinator):
        polaris_coordinator.data.zones = []
        assert sensor.native_value is None


class TestPolarisZoneDamperSensor:
    @pytest.fixture
    def sensor(self, polaris_coordinator):
        return PolarisZoneDamperSensor(polaris_coordinator, 1)

    @pytest.mark.parametrize("level,percentage,icon", [
        (0, 0, "mdi:valve-closed"),
        (1, 33, "mdi:valve"),
        (2, 67, "mdi:valve"),
        (3, 100, "mdi:valve-open"),
        (0x10, 0, "mdi:valve-closed"),
        (0x11, 33, "mdi:valve"),
        (0x12, 67, "mdi:valve"),
        (0x13, 100, "mdi:valve-open"),
        (0x21, 33, "mdi:valve"),
        (-1, None, "mdi:help-circle-outline"),
        (None, None, "mdi:help-circle-outline"),
        (4, None, "mdi:help-circle-outline"),
        (7, None, "mdi:help-circle-outline"),
    ])
    def test_reported_position(self, sensor, polaris_coordinator, level, percentage, icon):
        polaris_coordinator.data.zones[0].serranda = level
        polaris_coordinator.data.zones[0].serranda_set = 3
        assert sensor.native_value == percentage
        assert sensor.icon == icon

    def test_metadata(self, sensor, polaris_coordinator):
        assert sensor.unique_id == f"polaris_{polaris_coordinator.serial}_zone_1_damper"
        assert sensor.name == "Living Room Damper"
        assert sensor.native_unit_of_measurement == "%"
        assert sensor.state_class == "measurement"
        assert sensor.suggested_display_precision == 0
        assert sensor.device_class is None
        assert sensor.should_poll is False
        assert sensor.available is True
        assert (DOMAIN, f"polaris_{polaris_coordinator.serial}") in sensor.device_info["identifiers"]

    def test_delayed_details_and_updates(self, sensor, polaris_coordinator):
        polaris_coordinator.data.zones[0].serranda = -1
        assert sensor.native_value is None
        polaris_coordinator.zone_details[1] = {"shu": 1, "shu_set": 3}
        sensor._handle_coordinator_update()
        assert sensor.native_value == 33
        sensor.async_write_ha_state.assert_called_once()
        polaris_coordinator.zone_details[1]["shu"] = 2
        assert sensor.native_value == 67

    @pytest.mark.parametrize("detail,expected", [
        ({"shu": -1, "EV": 2, "EV_set": 3}, 67),
        ({"shu": 1, "EV": 2, "EV_set": 3}, 33),
        ({"shu": -1, "EV": 2}, None),
        ({"shu": -1, "EV": 2, "EV_set": -1}, None),
        ({"shu": -1, "EV_set": 3}, None),
        ({"shu": -1, "EV": -1, "EV_set": 3}, None),
    ])
    def test_minidiscovery_fallback(self, sensor, polaris_coordinator, detail, expected):
        polaris_coordinator.zone_details[1] = detail
        assert sensor.native_value == expected

    @pytest.mark.parametrize("no_data", [False, True])
    def test_missing_zone(self, sensor, polaris_coordinator, no_data):
        polaris_coordinator.zone_details[1] = {"shu": 3}
        if no_data:
            polaris_coordinator.data = None
        else:
            polaris_coordinator.data.zones = []
        assert sensor.available is False
        assert sensor.native_value is None
        assert sensor.icon == "mdi:help-circle-outline"
        assert sensor.name == "Zone 1 Damper"
        assert sensor.device_info["model"] == "Polaris 5X"

    def test_failed_poll(self, sensor, polaris_coordinator):
        polaris_coordinator.last_update_success = False
        assert sensor.available is False

    def test_independent_zones(self, sensor, polaris_coordinator):
        polaris_coordinator.data.zones[0].serranda = 1
        polaris_coordinator.data.zones[1].serranda = 3
        other = PolarisZoneDamperSensor(polaris_coordinator, 2)
        assert sensor.native_value == 33
        assert other.native_value == 100
        assert sensor.unique_id != other.unique_id


async def test_setup_creates_damper_for_each_zone(
    mock_hass, polaris_config_entry, polaris_coordinator,
):
    mock_hass.data[DOMAIN] = {
        polaris_config_entry.entry_id: {"coordinator": polaris_coordinator},
    }
    add_entities = MagicMock()
    await async_setup_entry(mock_hass, polaris_config_entry, add_entities)
    entities = add_entities.call_args.args[0]
    dampers = [entity for entity in entities if isinstance(entity, PolarisZoneDamperSensor)]
    assert len(entities) == 13
    assert [sensor._zone_id for sensor in dampers] == [1, 2]


class TestPolarisOperatingModeSensor:
    @pytest.fixture
    def sensor(self, polaris_coordinator):
        return PolarisOperatingModeSensor(polaris_coordinator)

    def test_unique_id(self, sensor, polaris_coordinator):
        assert sensor.unique_id == f"polaris_{polaris_coordinator.serial}_operating_mode"

    def test_native_value_heating(self, sensor, polaris_coordinator):
        polaris_coordinator.data.device.operating_mode = 0
        assert sensor.native_value == "heating"

    def test_native_value_cooling(self, sensor, polaris_coordinator):
        polaris_coordinator.data.device.operating_mode = 1
        assert sensor.native_value == "cooling"

    def test_native_value_dehumidification(self, sensor, polaris_coordinator):
        polaris_coordinator.data.device.operating_mode = 2
        assert sensor.native_value == "dehumidification"

    def test_native_value_ventilation(self, sensor, polaris_coordinator):
        polaris_coordinator.data.device.operating_mode = 3
        assert sensor.native_value == "ventilation"

    def test_native_value_unknown(self, sensor, polaris_coordinator):
        polaris_coordinator.data.device.operating_mode = 99
        assert sensor.native_value == "unknown"

    def test_native_value_no_data(self, sensor, polaris_coordinator):
        polaris_coordinator.data = None
        assert sensor.native_value is None

    def test_extra_state_attributes(self, sensor, polaris_coordinator):
        attrs = sensor.extra_state_attributes
        assert "operating_mode_id" in attrs
        assert "is_cooling" in attrs
        assert "firmware" in attrs
        assert "serial" in attrs

    def test_device_info_sw_version(self, sensor, polaris_coordinator):
        info = sensor.device_info
        assert info["sw_version"] == polaris_coordinator.data.device.fw_ver
