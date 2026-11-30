from dataclasses import dataclass

from homeassistant.components.number import (
    NumberDeviceClass, NumberEntity, NumberEntityDescription, NumberMode,
)
from homeassistant.const import EntityCategory, UnitOfPressure
from homeassistant.exceptions import ServiceValidationError

from .const import DOMAIN, REG_SET_PRESSURE, REG_START_PRESSURE
from .entity import SofarEntity


@dataclass(frozen=True, kw_only=True)
class SofarNumberDescription(NumberEntityDescription):
    prop: str
    # Snapshot unit in bar: P is reported in 0.1 bar, StartP in 0.01 bar.
    prop_scale: float
    register: int


NUMBERS = (
    SofarNumberDescription(
        key="set_pressure", prop="P", prop_scale=0.1, register=REG_SET_PRESSURE,
        native_min_value=1.0, native_max_value=8.0, native_step=0.1,
    ),
    SofarNumberDescription(
        key="start_pressure", prop="StartP", prop_scale=0.01, register=REG_START_PRESSURE,
        native_min_value=1.0, native_max_value=8.0, native_step=0.1,
    ),
)


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        SofarPressureNumber(coordinator, dev, desc) for dev in coordinator.devices for desc in NUMBERS
    )


class SofarPressureNumber(SofarEntity, NumberEntity):
    entity_description: SofarNumberDescription
    _attr_device_class = NumberDeviceClass.PRESSURE
    _attr_native_unit_of_measurement = UnitOfPressure.BAR
    _attr_mode = NumberMode.BOX
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator, device, description: SofarNumberDescription) -> None:
        super().__init__(coordinator, device, description.key)
        self.entity_description = description

    def _bar(self, prop: str, scale: float) -> float | None:
        value = self.props.get(prop)
        return None if value is None else round(value * scale, 2)

    @property
    def native_value(self):
        d = self.entity_description
        return self._bar(d.prop, d.prop_scale)

    async def async_set_native_value(self, value: float) -> None:
        d = self.entity_description
        # The pump restarts when pressure drops to the start pressure, so it
        # has to stay below the set pressure.
        if d.key == "start_pressure":
            target = self._bar("P", 0.1)
            if target is not None and value >= target:
                raise ServiceValidationError(
                    translation_domain=DOMAIN, translation_key="start_above_target",
                    translation_placeholders={"target": str(target)},
                )
        else:
            start = self._bar("StartP", 0.01)
            if start is not None and value <= start:
                raise ServiceValidationError(
                    translation_domain=DOMAIN, translation_key="target_below_start",
                    translation_placeholders={"start": str(start)},
                )
        register_value = round(value * 100)
        await self.coordinator.async_write(
            self._device_id, d.register, register_value, d.prop, round(value / d.prop_scale)
        )
