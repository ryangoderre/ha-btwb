from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from . import BtwbConfigEntry
from .display import on_this_day
from .entity import BtwbEntity


class OnThisDaySensor(BtwbEntity, SensorEntity):
    """How many results were logged on today's date in past years.

    The list itself is in the ``workouts`` attribute (newest first) for
    dashboard cards; it is kept out of the recorder.
    """

    _attr_name = "On this day"
    _attr_icon = "mdi:calendar-clock"
    _attr_native_unit_of_measurement = "workouts"
    _unrecorded_attributes = frozenset({"workouts"})

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator, entry, "on_this_day")

    @property
    def _workouts(self) -> list[dict[str, Any]]:
        return on_this_day(self.coordinator.store.by_date, dt_util.now().date())

    @property
    def native_value(self) -> int:
        return len(self._workouts)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        workouts = self._workouts
        return {
            "date": dt_util.now().date().isoformat(),
            "years": len({w["year"] for w in workouts}),
            "workouts": workouts,
        }


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BtwbConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    async_add_entities([OnThisDaySensor(entry.runtime_data, entry)])
