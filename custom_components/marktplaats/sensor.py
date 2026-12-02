"""Sensor-platform voor de Marktplaats-integratie."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import MarktplaatsConfigEntry, MarktplaatsCoordinator, price_cents_or_none


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MarktplaatsConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities([MarktplaatsListingsSensor(coordinator, entry)])


class MarktplaatsListingsSensor(CoordinatorEntity[MarktplaatsCoordinator], SensorEntity):
    """Aantal advertenties dat momenteel aan de zoekopdracht voldoet.

    Nieuwe advertenties worden gemeld via het `marktplaats_new_listing` event
    op de HA event bus (zie coordinator.py) - dat event bevat de volledige
    advertentiegegevens en is bedoeld om automations op te bouwen. Deze
    sensor is vooral bedoeld voor dashboards/overzicht.
    """

    _attr_has_entity_name = True
    _attr_translation_key = "matching_listings"
    # Icoon staat in icons.json; state_class zorgt voor langetermijnstatistiek.
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: MarktplaatsCoordinator, entry: MarktplaatsConfigEntry) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_matching_listings"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="Marktplaats.nl (onofficiële integratie)",
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def native_value(self) -> int | None:
        # data is None als de eerste poll mislukte door een 429/5xx-backoff.
        if self.coordinator.data is None:
            return None
        return self.coordinator.data.total_count

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data
        if data is None:
            return {}
        return {
            "new_listings_last_poll": len(data.new_listings),
            "latest_new_listings": [
                {
                    "title": item.get("title"),
                    "price_cents": price_cents_or_none(item),
                    "url": f"https://link.marktplaats.nl/{item.get('itemId')}",
                }
                for item in data.recent_new_listings
            ],
        }
