"""DataUpdateCoordinator voor een enkele Marktplaats-zoekopdracht."""

from __future__ import annotations

import logging
from collections import deque
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from homeassistant.components.notify.const import ATTR_DATA, ATTR_MESSAGE, ATTR_TITLE
from homeassistant.components.notify.const import DOMAIN as NOTIFY_DOMAIN
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from . import api
from .const import (
    CONF_CONDITION,
    CONF_L1_CATEGORY_ID,
    CONF_L2_CATEGORY_ID,
    CONF_MAX_PRICE,
    CONF_MIN_PRICE,
    CONF_NOTIFY_SERVICE,
    CONF_POSTCODE,
    CONF_QUERY,
    CONF_RADIUS_KM,
    CONF_TITLE_ONLY,
    DOMAIN,
    EVENT_NEW_LISTING,
    MAX_BACKOFF_MINUTES,
    MAX_RECENT_NEW_LISTINGS,
    MAX_RETRY_AFTER_MINUTES,
    MAX_SEEN_IDS,
    SEARCH_RESULT_LIMIT,
)

_LOGGER = logging.getLogger(__name__)
STORAGE_VERSION = 1

type MarktplaatsConfigEntry = ConfigEntry["MarktplaatsCoordinator"]


def entry_config(entry: ConfigEntry[Any]) -> dict[str, Any]:
    """De actuele instellingen van een zoekopdracht: data, aangevuld met options.

    Options (het tandwiel) winnen van data. De options flow slaat altijd álle
    OPTION_KEYS op, ook leeggemaakte velden als None, zodat een gewiste
    maximumprijs niet stilletjes terugkomt uit data.
    """
    return {**entry.data, **entry.options}


def compute_backoff(
    normal_interval: timedelta, failures: int, retry_after: float | None
) -> timedelta:
    """Wachttijd tot de volgende poll na `failures` keer achter elkaar 429/5xx.

    Met Retry-After: die waarde volgen, maar nooit sneller dan het normale
    interval (dat minimum is een harde afspraak, zie const.py) en nooit langer
    dan MAX_RETRY_AFTER_MINUTES. Zonder: exponentieel (2x, 4x, 8x het normale
    interval), begrensd op MAX_BACKOFF_MINUTES.
    """
    if retry_after is not None:
        wait = min(timedelta(seconds=retry_after), timedelta(minutes=MAX_RETRY_AFTER_MINUTES))
        return max(wait, normal_interval)
    cap = max(timedelta(minutes=MAX_BACKOFF_MINUTES), normal_interval)
    # Exponent begrenzen, zodat 2**failures niet onnodig groot wordt.
    return min(normal_interval * (1 << min(failures, 16)), cap)


@dataclass
class MarktplaatsData:
    """Resultaat van een enkele pollronde."""

    # Marktplaats' eigen totalResultCount, NIET len(all_listings) - dat laatste
    # is altijd afgekapt op SEARCH_RESULT_LIMIT en zou het werkelijke aantal
    # bij een brede zoekterm ernstig te laag weergeven.
    total_count: int
    new_listings: list[dict[str, Any]] = field(default_factory=list)
    all_listings: list[dict[str, Any]] = field(default_factory=list)
    # De laatst gevonden nieuwe advertenties over meerdere polls heen (nieuwste
    # eerst), zodat het sensor-attribuut niet na elke lege poll leeg raakt.
    recent_new_listings: list[dict[str, Any]] = field(default_factory=list)


def price_cents_or_none(item: dict[str, Any]) -> int | None:
    """Geeft de vraagprijs in centen, of None als er geen echte prijs is.

    Bij o.a. priceType "SEE_DESCRIPTION" en "FAST_BID" stuurt de API
    priceCents 0 mee (live geverifieerd 2026-12-02); dat is geen prijs van
    nul euro, dus dan geven we None terug.
    """
    price_info = item.get("priceInfo") or {}
    price_cents = price_info.get("priceCents")
    if not isinstance(price_cents, int) or price_cents <= 0:
        return None
    return price_cents


def _first_image_url(item: dict[str, Any]) -> str | None:
    image_urls = item.get("imageUrls") or []
    if not image_urls:
        return None
    url = image_urls[0]
    return f"https:{url}" if url.startswith("//") else url


def _format_price(item: dict[str, Any]) -> str | None:
    # priceType (bv. "SEE_DESCRIPTION", "ON_REQUEST") is nooit empirisch
    # geverifieerd als vaste enum-lijst (zie const.py's CONDITIONS-commentaar
    # voor wat hier wel geverifieerd is), dus alleen de wel-geverifieerde
    # priceCents wordt getoond - liever geen prijs dan een geraden label.
    price_cents = price_cents_or_none(item)
    if price_cents is None:
        return None
    return f"€ {price_cents / 100:.2f}".replace(".", ",")


def _build_notify_payload(item: dict[str, Any]) -> dict[str, Any]:
    """Bouwt de payload voor een klassieke notify-service uit een advertentie.

    Zet zowel "url" (de sleutel die de iOS Companion App leest) als
    "clickAction" (het Android-equivalent - los, niet-uitwisselbaar veld,
    empirisch geverifieerd via companion.home-assistant.io/docs/notifications/
    notifications-basic) op dezelfde advertentielink, zodat tikken op de
    melding de advertentie opent ongeacht op welk platform de geconfigureerde
    notify-service daadwerkelijk uitkomt (de integratie weet dat zelf niet -
    de gebruiker vult alleen een servicenaam in).
    """
    price = _format_price(item)
    location = (item.get("location") or {}).get("cityName")
    subtitle = " · ".join(part for part in (price, location) if part)
    url = f"https://link.marktplaats.nl/{item.get('itemId')}"

    payload: dict[str, Any] = {
        ATTR_TITLE: item.get("title"),
        ATTR_MESSAGE: "\n".join(line for line in (subtitle, url) if line),
    }
    data: dict[str, Any] = {"url": url, "clickAction": url}
    image_url = _first_image_url(item)
    if image_url:
        data["image"] = image_url
    payload[ATTR_DATA] = data
    return payload


class MarktplaatsCoordinator(DataUpdateCoordinator[MarktplaatsData]):
    """Poll een enkele opgeslagen zoekopdracht en meld nieuwe advertenties."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: MarktplaatsConfigEntry,
        update_interval: timedelta,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_{entry.entry_id}",
            update_interval=update_interval,
        )
        self.entry = entry
        # Het ingestelde interval; update_interval zelf wordt tijdelijk
        # verhoogd zolang Marktplaats ons afremt (zie compute_backoff).
        self.normal_interval = update_interval
        # Instellingen waarmee deze coordinator draait; de update-listener in
        # __init__.py herlaadt alleen als die echt veranderd zijn.
        self.config_snapshot = (entry.title, entry_config(entry))
        # Aantal polls op rij dat met 429/5xx mislukte; 0 = geen backoff.
        self.backoff_failures = 0
        self._session = async_get_clientsession(hass)
        self._store: Store[list[str]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}_{entry.entry_id}_seen"
        )
        # dict i.p.v. set: behoudt de volgorde waarin ID's gezien zijn, zodat
        # de oudste ID's weggegooid kunnen worden (zie MAX_SEEN_IDS).
        self._seen_ids: dict[str, None] | None = None
        self._recent_new: deque[dict[str, Any]] = deque(maxlen=MAX_RECENT_NEW_LISTINGS)
        # Blijft None totdat de opslag voor het eerst gelezen is; onderscheidt
        # "nooit eerder gepolld" (geen storage-bestand) van "wel eerder
        # gepolld, toen waren er gewoon 0 advertenties" (leeg bestand). Zonder
        # dit onderscheid zou de allereerste poll van een nieuwe zoekopdracht
        # in een keer tot wel 30 "nieuwe advertentie"-meldingen leiden voor
        # advertenties die er allang stonden.
        self._is_new_search: bool | None = None

    async def _async_load_seen_ids(self) -> dict[str, None]:
        if self._seen_ids is None:
            stored = await self._store.async_load()
            self._is_new_search = stored is None
            self._seen_ids = dict.fromkeys(stored or [])
        return self._seen_ids

    async def _async_update_data(self) -> MarktplaatsData:
        seen_ids = await self._async_load_seen_ids()

        entry_data = entry_config(self.entry)
        try:
            listings, total_result_count = await api.fetch_listings(
                self._session,
                entry_data[CONF_QUERY],
                entry_data[CONF_POSTCODE],
                entry_data[CONF_RADIUS_KM],
                limit=SEARCH_RESULT_LIMIT,
                title_only=entry_data.get(CONF_TITLE_ONLY, False),
                min_price=entry_data.get(CONF_MIN_PRICE),
                max_price=entry_data.get(CONF_MAX_PRICE),
                condition=entry_data.get(CONF_CONDITION),
                l1_category_id=entry_data.get(CONF_L1_CATEGORY_ID),
                l2_category_id=entry_data.get(CONF_L2_CATEGORY_ID),
            )
        except api.MarktplaatsBackoffError as err:
            self.backoff_failures += 1
            self.update_interval = compute_backoff(
                self.normal_interval, self.backoff_failures, err.retry_after
            )
            minutes = round(self.update_interval.total_seconds() / 60)
            # UpdateFailed geeft één nette logregel (geen stacktrace); de
            # coordinator logt pas weer als het herstelt.
            raise UpdateFailed(f"{err}; volgende poging over {minutes} minuten") from err
        except api.MarktplaatsApiError as err:
            self._reset_backoff()
            raise UpdateFailed(str(err)) from err

        if self.backoff_failures:
            _LOGGER.info("Marktplaats reageert weer normaal voor '%s'", entry_data[CONF_QUERY])
        self._reset_backoff()

        if self._is_new_search:
            # Eerste poll ooit voor deze zoekopdracht: dit is de baseline,
            # geen van deze bestaande advertenties is "nieuw".
            new_listings: list[dict[str, Any]] = []
            self._is_new_search = False
        else:
            new_listings = [item for item in listings if item.get("itemId") not in seen_ids]

        notify_service = entry_data.get(CONF_NOTIFY_SERVICE)
        for item in new_listings:
            price_info = item.get("priceInfo") or {}
            self.hass.bus.async_fire(
                EVENT_NEW_LISTING,
                {
                    "entry_id": self.entry.entry_id,
                    "query": entry_data[CONF_QUERY],
                    "item_id": item.get("itemId"),
                    "title": item.get("title"),
                    "price_cents": price_cents_or_none(item),
                    "price_type": price_info.get("priceType"),
                    "url": f"https://link.marktplaats.nl/{item.get('itemId')}",
                    "location": (item.get("location") or {}).get("cityName"),
                    "image_url": _first_image_url(item),
                },
            )
            if notify_service:
                await self._async_notify(notify_service, item)

        # Nieuwste eerst bewaren voor het sensor-attribuut.
        self._recent_new.extendleft(reversed(new_listings))

        for item in listings:
            item_id = item.get("itemId")
            if item_id is not None:
                # Opnieuw invoegen zet het ID achteraan (= recent gezien).
                seen_ids.pop(item_id, None)
                seen_ids[item_id] = None
        # Begrens de opslag: alleen de meest recent geziene ID's bewaren.
        for old_id in list(seen_ids)[: max(len(seen_ids) - MAX_SEEN_IDS, 0)]:
            del seen_ids[old_id]
        await self._store.async_save(list(seen_ids))

        return MarktplaatsData(
            total_count=total_result_count,
            new_listings=new_listings,
            all_listings=listings,
            recent_new_listings=list(self._recent_new),
        )

    def _reset_backoff(self) -> None:
        self.backoff_failures = 0
        self.update_interval = self.normal_interval

    async def _async_notify(self, service_name: str, item: dict[str, Any]) -> None:
        """Stuurt een pushmelding voor één nieuwe advertentie.

        Roept bewust de klassieke, per-doel notify-service aan (bv.
        "mobile_app_telefoon") in plaats van de moderne entity-gebaseerde
        notify.send_message - alleen die klassieke variant accepteert nog een
        "data"-veld, nodig om de foto als bijlage mee te sturen (zie
        CONF_NOTIFY_SERVICE in const.py). Fouten (bv. een niet-bestaande of
        inmiddels verwijderde service) worden alleen gelogd, niet
        doorgegeven - een mislukte melding mag de poll zelf niet laten
        mislukken (de sensor/het event zijn dan nog steeds bijgewerkt).
        """
        try:
            await self.hass.services.async_call(
                NOTIFY_DOMAIN,
                service_name,
                _build_notify_payload(item),
                blocking=True,
            )
        except HomeAssistantError as err:
            _LOGGER.warning(
                "Kon geen melding sturen via notify.%s voor advertentie %s: %s",
                service_name,
                item.get("itemId"),
                err,
            )
