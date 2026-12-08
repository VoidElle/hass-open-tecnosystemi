"""Tests for climate entities (PolarisMainClimate, PolarisZoneClimate)."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, PropertyMock

import pytest
from homeassistant.components.climate import ClimateEntityFeature, HVACMode, HVACAction

from custom_components.open_pico.climate import PolarisMainClimate, PolarisZoneClimate
from custom_components.open_pico.const import DOMAIN
from tests.conftest import make_polaris_device, make_polaris_zone


@pytest.fixture
def main_climate(polaris_coordinator):
    return PolarisMainClimate(polaris_coordinator)


@pytest.fixture
def zone_climate(polaris_coordinator):
    return PolarisZoneClimate(polaris_coordinator, 1)


# ─── PolarisMainClimate ───────────────────────────────────────────────────────

class TestPolarisMainClimateAttributes:
    def test_supported_features(self, main_climate):
        assert main_climate.supported_features == (
            ClimateEntityFeature.TARGET_TEMPERATURE
            | ClimateEntityFeature.TURN_ON
            | ClimateEntityFeature.TURN_OFF
        )

    def test_temperature_controls(self, main_climate):
        assert main_climate.target_temperature_step == 1.0
        assert main_climate.min_temp == 18.0
        assert main_climate.max_temp == 30.0

    def test_unique_id(self, main_climate, polaris_coordinator):
        assert main_climate.unique_id == f"polaris_{polaris_coordinator.serial}_main"

    def test_hvac_modes(self, main_climate):
        modes = main_climate.hvac_modes
        assert HVACMode.OFF in modes
        assert HVACMode.HEAT in modes
        assert HVACMode.COOL in modes
        assert HVACMode.DRY in modes
        assert HVACMode.FAN_ONLY in modes

    def test_device_info_has_identifiers(self, main_climate, polaris_coordinator):
        info = main_climate.device_info
        assert (DOMAIN, f"polaris_{polaris_coordinator.serial}") in info["identifiers"]


class TestPolarisMainClimateHvacMode:
    def test_hvac_mode_off_when_device_off(self, main_climate, polaris_coordinator):
        polaris_coordinator.data.device.is_off = True
        assert main_climate.hvac_mode == HVACMode.OFF

    def test_hvac_mode_no_data(self, main_climate, polaris_coordinator):
        polaris_coordinator.data = None
        assert main_climate.hvac_mode == HVACMode.OFF

    def test_hvac_mode_heat(self, main_climate, polaris_coordinator):
        polaris_coordinator.data.device.is_off = False
        polaris_coordinator.data.device.is_cooling = False
        polaris_coordinator.data.device.operating_mode = 0
        assert main_climate.hvac_mode == HVACMode.HEAT

    def test_hvac_mode_cool(self, main_climate, polaris_coordinator):
        polaris_coordinator.data.device.is_off = False
        polaris_coordinator.data.device.is_cooling = True
        polaris_coordinator.data.device.operating_mode = 1
        assert main_climate.hvac_mode == HVACMode.COOL

    def test_hvac_mode_dry(self, main_climate, polaris_coordinator):
        polaris_coordinator.data.device.is_off = False
        polaris_coordinator.data.device.is_cooling = True
        polaris_coordinator.data.device.operating_mode = 2
        assert main_climate.hvac_mode == HVACMode.DRY

    def test_hvac_mode_fan_only(self, main_climate, polaris_coordinator):
        polaris_coordinator.data.device.is_off = False
        polaris_coordinator.data.device.is_cooling = True
        polaris_coordinator.data.device.operating_mode = 3
        assert main_climate.hvac_mode == HVACMode.FAN_ONLY


class TestPolarisMainClimateHvacAction:
    def test_hvac_action_off(self, main_climate, polaris_coordinator):
        polaris_coordinator.data.device.is_off = True
        assert main_climate.hvac_action == HVACAction.OFF

    def test_hvac_action_heating(self, main_climate, polaris_coordinator):
        polaris_coordinator.data.device.is_off = False
        polaris_coordinator.data.device.is_cooling = False
        polaris_coordinator.data.device.operating_mode = 0
        assert main_climate.hvac_action == HVACAction.HEATING

    def test_hvac_action_cooling(self, main_climate, polaris_coordinator):
        polaris_coordinator.data.device.is_off = False
        polaris_coordinator.data.device.is_cooling = True
        polaris_coordinator.data.device.operating_mode = 1
        assert main_climate.hvac_action == HVACAction.COOLING

    def test_hvac_action_drying(self, main_climate, polaris_coordinator):
        polaris_coordinator.data.device.is_off = False
        polaris_coordinator.data.device.is_cooling = True
        polaris_coordinator.data.device.operating_mode = 2
        assert main_climate.hvac_action == HVACAction.DRYING

    def test_hvac_action_fan(self, main_climate, polaris_coordinator):
        polaris_coordinator.data.device.is_off = False
        polaris_coordinator.data.device.is_cooling = True
        polaris_coordinator.data.device.operating_mode = 3
        assert main_climate.hvac_action == HVACAction.FAN


class TestPolarisMainClimateTargetTemp:
    @pytest.mark.parametrize("temperature", [10.0, 23.0, 23.5, 35.0])
    def test_target_temperature(self, main_climate, polaris_coordinator, temperature):
        polaris_coordinator.data.device.t_can = temperature
        assert main_climate.native_target_temperature == temperature

    def test_target_temperature_none(self, main_climate, polaris_coordinator):
        polaris_coordinator.data.device.t_can = None
        assert main_climate.native_target_temperature is None

    def test_target_temperature_no_data(self, main_climate, polaris_coordinator):
        polaris_coordinator.data = None
        assert main_climate.native_target_temperature is None

    def test_target_temperature_no_device(self, main_climate, polaris_coordinator):
        polaris_coordinator.data.device = None
        assert main_climate.native_target_temperature is None

    def test_no_current_temperature(self, main_climate):
        assert main_climate.current_temperature is None


class TestPolarisMainClimateControl:
    @pytest.mark.parametrize("requested,expected", [
        (18.0, 18.0), (23.0, 23.0), (30.0, 30.0),
        (22.5, 23.0), (23.5, 24.0), (24.5, 25.0),
        (22.4, 22.0), (22.6, 23.0),
    ])
    async def test_set_temperature(self, main_climate, polaris_coordinator, requested, expected):
        polaris_coordinator.async_set_temperature = AsyncMock()
        await main_climate.async_set_temperature(temperature=requested)
        polaris_coordinator.async_set_temperature.assert_awaited_once_with(expected)

    @pytest.mark.parametrize("step,expected", [(-1, 23.0), (1, 25.0)])
    async def test_step_from_fractional_target(self, main_climate, polaris_coordinator, step, expected):
        polaris_coordinator.data.device.t_can = 23.5
        polaris_coordinator.async_set_temperature = AsyncMock()

        await main_climate.async_set_temperature(
            temperature=main_climate.native_target_temperature + step,
        )

        polaris_coordinator.async_set_temperature.assert_awaited_once_with(expected)
        assert main_climate.native_target_temperature == 23.5

    @pytest.mark.parametrize("kwargs", [{}, {"temperature": None}])
    async def test_set_temperature_without_value(self, main_climate, polaris_coordinator, kwargs):
        polaris_coordinator.async_set_temperature = AsyncMock()
        await main_climate.async_set_temperature(**kwargs)
        polaris_coordinator.async_set_temperature.assert_not_awaited()

    @pytest.mark.parametrize("is_off", [False, True])
    async def test_temperature_only_command(self, main_climate, polaris_coordinator, is_off, monkeypatch):
        import custom_components.open_pico.polaris_coordinator as mod

        monkeypatch.setattr(mod.asyncio, "sleep", AsyncMock())
        device = polaris_coordinator.data.device
        device.is_off = is_off
        device.is_cooling = True
        device.operating_mode = 2
        old_target = device.t_can
        old_zone_targets = [z.set_temp for z in polaris_coordinator.data.zones]

        await main_climate.async_set_temperature(temperature=23.5)

        client = polaris_coordinator.client
        client.update_cu.assert_awaited_once_with(t_can=24.0)
        client.turn_on.assert_not_awaited()
        client.turn_off.assert_not_awaited()
        client.set_zone_temp.assert_not_awaited()
        client.update_zone.assert_not_awaited()
        assert device.is_off == is_off
        assert device.is_cooling is True
        assert device.operating_mode == 2
        assert device.t_can == old_target
        assert [z.set_temp for z in polaris_coordinator.data.zones] == old_zone_targets
        polaris_coordinator.async_request_refresh.assert_awaited_once()

    async def test_set_hvac_mode_off(self, main_climate, polaris_coordinator):
        polaris_coordinator.async_turn_off = AsyncMock()
        await main_climate.async_set_hvac_mode(HVACMode.OFF)
        polaris_coordinator.async_turn_off.assert_called_once()

    async def test_set_hvac_mode_heat(self, main_climate, polaris_coordinator):
        polaris_coordinator.client.update_cu = AsyncMock()
        polaris_coordinator.async_request_refresh = AsyncMock()
        await main_climate.async_set_hvac_mode(HVACMode.HEAT)
        polaris_coordinator.client.update_cu.assert_called_once_with(
            is_off=False, is_cooling=False, operating_mode=0
        )

    async def test_set_hvac_mode_cool(self, main_climate, polaris_coordinator):
        polaris_coordinator.client.update_cu = AsyncMock()
        polaris_coordinator.async_request_refresh = AsyncMock()
        await main_climate.async_set_hvac_mode(HVACMode.COOL)
        polaris_coordinator.client.update_cu.assert_called_once_with(
            is_off=False, is_cooling=True, operating_mode=1
        )

    async def test_set_hvac_mode_dry(self, main_climate, polaris_coordinator):
        polaris_coordinator.client.update_cu = AsyncMock()
        polaris_coordinator.async_request_refresh = AsyncMock()
        await main_climate.async_set_hvac_mode(HVACMode.DRY)
        polaris_coordinator.client.update_cu.assert_called_once_with(
            is_off=False, is_cooling=True, operating_mode=2
        )

    async def test_set_hvac_mode_fan_only(self, main_climate, polaris_coordinator):
        polaris_coordinator.client.update_cu = AsyncMock()
        polaris_coordinator.async_request_refresh = AsyncMock()
        await main_climate.async_set_hvac_mode(HVACMode.FAN_ONLY)
        polaris_coordinator.client.update_cu.assert_called_once_with(
            is_off=False, is_cooling=True, operating_mode=3
        )

    async def test_turn_on(self, main_climate, polaris_coordinator):
        polaris_coordinator.async_turn_on = AsyncMock()
        await main_climate.async_turn_on()
        polaris_coordinator.async_turn_on.assert_called_once()

    async def test_turn_off(self, main_climate, polaris_coordinator):
        polaris_coordinator.async_turn_off = AsyncMock()
        await main_climate.async_turn_off()
        polaris_coordinator.async_turn_off.assert_called_once()


# ─── PolarisZoneClimate ───────────────────────────────────────────────────────

class TestPolarisZoneClimateAttributes:
    def test_unique_id(self, zone_climate, polaris_coordinator):
        assert zone_climate.unique_id == f"polaris_{polaris_coordinator.serial}_zone_1"

    def test_name_from_zone(self, zone_climate, polaris_coordinator):
        assert zone_climate.name == "Living Room"

    def test_name_fallback_when_no_data(self, zone_climate, polaris_coordinator):
        polaris_coordinator.data = None
        assert zone_climate.name == "Zone 1"

    def test_hvac_modes(self, zone_climate):
        assert HVACMode.OFF in zone_climate.hvac_modes
        assert HVACMode.AUTO in zone_climate.hvac_modes

    def test_target_temperature_step(self, zone_climate):
        assert zone_climate.target_temperature_step == 0.5

    def test_min_max_temp(self, zone_climate):
        assert zone_climate.min_temp == 10.0
        assert zone_climate.max_temp == 35.0


class TestPolarisZoneClimateState:
    def test_hvac_mode_off_when_zone_off(self, zone_climate, polaris_coordinator):
        polaris_coordinator.data.zones[0].is_off = True
        assert zone_climate.hvac_mode == HVACMode.OFF

    def test_hvac_mode_off_when_machine_off(self, zone_climate, polaris_coordinator):
        polaris_coordinator.data.zones[0].is_off = False
        polaris_coordinator.data.device.is_off = True
        assert zone_climate.hvac_mode == HVACMode.OFF

    def test_hvac_mode_auto_when_zone_on(self, zone_climate, polaris_coordinator):
        polaris_coordinator.data.zones[0].is_off = False
        polaris_coordinator.data.device.is_off = False
        assert zone_climate.hvac_mode == HVACMode.AUTO

    def test_hvac_action_off(self, zone_climate, polaris_coordinator):
        polaris_coordinator.data.zones[0].is_off = True
        assert zone_climate.hvac_action == HVACAction.OFF

    def test_hvac_action_heating(self, zone_climate, polaris_coordinator):
        """Zone inherits action from CU mode (default: heat)."""
        polaris_coordinator.data.zones[0].is_off = False
        polaris_coordinator.data.device.is_off = False
        polaris_coordinator.data.device.is_cooling = False
        polaris_coordinator.data.device.operating_mode = 0
        assert zone_climate.hvac_action == HVACAction.HEATING

    def test_hvac_action_cooling(self, zone_climate, polaris_coordinator):
        polaris_coordinator.data.zones[0].is_off = False
        polaris_coordinator.data.device.is_off = False
        polaris_coordinator.data.device.is_cooling = True
        polaris_coordinator.data.device.operating_mode = 1
        assert zone_climate.hvac_action == HVACAction.COOLING

    def test_hvac_action_drying(self, zone_climate, polaris_coordinator):
        polaris_coordinator.data.zones[0].is_off = False
        polaris_coordinator.data.device.is_off = False
        polaris_coordinator.data.device.is_cooling = True
        polaris_coordinator.data.device.operating_mode = 2
        assert zone_climate.hvac_action == HVACAction.DRYING

    def test_hvac_action_fan(self, zone_climate, polaris_coordinator):
        polaris_coordinator.data.zones[0].is_off = False
        polaris_coordinator.data.device.is_off = False
        polaris_coordinator.data.device.is_cooling = True
        polaris_coordinator.data.device.operating_mode = 3
        assert zone_climate.hvac_action == HVACAction.FAN

    def test_current_temperature(self, zone_climate, polaris_coordinator):
        polaris_coordinator.data.zones[0].current_temp = 21.0
        assert zone_climate.native_current_temperature == 21.0

    def test_target_temperature(self, zone_climate, polaris_coordinator):
        polaris_coordinator.data.zones[0].set_temp = 22.0
        assert zone_climate.native_target_temperature == 22.0

    def test_current_humidity(self, zone_climate, polaris_coordinator):
        polaris_coordinator.data.zones[0].humidity = 55.0
        assert zone_climate.current_humidity == 55.0

    def test_available_false_when_zone_missing(self, zone_climate, polaris_coordinator):
        polaris_coordinator.data.zones = []
        assert zone_climate.available is False


class TestPolarisZoneClimateControl:
    async def test_set_hvac_mode_off(self, zone_climate, polaris_coordinator):
        polaris_coordinator.async_turn_zone_off = AsyncMock()
        await zone_climate.async_set_hvac_mode(HVACMode.OFF)
        polaris_coordinator.async_turn_zone_off.assert_called_once_with(1)

    async def test_set_hvac_mode_auto(self, zone_climate, polaris_coordinator):
        polaris_coordinator.async_turn_zone_on = AsyncMock()
        await zone_climate.async_set_hvac_mode(HVACMode.AUTO)
        polaris_coordinator.async_turn_zone_on.assert_called_once_with(1)

    @pytest.mark.parametrize("temperature", [10.0, 10.5, 22.5, 30.5, 34.5, 35.0])
    async def test_set_temperature(self, zone_climate, polaris_coordinator, temperature):
        polaris_coordinator.async_set_zone_temp = AsyncMock()
        await zone_climate.async_set_temperature(temperature=temperature)
        polaris_coordinator.async_set_zone_temp.assert_awaited_once_with(1, temperature)

    async def test_set_temperature_no_temp_arg(self, zone_climate, polaris_coordinator):
        polaris_coordinator.async_set_zone_temp = AsyncMock()
        await zone_climate.async_set_temperature()
        polaris_coordinator.async_set_zone_temp.assert_not_called()

    async def test_turn_on(self, zone_climate, polaris_coordinator):
        polaris_coordinator.async_turn_zone_on = AsyncMock()
        await zone_climate.async_turn_on()
        polaris_coordinator.async_turn_zone_on.assert_called_once_with(1)

    async def test_turn_off(self, zone_climate, polaris_coordinator):
        polaris_coordinator.async_turn_zone_off = AsyncMock()
        await zone_climate.async_turn_off()
        polaris_coordinator.async_turn_zone_off.assert_called_once_with(1)


# ─── Dynamic SWING_MODE (issue #23 / PR #24) ─────────────────────────────────

@pytest.fixture
def swing_zone(zone_climate):
    zone_climate.async_write_ha_state = MagicMock()
    return zone_climate


class TestPolarisZoneClimateSwing:
    def test_no_swing_without_details(self, swing_zone):
        swing_zone._handle_coordinator_update()
        assert not swing_zone.supported_features & ClimateEntityFeature.SWING_MODE
        assert swing_zone.swing_mode is None

    def test_swing_enabled_when_details_arrive(self, swing_zone, polaris_coordinator):
        swing_zone._handle_coordinator_update()
        assert not swing_zone.supported_features & ClimateEntityFeature.SWING_MODE

        polaris_coordinator._zone_details[1] = {"shu": -1, "shu_set": -1, "EV": 2, "EV_set": 2}
        swing_zone._handle_coordinator_update()

        assert swing_zone.supported_features & ClimateEntityFeature.SWING_MODE
        assert swing_zone.swing_modes == ["Auto", "A1", "A2", "A3"]
        swing_zone.async_write_ha_state.assert_called()

    def test_swing_disabled_when_details_lose_damper(self, swing_zone, polaris_coordinator):
        polaris_coordinator._zone_details[1] = {"shu": 1, "shu_set": 1}
        swing_zone._handle_coordinator_update()
        polaris_coordinator._zone_details[1] = {"shu": -1, "shu_set": -1, "EV_set": -1}
        swing_zone._handle_coordinator_update()
        assert not swing_zone.supported_features & ClimateEntityFeature.SWING_MODE
        assert swing_zone.swing_modes is None

    def test_no_swing_when_no_damper_fields(self, swing_zone, polaris_coordinator):
        polaris_coordinator._zone_details[1] = {"shu": -1, "shu_set": -1, "EV": -1, "EV_set": -1}
        swing_zone._handle_coordinator_update()
        assert not swing_zone.supported_features & ClimateEntityFeature.SWING_MODE

    def test_swing_mode_reads_shu_set(self, swing_zone, polaris_coordinator):
        polaris_coordinator._zone_details[1] = {"shu": 3, "shu_set": 3, "EV_set": 0}
        swing_zone._handle_coordinator_update()
        assert swing_zone.swing_mode == "A3"

    def test_swing_mode_falls_back_to_ev_set(self, swing_zone, polaris_coordinator):
        polaris_coordinator._zone_details[1] = {"shu": -1, "shu_set": -1, "EV": 1, "EV_set": 1}
        swing_zone._handle_coordinator_update()
        assert swing_zone.swing_mode == "A1"

    async def test_set_swing_mode_calls_coordinator(self, swing_zone, polaris_coordinator):
        polaris_coordinator.async_set_zone_serranda = AsyncMock()
        await swing_zone.async_set_swing_mode("A2")
        polaris_coordinator.async_set_zone_serranda.assert_awaited_once_with(1, 2)

    async def test_set_swing_mode_unknown_label_ignored(self, swing_zone, polaris_coordinator):
        polaris_coordinator.async_set_zone_serranda = AsyncMock()
        await swing_zone.async_set_swing_mode("A9")
        polaris_coordinator.async_set_zone_serranda.assert_not_called()
