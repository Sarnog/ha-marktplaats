"""Config flow-tests tegen een echte HA-testinstantie."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.marktplaats import api
from custom_components.marktplaats.config_flow import _build_unique_id
from custom_components.marktplaats.const import DOMAIN

from .conftest import ENTRY_DATA

USER_INPUT = {"query": "fiets", "postcode": "3511AA", "radius_km": 25}


async def test_user_flow_creates_entry(hass: HomeAssistant, mock_fetch: AsyncMock) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM

    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "fiets"
    assert result["data"]["postcode"] == "3511AA"


@pytest.mark.parametrize(
    ("side_effect", "error"),
    [
        (api.MarktplaatsApiError("captcha"), "cannot_connect"),
        (RuntimeError("iets onverwachts"), "unknown"),
    ],
)
async def test_user_flow_errors_show_form_instead_of_crash(
    hass: HomeAssistant, side_effect: Exception, error: str
) -> None:
    with patch(
        "custom_components.marktplaats.api.fetch_listings",
        new_callable=AsyncMock,
        side_effect=side_effect,
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}


async def test_user_flow_rejects_min_price_above_max(
    hass: HomeAssistant, mock_fetch: AsyncMock
) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**USER_INPUT, "min_price": 100, "max_price": 50}
    )

    assert result["errors"] == {"base": "min_price_above_max"}
    mock_fetch.assert_not_called()


async def test_user_flow_aborts_on_duplicate(hass: HomeAssistant, mock_fetch: AsyncMock) -> None:
    for _ in range(2):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reconfigure_to_existing_search_shows_error(
    hass: HomeAssistant, mock_fetch: AsyncMock
) -> None:
    other = {**ENTRY_DATA, "query": "lego"}
    existing = MockConfigEntry(
        domain=DOMAIN, data=ENTRY_DATA, unique_id=_build_unique_id(ENTRY_DATA)
    )
    existing.add_to_hass(hass)
    entry = MockConfigEntry(domain=DOMAIN, data=other, unique_id=_build_unique_id(other))
    entry.add_to_hass(hass)

    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "already_configured"}


async def test_reconfigure_updates_entry(hass: HomeAssistant, mock_fetch: AsyncMock) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN, data=ENTRY_DATA, unique_id=_build_unique_id(ENTRY_DATA), title="fiets"
    )
    entry.add_to_hass(hass)

    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**USER_INPUT, "query": "racefiets"}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data["query"] == "racefiets"
    assert entry.title == "racefiets"
