from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from . import BtwbConfigEntry
from .coordinator import HistoryCoordinator
from .display import event_description
from .entity import BtwbEntity


def _event(r: dict[str, Any]) -> CalendarEvent:
    d = date.fromisoformat(r["date"])
    return CalendarEvent(
        start=d,
        end=d + timedelta(days=1),  # all-day events end the next day
        summary=r["workout"],
        description=event_description(r),
        # Session IDs are unique; apps that key events by uid (e.g. the
        # iOS/macOS calendar widget) otherwise draw same-day events twice.
        uid=r["id"],
    )


class BtwbWorkoutsCalendar(BtwbEntity[HistoryCoordinator], CalendarEntity):
    """Every logged result as an all-day event, served from local storage."""

    _attr_name = "Workouts"
    _attr_icon = "mdi:weight-lifter"

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator, entry, "workouts")

    @property
    def event(self) -> CalendarEvent | None:
        """Today's first result: there are never upcoming ones."""
        today = self.coordinator.store.by_date.get(dt_util.now().date().isoformat())
        return _event(today[0]) if today else None

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        by_date = self.coordinator.store.by_date
        day = dt_util.as_local(start_date).date()
        # The end of the range is exclusive.
        last = (dt_util.as_local(end_date) - timedelta(microseconds=1)).date()
        if by_date:
            # Clamp open-ended queries (e.g. "all events") to the stored range.
            day = max(day, date.fromisoformat(min(by_date)))
            last = min(last, date.fromisoformat(max(by_date)))
        events: list[CalendarEvent] = []
        while day <= last:
            events.extend(_event(r) for r in by_date.get(day.isoformat(), []))
            day += timedelta(days=1)
        return events


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BtwbConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    async_add_entities([BtwbWorkoutsCalendar(entry.runtime_data.history, entry)])
