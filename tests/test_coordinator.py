"""Tests for MainCoordinator (Pico)."""
from __future__ import annotations

import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock, PropertyMock, patch

import pytest

from tests.conftest import make_pico_device_model, make_pico_operating


@pytest.fixture
def real_pico_coordinator(mock_hass, mock_pico_client):
    """Instantiate the real MainCoordinator for logic tests."""
    from custom_components.open_pico.coordinator import MainCoordinator
    coord = MainCoordinator(mock_hass, mock_pico_client, "Test Device")
    coord.data = make_pico_device_model()
    coord.async_request_refresh = AsyncMock()
    coord.async_refresh = AsyncMock()
    return coord


class TestMainCoordinatorProperties:
    def test_family_name_slug(self, real_pico_coordinator):
        assert real_pico_coordinator.family_name == "test_device"

    def test_family_name_special_chars(self, mock_hass, mock_pico_client):
        from custom_components.open_pico.coordinator import MainCoordinator
        coord = MainCoordinator(mock_hass, mock_pico_client, "Hallway -- Unit #1!")
        assert coord.family_name == "hallway_unit_1"

    def test_is_on_true(self, real_pico_coordinator):
        real_pico_coordinator.data.is_on = True
        assert real_pico_coordinator.is_on is True

    def test_is_on_no_data(self, real_pico_coordinator):
        real_pico_coordinator.data = None
        assert real_pico_coordinator.is_on is False

    def test_fan_speed(self, real_pico_coordinator):
        real_pico_coordinator.data.operating.speed_requested = 75
        assert real_pico_coordinator.fan_speed == 75

    def test_night_mode_enabled(self, real_pico_coordinator):
        real_pico_coordinator.data.operating.night_mode = 1
        assert real_pico_coordinator.night_mode_enabled is True

    def test_night_mode_disabled(self, real_pico_coordinator):
        real_pico_coordinator.data.operating.night_mode = 0
        assert real_pico_coordinator.night_mode_enabled is False

    def test_supports_fan_speed(self, real_pico_coordinator):
        real_pico_coordinator.data.support_fan_speed_control = True
        assert real_pico_coordinator.supports_fan_speed is True

    def test_supports_night_mode(self, real_pico_coordinator):
        real_pico_coordinator.data.support_night_mode_toggle = True
        assert real_pico_coordinator.supports_night_mode is True

    def test_supports_target_humidity(self, real_pico_coordinator):
        real_pico_coordinator.data.support_target_humidity_selection = True
        assert real_pico_coordinator.supports_target_humidity is True


class TestMainCoordinatorPolling:
    async def test_repolls_when_command_lands_during_poll(self, real_pico_coordinator, mock_pico_client):
        async def get_status(retry=True):
            if mock_pico_client.get_status.await_count == 1:
                real_pico_coordinator._cmd_seq += 1  # command issued while the first poll is in flight
            return make_pico_device_model()

        mock_pico_client.get_status = AsyncMock(side_effect=get_status)
        await real_pico_coordinator.async_update_data()
        assert mock_pico_client.get_status.await_count == 2

    async def test_no_repoll_without_command(self, real_pico_coordinator, mock_pico_client):
        await real_pico_coordinator.async_update_data()
        mock_pico_client.get_status.assert_awaited_once()

    async def test_resets_idp_after_repeated_failures(self, real_pico_coordinator, mock_pico_client):
        from homeassistant.helpers.update_coordinator import UpdateFailed
        mock_pico_client.reset_idp = AsyncMock()
        mock_pico_client.get_status = AsyncMock(return_value=None)
        for _ in range(3):
            with pytest.raises(UpdateFailed):
                await real_pico_coordinator.async_update_data()
        mock_pico_client.reset_idp.assert_awaited_once()


class TestMainCoordinatorControl:
    async def test_turn_on(self, real_pico_coordinator, mock_pico_client):
        await real_pico_coordinator.async_turn_on()
        mock_pico_client.turn_on.assert_called_once_with(retry=True)
        real_pico_coordinator.async_refresh.assert_called_once()

    async def test_turn_off(self, real_pico_coordinator, mock_pico_client):
        await real_pico_coordinator.async_turn_off()
        mock_pico_client.turn_off.assert_called_once_with(retry=True)
        real_pico_coordinator.async_refresh.assert_called_once()

    async def test_set_mode(self, real_pico_coordinator, mock_pico_client):
        mode = MagicMock()
        await real_pico_coordinator.async_set_mode(mode)
        mock_pico_client.change_operating_mode.assert_called_once_with(mode, retry=True)
        real_pico_coordinator.async_refresh.assert_called_once()

    async def test_set_fan_speed_valid(self, real_pico_coordinator, mock_pico_client):
        real_pico_coordinator.data.support_fan_speed_control = True
        real_pico_coordinator.data.operating.night_mode = 0
        await real_pico_coordinator.async_set_fan_speed(80)
        mock_pico_client.change_fan_speed.assert_called_once_with(80, retry=True, force=True)

    async def test_set_fan_speed_unsupported_raises(self, real_pico_coordinator):
        real_pico_coordinator.data.support_fan_speed_control = False
        with pytest.raises(ValueError, match="does not support"):
            await real_pico_coordinator.async_set_fan_speed(50)

    async def test_set_night_mode_on(self, real_pico_coordinator, mock_pico_client):
        real_pico_coordinator.data.support_night_mode_toggle = True
        await real_pico_coordinator.async_set_night_mode(True)
        mock_pico_client.set_night_mode.assert_called_once_with(True, retry=True, force=True)

    async def test_set_night_mode_unsupported_raises(self, real_pico_coordinator):
        real_pico_coordinator.data.support_night_mode_toggle = False
        with pytest.raises(ValueError, match="does not support"):
            await real_pico_coordinator.async_set_night_mode(True)

    async def test_set_led_status(self, real_pico_coordinator, mock_pico_client):
        await real_pico_coordinator.async_set_led_status(True)
        mock_pico_client.set_led_status.assert_called_once_with(True, retry=True)

    async def test_set_target_humidity_valid(self, real_pico_coordinator, mock_pico_client):
        real_pico_coordinator.data.support_target_humidity_selection = True
        await real_pico_coordinator.async_set_target_humidity(2)
        mock_pico_client.set_target_humidity.assert_called_once_with(2, retry=True, force=True)

    async def test_set_target_humidity_unsupported_raises(self, real_pico_coordinator):
        real_pico_coordinator.data.support_target_humidity_selection = False
        with pytest.raises(ValueError, match="does not support"):
            await real_pico_coordinator.async_set_target_humidity(2)


class TestMainCoordinatorCloudTiming:
    def test_default_interval(self, real_pico_coordinator):
        assert real_pico_coordinator.update_interval == timedelta(seconds=5)

    def test_scan_interval_honoured(self, mock_hass, mock_pico_client):
        from custom_components.open_pico.coordinator import MainCoordinator
        coord = MainCoordinator(mock_hass, mock_pico_client, "Test", scan_interval=30)
        assert coord.update_interval == timedelta(seconds=30)

    async def test_command_delay_sleeps_before_refresh(self, mock_hass, mock_pico_client):
        from custom_components.open_pico.coordinator import MainCoordinator
        coord = MainCoordinator(mock_hass, mock_pico_client, "Test", command_delay=3)
        coord.async_refresh = AsyncMock()
        with patch("custom_components.open_pico.coordinator.asyncio.sleep", new=AsyncMock()) as sleep:
            await coord.async_turn_on()
        sleep.assert_awaited_once_with(3)
        coord.async_refresh.assert_awaited_once()

    async def test_no_delay_no_sleep(self, mock_hass, mock_pico_client):
        from custom_components.open_pico.coordinator import MainCoordinator
        coord = MainCoordinator(mock_hass, mock_pico_client, "Test")
        coord.async_refresh = AsyncMock()
        with patch("custom_components.open_pico.coordinator.asyncio.sleep", new=AsyncMock()) as sleep:
            await coord.async_turn_on()
        sleep.assert_not_awaited()
        coord.async_refresh.assert_awaited_once()


class TestMainCoordinatorUpdateData:
    async def test_successful_update(self, real_pico_coordinator, mock_pico_client):
        new_data = make_pico_device_model(is_on=False)
        mock_pico_client.get_status.return_value = new_data
        mock_pico_client.connected = True

        result = await real_pico_coordinator.async_update_data()
        assert result is new_data

    async def test_update_reconnects_when_disconnected(self, real_pico_coordinator, mock_pico_client):
        mock_pico_client.connected = False
        new_data = make_pico_device_model()
        mock_pico_client.get_status.return_value = new_data

        await real_pico_coordinator.async_update_data()
        mock_pico_client.connect.assert_called_once()

    async def test_update_none_status_raises(self, real_pico_coordinator, mock_pico_client):
        from homeassistant.helpers.update_coordinator import UpdateFailed
        mock_pico_client.connected = True
        mock_pico_client.get_status.return_value = None
        with pytest.raises(UpdateFailed, match="no status data"):
            await real_pico_coordinator.async_update_data()

    async def test_update_exception_raises_update_failed(self, real_pico_coordinator, mock_pico_client):
        from homeassistant.helpers.update_coordinator import UpdateFailed
        mock_pico_client.connected = True
        mock_pico_client.get_status.side_effect = OSError("network error")
        with pytest.raises(UpdateFailed):
            await real_pico_coordinator.async_update_data()


class TestMainCoordinatorSoftAp:
    @pytest.fixture
    def coord(self, mock_hass, mock_pico_client):
        """Real coordinator whose refresh runs a real poll."""
        from custom_components.open_pico.coordinator import MainCoordinator
        coord = MainCoordinator(mock_hass, mock_pico_client, "Test", read_soft_ap=True)
        coord.async_refresh = AsyncMock(side_effect=coord.async_update_data)
        return coord

    async def test_read_once_per_interval(self, coord, mock_pico_client):
        with patch("custom_components.open_pico.coordinator.time.monotonic") as now:
            for now.return_value, reads in ((1000, 1), (1059, 1), (1060, 2)):
                await coord.async_update_data()
                assert mock_pico_client.get_soft_ap.await_count == reads
        assert coord.soft_ap is True

    async def test_not_read_unless_enabled(self, real_pico_coordinator, mock_pico_client):
        await real_pico_coordinator.async_update_data()
        mock_pico_client.get_soft_ap.assert_not_awaited()
        assert real_pico_coordinator.soft_ap is None

    async def test_failed_read_does_not_fail_the_poll(self, coord, mock_pico_client):
        coord.soft_ap = True
        mock_pico_client.get_soft_ap.side_effect = OSError("no answer")
        assert await coord.async_update_data() is mock_pico_client.get_status.return_value
        assert coord.soft_ap is None

    async def test_slow_read_is_cut(self, coord, mock_pico_client):
        async def hang():
            await asyncio.Event().wait()

        mock_pico_client.get_soft_ap.side_effect = hang
        with patch("custom_components.open_pico.coordinator.SOFT_AP_READ_TIMEOUT", 0.01):
            await coord.async_update_data()
        assert coord.soft_ap is None

    async def test_command_reads_the_state_back(self, coord, mock_pico_client):
        await coord.async_update_data()
        mock_pico_client.get_soft_ap.return_value = False
        await coord.async_set_soft_ap(False)
        mock_pico_client.set_soft_ap.assert_awaited_once_with(False, retry=True)
        assert coord.soft_ap is False

    async def test_unconfirmed_command_is_read_again_at_the_next_poll(self, coord, mock_pico_client):
        await coord.async_set_soft_ap(False)  # accepted, but the device still reports the old state
        mock_pico_client.get_soft_ap.return_value = False
        await coord.async_update_data()
        assert coord.soft_ap is False

    async def test_lost_reply_is_fine_when_the_state_changed(self, coord, mock_pico_client):
        from open_pico_local_api import PicoTimeoutError
        mock_pico_client.set_soft_ap.side_effect = PicoTimeoutError("no reply")
        mock_pico_client.get_soft_ap.return_value = False
        await coord.async_set_soft_ap(False)
        assert coord.soft_ap is False

    async def test_lost_reply_raises_when_the_state_did_not_change(self, coord, mock_pico_client):
        from open_pico_local_api import PicoTimeoutError
        mock_pico_client.set_soft_ap.side_effect = PicoTimeoutError("no reply")
        with pytest.raises(PicoTimeoutError):
            await coord.async_set_soft_ap(False)

    async def test_refusal_is_raised_without_refresh(self, coord, mock_pico_client):
        mock_pico_client.set_soft_ap.side_effect = RuntimeError("refused")
        with pytest.raises(RuntimeError):
            await coord.async_set_soft_ap(False)
        coord.async_refresh.assert_not_awaited()


class TestMainCoordinatorShutdown:
    async def test_shutdown_is_noop(self, real_pico_coordinator):
        await real_pico_coordinator.async_shutdown()
