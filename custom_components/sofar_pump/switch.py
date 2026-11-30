from homeassistant.components.switch import SwitchEntity

from .const import DOMAIN, REG_MAIN_SWITCH, SWITCH_OFF, SWITCH_ON
from .entity import SofarEntity


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(SofarPowerSwitch(coordinator, dev) for dev in coordinator.devices)


class SofarPowerSwitch(SofarEntity, SwitchEntity):
    """Main switch: 0xAA on, 0x55 off (MainSwitch 170 / 85)."""

    def __init__(self, coordinator, device) -> None:
        super().__init__(coordinator, device, "power")

    @property
    def is_on(self):
        value = self.props.get("MainSwitch")
        if value == SWITCH_ON:
            return True
        if value == SWITCH_OFF:
            return False
        return None

    async def async_turn_on(self, **kwargs) -> None:
        await self.coordinator.async_write(
            self._device_id, REG_MAIN_SWITCH, SWITCH_ON, "MainSwitch", SWITCH_ON
        )

    async def async_turn_off(self, **kwargs) -> None:
        await self.coordinator.async_write(
            self._device_id, REG_MAIN_SWITCH, SWITCH_OFF, "MainSwitch", SWITCH_OFF
        )
