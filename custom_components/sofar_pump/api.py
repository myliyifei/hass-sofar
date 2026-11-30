"""Client for the Sofar pump cloud (an open-iita deployment).

The mini program "苏法尔智控" talks to prd-factory.openiita.com. Reads come back as
a property snapshot; writes are raw Modbus RTU frames sent as the "WriteD"
property, which the pump's Wi-Fi module forwards to the motor controller.
"""

import asyncio
import json
import logging
import time

import aiohttp

from .const import BASE_URL, SLAVE_ID

_LOGGER = logging.getLogger(__name__)

_HEADERS = {"tenant-id": "1", "app": "1", "lang": "cn"}
_TIMEOUT = aiohttp.ClientTimeout(total=15)
_LOGIN_FAILED = 1002000000
_UNAUTHORIZED = 401


class SofarError(Exception):
    pass


class SofarAuthError(SofarError):
    pass


class SofarConnectionError(SofarError):
    pass


def crc16(frame: bytes) -> bytes:
    crc = 0xFFFF
    for byte in frame:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc.to_bytes(2, "little")


def modbus_frame(function: int, register: int, value: int) -> str:
    """Hex frame for function 0x03 (value = count) or 0x06 (value = data)."""
    body = bytes([SLAVE_ID, function]) + register.to_bytes(2, "big") + value.to_bytes(2, "big")
    return (body + crc16(body)).hex()


class SofarApiClient:

    def __init__(self, session: aiohttp.ClientSession, username: str, password: str) -> None:
        self._session = session
        self._username = username
        self._password = password
        self._token: str | None = None
        self._expires = 0.0
        self._login_lock = asyncio.Lock()

    async def login(self) -> None:
        resp = await self._request(
            "/admin-api/system/auth/login",
            {"username": self._username, "password": self._password, "deptId": 2},
            auth=False,
        )
        code = resp.get("code")
        if code == _LOGIN_FAILED:
            raise SofarAuthError(resp.get("msg") or "login failed")
        if code != 0 or not resp.get("data"):
            raise SofarError(f"login: {resp}")
        data = resp["data"]
        self._token = data["accessToken"]
        self._expires = data.get("expiresTime", 0) / 1000

    async def _ensure_token(self) -> None:
        async with self._login_lock:
            if self._token is None or time.time() > self._expires - 86400:
                await self.login()

    async def _request(self, path: str, body: dict, auth: bool = True) -> dict:
        headers = dict(_HEADERS)
        if auth:
            headers["Authorization"] = f"Bearer {self._token}"
        try:
            async with self._session.post(
                BASE_URL + path, json=body, headers=headers, timeout=_TIMEOUT
            ) as resp:
                if resp.status == 401:
                    return {"code": _UNAUTHORIZED}
                resp.raise_for_status()
                return await resp.json(content_type=None)
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as e:
            raise SofarConnectionError(f"{path}: {e!r}") from e

    async def _call(self, path: str, body: dict):
        """Authenticated call; returns the outer "data". Re-logs in once on 401."""
        await self._ensure_token()
        resp = await self._request(path, body)
        if resp.get("code") == _UNAUTHORIZED:
            self._token = None
            await self._ensure_token()
            resp = await self._request(path, body)
        if resp.get("code") == _UNAUTHORIZED:
            raise SofarAuthError("token rejected")
        if resp.get("code") != 0:
            raise SofarError(f"{path}: {resp.get('code')} {resp.get('msg')}")
        return resp.get("data")

    async def _iot_call(self, path: str, body: dict) -> dict:
        """open-iita calls wrap a second {code: 200, data} envelope."""
        data = await self._call(path, body)
        if not isinstance(data, dict) or data.get("code") != 200:
            raise SofarError(f"{path}: {data}")
        return data

    async def get_devices(self) -> list[dict]:
        return await self._call("/app-api/mobile/device/getMyDeviceList", {}) or []

    async def get_detail(self, device_id: str) -> dict:
        """{"online": bool, "props": {name: value}}."""
        data = (await self._iot_call(
            "/app-api/mobile/openiita/getDeviceDetail", {"deviceId": device_id}
        ))["data"]
        props = {k: v.get("value") for k, v in (data.get("property") or {}).items()}
        return {"online": bool((data.get("state") or {}).get("online")), "props": props}

    async def send_frame(self, device_id: str, frame: str) -> None:
        data = await self._iot_call(
            "/app-api/mobile/openiita/setDeviceProperty",
            {"deviceId": device_id, "items": json.dumps({"WriteD": frame})},
        )
        if not data.get("result", True):
            raise SofarError(f"pump rejected {frame}")
        _LOGGER.debug("Sent %s to %s", frame, device_id)

    async def write_register(self, device_id: str, register: int, value: int) -> None:
        await self.send_frame(device_id, modbus_frame(0x06, register, value))

    async def read_registers(self, device_id: str, register: int, count: int) -> None:
        """Ask the pump to report a register block; values land in the snapshot later."""
        await self.send_frame(device_id, modbus_frame(0x03, register, count))
