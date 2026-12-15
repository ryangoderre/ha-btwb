from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util, slugify

from . import BtwbConfigEntry
from .const import FITNESS_CATEGORIES
from .coordinator import FitnessCoordinator, HistoryCoordinator
from .display import on_this_day, session_url
from .entity import BtwbEntity


class OnThisDaySensor(BtwbEntity[HistoryCoordinator], SensorEntity):
    """How many results were logged on today's date in past years.

    The list itself is in the ``workouts`` attribute (newest first) for
    dashboard cards; it is kept out of the recorder.
    """

    _attr_name = "On this day"
    _attr_icon = "mdi:calendar-clock"
    _attr_native_unit_of_measurement = "workouts"
    _unrecorded_attributes = frozenset({"workouts"})

    def __init__(self, coordinator: HistoryCoordinator, entry: ConfigEntry) -> None:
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


class FitnessLevelSensor(BtwbEntity[FitnessCoordinator], SensorEntity):
    """The overall Fitness Level (slug None) or one category's level."""

    _attr_icon = "mdi:arm-flex"
    _attr_state_class = SensorStateClass.MEASUREMENT  # long-term statistics

    def __init__(
        self, coordinator: FitnessCoordinator, entry: ConfigEntry, slug: str | None
    ) -> None:
        super().__init__(
            coordinator, entry, "fitness_level" if slug is None else f"fitness_level_{slug}"
        )
        self._slug = slug
        self._attr_name = (
            "Fitness level" if slug is None else f"{FITNESS_CATEGORIES[slug]} level"
        )

    @property
    def _block(self) -> dict[str, Any] | None:
        data = self.coordinator.data
        if not data or self._slug is None:
            return data
        return data["categories"].get(self._slug)

    @property
    def available(self) -> bool:
        return super().available and self._block is not None

    @property
    def native_value(self) -> int | None:
        return self._block["level"] if self._block else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        block = self._block
        if not block:
            return {}
        attrs = {
            "confidence": block.get("confidence"),
            "change": block.get("change"),
            "change_period": block.get("change_period"),
            "last_updated": self.coordinator.data.get("last_updated"),
        }
        if self._slug is not None:
            current = [r for r in block.get("results", []) if not r["expired"]]
            attrs["results"] = len(current)
            # When the next result stops counting: re-test before then.
            attrs["next_expiry"] = min((r["expires"] for r in current if r["expires"]), default=None)
        return attrs


class FitnessResultSensor(BtwbEntity[FitnessCoordinator], SensorEntity):
    """One result card from a category page (e.g. Back Squat): state = its level."""

    _attr_icon = "mdi:trophy-outline"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(
        self, coordinator: FitnessCoordinator, entry: ConfigEntry, slug: str, name: str
    ) -> None:
        super().__init__(coordinator, entry, f"fitness_result_{slug}_{slugify(name)}")
        self._slug = slug
        self._card_name = name
        self._attr_name = name

    @property
    def _card(self) -> dict[str, Any] | None:
        data = self.coordinator.data
        category = (data or {}).get("categories", {}).get(self._slug, {})
        return next(
            (r for r in category.get("results", []) if r["name"] == self._card_name),
            None,
        )

    @property
    def available(self) -> bool:
        # A card disappears when a different result replaces it.
        return super().available and self._card is not None

    @property
    def native_value(self) -> int | None:
        return self._card["level"] if self._card else None  # None once expired

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        card = self._card
        if not card:
            return {}
        return {
            "category": FITNESS_CATEGORIES[self._slug],
            "score": card["score"],
            "rx": card["rx"],
            "date": card["date"],
            "expires": card["expires"],
            "expired": card["expired"],
            "source_workout": card["source"],
            "change": card["change"],
            "improved": card["improved"],
            "url": session_url(card["session_id"]) if card["session_id"] else None,
        }


def _cards(data: dict[str, Any] | None) -> set[tuple[str, str]]:
    return {
        (slug, r["name"])
        for slug, cat in (data or {}).get("categories", {}).items()
        if slug in FITNESS_CATEGORIES
        for r in cat.get("results", [])
    }


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BtwbConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    history, fitness = entry.runtime_data.history, entry.runtime_data.fitness
    async_add_entities(
        [
            OnThisDaySensor(history, entry),
            FitnessLevelSensor(fitness, entry, None),
            *(FitnessLevelSensor(fitness, entry, slug) for slug in FITNESS_CATEGORIES),
        ]
    )

    # Result cards come and go (a new result replaces another), so add
    # sensors for new ones whenever the Fitness Level is refreshed.
    known: set[tuple[str, str]] = set()

    @callback
    def _add_new_cards() -> None:
        new = _cards(fitness.data) - known
        if new:
            known.update(new)
            async_add_entities(
                FitnessResultSensor(fitness, entry, slug, name) for slug, name in sorted(new)
            )

    _add_new_cards()
    entry.async_on_unload(fitness.async_add_listener(_add_new_cards))
