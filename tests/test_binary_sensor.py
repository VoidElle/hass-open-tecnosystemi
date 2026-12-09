"""Tests for binary sensor entities (Pico + Polaris)."""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from custom_components.open_pico.binary_sensor import (
    PicoChronothermostatBinarySensor,
    PicoDeviceErrorBinarySensor,
    PicoMaintenanceBinarySensor,
    PicoTimeSlotActiveBinarySensor,
    PolarisDeviceErrorBinarySensor,
    PolarisZoneErrorBinarySensor,
)
from custom_components.open_pico.const import DOMAIN
from tests.conftest import make_polaris_zone


class TestPicoMaintenanceBinarySensor:
    @pytest.fixture
    def sensor(self, pico_coordinator):
        return PicoMaintenanceBinarySensor(pico_coordinator, 0)

    def test_unique_id(self, sensor, pico_coordinator):
        assert sensor.unique_id == f"{DOMAIN}_filter_maintenance_{pico_coordinator.family_name}"

    def test_name(self, sensor):
        assert sensor._attr_translation_key == "filter_maintenance"

    def test_is_on_when_maintenance_needed(self, sensor, pico_coordinator):
        pico_coordinator.data.device_info.needs_clean_filters_maintenance = True
        assert sensor.is_on is True

    def test_is_off_when_no_maintenance(self, sensor, pico_coordinator):
        pico_coordinator.data.device_info.needs_clean_filters_maintenance = False
        assert sensor.is_on is False

    def test_is_none_when_no_data(self, sensor, pico_coordinator):
        pico_coordinator.data = None
        assert sensor.is_on is None

    def test_is_none_when_no_device_info(self, sensor, pico_coordinator):
        pico_coordinator.data.device_info = None
        assert sensor.is_on is None

    def test_icon_maintenance_needed(self, sensor, pico_coordinator):
        pico_coordinator.data.device_info.needs_clean_filters_maintenance = True
        assert sensor.icon == "mdi:air-filter-remove"

    def test_icon_no_maintenance(self, sensor, pico_coordinator):
        pico_coordinator.data.device_info.needs_clean_filters_maintenance = False
        assert sensor.icon == "mdi:air-filter"


class TestPicoDeviceErrorBinarySensor:
    @pytest.fixture
    def sensor(self, pico_coordinator):
        return PicoDeviceErrorBinarySensor(pico_coordinator, 0)

    def test_unique_id(self, sensor, pico_coordinator):
        assert sensor.unique_id == f"{DOMAIN}_device_error_{pico_coordinator.family_name}"

    def _set_errors(self, pico_coordinator, codes):
        # The library returns the non-zero codes of err[0] (this Pico only).
        pico_coordinator.data.parameters.active_errors = codes
        pico_coordinator.data.parameters.has_errors = bool(codes)

    def test_off_without_errors(self, sensor, pico_coordinator):
        self._set_errors(pico_coordinator, [])
        assert sensor.is_on is False
        assert sensor.extra_state_attributes == {"error_codes": [], "errors": []}

    def test_decodes_known_and_combined_codes(self, sensor, pico_coordinator):
        self._set_errors(pico_coordinator, [1001, 3003, 3004])
        assert sensor.is_on is True
        assert sensor.extra_state_attributes == {
            "error_codes": [1001, 3003, 3004],
            "errors": [
                "Temperature sensor not found",
                "Limit switch not found",
                "Shutter error",
                "Shutter motor error",
            ],
        }

    def test_unknown_code_keeps_its_id(self, sensor, pico_coordinator):
        self._set_errors(pico_coordinator, [10004])
        assert sensor.extra_state_attributes["errors"] == ["ERRPICO10003"]

    def test_is_none_when_no_data(self, sensor, pico_coordinator):
        pico_coordinator.data = None
        assert sensor.is_on is None
        assert sensor.extra_state_attributes == {}


class TestPicoChronothermostatBinarySensor:
    @pytest.fixture
    def sensor(self, pico_coordinator):
        return PicoChronothermostatBinarySensor(pico_coordinator, 0)

    def test_unique_id(self, sensor, pico_coordinator):
        assert sensor.unique_id == f"{DOMAIN}_chronothermostat_{pico_coordinator.family_name}"

    @pytest.mark.parametrize(("chrono_mode", "expected"), [(1, True), (2, False), (0, False)])
    def test_is_on(self, sensor, pico_coordinator, chrono_mode, expected):
        pico_coordinator.data.operating.chrono_mode = chrono_mode
        assert sensor.is_on is expected

    def test_is_none_when_no_data(self, sensor, pico_coordinator):
        pico_coordinator.data = None
        assert sensor.is_on is None


class TestPicoTimeSlotActiveBinarySensor:
    @pytest.fixture
    def sensor(self, pico_coordinator):
        return PicoTimeSlotActiveBinarySensor(pico_coordinator, 0)

    def test_unique_id(self, sensor, pico_coordinator):
        assert sensor.unique_id == f"{DOMAIN}_time_slot_active_{pico_coordinator.family_name}"

    @pytest.mark.parametrize(
        ("chrono_mode", "timer_active", "expected"),
        [(1, 1, True), (1, 0, False), (2, 1, False), (2, 0, False)],
    )
    def test_is_on(self, sensor, pico_coordinator, chrono_mode, timer_active, expected):
        pico_coordinator.data.operating.chrono_mode = chrono_mode
        pico_coordinator.data.operating.timer_active = timer_active
        assert sensor.is_on is expected

    def test_is_none_when_no_data(self, sensor, pico_coordinator):
        pico_coordinator.data = None
        assert sensor.is_on is None


class TestPolarisDeviceErrorBinarySensor:
    @pytest.fixture
    def sensor(self, polaris_coordinator):
        return PolarisDeviceErrorBinarySensor(polaris_coordinator)

    def test_unique_id(self, sensor, polaris_coordinator):
        assert sensor.unique_id == f"polaris_{polaris_coordinator.serial}_device_error"

    def test_is_on_when_error(self, sensor, polaris_coordinator):
        polaris_coordinator.data.device.has_error = True
        assert sensor.is_on is True

    def test_is_off_when_no_error(self, sensor, polaris_coordinator):
        polaris_coordinator.data.device.has_error = False
        assert sensor.is_on is False

    def test_is_none_when_no_data(self, sensor, polaris_coordinator):
        polaris_coordinator.data = None
        assert sensor.is_on is None

    def test_extra_state_attributes_with_errors(self, sensor, polaris_coordinator):
        polaris_coordinator.data.device.active_errors = ["E01", "E02"]
        attrs = sensor.extra_state_attributes
        assert attrs["active_errors"] == ["E01", "E02"]

    def test_extra_state_attributes_no_data(self, sensor, polaris_coordinator):
        polaris_coordinator.data = None
        assert sensor.extra_state_attributes == {}

    def test_device_info(self, sensor, polaris_coordinator):
        info = sensor.device_info
        assert (DOMAIN, f"polaris_{polaris_coordinator.serial}") in info["identifiers"]
        assert info["manufacturer"] == "Tecnosystemi"


class TestPolarisZoneErrorBinarySensor:
    @pytest.fixture
    def sensor(self, polaris_coordinator):
        return PolarisZoneErrorBinarySensor(polaris_coordinator, 1)

    def test_unique_id(self, sensor, polaris_coordinator):
        assert sensor.unique_id == f"polaris_{polaris_coordinator.serial}_zone_1_error"

    def test_name_from_zone(self, sensor, polaris_coordinator):
        name = sensor.name
        assert name is not None
        assert "Error" in name

    def test_name_none_when_zone_missing(self, sensor, polaris_coordinator):
        polaris_coordinator.data.zones = []
        assert sensor.name is None

    def test_is_on_when_zone_error(self, sensor, polaris_coordinator):
        polaris_coordinator.data.zones[0].has_error = True
        assert sensor.is_on is True

    def test_is_off_when_no_zone_error(self, sensor, polaris_coordinator):
        polaris_coordinator.data.zones[0].has_error = False
        assert sensor.is_on is False

    def test_is_none_when_no_data(self, sensor, polaris_coordinator):
        polaris_coordinator.data = None
        assert sensor.is_on is None

    def test_available_false_when_zone_missing(self, sensor, polaris_coordinator):
        polaris_coordinator.data.zones = []
        assert sensor.available is False

    def test_extra_state_attributes(self, sensor, polaris_coordinator):
        polaris_coordinator.data.zones[0].active_errors = ["Z01"]
        attrs = sensor.extra_state_attributes
        assert attrs["active_errors"] == ["Z01"]

    def test_extra_state_attributes_no_zone(self, sensor, polaris_coordinator):
        polaris_coordinator.data.zones = []
        assert sensor.extra_state_attributes == {}
