"""Tests for the Wi-Fi access point entities (Pico, local only)."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.exceptions import HomeAssistantError

from custom_components.open_pico import binary_sensor, switch
from custom_components.open_pico.binary_sensor import PicoSoftApBinarySensor
from custom_components.open_pico.const import DOMAIN
from custom_components.open_pico.switch import PicoSoftApSwitch


@pytest.fixture
def ap_switch(pico_coordinator):
    pico_coordinator.async_set_soft_ap = AsyncMock()
    return PicoSoftApSwitch(pico_coordinator, 0)


@pytest.mark.parametrize("entity_class", [PicoSoftApBinarySensor, PicoSoftApSwitch])
@pytest.mark.parametrize("state", [True, False, None])
def test_state_and_unique_id(pico_coordinator, entity_class, state):
    pico_coordinator.soft_ap = state
    entity = entity_class(pico_coordinator, 0)
    assert entity.is_on is state
    assert entity.unique_id == f"{DOMAIN}_wifi_access_point_{pico_coordinator.family_name}"


async def test_switch_sends_the_command(ap_switch, pico_coordinator):
    await ap_switch.async_turn_off()
    pico_coordinator.async_set_soft_ap.assert_awaited_once_with(False)
    assert ap_switch.is_on is False  # optimistic until the next coordinator update
    await ap_switch.async_turn_on()
    pico_coordinator.async_set_soft_ap.assert_awaited_with(True)


async def test_switch_error_restores_the_state(ap_switch, pico_coordinator):
    pico_coordinator.soft_ap = True
    pico_coordinator.async_set_soft_ap.side_effect = RuntimeError("fail")
    with pytest.raises(HomeAssistantError):
        await ap_switch.async_turn_off()
    assert ap_switch.is_on is True


@pytest.mark.parametrize(("connection", "expected"), [(None, 1), ("local", 1), ("cloud", 0)])
@pytest.mark.parametrize("platform", [binary_sensor, switch])
async def test_created_for_local_devices_only(pico_coordinator, platform, connection, expected):
    entry = MagicMock(entry_id="e1", data={"device_type": "pico"})
    if connection:
        entry.data["connection"] = connection
    hass = MagicMock(data={DOMAIN: {"e1": {"coordinator": pico_coordinator}}})
    add = MagicMock()
    await platform.async_setup_entry(hass, entry, add)
    entities = add.call_args.args[0]
    assert sum(isinstance(e, (PicoSoftApBinarySensor, PicoSoftApSwitch)) for e in entities) == expected
