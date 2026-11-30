from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity

from .const import DOMAIN
from .entity import SofarEntity

_NO_ERROR = ("", "无", None)


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = hass.data[DOMAIN][entry.entry_id]
    entities = []
    for dev in coordinator.devices:
        entities += [SofarRunning(coordinator, dev), SofarProblem(coordinator, dev)]
    async_add_entities(entities)


class SofarRunning(SofarEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.RUNNING

    def __init__(self, coordinator, device) -> None:
        super().__init__(coordinator, device, "running")

    @property
    def is_on(self):
        speed = self.props.get("Speed")
        return None if speed is None else speed > 0


class SofarProblem(SofarEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, coordinator, device) -> None:
        super().__init__(coordinator, device, "problem")

    @property
    def is_on(self):
        return self.props.get("Err") not in _NO_ERROR

    @property
    def extra_state_attributes(self):
        return {"error": self.props.get("Err"), "warning": self.props.get("WarnningTips")}
