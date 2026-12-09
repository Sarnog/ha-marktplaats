"""Options flow (het tandwiel) en reconfigure tegen een echte HA-testinstantie."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import Event, HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.storage import Store
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.marktplaats import api
from custom_components.marktplaats.config_flow import _build_unique_id
from custom_components.marktplaats.const import DOMAIN, EVENT_NEW_LISTING
from custom_components.marktplaats.coordinator import STORAGE_VERSION

from .conftest import ENTRY_DATA, make_listing

OPTIONS_INPUT: dict[str, Any] = {
    "title_only": False,
    "radius_km": 25,
    "scan_interval_minutes": 15,
}


async def _setup(hass: HomeAssistant, data: dict[str, Any] | None = None) -> MockConfigEntry:
    data = data or ENTRY_DATA
    entry = MockConfigEntry(
        domain=DOMAIN, data=data, title="fiets", unique_id=_build_unique_id(data)
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _store(hass: HomeAssistant, entry: MockConfigEntry) -> Store[list[str]]:
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}_{entry.entry_id}_seen")


async def _configure_options(
    hass: HomeAssistant, entry: MockConfigEntry, user_input: dict[str, Any]
) -> Any:
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"
    result = await hass.config_entries.options.async_configure(result["flow_id"], user_input)
    await hass.async_block_till_done()
    return result


async def test_options_change_interval_keeps_entity_and_seen_listings(
    hass: HomeAssistant, mock_fetch: AsyncMock
) -> None:
    entry = await _setup(hass)
    registry = er.async_get(hass)
    entity_id = next(iter(hass.states.async_entity_ids("sensor")))
    unique_id_before = entry.unique_id
    assert await _store(hass, entry).async_load() is not None

    result = await _configure_options(hass, entry, {**OPTIONS_INPUT, "scan_interval_minutes": 60})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["scan_interval_minutes"] == 60
    assert entry.state is ConfigEntryState.LOADED
    # Herladen met het nieuwe interval.
    assert entry.runtime_data.update_interval.total_seconds() == 3600
    # Zelfde entity (dus historie blijft), zelfde zoekopdracht, opslag intact.
    assert registry.async_get(entity_id) is not None
    assert hass.states.get(entity_id) is not None
    assert entry.unique_id == unique_id_before
    assert await _store(hass, entry).async_load() == ["m1", "m2"]


async def test_options_change_max_price_is_used_and_resets_seen_listings(
    hass: HomeAssistant, mock_fetch: AsyncMock
) -> None:
    entry = await _setup(hass, {**ENTRY_DATA, "max_price": 500.0})
    entity_id = next(iter(hass.states.async_entity_ids("sensor")))

    events: list[Event] = []
    hass.bus.async_listen(EVENT_NEW_LISTING, events.append)
    # Bij de nieuwe maxprijs horen andere advertenties dan de geziene m1/m2.
    mock_fetch.return_value = ([make_listing("m3"), make_listing("m4")], 2)

    result = await _configure_options(hass, entry, {**OPTIONS_INPUT, "max_price": 300})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    # Nieuwe criteria: schone nulmeting, dus geen meldingen voor m3/m4.
    assert events == []
    assert await _store(hass, entry).async_load() == ["m3", "m4"]
    assert entry.options["max_price"] == 300
    assert entry.unique_id == _build_unique_id({**ENTRY_DATA, "max_price": 300.0})
    # De nieuwe maxprijs gaat naar de API.
    assert mock_fetch.call_args.kwargs["max_price"] == 300
    assert hass.states.get(entity_id) is not None


async def test_options_clearing_max_price_overrides_data(
    hass: HomeAssistant, mock_fetch: AsyncMock
) -> None:
    entry = await _setup(hass, {**ENTRY_DATA, "max_price": 500.0})

    # Veld leeggemaakt in de UI: de sleutel ontbreekt in de invoer.
    await _configure_options(hass, entry, OPTIONS_INPUT)

    assert entry.options["max_price"] is None
    assert mock_fetch.call_args.kwargs["max_price"] is None


async def test_options_form_shows_current_values(
    hass: HomeAssistant, mock_fetch: AsyncMock
) -> None:
    entry = await _setup(hass, {**ENTRY_DATA, "max_price": 500.0})

    result = await hass.config_entries.options.async_init(entry.entry_id)

    schema = result["data_schema"].schema
    suggested = {
        str(key): key.description.get("suggested_value") for key in schema if key.description
    }
    assert suggested["max_price"] == 500.0
    assert suggested["scan_interval_minutes"] == 15
    # Zoekterm en postcode horen niet in het tandwiel.
    assert "query" not in {str(key) for key in schema}
    assert "postcode" not in {str(key) for key in schema}


async def test_options_rejects_interval_below_minimum(
    hass: HomeAssistant, mock_fetch: AsyncMock
) -> None:
    entry = await _setup(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)

    try:
        await hass.config_entries.options.async_configure(
            result["flow_id"], {**OPTIONS_INPUT, "scan_interval_minutes": 5}
        )
    except Exception as err:  # noqa: BLE001 - vol.Invalid-variant verschilt per HA-versie
        assert "scan_interval_minutes" in str(err)
    else:
        raise AssertionError("Een interval onder de 15 minuten werd geaccepteerd")


async def test_options_conflict_with_other_search_shows_error(
    hass: HomeAssistant, mock_fetch: AsyncMock
) -> None:
    other_data = {**ENTRY_DATA, "max_price": 300.0}
    MockConfigEntry(
        domain=DOMAIN, data=other_data, unique_id=_build_unique_id(other_data)
    ).add_to_hass(hass)
    entry = await _setup(hass)

    result = await _configure_options(hass, entry, {**OPTIONS_INPUT, "max_price": 300})

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "already_configured"}
    assert entry.options == {}


async def test_options_rate_limited_shows_error(hass: HomeAssistant, mock_fetch: AsyncMock) -> None:
    entry = await _setup(hass)
    mock_fetch.side_effect = api.MarktplaatsBackoffError(429, None)

    result = await _configure_options(hass, entry, {**OPTIONS_INPUT, "max_price": 300})

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "rate_limited"}


async def test_reconfigure_after_options_clears_options(
    hass: HomeAssistant, mock_fetch: AsyncMock
) -> None:
    entry = await _setup(hass)
    await _configure_options(hass, entry, {**OPTIONS_INPUT, "scan_interval_minutes": 60})

    result = await entry.start_reconfigure_flow(hass)
    # Het formulier toont de waarden uit het tandwiel.
    suggested = {
        str(key): key.description.get("suggested_value")
        for key in result["data_schema"].schema
        if key.description
    }
    assert suggested["scan_interval_minutes"] == 60

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"query": "racefiets", "postcode": "3511AA", "radius_km": 25, "scan_interval_minutes": 30},
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.options == {}
    assert entry.data["scan_interval_minutes"] == 30
    assert entry.title == "racefiets"
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.update_interval.total_seconds() == 1800
