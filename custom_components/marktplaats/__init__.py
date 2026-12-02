"""De Marktplaats-integratie voor Home Assistant."""

from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady

from .const import (
    CONF_SCAN_INTERVAL_MINUTES,
    DEFAULT_SCAN_INTERVAL_MINUTES,
    MIN_SCAN_INTERVAL_MINUTES,
)
from .coordinator import MarktplaatsConfigEntry, MarktplaatsCoordinator, entry_config

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: MarktplaatsConfigEntry) -> bool:
    interval_minutes = max(
        entry_config(entry).get(CONF_SCAN_INTERVAL_MINUTES) or DEFAULT_SCAN_INTERVAL_MINUTES,
        MIN_SCAN_INTERVAL_MINUTES,
    )
    coordinator = MarktplaatsCoordinator(hass, entry, timedelta(minutes=interval_minutes))
    try:
        await coordinator.async_config_entry_first_refresh()
    except ConfigEntryNotReady:
        if not coordinator.backoff_failures:
            raise
        # Marktplaats remt ons af (429/5xx). Niet via ConfigEntryNotReady laten
        # lopen: HA probeert dan binnen enkele seconden tot ~1,5 minuut opnieuw,
        # precies wat we niet willen. Gewoon opstarten (sensor "niet
        # beschikbaar") en de coordinator na de backoff-tijd laten proberen.
        _LOGGER.warning(
            "Marktplaats-zoekopdracht '%s' start later: %s",
            entry.title,
            coordinator.last_exception,
        )

    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    # Wijzigingen via het tandwiel (options) of "Opnieuw configureren": herladen.
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def _async_update_listener(hass: HomeAssistant, entry: MarktplaatsConfigEntry) -> None:
    # Alleen herladen als titel of instellingen echt veranderd zijn; een losse
    # unique_id-update (options flow) hoeft geen extra herstart te geven.
    if (entry.title, entry_config(entry)) != entry.runtime_data.config_snapshot:
        hass.config_entries.async_schedule_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: MarktplaatsConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
