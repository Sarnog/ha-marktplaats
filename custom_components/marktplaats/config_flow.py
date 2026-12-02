"""Config flow voor de Marktplaats-integratie."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store

from . import api
from .const import (
    CONDITIONS,
    CONF_CONDITION,
    CONF_L1_CATEGORY_ID,
    CONF_L2_CATEGORY_ID,
    CONF_MAX_PRICE,
    CONF_MIN_PRICE,
    CONF_NOTIFY_SERVICE,
    CONF_POSTCODE,
    CONF_QUERY,
    CONF_RADIUS_KM,
    CONF_SCAN_INTERVAL_MINUTES,
    CONF_TITLE_ONLY,
    DEFAULT_RADIUS_KM,
    DEFAULT_SCAN_INTERVAL_MINUTES,
    DOMAIN,
    MIN_SCAN_INTERVAL_MINUTES,
    OPTION_KEYS,
)
from .coordinator import STORAGE_VERSION, entry_config

_LOGGER = logging.getLogger(__name__)

CONF_NAME = "name"


class InvalidPriceRange(Exception):
    """Minimumprijs is hoger dan de maximumprijs."""


class UniqueIdConflict(Exception):
    """Een identieke zoekopdracht bestaat al in een andere config entry."""


CONDITION_SELECTOR = selector.SelectSelector(
    selector.SelectSelectorConfig(
        options=list(CONDITIONS),
        mode=selector.SelectSelectorMode.DROPDOWN,
        translation_key="condition",
    )
)

DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_QUERY): str,
        vol.Optional(CONF_TITLE_ONLY, default=False): bool,
        vol.Optional(CONF_NAME): str,
        vol.Optional(CONF_POSTCODE, default=""): str,
        vol.Optional(CONF_RADIUS_KM, default=DEFAULT_RADIUS_KM): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=200)
        ),
        vol.Optional(CONF_MIN_PRICE): vol.Coerce(float),
        vol.Optional(CONF_MAX_PRICE): vol.Coerce(float),
        vol.Optional(CONF_CONDITION): CONDITION_SELECTOR,
        vol.Optional(CONF_L1_CATEGORY_ID): vol.Coerce(int),
        vol.Optional(CONF_L2_CATEGORY_ID): vol.Coerce(int),
        vol.Optional(CONF_SCAN_INTERVAL_MINUTES, default=DEFAULT_SCAN_INTERVAL_MINUTES): vol.All(
            vol.Coerce(int), vol.Range(min=MIN_SCAN_INTERVAL_MINUTES)
        ),
        vol.Optional(CONF_NOTIFY_SERVICE): str,
    }
)


# Het tandwiel toont alleen de aanpasbare instellingen (OPTION_KEYS); zelfde
# validatie als bij het toevoegen, zodat bv. het minimuminterval overal geldt.
OPTIONS_SCHEMA = vol.Schema(
    {key: value for key, value in DATA_SCHEMA.schema.items() if key in OPTION_KEYS}
)


def _build_unique_id(data: dict[str, Any]) -> str:
    """Stabiele identifier voor een zoekopdracht, zodat identieke zoekopdrachten
    niet twee keer toegevoegd kunnen worden maar variaties op dezelfde
    zoekterm (andere filters) wel apart mogen bestaan."""
    parts = [
        data[CONF_QUERY].strip().lower(),
        str(data.get(CONF_TITLE_ONLY, False)),
        data[CONF_POSTCODE],
        str(data[CONF_RADIUS_KM]),
        str(data.get(CONF_MIN_PRICE)),
        str(data.get(CONF_MAX_PRICE)),
        str(data.get(CONF_CONDITION)),
        str(data.get(CONF_L1_CATEGORY_ID)),
        str(data.get(CONF_L2_CATEGORY_ID)),
    ]
    return "|".join(parts)


def _normalize_notify_service(value: str) -> str:
    """Verdraagt de veelgemaakte fout om de volledige "notify.xxx" in te
    vullen i.p.v. alleen de servicenaam die hass.services.async_call
    verwacht."""
    return value.strip().removeprefix("notify.")


async def _async_reset_seen_listings(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Wist de opgeslagen 'geziene advertenties' voor een config entry.

    Gebruikt dezelfde opslagsleutel als MarktplaatsCoordinator (zie
    coordinator.py), zodat de eerstvolgende poll na een reconfigure met
    gewijzigde zoekcriteria een schone baseline krijgt in plaats van alle
    huidige treffers als "nieuw" te melden.
    """
    store: Store[list[str]] = Store(hass, STORAGE_VERSION, f"{DOMAIN}_{entry.entry_id}_seen")
    await store.async_remove()


async def _async_validate_and_resolve(
    hass: HomeAssistant, user_input: dict[str, Any]
) -> dict[str, Any]:
    """Vult data aan (postcode-resolutie) en test de zoekopdracht live."""
    data = {k: v for k, v in user_input.items() if k != CONF_NAME}

    min_price = data.get(CONF_MIN_PRICE)
    max_price = data.get(CONF_MAX_PRICE)
    if min_price is not None and max_price is not None and min_price > max_price:
        raise InvalidPriceRange
    session = async_get_clientsession(hass)

    if notify_service := data.get(CONF_NOTIFY_SERVICE):
        data[CONF_NOTIFY_SERVICE] = _normalize_notify_service(notify_service)

    postcode = data.get(CONF_POSTCODE) or ""
    if not postcode:
        postcode = await api.resolve_postcode_from_latlon(
            session, hass.config.latitude, hass.config.longitude
        )
    data[CONF_POSTCODE] = postcode

    # Test-call: bevestigt dat de combinatie van zoekterm/postcode/filters
    # daadwerkelijk werkt voordat de config entry aangemaakt/aangepast wordt.
    await api.fetch_listings(
        session,
        data[CONF_QUERY],
        postcode,
        data[CONF_RADIUS_KM],
        limit=1,
        title_only=data.get(CONF_TITLE_ONLY, False),
        min_price=data.get(CONF_MIN_PRICE),
        max_price=data.get(CONF_MAX_PRICE),
        condition=data.get(CONF_CONDITION),
        l1_category_id=data.get(CONF_L1_CATEGORY_ID),
        l2_category_id=data.get(CONF_L2_CATEGORY_ID),
    )
    return data


async def _async_try_validate(
    hass: HomeAssistant, user_input: dict[str, Any], errors: dict[str, str]
) -> dict[str, Any] | None:
    """Valideert de invoer; vult `errors` en geeft None terug bij een fout."""
    try:
        return await _async_validate_and_resolve(hass, user_input)
    except InvalidPriceRange:
        errors["base"] = "min_price_above_max"
    except api.PostcodeResolutionError:
        errors["base"] = "postcode_resolution_failed"
    except api.MarktplaatsBackoffError:
        # 429/5xx: Marktplaats vraagt ons even te wachten.
        errors["base"] = "rate_limited"
    except api.MarktplaatsApiError:
        errors["base"] = "cannot_connect"
    except Exception:  # noqa: BLE001 - laatste vangnet, nooit een crash in de UI
        _LOGGER.exception("Onverwachte fout bij het controleren van de zoekopdracht")
        errors["base"] = "unknown"
    return None


async def _async_apply_new_unique_id(
    hass: HomeAssistant, entry: ConfigEntry, new_config: dict[str, Any]
) -> str:
    """Controleert de unique_id van gewijzigde zoekcriteria.

    Gooit UniqueIdConflict als een ANDERE entry al exact deze zoekopdracht
    heeft. Zijn de zoekcriteria echt gewijzigd, dan wordt de "geziene
    advertenties"-opslag gewist: anders zou de eerstvolgende poll alle huidige
    treffers van de nieuwe zoekopdracht als "nieuw" melden. Alleen interval of
    notify aanpassen verandert de unique_id niet en houdt de opslag dus intact.
    """
    unique_id = _build_unique_id(new_config)
    for other in hass.config_entries.async_entries(DOMAIN):
        if other.entry_id != entry.entry_id and other.unique_id == unique_id:
            raise UniqueIdConflict
    if unique_id != entry.unique_id:
        await _async_reset_seen_listings(hass, entry)
    return unique_id


class MarktplaatsConfigFlow(ConfigFlow, domain=DOMAIN):
    """Config flow: een enkele Marktplaats-zoekopdracht per config entry."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> MarktplaatsOptionsFlow:
        return MarktplaatsOptionsFlow(config_entry)

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            resolved = await _async_try_validate(self.hass, user_input, errors)
            if resolved is not None:
                await self.async_set_unique_id(_build_unique_id(resolved))
                self._abort_if_unique_id_configured()
                title = user_input.get(CONF_NAME) or resolved[CONF_QUERY]
                return self.async_create_entry(title=title, data=resolved)

        return self.async_show_form(step_id="user", data_schema=DATA_SCHEMA, errors=errors)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        reconfigure_entry = self._get_reconfigure_entry()

        if user_input is not None:
            resolved = await _async_try_validate(self.hass, user_input, errors)
            if resolved is not None:
                # Let op: geen self._abort_if_unique_id_mismatch() hier. Die
                # is bedoeld voor een vaste identiteit (bv. een serienummer) en
                # zou elke wijziging van zoekterm/filters blokkeren - precies
                # wat je via reconfigure wilt kunnen aanpassen.
                try:
                    unique_id = await _async_apply_new_unique_id(
                        self.hass, reconfigure_entry, resolved
                    )
                except UniqueIdConflict:
                    errors["base"] = "already_configured"
                else:
                    # Reconfigure toont álle velden, dus alles gaat naar data
                    # en de options (tandwiel) worden leeggemaakt. Geen
                    # async_update_reload_and_abort: de update-listener in
                    # __init__.py herlaadt al, anders zou dat dubbel gebeuren.
                    self.hass.config_entries.async_update_entry(
                        reconfigure_entry,
                        title=user_input.get(CONF_NAME) or resolved[CONF_QUERY],
                        data=resolved,
                        options={},
                        unique_id=unique_id,
                    )
                    return self.async_abort(reason="reconfigure_successful")

        suggested = {**entry_config(reconfigure_entry), CONF_NAME: reconfigure_entry.title}
        schema = self.add_suggested_values_to_schema(DATA_SCHEMA, suggested)
        return self.async_show_form(step_id="reconfigure", data_schema=schema, errors=errors)


class MarktplaatsOptionsFlow(OptionsFlow):
    """Het tandwiel: interval, prijzen en filters aanpassen zonder opnieuw toe te voegen.

    De entity (en dus de sensorhistorie) blijft gewoon bestaan; de integratie
    wordt alleen herladen met de nieuwe instellingen.
    """

    def __init__(self, config_entry: ConfigEntry) -> None:
        # Eigen attribuut i.p.v. self.config_entry: die property bestaat pas
        # sinds HA 2024.12, en zelf zetten is daar juist deprecated. Zo werkt
        # het op 2024.11 (onze minimumversie) én nieuwer.
        self._entry = config_entry

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        current = entry_config(self._entry)

        if user_input is not None:
            # Leeggemaakte optionele velden ontbreken in user_input; expliciet
            # None maken, anders blijft de oude waarde uit data gelden.
            new_options = {key: user_input.get(key) for key in OPTION_KEYS}
            resolved = await _async_try_validate(self.hass, {**current, **new_options}, errors)
            if resolved is not None:
                try:
                    unique_id = await _async_apply_new_unique_id(self.hass, self._entry, resolved)
                except UniqueIdConflict:
                    errors["base"] = "already_configured"
                else:
                    if unique_id != self._entry.unique_id:
                        self.hass.config_entries.async_update_entry(
                            self._entry, unique_id=unique_id
                        )
                    return self.async_create_entry(
                        data={key: resolved.get(key) for key in OPTION_KEYS}
                    )

        schema = self.add_suggested_values_to_schema(OPTIONS_SCHEMA, current)
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)
