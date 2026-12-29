"""Purifier sensors."""

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.sensor import SensorDeviceClass as DC
from homeassistant.components.sensor import (
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, EntityCategory

from .api import is_humidifier, to_float
from .coordinator import MolekuleEntity


@dataclass(frozen=True, kw_only=True)
class Description(SensorEntityDescription):
    """A sensor and how to read it from the device record."""

    value: Callable[[dict], str | float | None]
    needs_online: bool = True


def reading(key: str, kind: str, device_class: DC, unit: str) -> Description:
    """Describe a sensor fed by the sensordata endpoint."""
    return Description(
        key=key, device_class=device_class, native_unit_of_measurement=unit,
        state_class=SensorStateClass.MEASUREMENT, value=lambda d: d["readings"].get(kind),
    )


def viral_index(device: dict) -> float | None:
    """Return the index unless the cloud marks it as old."""
    index = device.get("viralIndex") or {}
    return None if index.get("status") == "STALE" else to_float(index.get("rvi"))


SENSORS = (
    reading("pm1", "PM1", DC.PM1, "μg/m³"),
    reading("pm25", "PM2_5", DC.PM25, "μg/m³"),
    reading("pm10", "PM10", DC.PM10, "μg/m³"),
    reading("voc", "TVOC", DC.VOLATILE_ORGANIC_COMPOUNDS_PARTS, "ppb"),
    reading("co2", "CO2", DC.CO2, "ppm"),
    reading("humidity", "RH", DC.HUMIDITY, PERCENTAGE),
    Description(
        key="air_quality", translation_key="air_quality", device_class=DC.ENUM,
        options=["good", "moderate", "bad", "very_bad"],
        value=lambda d: {
            "good": "good", "moderate": "moderate", "bad": "bad", "very bad": "very_bad"
        }.get(str(d.get("aqi")).lower()),
    ),
    Description(
        key="air_score", translation_key="air_score",
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda d: to_float(d.get("airScore")),
    ),
    Description(
        key="viral_index", translation_key="viral_index",
        state_class=SensorStateClass.MEASUREMENT, value=viral_index,
    ),
    Description(
        key="air_changes", translation_key="air_changes",
        native_unit_of_measurement="ACH", suggested_display_precision=2, needs_online=False,
        value=lambda d: to_float((d.get("airChanges") or {}).get("eAch")),
    ),
    Description(
        key="filter_life", translation_key="filter_life",
        native_unit_of_measurement=PERCENTAGE, state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC, needs_online=False,
        value=lambda d: to_float(d.get("pecoFilter")),
    ),
)


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    """Add the purifier sensors. The cloud reports none for the Glow."""
    coordinator = entry.runtime_data
    async_add_entities(
        MolekuleSensor(coordinator, serial, description)
        for serial, device in coordinator.data.items()
        if not is_humidifier(device)
        for description in SENSORS
    )


class MolekuleSensor(MolekuleEntity, SensorEntity):
    """One purifier sensor."""

    entity_description: Description

    def __init__(self, coordinator, serial: str, description: Description) -> None:
        super().__init__(coordinator, serial, description.key)
        self.entity_description = description
        self._needs_online = description.needs_online

    @property
    def native_value(self) -> str | float | None:
        """Return the value."""
        return self.entity_description.value(self.device)
