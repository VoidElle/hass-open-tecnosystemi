"""Tests for PolarisCoordinator."""
from __future__ import annotations

import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from tests.conftest import make_polaris_device, make_polaris_zone
from custom_components.open_pico.polaris_coordinator import PolarisCoordinator, PolarisData


@pytest.fixture
def real_polaris_coordinator(mock_hass, mock_polaris_client):
    """Instantiate the real PolarisCoordinator for logic tests."""
    coord = PolarisCoordinator(mock_hass, mock_polaris_client, "Test Polaris", scan_interval=30)
    device = make_polaris_device()
    zones = [make_polaris_zone(zone_id=1), make_polaris_zone(zone_id=2, name="Bedroom")]
    coord.data = PolarisData(device=device, zones=zones)
    coord.async_request_refresh = AsyncMock()
    return coord


class TestPolarisCoordinatorProperties:
    @pytest.mark.parametrize("requested_interval", [30, 60, 120])
    def test_local_interval_is_fixed(self, mock_hass, mock_polaris_client, requested_interval):
        coord = PolarisCoordinator(
            mock_hass, mock_polaris_client, "Test Polaris", scan_interval=requested_interval,
        )
        assert coord.update_interval == timedelta(seconds=90)

    def test_cloud_interval_remains_configurable(self, mock_hass, mock_polaris_client):
        coord = PolarisCoordinator(
            mock_hass, mock_polaris_client, "Cloud Polaris", scan_interval=45, cloud=True,
        )
        assert coord.update_interval == timedelta(seconds=45)

    def test_serial_from_client_device(self, real_polaris_coordinator, mock_polaris_client):
        mock_polaris_client.device.serial = "ABC123"
        assert real_polaris_coordinator.serial == "ABC123"

    def test_serial_fallback_to_ip(self, real_polaris_coordinator, mock_polaris_client):
        mock_polaris_client.device = None
        # Patch client.device to None so serial falls back
        real_polaris_coordinator.client.device = None
        result = real_polaris_coordinator.serial
        # IP is 192.168.1.60 → fallback is "192_168_1_60" or comes from client.ip
        assert "." not in result  # Should be IP with underscores

    def test_polaris_device_from_data(self, real_polaris_coordinator):
        dev = real_polaris_coordinator.polaris_device
        assert dev is not None
        assert dev.serial == "SN123456"

    def test_polaris_device_no_data(self, real_polaris_coordinator):
        real_polaris_coordinator.data = None
        assert real_polaris_coordinator.polaris_device is None

    def test_polaris_zones_from_data(self, real_polaris_coordinator):
        zones = real_polaris_coordinator.polaris_zones
        assert len(zones) == 2
        assert zones[0].zone_id == 1

    def test_polaris_zones_no_data(self, real_polaris_coordinator):
        real_polaris_coordinator.data = None
        assert real_polaris_coordinator.polaris_zones == []


class TestPolarisCoordinatorControl:
    async def test_turn_on(self, real_polaris_coordinator, mock_polaris_client):
        await real_polaris_coordinator.async_turn_on()
        mock_polaris_client.turn_on.assert_called_once()
        real_polaris_coordinator.async_request_refresh.assert_called_once()

    async def test_turn_off(self, real_polaris_coordinator, mock_polaris_client):
        await real_polaris_coordinator.async_turn_off()
        mock_polaris_client.turn_off.assert_called_once()
        real_polaris_coordinator.async_request_refresh.assert_called_once()

    async def test_set_cooling_mode(self, real_polaris_coordinator, mock_polaris_client):
        await real_polaris_coordinator.async_set_cooling_mode(1)
        mock_polaris_client.set_cooling_mode.assert_called_once_with(1)

    async def test_set_heating_mode(self, real_polaris_coordinator, mock_polaris_client):
        await real_polaris_coordinator.async_set_heating_mode()
        mock_polaris_client.set_heating_mode.assert_called_once()


class TestPolarisTcpSpacing:
    """Exchanges with the CU start at least _MIN_TCP_GAP apart (issue #27)."""

    async def test_back_to_back_commands_are_spaced(self, real_polaris_coordinator, monkeypatch):
        """An automation turning on several zones at once must not burst connections."""
        import time as real_time

        import custom_components.open_pico.polaris_coordinator as mod

        coord = real_polaris_coordinator
        gap = 0.05
        monkeypatch.setattr(mod, "_MIN_TCP_GAP", gap)
        coord._command_delay = 0
        spans = []

        async def command(*_args, **_kwargs):
            start = real_time.monotonic()
            await asyncio.sleep(0.01)  # the exchange itself
            spans.append((start, real_time.monotonic()))

        coord.client.turn_on.side_effect = command
        coord.client.turn_off.side_effect = command
        await asyncio.gather(
            coord.async_turn_on(), coord.async_turn_off(), coord.async_turn_on(),
        )
        assert len(spans) == 3
        for (_, prev_end), (next_start, _) in zip(spans, spans[1:]):
            assert next_start - prev_end >= gap * 0.9

    async def test_no_wait_when_gap_already_elapsed(self, real_polaris_coordinator, monkeypatch):
        import custom_components.open_pico.polaris_coordinator as mod

        coord = real_polaris_coordinator
        monkeypatch.setattr(mod.time, "monotonic", lambda: 500.0)
        coord._last_tcp_end = 500.0 - mod._MIN_TCP_GAP - 0.1
        sleep = AsyncMock()
        monkeypatch.setattr(mod.asyncio, "sleep", sleep)
        async with coord._tcp_slot():
            pass
        sleep.assert_not_awaited()

    async def test_poll_waits_after_command(self, real_polaris_coordinator, mock_polaris_client, monkeypatch):
        import custom_components.open_pico.polaris_coordinator as mod

        coord = real_polaris_coordinator
        monkeypatch.setattr(mod.time, "monotonic", lambda: 200.0)
        coord._last_tcp_end = 199.7  # a command ended 0.3s ago
        sleep = AsyncMock()
        monkeypatch.setattr(mod.asyncio, "sleep", sleep)
        mock_polaris_client.async_update.return_value = (make_polaris_device(), _zones(1))
        coord.data = None
        await coord._async_update_data()
        sleep.assert_any_await(pytest.approx(0.7))

    async def test_cloud_not_spaced(self, cloud_coordinator, monkeypatch):
        import custom_components.open_pico.polaris_coordinator as mod

        coord = cloud_coordinator
        monkeypatch.setattr(mod.time, "monotonic", lambda: 300.0)
        coord._last_tcp_end = 300.0
        sleep = AsyncMock()
        monkeypatch.setattr(mod.asyncio, "sleep", sleep)
        async with coord._tcp_slot():
            pass
        sleep.assert_not_awaited()

    async def test_slot_released_and_stamped_on_error(self, real_polaris_coordinator, monkeypatch):
        import custom_components.open_pico.polaris_coordinator as mod

        coord = real_polaris_coordinator
        monkeypatch.setattr(mod.time, "monotonic", lambda: 42.0)
        with pytest.raises(RuntimeError):
            async with coord._tcp_slot():
                raise RuntimeError("boom")
        assert not coord._tcp_lock.locked()
        assert coord._last_tcp_end == 42.0


class TestPolarisCoordinatorTemperature:
    @pytest.mark.parametrize("coordinator_fixture,delay", [
        ("real_polaris_coordinator", 1.0),
        ("cloud_coordinator", 3),
    ])
    @pytest.mark.parametrize("temperature", [10.0, 23.5, 35.0])
    async def test_set_temperature(self, request, monkeypatch, coordinator_fixture, delay, temperature):
        import custom_components.open_pico.polaris_coordinator as mod

        coord = request.getfixturevalue(coordinator_fixture)
        events = []

        async def send(**kwargs):
            assert coord._tcp_lock.locked()
            events.append("command")

        async def settle(seconds):
            assert seconds == delay
            assert not coord._tcp_lock.locked()
            events.append("settle")

        coord.client.update_cu.side_effect = send
        monkeypatch.setattr(mod.asyncio, "sleep", AsyncMock(side_effect=settle))
        coord.async_request_refresh.side_effect = lambda: events.append("refresh")
        old_target = coord.data.device.t_can

        await coord.async_set_temperature(temperature)

        coord.client.update_cu.assert_awaited_once_with(t_can=temperature)
        assert events == ["command", "settle", "refresh"]
        assert coord.data.device.t_can == old_target

    async def test_waits_for_tcp_lock(self, real_polaris_coordinator, monkeypatch):
        import custom_components.open_pico.polaris_coordinator as mod

        coord = real_polaris_coordinator
        monkeypatch.setattr(mod.asyncio, "sleep", AsyncMock())
        started = asyncio.Event()

        async def set_temperature():
            started.set()
            await coord.async_set_temperature(23.5)

        await coord._tcp_lock.acquire()
        try:
            task = asyncio.create_task(set_temperature())
            await asyncio.wait_for(started.wait(), timeout=1)
            coord.client.update_cu.assert_not_awaited()
            coord.async_request_refresh.assert_not_awaited()
        finally:
            coord._tcp_lock.release()
            await asyncio.wait_for(task, timeout=1)

        coord.client.update_cu.assert_awaited_once_with(t_can=23.5)
        coord.async_request_refresh.assert_awaited_once()

    async def test_command_error_propagates(self, real_polaris_coordinator, monkeypatch):
        import custom_components.open_pico.polaris_coordinator as mod
        from open_polaris_local_api import PolarisApiError

        coord = real_polaris_coordinator
        sleep = AsyncMock()
        monkeypatch.setattr(mod.asyncio, "sleep", sleep)
        coord.client.update_cu.side_effect = PolarisApiError("command failed")
        old_target = coord.data.device.t_can

        with pytest.raises(PolarisApiError, match="command failed"):
            await coord.async_set_temperature(23.5)

        assert not coord._tcp_lock.locked()
        assert coord.data.device.t_can == old_target
        sleep.assert_not_awaited()
        coord.async_request_refresh.assert_not_awaited()


class TestPolarisCoordinatorZoneControl:
    async def test_set_zone_temp_found(self, real_polaris_coordinator, mock_polaris_client):
        await real_polaris_coordinator.async_set_zone_temp(1, 22.5)
        mock_polaris_client.set_zone_temp.assert_called_once()
        zone_arg, temp_arg = mock_polaris_client.set_zone_temp.call_args[0]
        assert zone_arg.zone_id == 1
        assert temp_arg == 22.5

    async def test_set_zone_temp_not_found(self, real_polaris_coordinator, mock_polaris_client):
        await real_polaris_coordinator.async_set_zone_temp(99, 22.5)
        mock_polaris_client.set_zone_temp.assert_not_called()

    async def test_turn_zone_on(self, real_polaris_coordinator, mock_polaris_client):
        await real_polaris_coordinator.async_turn_zone_on(1)
        mock_polaris_client.turn_zone_on.assert_called_once()

    async def test_turn_zone_off(self, real_polaris_coordinator, mock_polaris_client):
        await real_polaris_coordinator.async_turn_zone_off(2)
        mock_polaris_client.turn_zone_off.assert_called_once()

    async def test_update_zone(self, real_polaris_coordinator, mock_polaris_client):
        await real_polaris_coordinator.async_update_zone(1, fancoil_set=2)
        mock_polaris_client.update_zone.assert_called_once()
        kwargs = mock_polaris_client.update_zone.call_args[1]
        assert kwargs["fancoil_set"] == 2


class TestPolarisCoordinatorUpdateData:
    async def test_successful_update(self, real_polaris_coordinator, mock_polaris_client):
        device = make_polaris_device()
        zones = [make_polaris_zone()]
        mock_polaris_client.async_update.return_value = (device, zones)

        result = await real_polaris_coordinator._async_update_data()
        assert result.device is device
        assert result.zones == zones

    async def test_polaris_api_error_raises_update_failed(self, real_polaris_coordinator, mock_polaris_client):
        from homeassistant.helpers.update_coordinator import UpdateFailed
        from open_polaris_local_api import PolarisApiError
        mock_polaris_client.async_update.side_effect = PolarisApiError("bad response")
        with pytest.raises(UpdateFailed, match="Polaris error"):
            await real_polaris_coordinator._async_update_data()

    async def test_timeout_raises_update_failed(self, real_polaris_coordinator, mock_polaris_client, monkeypatch):
        """No answer twice in a row (with the delayed retry): the poll fails."""
        import custom_components.open_pico.polaris_coordinator as mod
        from homeassistant.helpers.update_coordinator import UpdateFailed

        monkeypatch.setattr(mod.asyncio, "sleep", AsyncMock())
        mock_polaris_client.async_update.side_effect = TimeoutError()
        with pytest.raises(UpdateFailed, match="timeout"):
            await real_polaris_coordinator._async_update_data()
        assert mock_polaris_client.async_update.await_count == 2

    async def test_no_answer_retried_once_after_delay(self, real_polaris_coordinator, mock_polaris_client, monkeypatch):
        """A CU busy for a few seconds does not make the entities unavailable."""
        import custom_components.open_pico.polaris_coordinator as mod

        sleep = AsyncMock()
        monkeypatch.setattr(mod.asyncio, "sleep", sleep)
        device, zones = make_polaris_device(), [make_polaris_zone()]
        mock_polaris_client.async_update.side_effect = [TimeoutError(), (device, zones)]
        result = await real_polaris_coordinator._async_update_data()
        assert result.device is device
        sleep.assert_any_await(mod._NO_ANSWER_RETRY_DELAY)

    async def test_api_error_not_retried(self, real_polaris_coordinator, mock_polaris_client, monkeypatch):
        """res=3 means a rebooting CU: no extra request."""
        import custom_components.open_pico.polaris_coordinator as mod
        from homeassistant.helpers.update_coordinator import UpdateFailed
        from open_polaris_local_api import PolarisApiError

        monkeypatch.setattr(mod.asyncio, "sleep", AsyncMock())
        mock_polaris_client.async_update.side_effect = PolarisApiError("stato error: res=3")
        with pytest.raises(UpdateFailed):
            await real_polaris_coordinator._async_update_data()
        assert mock_polaris_client.async_update.await_count == 1

    async def test_first_refresh_not_retried(self, real_polaris_coordinator, mock_polaris_client, monkeypatch):
        """The first refresh runs inside the 30s setup timeout: fail fast."""
        import custom_components.open_pico.polaris_coordinator as mod
        from homeassistant.helpers.update_coordinator import UpdateFailed

        monkeypatch.setattr(mod.asyncio, "sleep", AsyncMock())
        real_polaris_coordinator.data = None
        mock_polaris_client.async_update.side_effect = TimeoutError()
        with pytest.raises(UpdateFailed):
            await real_polaris_coordinator._async_update_data()
        assert mock_polaris_client.async_update.await_count == 1

    async def test_generic_error_raises_update_failed(self, real_polaris_coordinator, mock_polaris_client):
        from homeassistant.helpers.update_coordinator import UpdateFailed
        mock_polaris_client.async_update.side_effect = RuntimeError("boom")
        with pytest.raises(UpdateFailed):
            await real_polaris_coordinator._async_update_data()


    async def test_failed_poll_does_not_pause_zone_requests(self, detail_coordinator, mock_polaris_client):
        from homeassistant.helpers.update_coordinator import UpdateFailed
        from open_polaris_local_api import PolarisApiError
        mock_polaris_client.async_update.side_effect = [
            PolarisApiError("stato error: res=3"),
            (make_polaris_device(), _zones(1, 2)),
        ]
        with pytest.raises(UpdateFailed):
            await detail_coordinator._async_update_data()
        await detail_coordinator._async_update_data()
        assert [c.args[0] for c in mock_polaris_client.get_zone_detail.await_args_list] == [1, 2]

    async def test_blank_state_after_zones_fails(self, real_polaris_coordinator, mock_polaris_client):
        """A rebooting CU reports zones=0: must not overwrite the last good data."""
        from homeassistant.helpers.update_coordinator import UpdateFailed
        mock_polaris_client.async_update.return_value = (make_polaris_device(), [])
        with pytest.raises(UpdateFailed, match="no zones"):
            await real_polaris_coordinator._async_update_data()


    async def test_blank_state_on_first_refresh_fails_and_can_recover(
        self, real_polaris_coordinator, mock_polaris_client,
    ):
        from homeassistant.helpers.update_coordinator import UpdateFailed

        real_polaris_coordinator.data = None
        mock_polaris_client.async_update.side_effect = [
            (make_polaris_device(), []),
            (make_polaris_device(), _zones(1, 2)),
        ]
        with pytest.raises(UpdateFailed, match="no zones"):
            await real_polaris_coordinator._async_update_data()
        result = await real_polaris_coordinator._async_update_data()
        assert [zone.zone_id for zone in result.zones] == [1, 2]


class TestPolarisCoordinatorShutdown:
    async def test_shutdown_closes_client(self, real_polaris_coordinator, mock_polaris_client):
        await real_polaris_coordinator.async_shutdown()
        mock_polaris_client.close.assert_called_once()


# ─── Zone details ─────────────────────────────────────────────────────────

MINI_DETAIL = {"shu": -1, "shu_set": -1, "EV": 2, "EV_set": 2, "fan": -1, "fan_set": -1}
STEALTH_DETAIL = {"shu": 1, "shu_set": 1, "EV": 0, "EV_set": 0, "fan": 3, "fan_set": 3}


@pytest.fixture
def detail_coordinator(real_polaris_coordinator, mock_polaris_client, monkeypatch):
    """Coordinator with get_zone_detail mocked and the 1s spacing sleeps disabled."""
    import custom_components.open_pico.polaris_coordinator as mod

    monkeypatch.setattr(mod.asyncio, "sleep", AsyncMock())
    mock_polaris_client.timeout = 20.0
    mock_polaris_client.get_zone_detail = AsyncMock(return_value=dict(MINI_DETAIL))
    mock_polaris_client.set_zone_serranda = AsyncMock()
    return real_polaris_coordinator


def _zones(*ids, **kwargs):
    return [make_polaris_zone(zone_id=i, **kwargs) for i in ids]


class TestPolarisZoneDetails:
    async def test_first_refresh_fetches_details(self, detail_coordinator, mock_polaris_client):
        detail_coordinator.data = None
        mock_polaris_client.get_diagnostics.return_value = {"ONLINE": "206", "vfw": "5.0.17"}
        result = await detail_coordinator._async_update_data()
        assert [c.args[0] for c in mock_polaris_client.get_zone_detail.await_args_list] == [1, 2]
        mock_polaris_client.get_diagnostics.assert_awaited_once()
        assert result.diagnostics == {"ONLINE": "206", "vfw": "5.0.17"}
        assert result.firmware_version == "5.0.17"

    async def test_fetches_all_zones_each_poll(self, detail_coordinator, mock_polaris_client):
        mock_polaris_client.async_update.return_value = (make_polaris_device(), _zones(1, 2, 3))
        await detail_coordinator._async_update_data()
        assert [c.args[0] for c in mock_polaris_client.get_zone_detail.call_args_list] == [1, 2, 3]
        assert set(detail_coordinator.zone_details) == {1, 2, 3}

        mock_polaris_client.get_zone_detail.reset_mock()
        await detail_coordinator._async_update_data()
        assert [c.args[0] for c in mock_polaris_client.get_zone_detail.call_args_list] == [1, 2, 3]
        assert set(detail_coordinator.zone_details) == {1, 2, 3}

    async def test_failed_zone_succeeds_on_next_poll(self, detail_coordinator, mock_polaris_client):
        mock_polaris_client.async_update.return_value = (make_polaris_device(), _zones(1, 2))
        mock_polaris_client.get_zone_detail.side_effect = [
            TimeoutError("no answer"), dict(MINI_DETAIL), dict(MINI_DETAIL),
        ]
        await detail_coordinator._async_update_data()
        assert detail_coordinator.zone_details == {}
        mock_polaris_client.get_zone_detail.assert_awaited_once_with(1)

        await detail_coordinator._async_update_data()
        assert set(detail_coordinator.zone_details) == {1, 2}
        assert [c.args[0] for c in mock_polaris_client.get_zone_detail.await_args_list] == [1, 1, 2]

    async def test_zone_retried_without_failure_limit(self, detail_coordinator, mock_polaris_client):
        mock_polaris_client.async_update.return_value = (make_polaris_device(), _zones(1))
        mock_polaris_client.get_zone_detail.side_effect = TimeoutError("no answer")
        for _ in range(5):
            await detail_coordinator._async_update_data()
        assert mock_polaris_client.get_zone_detail.await_count == 5
        mock_polaris_client.get_zone_detail.side_effect = None
        await detail_coordinator._async_update_data()
        assert set(detail_coordinator.zone_details) == {1}

    async def test_errored_zones_skipped(self, detail_coordinator, mock_polaris_client):
        zones = _zones(1, num_error=1) + _zones(2)
        mock_polaris_client.async_update.return_value = (make_polaris_device(), zones)
        await detail_coordinator._async_update_data()
        mock_polaris_client.get_zone_detail.assert_awaited_once_with(2)
        assert set(detail_coordinator.zone_details) == {2}

    async def test_poll_runs_inside_one_session(self, detail_coordinator, mock_polaris_client):
        """stato_r and stato_zona of a poll share one connection (issue #27)."""
        import custom_components.open_pico.polaris_coordinator as mod

        calls = []
        session = MagicMock()
        session.__aenter__ = AsyncMock(side_effect=lambda *_: calls.append("open"))
        session.__aexit__ = AsyncMock(side_effect=lambda *_: calls.append("close"))
        mock_polaris_client.session = MagicMock(return_value=session)

        async def update():
            calls.append("stato_r")
            return make_polaris_device(), _zones(1)

        async def zone(_zone_id):
            calls.append("stato_zona")
            return {"res": 1, "shu": 1}

        mock_polaris_client.async_update.side_effect = update
        async def diagnostics():
            assert detail_coordinator._tcp_lock.locked()
            calls.append("read_stato_r")
            return {"w_rssi": -57}

        mock_polaris_client.get_zone_detail.side_effect = zone
        mock_polaris_client.get_diagnostics.side_effect = diagnostics
        result = await detail_coordinator._async_update_data()
        assert result.diagnostics == {"w_rssi": -57}
        assert calls == ["open", "stato_r", "stato_zona", "read_stato_r", "close"]
        assert [c.args[0] for c in mod.asyncio.sleep.await_args_list] == [mod._POLL_COMMAND_DELAY] * 2

    @pytest.mark.parametrize("delay", [0.0, 0.3])
    async def test_paced_poll_keeps_one_session_and_lock(
        self, detail_coordinator, mock_polaris_client, monkeypatch, delay,
    ):
        import custom_components.open_pico.polaris_coordinator as mod

        coord = detail_coordinator
        monkeypatch.setattr(mod, "_POLL_COMMAND_DELAY", delay)
        events = []
        session = MagicMock()
        session.__aenter__ = AsyncMock(side_effect=lambda *_: events.append("open"))
        session.__aexit__ = AsyncMock(side_effect=lambda *_: events.append("close"))
        mock_polaris_client.session = MagicMock(return_value=session)

        async def update():
            events.append("status")
            return make_polaris_device(), _zones(1) + _zones(2, num_error=1) + _zones(3)

        async def zone(zone_id):
            events.append(zone_id)
            return dict(MINI_DETAIL)

        async def pause(seconds):
            assert coord._tcp_lock.locked()
            assert seconds == delay
            events.append("pause")

        mock_polaris_client.async_update.side_effect = update
        mock_polaris_client.get_zone_detail.side_effect = zone
        sleep = AsyncMock(side_effect=pause)
        monkeypatch.setattr(mod.asyncio, "sleep", sleep)
        await coord._async_update_data()

        expected = ["open", "status", 1, 3, "close"]
        if delay:
            expected = ["open", "status", "pause", 1, "pause", 3, "pause", "close"]
        assert events == expected
        assert sleep.await_count == (3 if delay else 0)
        mock_polaris_client.get_diagnostics.assert_awaited_once()
        mock_polaris_client.session.assert_called_once()
        assert not coord._tcp_lock.locked()

    async def test_paced_poll_stops_on_failed_zone(self, detail_coordinator, mock_polaris_client):
        import custom_components.open_pico.polaris_coordinator as mod

        mock_polaris_client.async_update.return_value = (make_polaris_device(), _zones(1, 2, 3))
        mock_polaris_client.get_zone_detail.side_effect = [dict(MINI_DETAIL), TimeoutError()]
        await detail_coordinator._async_update_data()
        assert [c.args[0] for c in mock_polaris_client.get_zone_detail.await_args_list] == [1, 2]
        assert [c.args[0] for c in mod.asyncio.sleep.await_args_list] == [mod._POLL_COMMAND_DELAY] * 2
        assert not detail_coordinator._tcp_lock.locked()

    async def test_zone_timeout_aborts_session_and_preserves_partial_progress(
        self, detail_coordinator, mock_polaris_client,
    ):
        """A failed request must not open another socket within the same slot."""
        session = MagicMock()
        session.__aenter__ = AsyncMock()
        session.__aexit__ = AsyncMock()
        mock_polaris_client.session = MagicMock(return_value=session)
        mock_polaris_client.async_update.return_value = (make_polaris_device(), _zones(1, 2, 3))
        mock_polaris_client.get_zone_detail.side_effect = [
            dict(MINI_DETAIL), TimeoutError("no answer"),
        ]
        await detail_coordinator._async_update_data()
        assert [c.args[0] for c in mock_polaris_client.get_zone_detail.await_args_list] == [1, 2]
        assert detail_coordinator.zone_details == {1: MINI_DETAIL}
        session.__aexit__.assert_awaited_once()
        assert not detail_coordinator._tcp_lock.locked()

    async def test_wrong_zone_reply_aborts_batch_and_preserves_cache(
        self, detail_coordinator, mock_polaris_client,
    ):
        mock_polaris_client.async_update.return_value = (make_polaris_device(), _zones(1, 2))
        await detail_coordinator._async_update_data()
        mock_polaris_client.get_zone_detail.reset_mock()
        mock_polaris_client.get_zone_detail.return_value = {"id_zona": 2, "shu": 3}
        await detail_coordinator._async_update_data()
        mock_polaris_client.get_zone_detail.assert_awaited_once_with(1)
        assert detail_coordinator.zone_details == {1: MINI_DETAIL, 2: MINI_DETAIL}

    async def test_matching_zone_id_is_cached(self, detail_coordinator, mock_polaris_client):
        mock_polaris_client.async_update.return_value = (make_polaris_device(), _zones(1))
        detail = {**MINI_DETAIL, "id_zona": 1}
        mock_polaris_client.get_zone_detail.return_value = detail
        await detail_coordinator._async_update_data()
        assert detail_coordinator.zone_details == {1: detail}

    async def test_failed_refresh_preserves_cached_details(self, detail_coordinator, mock_polaris_client):
        mock_polaris_client.async_update.return_value = (make_polaris_device(), _zones(1))
        await detail_coordinator._async_update_data()
        mock_polaris_client.get_zone_detail.side_effect = TimeoutError("no answer")
        await detail_coordinator._async_update_data()
        assert detail_coordinator.zone_details[1] == MINI_DETAIL


class TestPolarisZoneDetailsMerge:
    async def test_merge_has_no_ev_fallback(self, detail_coordinator, mock_polaris_client):
        # MiniDiscovery2X: damper lives in EV/EV_set; zone.serranda must stay -1
        # so ordinary commands do not carry shu_set (issue #23 item 5).
        zones = _zones(1)
        mock_polaris_client.async_update.return_value = (make_polaris_device(), zones)
        result = await detail_coordinator._async_update_data()
        z = result.zones[0]
        assert (z.serranda, z.serranda_set, z.fancoil, z.fancoil_set) == (-1, -1, -1, -1)

    async def test_merge_copies_shu_and_fan(self, detail_coordinator, mock_polaris_client):
        mock_polaris_client.async_update.return_value = (make_polaris_device(), _zones(1))
        mock_polaris_client.get_zone_detail.return_value = dict(STEALTH_DETAIL)
        result = await detail_coordinator._async_update_data()
        z = result.zones[0]
        assert (z.serranda, z.serranda_set, z.fancoil, z.fancoil_set) == (1, 1, 3, 3)


class TestPolarisSetZoneSerranda:
    async def test_override_visible_during_send_and_restored(self, detail_coordinator, mock_polaris_client):
        zone = detail_coordinator.data.zones[0]
        zone.serranda = -1
        seen = []
        mock_polaris_client.set_zone_serranda.side_effect = lambda z, v: seen.append(z.serranda)

        await detail_coordinator.async_set_zone_serranda(1, 2)

        assert seen == [2]
        assert zone.serranda == -1
        detail_coordinator.async_request_refresh.assert_awaited_once()

    async def test_override_restored_when_send_fails(self, detail_coordinator, mock_polaris_client):
        zone = detail_coordinator.data.zones[0]
        zone.serranda = -1
        mock_polaris_client.set_zone_serranda.side_effect = OSError("boom")
        with pytest.raises(OSError):
            await detail_coordinator.async_set_zone_serranda(1, 2)
        assert zone.serranda == -1

    async def test_unknown_zone_sends_nothing(self, detail_coordinator, mock_polaris_client):
        await detail_coordinator.async_set_zone_serranda(99, 2)
        mock_polaris_client.set_zone_serranda.assert_not_called()

    async def test_mini_cache_writes_ev_set_only(self, detail_coordinator):
        # MiniDiscovery2X: writing shu would make the merge set zone.serranda
        # and add shu_set to every later command (issue #23 item 5).
        # The reported EV keeps its value until the next stato_zona refresh.
        detail_coordinator._zone_details[1] = dict(MINI_DETAIL)
        await detail_coordinator.async_set_zone_serranda(1, 3)
        detail = detail_coordinator.zone_details[1]
        assert (detail["EV"], detail["EV_set"]) == (2, 3)
        assert (detail["shu"], detail["shu_set"]) == (-1, -1)

    async def test_stealth_cache_writes_shu_set_only(self, detail_coordinator):
        # Stealth2X: EV is the valve state and must not be overwritten.
        detail_coordinator._zone_details[1] = dict(STEALTH_DETAIL)
        await detail_coordinator.async_set_zone_serranda(1, 3)
        detail = detail_coordinator.zone_details[1]
        assert (detail["shu"], detail["shu_set"]) == (1, 3)
        assert (detail["EV"], detail["EV_set"]) == (0, 0)

    async def test_cache_updated_and_pushed_before_refresh(self, detail_coordinator):
        detail_coordinator._zone_details[1] = dict(MINI_DETAIL)
        seen = []
        detail_coordinator.async_update_listeners = MagicMock(
            side_effect=lambda: seen.append(("listeners", detail_coordinator.zone_details[1]["EV_set"]))
        )
        detail_coordinator.async_request_refresh.side_effect = lambda: seen.append(("refresh", None))
        await detail_coordinator.async_set_zone_serranda(1, 3)
        assert seen == [("listeners", 3), ("refresh", None)]

    async def test_no_cache_entry_no_listener_push(self, detail_coordinator):
        detail_coordinator.async_update_listeners = MagicMock()
        await detail_coordinator.async_set_zone_serranda(1, 3)
        detail_coordinator.async_update_listeners.assert_not_called()
        assert 1 not in detail_coordinator.zone_details


@pytest.fixture
def cloud_coordinator(mock_hass, mock_polaris_client, monkeypatch):
    """Real coordinator in cloud mode, sleeps recorded instead of awaited."""
    import custom_components.open_pico.polaris_coordinator as mod

    sleep = AsyncMock()
    monkeypatch.setattr(mod.asyncio, "sleep", sleep)
    mock_polaris_client.serial = "CU1"
    mock_polaris_client.get_zone_detail = AsyncMock()
    mock_polaris_client.set_zone_serranda = AsyncMock()
    coord = PolarisCoordinator(mock_hass, mock_polaris_client, "Cloud Polaris",
                               scan_interval=30, command_delay=3, cloud=True)
    coord.data = PolarisData(device=make_polaris_device(), zones=_zones(1))
    coord.async_request_refresh = AsyncMock()
    coord.sleep = sleep
    return coord


class TestPolarisCloudCoordinator:
    async def test_zone_details_built_from_cloud_zones(self, cloud_coordinator, mock_polaris_client):
        zones = [make_polaris_zone(zone_id=1, serranda=1, serranda_set=2, fancoil=-1, fancoil_set=-1, ev=0)]
        mock_polaris_client.async_update = AsyncMock(return_value=(make_polaris_device(), zones))

        await cloud_coordinator._async_update_data()

        mock_polaris_client.get_zone_detail.assert_not_called()  # stato_zona is local-only
        cloud_coordinator.sleep.assert_not_awaited()
        assert cloud_coordinator.zone_details[1] == {"shu": 1, "shu_set": 2, "fan": -1, "fan_set": -1, "EV": 0}

    async def test_command_waits_command_delay(self, cloud_coordinator, mock_polaris_client):
        await cloud_coordinator.async_turn_on()
        mock_polaris_client.turn_on.assert_called_once()
        cloud_coordinator.sleep.assert_awaited_once_with(3)
        cloud_coordinator.async_request_refresh.assert_awaited_once()

    async def test_serranda_waits_at_least_command_delay(self, cloud_coordinator):
        cloud_coordinator._command_delay = 5
        await cloud_coordinator.async_set_zone_serranda(1, 2)
        cloud_coordinator.sleep.assert_awaited_once_with(5)

    def test_serial_fallback_uses_cloud_serial(self, cloud_coordinator, mock_polaris_client):
        mock_polaris_client.device = None
        assert cloud_coordinator.serial == "CU1"

    async def test_local_command_waits_settle_delay(self, detail_coordinator, mock_polaris_client):
        import custom_components.open_pico.polaris_coordinator as mod

        await detail_coordinator.async_turn_on()
        mod.asyncio.sleep.assert_awaited_once_with(mod._CMD_SETTLE_DELAY)

    async def test_local_serranda_waits_longer_settle_delay(self, detail_coordinator):
        import custom_components.open_pico.polaris_coordinator as mod

        await detail_coordinator.async_set_zone_serranda(1, 2)
        mod.asyncio.sleep.assert_awaited_once_with(2)
        detail_coordinator.async_request_refresh.assert_awaited_once()


class TestPolarisDiagnostics:
    async def test_fetches_diagnostics_on_every_poll(self, detail_coordinator, mock_polaris_client):
        coord = detail_coordinator
        mock_polaris_client.get_diagnostics.side_effect = [
            {"ONLINE": "206"}, {"ONLINE": "207"}, {"ONLINE": "208"},
        ]
        for value in ("206", "207", "208"):
            coord.data = await coord._async_update_data()
            assert coord.data.diagnostics == {"ONLINE": value}
        assert mock_polaris_client.get_diagnostics.await_count == 3

    @pytest.mark.parametrize("failure", ["api", "timeout", "oserror", "empty"])
    async def test_optional_failure_does_not_fail_hvac(
        self, detail_coordinator, mock_polaris_client, failure,
    ):
        from open_polaris_local_api import PolarisApiError

        coord = detail_coordinator
        previous = {"ONLINE": "206", "w_rssi": -57}
        coord.data.diagnostics = previous
        failed_sample = {
            "api": PolarisApiError("read_stato_r error: res=4"),
            "timeout": TimeoutError("no response"),
            "oserror": OSError("connection closed"),
            "empty": {},
        }[failure]
        mock_polaris_client.get_diagnostics.side_effect = [
            failed_sample, failed_sample, {"ONLINE": "207"},
        ]
        for _ in range(2):
            coord.data = await coord._async_update_data()
            assert coord.data.zones
            assert coord.data.diagnostics == previous
            assert coord.data.diagnostics is not previous
        # The next successful sample replaces rather than merges cached fields.
        result = await coord._async_update_data()
        assert result.zones
        assert result.diagnostics == {"ONLINE": "207"}
        assert mock_polaris_client.get_diagnostics.await_count == 3

    async def test_timeout_retries_on_next_poll(self, detail_coordinator, mock_polaris_client):
        coord = detail_coordinator
        coord.data = None
        mock_polaris_client.get_diagnostics.side_effect = [
            TimeoutError("no response"), {"ONLINE": "207"},
        ]
        coord.data = await coord._async_update_data()
        assert coord.data.zones
        assert coord.data.diagnostics == {}
        result = await coord._async_update_data()
        assert result.diagnostics == {"ONLINE": "207"}
        assert mock_polaris_client.get_diagnostics.await_count == 2
        assert mock_polaris_client.get_zone_detail.await_count == 4

    @pytest.mark.parametrize("failure", ["api", "timeout"])
    async def test_zone_failure_skips_diagnostics(
        self, detail_coordinator, mock_polaris_client, failure,
    ):
        from open_polaris_local_api import PolarisApiError

        coord = detail_coordinator
        previous = {"ONLINE": "206", "w_rssi": -57}
        coord.data.diagnostics = previous
        mock_polaris_client.async_update.return_value = (make_polaris_device(), _zones(1, 2, 3))
        error = (
            PolarisApiError("stato_zona error: res=4")
            if failure == "api" else TimeoutError("no response")
        )
        mock_polaris_client.get_zone_detail.side_effect = [dict(MINI_DETAIL), error]
        coord.data = await coord._async_update_data()
        assert len(coord.data.zones) == 3
        assert coord.data.diagnostics == previous
        assert coord.data.diagnostics is not previous
        assert [c.args[0] for c in mock_polaris_client.get_zone_detail.await_args_list] == [1, 2]
        mock_polaris_client.get_diagnostics.assert_not_called()

        # Resume normal polling on the next cycle, without a diagnostic retry.
        mock_polaris_client.get_zone_detail.side_effect = None
        mock_polaris_client.get_diagnostics.return_value = {"ONLINE": "207"}
        result = await coord._async_update_data()
        assert result.diagnostics == {"ONLINE": "207"}
        mock_polaris_client.get_diagnostics.assert_awaited_once()

    async def test_initial_zone_failure_has_no_diagnostic_sample(
        self, detail_coordinator, mock_polaris_client,
    ):
        detail_coordinator.data = None
        mock_polaris_client.get_zone_detail.side_effect = TimeoutError("no response")
        result = await detail_coordinator._async_update_data()
        assert result.zones
        assert result.diagnostics == {}
        mock_polaris_client.get_diagnostics.assert_not_called()

    async def test_cloud_skips_diagnostics(self, cloud_coordinator, mock_polaris_client):
        result = await cloud_coordinator._async_update_data()
        assert result.diagnostics == {}
        mock_polaris_client.get_diagnostics.assert_not_called()

    async def test_firmware_updates_existing_device(self, detail_coordinator, mock_polaris_client, monkeypatch):
        import custom_components.open_pico.polaris_coordinator as mod

        detail_coordinator.config_entry = MagicMock(entry_id="polaris-entry")
        registry = MagicMock()
        registered_device = registry.async_get_device_by_identifier.return_value
        registered_device.sw_version = "5.0.16"
        monkeypatch.setattr(mod.dr, "async_get", lambda hass: registry)
        mock_polaris_client.get_diagnostics.return_value = {"vfw": "5.0.17"}
        result = await detail_coordinator._async_update_data()
        assert result.firmware_version == "5.0.17"
        registry.async_get_device_by_identifier.assert_called_once_with(
            (mod.DOMAIN, f"polaris_{detail_coordinator.serial}"), "polaris-entry"
        )
        registry.async_get_device.assert_not_called()
        registry.async_update_device.assert_called_once_with(
            registered_device.id, sw_version="5.0.17"
        )

    @pytest.mark.parametrize("device_exists", [True, False])
    def test_firmware_no_registry_write_when_unchanged_or_missing(
        self, detail_coordinator, monkeypatch, device_exists,
    ):
        import custom_components.open_pico.polaris_coordinator as mod

        detail_coordinator.config_entry = MagicMock(entry_id="polaris-entry")
        registry = MagicMock()
        registry.async_get_device_by_identifier.return_value = (
            MagicMock(sw_version="5.0.17") if device_exists else None
        )
        monkeypatch.setattr(mod.dr, "async_get", lambda hass: registry)
        detail_coordinator._update_firmware_version({"vfw": "5.0.17"})
        registry.async_get_device_by_identifier.assert_called_once_with(
            (mod.DOMAIN, f"polaris_{detail_coordinator.serial}"), "polaris-entry"
        )
        registry.async_update_device.assert_not_called()

    def test_firmware_no_lookup_without_config_entry(self, detail_coordinator, monkeypatch):
        import custom_components.open_pico.polaris_coordinator as mod

        detail_coordinator.config_entry = None
        get_registry = MagicMock()
        monkeypatch.setattr(mod.dr, "async_get", get_registry)
        detail_coordinator._update_firmware_version({"vfw": "5.0.17"})
        get_registry.assert_not_called()
