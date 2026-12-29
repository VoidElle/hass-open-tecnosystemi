"""DataUpdateCoordinator for Open Pico integration."""

import asyncio
from datetime import timedelta
import logging
import re
import time

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from open_pico_local_api import PicoClient, PicoDeviceModel, PicoTimeoutError, DeviceModeEnum

from .const import DEFAULT_SCAN_INTERVAL, DOMAIN, SOFT_AP_READ_INTERVAL, SOFT_AP_READ_TIMEOUT

_LOGGER = logging.getLogger(__name__)

class MainCoordinator(DataUpdateCoordinator):
    """The main coordinator for Open Pico devices."""

    data: PicoDeviceModel | None

    def __init__(
            self,
            hass: HomeAssistant,
            client: PicoClient,
            device_name: str,
            scan_interval: int = DEFAULT_SCAN_INTERVAL,
            command_delay: float = 0,
            read_soft_ap: bool = False,
    ) -> None:
        """Initialize coordinator."""
        self.client = client
        self.pico_ip = client.ip
        self.device_id = client.device_id
        self.device_name = device_name

        # Read once at setup (pico_info / cloud config); None when the device did not return it
        self.serial: str | None = None

        # Whether the device's own Wi-Fi access point is on; None when unknown (always in cloud mode)
        self.soft_ap: bool | None = None
        self._read_soft_ap = read_soft_ap
        self._next_soft_ap_read = 0.0

        # Track consecutive failures for IDP reset
        self._consecutive_failures = 0
        self._max_failures_before_reset = 3

        # Bumped on every command so a poll sent before it can be detected as stale
        self._cmd_seq = 0

        # Cloud commands are applied asynchronously: wait before refreshing
        self._command_delay = command_delay

        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN} ({self.device_name})",
            update_method=self.async_update_data,
            update_interval=timedelta(seconds=scan_interval),
        )

    async def async_update_data(self) -> PicoDeviceModel:
        """
        Fetch data from device.

        This is called independently by Home Assistant's coordinator
        for each device at the specified update_interval.
        No coordination with other devices is needed!
        """
        try:
            _LOGGER.debug("[%s] Starting data update", self.device_name)

            # Check connection status
            if not self.client.connected:
                _LOGGER.warning("[%s] Device not connected, attempting to reconnect...", self.device_name)
                try:
                    await self.client.connect()
                    _LOGGER.info("[%s] Reconnected successfully", self.device_name)
                except Exception as conn_err:
                    raise UpdateFailed(f"Failed to reconnect: {conn_err}") from conn_err

            # Get device status (independent API call)
            # A command issued while polling means the reply may predate it: poll again
            for _ in range(3):
                seq = self._cmd_seq
                status = await self.client.get_status(retry=True)
                if seq == self._cmd_seq:
                    break

            if status is None:
                raise UpdateFailed("Device returned no status data")

            _LOGGER.debug(
                "[%s] Status: ON=%s, Mode=%s, Temp=%.1f°C, Humidity=%.1f%%, Speed=%d%%, Drive=%d",
                self.device_name,
                status.is_on,
                status.operating.mode.name,
                status.sensors.temperature,
                status.sensors.humidity,
                status.operating.speed_requested,
                status.operating.speed_row
            )

            await self._update_soft_ap()

            self._consecutive_failures = 0
            return status

        except UpdateFailed:
            await self._note_failure()
            raise
        except Exception as err:
            _LOGGER.error(
                "[%s] Error communicating with device: %s",
                self.device_name, err, exc_info=True
            )
            await self._note_failure()
            raise UpdateFailed(f"Error communicating with device: {err}") from err

    async def _update_soft_ap(self) -> None:
        """Read the SoftAP state when it is due. A failure must not fail the poll."""
        if not self._read_soft_ap or time.monotonic() < self._next_soft_ap_read:
            return
        self._next_soft_ap_read = time.monotonic() + SOFT_AP_READ_INTERVAL
        try:
            async with asyncio.timeout(SOFT_AP_READ_TIMEOUT):
                self.soft_ap = await self.client.get_soft_ap()
        except Exception as err:
            _LOGGER.debug("[%s] Could not read the SoftAP state: %r", self.device_name, err)
            self.soft_ap = None

    async def _note_failure(self) -> None:
        """Reset the IDP counter after repeated failed polls (device may have restarted)."""
        self._consecutive_failures += 1
        if self._consecutive_failures >= self._max_failures_before_reset:
            _LOGGER.warning("[%s] %d failed polls, resetting IDP counter", self.device_name, self._consecutive_failures)
            self._consecutive_failures = 0
            try:
                await self.client.reset_idp()
            except Exception as err:
                _LOGGER.debug("[%s] IDP reset failed: %s", self.device_name, err)

    async def async_shutdown(self) -> None:
        """Shutdown the coordinator."""
        _LOGGER.debug("[%s] Shutting down coordinator", self.device_name)
        # Client disconnect is handled by PicoClientManager
        pass

    @property
    def family_name(self) -> str:
        """Return a normalized device name suitable for use in unique IDs and device registry.

        Derived from the mandatory user-configured ``name``. Stable as long as name is not changed.

        Example: "Living Room Pico" -> "living_room_pico"
        """
        return re.sub(r"[^a-z0-9]+", "_", self.device_name.lower()).strip("_")

    # Helper properties for easy access to device data
    @property
    def is_on(self) -> bool:
        """Check if device is on."""
        return self.data.is_on if self.data else False

    @property
    def current_mode(self) -> DeviceModeEnum | None:
        """Get current operating mode."""
        return self.data.operating.mode if self.data else None

    @property
    def fan_speed(self) -> int:
        """Get current fan speed percentage."""
        return self.data.operating.speed_requested if self.data else 0

    @property
    def night_mode_enabled(self) -> bool:
        """Check if night mode is enabled."""
        return self.data.operating.night_mode == 1 if self.data else False

    @property
    def supports_fan_speed(self) -> bool:
        """Check if device supports fan speed control."""
        return self.data.support_fan_speed_control if self.data else False

    @property
    def supports_night_mode(self) -> bool:
        """Check if device supports night mode."""
        return self.data.support_night_mode_toggle if self.data else False

    @property
    def supports_target_humidity(self) -> bool:
        """Check if device supports target humidity selection."""
        return self.data.support_target_humidity_selection if self.data else False

    async def _refresh_after_command(self) -> None:
        """Refresh after a command, waiting first if the backend applies it asynchronously."""
        if self._command_delay:
            await asyncio.sleep(self._command_delay)
        await self.async_refresh()

    # Control methods - these trigger immediate actions followed by refresh
    async def async_turn_on(self) -> None:
        """Turn the device on."""
        _LOGGER.debug("[%s] Turning ON", self.device_name)
        self._cmd_seq += 1
        await self.client.turn_on(retry=True)
        await self._refresh_after_command()

    async def async_turn_off(self) -> None:
        """Turn the device off."""
        _LOGGER.debug("[%s] Turning OFF", self.device_name)
        self._cmd_seq += 1
        await self.client.turn_off(retry=True)
        await self._refresh_after_command()

    async def async_set_mode(self, mode: DeviceModeEnum | int) -> None:
        """Set operating mode."""
        _LOGGER.debug("[%s] Setting mode to %s", self.device_name, mode)
        self._cmd_seq += 1
        await self.client.change_operating_mode(mode, retry=True)
        await self._refresh_after_command()

    async def async_set_fan_speed(self, percentage: int) -> None:
        """Set fan speed percentage."""
        _LOGGER.debug("[%s] Setting fan speed to %d%%", self.device_name, percentage)

        if not self.supports_fan_speed and percentage != 100:
            raise ValueError(f"Device does not support fan speed control in current mode ({self.current_mode})")

        self._cmd_seq += 1
        await self.client.change_fan_speed(percentage, retry=True, force=True)
        await self._refresh_after_command()

    async def async_set_night_mode(self, enable: bool) -> None:
        """Set night mode."""
        _LOGGER.debug("[%s] Setting night mode to %s", self.device_name, enable)

        if not self.supports_night_mode:
            raise ValueError(f"Device does not support night mode in current mode ({self.current_mode})")

        self._cmd_seq += 1
        await self.client.set_night_mode(enable, retry=True, force=True)
        await self._refresh_after_command()

    async def async_set_led_status(self, enable: bool) -> None:
        """Set LED status."""
        _LOGGER.debug("[%s] Setting LED to %s", self.device_name, "ON" if enable else "OFF")
        self._cmd_seq += 1
        await self.client.set_led_status(enable, retry=True)
        await self._refresh_after_command()

    async def async_set_soft_ap(self, enable: bool) -> None:
        """Turn the device's own Wi-Fi access point on or off, then read it back."""
        _LOGGER.debug("[%s] Setting SoftAP to %s", self.device_name, "ON" if enable else "OFF")
        self._cmd_seq += 1
        no_reply: PicoTimeoutError | None = None
        try:
            await self.client.set_soft_ap(enable, retry=True)
        except PicoTimeoutError as err:
            # The device restarts its Wi-Fi, so its reply can get lost: the state read below decides
            no_reply = err

        self._next_soft_ap_read = 0.0
        await self._refresh_after_command()
        if self.soft_ap is not enable:
            self._next_soft_ap_read = 0.0  # not confirmed yet: read again at the next poll
            if no_reply:
                raise no_reply

    async def async_set_target_humidity(self, target: int) -> None:
        """Set target humidity."""
        _LOGGER.debug("[%s] Setting target humidity to %d", self.device_name, target)

        if not self.supports_target_humidity:
            raise ValueError(f"Device does not support target humidity in current mode ({self.current_mode})")

        self._cmd_seq += 1
        await self.client.set_target_humidity(target, retry=True, force=True)
        await self._refresh_after_command()