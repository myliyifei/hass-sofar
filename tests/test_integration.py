"""End-to-end tests against a fake Sofar cloud (the API client is patched)."""

from unittest.mock import patch

import pytest
from homeassistant import config_entries
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.exceptions import ServiceValidationError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sofar_pump.api import SofarAuthError, modbus_frame
from custom_components.sofar_pump.const import DOMAIN

DEVICE = {
    "deviceId": "ESP32AA:BB:CC:DD:EE:01", "name": "v465pro", "model": "sofar V4-65 PRO",
    "mac": "AA:BB:CC:DD:EE:03", "version": "1.0.1", "nickname": None,
}
PROPS = {
    "MainSwitch": 170, "P": 37, "StartP": 210, "EmtyRunP": 1, "CurrentP": 488,
    "Speed": 0, "Powerlpf": 0, "Iamax": 0, "VDC": 228, "WaterTemp": 20, "McTemp": 20,
    "IpmTemp": 25, "Err": "无", "WarnningTips": "", "RunWorkTimes": 1738,
    "SwitchState": ["0", "0", "1"], "McuVersion": "1.0.1", "HardwareVersion": "1.0.0",
}


class FakeApi:
    def __init__(self, session, username, password):
        self.password = password
        self.props = dict(PROPS)
        self.frames: list[str] = []

    async def login(self):
        if self.password != "good":
            raise SofarAuthError("bad")

    async def get_devices(self):
        return [DEVICE]

    async def get_detail(self, device_id):
        return {"online": True, "props": dict(self.props)}

    async def read_registers(self, device_id, register, count):
        self.frames.append(modbus_frame(3, register, count))

    async def write_register(self, device_id, register, value):
        self.frames.append(modbus_frame(6, register, value))


@pytest.fixture
def fake_api():
    holder = {}

    def factory(*args):
        holder["api"] = FakeApi(*args)
        return holder["api"]

    with patch("custom_components.sofar_pump.SofarApiClient", side_effect=factory), \
         patch("custom_components.sofar_pump.config_flow.SofarApiClient", side_effect=factory), \
         patch("custom_components.sofar_pump.coordinator._FRAME_GAP", 0):
        yield holder


async def _setup(hass, fake_api):
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_USERNAME: "13800000000", CONF_PASSWORD: "good"},
                            unique_id="13800000000")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry, fake_api["api"]


async def test_config_flow(hass, fake_api):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USERNAME: "13800000000", CONF_PASSWORD: "bad"})
    assert result["errors"] == {"base": "invalid_auth"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USERNAME: "13800000000", CONF_PASSWORD: "good"})
    assert result["type"] == "create_entry"


async def test_entities_and_first_poll(hass, fake_api):
    _, api = await _setup(hass, fake_api)
    # First poll reads the settings blocks, then starts live reporting.
    assert api.frames == [modbus_frame(3, 0x9D6C, 0x05), modbus_frame(3, 0x9DD0, 0x20),
                          "03069eed007837d7"]
    states = {s.entity_id: s.state for s in hass.states.async_all()}
    assert states["sensor.v465pro_pressure"] == "4.88"
    assert states["number.v465pro_set_pressure"] == "3.7"
    assert states["number.v465pro_start_pressure"] == "2.1"
    assert states["switch.v465pro_power"] == "on"
    assert states["binary_sensor.v465pro_running"] == "off"
    assert states["binary_sensor.v465pro_fault"] == "off"
    assert states["binary_sensor.v465pro_flow_switch"] == "off"


async def test_switch_and_numbers_write(hass, fake_api):
    _, api = await _setup(hass, fake_api)
    api.frames.clear()
    await hass.services.async_call("switch", "turn_off", {"entity_id": "switch.v465pro_power"}, blocking=True)
    assert modbus_frame(6, 0x9D6C, 0x55) in api.frames
    assert hass.states.get("switch.v465pro_power").state == "off"  # optimistic

    api.frames.clear()
    await hass.services.async_call("number", "set_value",
                                   {"entity_id": "number.v465pro_set_pressure", "value": 3.5}, blocking=True)
    assert modbus_frame(6, 0x9DD0, 350) in api.frames
    assert hass.states.get("number.v465pro_set_pressure").state == "3.5"

    api.frames.clear()
    await hass.services.async_call("number", "set_value",
                                   {"entity_id": "number.v465pro_start_pressure", "value": 2.5}, blocking=True)
    assert modbus_frame(6, 0x9DD2, 250) in api.frames

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call("number", "set_value",
                                       {"entity_id": "number.v465pro_start_pressure", "value": 3.5}, blocking=True)


async def test_override_survives_stale_snapshot(hass, fake_api):
    entry, api = await _setup(hass, fake_api)
    await hass.services.async_call("switch", "turn_off", {"entity_id": "switch.v465pro_power"}, blocking=True)
    coordinator = hass.data[DOMAIN][entry.entry_id]
    await coordinator.async_refresh()  # cloud still says 170
    assert hass.states.get("switch.v465pro_power").state == "off"
    api.props["MainSwitch"] = 85  # pump answered
    await coordinator.async_refresh()
    api.props["MainSwitch"] = 170  # turned on in the app
    await coordinator.async_refresh()
    assert hass.states.get("switch.v465pro_power").state == "on"
