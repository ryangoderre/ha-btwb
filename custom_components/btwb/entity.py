from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import BASE_URL, DOMAIN, NAME
from .coordinator import BtwbCoordinator


class BtwbEntity(CoordinatorEntity[BtwbCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: BtwbCoordinator, entry: ConfigEntry, key: str):
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.unique_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="BTWB",  # entity ids become calendar.btwb_workouts etc.
            manufacturer=NAME,
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=f"{BASE_URL}/members/{entry.unique_id}",
        )
