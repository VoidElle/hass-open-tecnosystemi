"""Tests for local Polaris diagnostic entities."""
from unittest.mock import MagicMock

import pytest

from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
from homeassistant.const import EntityCategory, UnitOfTime

from custom_components.open_pico import binary_sensor, sensor
from custom_components.open_pico.const import DOMAIN


@pytest.mark.parametrize(
    "key,field,raw,expected,enabled",
    [
        ("wifi_signal_strength", "w_rssi", -57, -57, True),
        ("wifi_connection_duration", "ONLINE", "206", 206, True),
        ("wifi_connection_duration", "ONLINE", "0", 0, True),
        ("ip_address", "ip", "192.0.2.1", "192.0.2.1", True),
        ("ip_address", "ip", "192.168.213.033", "192.168.213.33", True),
        ("ip_address", "ip", "010.000.008.255", "10.0.8.255", True),
        ("ip_address", "ip", "192.168.213.256", None, True),
        ("ip_address", "ip", "192.168.213.0033", None, True),
        ("ip_address", "ip", "192.168.213.+33", None, True),
        ("ip_address", "ip", "192.168.213. 33", None, True),
        ("ip_address", "ip", "192.168.213", None, True),
        ("ip_address", "ip", "192.168..033", None, True),
        ("ip_address", "ip", "192.168.213.٣٣", None, True),
        ("ip_address", "ip", 3232281889, None, True),
        ("mqtt_tx", "MQTTtx", "32", 32, False),
        ("mqtt_rx", "MQTTrx", "14", 14, False),
        ("mqtt_tx", "MQTTtx", 32, 32, False),
        ("mqtt_rx", "MQTTrx", "0", 0, False),
        ("last_reset_reason", "reset", "INDEPENDENT WATCHDOG RESET",
         "INDEPENDENT WATCHDOG RESET", False),
        ("mqtt_tx", "MQTTtx", "invalid", None, False),
        ("mqtt_rx", "MQTTrx", -1, None, False),
        ("wifi_signal_strength", "w_rssi", True, None, True),
        ("ip_address", "ip", "invalid", None, True),
    ],
)
def test_diagnostic_sensor(polaris_coordinator, key, field, raw, expected, enabled):
    description = next(d for d in sensor.POLARIS_DIAGNOSTIC_SENSORS if d.key == key)
    entity = sensor.PolarisDiagnosticSensor(polaris_coordinator, description)
    polaris_coordinator.data.diagnostics = {field: raw}
    assert entity.native_value == expected
    if key in ("mqtt_tx", "mqtt_rx") and expected is not None:
        assert type(entity.native_value) is int
    assert entity.entity_registry_enabled_default is enabled
    assert entity.entity_category == EntityCategory.DIAGNOSTIC
    assert entity.unique_id == f"polaris_{polaris_coordinator.serial}_{key}"
    assert (DOMAIN, f"polaris_{polaris_coordinator.serial}") in entity.device_info["identifiers"]
    polaris_coordinator.data.diagnostics = {}
    assert entity.native_value is None
    polaris_coordinator.last_update_success = False
    assert not entity.available


def test_sensor_metadata(polaris_coordinator):
    entities = {
        d.key: sensor.PolarisDiagnosticSensor(polaris_coordinator, d)
        for d in sensor.POLARIS_DIAGNOSTIC_SENSORS
    }
    rssi = entities["wifi_signal_strength"]
    assert rssi.device_class == SensorDeviceClass.SIGNAL_STRENGTH
    assert rssi.native_unit_of_measurement == "dBm"
    assert rssi.state_class == SensorStateClass.MEASUREMENT
    duration = entities["wifi_connection_duration"]
    assert duration.device_class == SensorDeviceClass.DURATION
    assert duration.native_unit_of_measurement == UnitOfTime.MINUTES
    assert duration.icon == "mdi:timer-outline"
    for key in ("mqtt_tx", "mqtt_rx"):
        counter = entities[key]
        assert counter.native_unit_of_measurement == "count"
        assert counter.unit_of_measurement == "count"
        assert counter.suggested_display_precision == 0
        # Treat the raw register as a sampled value, not an accumulating total.
        assert counter.state_class == SensorStateClass.MEASUREMENT
        assert counter.capability_attributes["state_class"] == "measurement"
    polaris_coordinator.data.diagnostics = {"vfw": "5.0.17"}
    assert rssi.device_info["sw_version"] == "5.0.17"


@pytest.mark.parametrize("raw,expected", [(0, False), (1, True), ("0", False), ("1", True), (2, None), (None, None)])
def test_ir_present(polaris_coordinator, raw, expected):
    entity = binary_sensor.PolarisIRPresentBinarySensor(polaris_coordinator)
    polaris_coordinator.data.diagnostics = {"ir_present": raw}
    assert entity.is_on is expected
    assert entity.entity_registry_enabled_default is False
    assert entity.entity_category == EntityCategory.DIAGNOSTIC


@pytest.mark.parametrize("connection", ["local", "cloud"])
async def test_platform_setup(mock_hass, polaris_config_entry, polaris_coordinator, connection):
    polaris_config_entry.data["connection"] = connection
    mock_hass.data[DOMAIN] = {
        polaris_config_entry.entry_id: {"coordinator": polaris_coordinator},
    }
    add = MagicMock()
    await sensor.async_setup_entry(mock_hass, polaris_config_entry, add)
    diagnostics = [e for e in add.call_args.args[0] if isinstance(e, sensor.PolarisDiagnosticSensor)]
    assert len(diagnostics) == (6 if connection == "local" else 0)
    await binary_sensor.async_setup_entry(mock_hass, polaris_config_entry, add)
    ir = [e for e in add.call_args.args[0] if isinstance(e, binary_sensor.PolarisIRPresentBinarySensor)]
    assert len(ir) == (1 if connection == "local" else 0)
