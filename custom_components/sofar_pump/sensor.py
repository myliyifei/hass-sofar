from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.sensor import (
    SensorDeviceClass, SensorEntity, SensorEntityDescription, SensorStateClass,
)
from homeassistant.const import (
    REVOLUTIONS_PER_MINUTE, EntityCategory, UnitOfElectricCurrent,
    UnitOfElectricPotential, UnitOfPower, UnitOfPressure, UnitOfTemperature,
)

from .const import DOMAIN
from .entity import SofarEntity


def _scaled(prop: str, factor: float) -> Callable[[dict], float | None]:
    def get(props: dict):
        value = props.get(prop)
        return None if value is None else round(value * factor, 2)
    return get


@dataclass(frozen=True, kw_only=True)
class SofarSensorDescription(SensorEntityDescription):
    value: Callable[[dict], object]


SENSORS = (
    SofarSensorDescription(
        key="pressure", value=_scaled("CurrentP", 0.01),
        device_class=SensorDeviceClass.PRESSURE, state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPressure.BAR, suggested_display_precision=2,
    ),
    SofarSensorDescription(
        key="speed", value=lambda p: p.get("Speed"),
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=REVOLUTIONS_PER_MINUTE,
    ),
    SofarSensorDescription(
        key="power", value=lambda p: p.get("Powerlpf"),
        device_class=SensorDeviceClass.POWER, state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
    ),
    SofarSensorDescription(
        key="current", value=lambda p: p.get("Iamax"),
        device_class=SensorDeviceClass.CURRENT, state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
    ),
    SofarSensorDescription(
        key="voltage", value=lambda p: p.get("VDC"),
        device_class=SensorDeviceClass.VOLTAGE, state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
    ),
    SofarSensorDescription(
        key="water_temperature", value=lambda p: p.get("WaterTemp"),
        device_class=SensorDeviceClass.TEMPERATURE, state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
    ),
    SofarSensorDescription(
        key="motor_temperature", value=lambda p: p.get("McTemp"),
        device_class=SensorDeviceClass.TEMPERATURE, state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SofarSensorDescription(
        key="ipm_temperature", value=lambda p: p.get("IpmTemp"),
        device_class=SensorDeviceClass.TEMPERATURE, state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SofarSensorDescription(
        key="error", value=lambda p: p.get("Err"),
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SofarSensorDescription(
        key="start_count", value=lambda p: p.get("RunWorkTimes"),
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_category=EntityCategory.DIAGNOSTIC, entity_registry_enabled_default=False,
    ),
)


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        SofarSensor(coordinator, dev, desc) for dev in coordinator.devices for desc in SENSORS
    )


class SofarSensor(SofarEntity, SensorEntity):
    entity_description: SofarSensorDescription

    def __init__(self, coordinator, device, description: SofarSensorDescription) -> None:
        super().__init__(coordinator, device, description.key)
        self.entity_description = description

    @property
    def native_value(self):
        return self.entity_description.value(self.props)
