import asyncio
import logging
import time
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady, HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import SofarApiClient, SofarAuthError, SofarError
from .const import (
    CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL, DOMAIN, LIVE_REPORT_RENEW,
    LIVE_REPORT_SECONDS, READ_BLOCKS, REG_LIVE_REPORT, SETTINGS_REFRESH,
)

_LOGGER = logging.getLogger(__name__)

# How long a value we just wrote wins over the cloud snapshot, which only
# catches up once the pump answers a register read.
_OVERRIDE_SECONDS = 120
# The cloud forwards one frame at a time; the app spaces them out too.
_FRAME_GAP = 1.0


class SofarCoordinator(DataUpdateCoordinator[dict[str, dict]]):

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, api: SofarApiClient) -> None:
        super().__init__(
            hass, _LOGGER,
            name=DOMAIN,
            config_entry=entry,
            update_interval=timedelta(
                seconds=entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
            ),
        )
        self.api = api
        self.devices: list[dict] = []
        self._live_until: dict[str, float] = {}
        self._settings_read: dict[str, float] = {}
        self._overrides: dict[str, dict[str, tuple[object, float]]] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    async def async_setup(self) -> None:
        try:
            await self.api.login()
            self.devices = await self.api.get_devices()
        except SofarAuthError as e:
            raise ConfigEntryAuthFailed(str(e)) from e
        except SofarError as e:
            raise ConfigEntryNotReady(f"Sofar cloud unavailable: {e}") from e
        for dev in self.devices:
            self._locks[dev["deviceId"]] = asyncio.Lock()

    async def _frames(self, device_id: str, frames) -> None:
        async with self._locks[device_id]:
            for i, (kind, register, value) in enumerate(frames):
                if i:
                    await asyncio.sleep(_FRAME_GAP)
                if kind == "read":
                    await self.api.read_registers(device_id, register, value)
                else:
                    await self.api.write_register(device_id, register, value)

    async def _poll_device(self, device_id: str) -> dict:
        now = time.monotonic()
        frames = []
        if now - self._settings_read.get(device_id, -SETTINGS_REFRESH) >= SETTINGS_REFRESH:
            frames += [("read", reg, count) for reg, count in READ_BLOCKS]
            self._settings_read[device_id] = now
        if frames or now >= self._live_until.get(device_id, 0):
            # Last, so the pump's answers to the reads get flushed as well.
            frames.append(("write", REG_LIVE_REPORT, LIVE_REPORT_SECONDS))
            self._live_until[device_id] = now + LIVE_REPORT_RENEW
        if frames:
            await self._frames(device_id, frames)
        detail = await self.api.get_detail(device_id)
        _LOGGER.debug("Snapshot for %s: %s", device_id, detail)
        return detail

    def _apply_overrides(self, device_id: str, detail: dict) -> dict:
        overrides = self._overrides.get(device_id)
        if not overrides:
            return detail
        now = time.monotonic()
        props = dict(detail["props"])
        for key, (value, until) in list(overrides.items()):
            if now > until or props.get(key) == value:
                del overrides[key]
            else:
                props[key] = value
        return {**detail, "props": props}

    async def _async_update_data(self) -> dict[str, dict]:
        ids = [d["deviceId"] for d in self.devices]
        results = await asyncio.gather(*(self._poll_device(i) for i in ids), return_exceptions=True)
        if any(isinstance(r, SofarAuthError) for r in results):
            raise ConfigEntryAuthFailed(str(next(r for r in results if isinstance(r, SofarAuthError))))
        if results and all(isinstance(r, Exception) for r in results):
            raise UpdateFailed(str(results[0]))
        data = {}
        for device_id, result in zip(ids, results):
            if isinstance(result, Exception):
                _LOGGER.warning("Failed to update %s: %s", device_id, result)
                # Force a fresh live-report command next time.
                self._live_until.pop(device_id, None)
                data[device_id] = (self.data or {}).get(device_id, {"online": False, "props": {}})
            else:
                data[device_id] = self._apply_overrides(device_id, result)
        return data

    async def async_write(self, device_id: str, register: int, value: int,
                          prop: str, prop_value) -> None:
        """Write one register, show the value right away, then read the block back."""
        try:
            await self._frames(device_id, [
                ("write", REG_LIVE_REPORT, LIVE_REPORT_SECONDS),
                ("write", register, value),
                *[("read", reg, count) for reg, count in READ_BLOCKS],
            ])
        except SofarAuthError as e:
            self.config_entry.async_start_reauth(self.hass)
            raise HomeAssistantError(f"Sofar login failed: {e}") from e
        except SofarError as e:
            raise HomeAssistantError(f"Sofar command failed: {e}") from e
        self._live_until[device_id] = time.monotonic() + LIVE_REPORT_RENEW
        self._overrides.setdefault(device_id, {})[prop] = (
            prop_value, time.monotonic() + _OVERRIDE_SECONDS
        )
        if self.data and device_id in self.data:
            data = dict(self.data)
            data[device_id] = self._apply_overrides(device_id, data[device_id])
            self.async_set_updated_data(data)
