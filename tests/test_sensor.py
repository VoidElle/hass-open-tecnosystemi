"""Tests for sensor entities (Pico + Polaris)."""
from __future__ import annotations

from unittest.mock import MagicMock, PropertyMock

import pytest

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
    PicoFirmwareSensor,
    PolarisZoneTemperatureSensor,
    PolarisZoneHumiditySensor,
    PolarisOperatingModeSensor,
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
