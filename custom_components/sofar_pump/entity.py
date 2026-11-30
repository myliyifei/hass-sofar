from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import SofarCoordinator


class SofarEntity(CoordinatorEntity[SofarCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: SofarCoordinator, device: dict, key: str) -> None:
        super().__init__(coordinator)
        self._device_id = device["deviceId"]
        self._attr_unique_id = f"{self._device_id}_{key}"
        self._attr_translation_key = key
        props = self.props
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, self._device_id)},
            name=device.get("nickname") or device.get("name") or device.get("model"),
            manufacturer="苏法尔 Sofar",
            model=device.get("model") or device.get("productId"),
            sw_version=props.get("McuVersion") or device.get("version"),
            hw_version=props.get("HardwareVersion"),
            connections={("mac", device["mac"].lower())} if device.get("mac") else set(),
        )

    @property
    def detail(self) -> dict:
        return (self.coordinator.data or {}).get(self._device_id) or {}

    @property
    def props(self) -> dict:
        return self.detail.get("props") or {}

    @property
    def available(self) -> bool:
        return super().available and bool(self.detail.get("online"))
