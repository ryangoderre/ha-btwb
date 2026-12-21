from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util, slugify

from . import BtwbConfigEntry
from .const import DATA_ICONS, FITNESS_CATEGORIES
from .coordinator import FitnessCoordinator, HistoryCoordinator
from .display import on_this_day, session_url
from .entity import BtwbEntity
from .fitness import LEVEL_TYPES, is_pending, level_type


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


class _FitnessBlockSensor(BtwbEntity[FitnessCoordinator], SensorEntity):
    """One block of the Fitness Level overview: overall (slug None) or a category."""

    _kind: str  # "level" or "type"

    def __init__(
        self, coordinator: FitnessCoordinator, entry: ConfigEntry, slug: str | None
    ) -> None:
        key = f"fitness_{self._kind}"
        super().__init__(coordinator, entry, key if slug is None else f"{key}_{slug}")
        self._slug = slug
        self._attr_name = (
            f"Fitness {self._kind}"
            if slug is None
            else f"{FITNESS_CATEGORIES[slug]} {self._kind}"
        )

    @property
    def _block(self) -> dict[str, Any] | None:
        data = self.coordinator.data
        if not data or self._slug is None:
            return data
        return data["categories"].get(self._slug)

    @property
    def _level(self) -> int | None:
        return self._block["level"] if self._block else None

    @property
    def available(self) -> bool:
        return super().available and self._block is not None


class FitnessLevelSensor(_FitnessBlockSensor):
    """The overall Fitness Level or one category's level."""

    _kind = "level"
    _attr_icon = "mdi:arm-flex"
    _attr_state_class = SensorStateClass.MEASUREMENT  # long-term statistics

    @property
    def native_value(self) -> int | None:
        return self._level

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        block = self._block
        if not block:
            return {}
        attrs = {
            "type": level_type(self._level),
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


class FitnessTypeSensor(_FitnessBlockSensor):
    """The animal BTWB shows for a level (Fox ... Dragon), derived from the level."""

    _kind = "type"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = list(LEVEL_TYPES)

    @property
    def native_value(self) -> str | None:
        return level_type(self._level)  # unknown only without a level

    @property
    def icon(self) -> str:
        # btwb:grizzly etc. when the user has made the icon set (see README).
        kind = level_type(self._level)
        if kind and self.hass.data.get(DATA_ICONS):
            return f"btwb:{kind.lower()}"
        return "mdi:paw"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"level": self._level} if self._block else {}


class FitnessResultSensor(BtwbEntity[FitnessCoordinator], SensorEntity):
    """One result card from a category page (e.g. Back Squat): state = its level."""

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
        # None once expired, and while pending (BTWB has no level for it yet).
        return self._card["level"] if self._card else None

    @property
    def icon(self) -> str:
        card = self._card
        return "mdi:timer-sand" if card and is_pending(card) else "mdi:trophy-outline"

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
            "pending": is_pending(card),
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
            *(
                cls(fitness, entry, slug)
                for cls in (FitnessLevelSensor, FitnessTypeSensor)
                for slug in (None, *FITNESS_CATEGORIES)
            ),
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
