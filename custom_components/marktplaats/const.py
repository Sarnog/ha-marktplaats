"""Constanten voor de Marktplaats-integratie.

Constants for the Marktplaats integration.
"""

from __future__ import annotations

import aiohttp

DOMAIN = "marktplaats"

API_URL = "https://www.marktplaats.nl/lrp/api/search"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/reverse"
# Nominatim's gebruiksvoorwaarden vereisen een identificerende User-Agent.
NOMINATIM_USER_AGENT = "ha-marktplaats (github.com/Sarnog/ha-marktplaats)"

REQUEST_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json",
}
# Maximale wachttijd per HTTP-verzoek in seconden.
REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=30)
# searchType van "lijkt op"-opvultreffers die niet echt aan de zoekterm voldoen.
SEARCH_TYPE_SIMILAR = "kNN"

# Marktplaats' interne conditie-attribuut-ID's (empirisch geverifieerd tijdens
# de PoC: elke waarde geeft alleen advertenties met die exacte conditie terug).
CONDITIONS: dict[str, int] = {
    "nieuw": 30,
    "zo_goed_als_nieuw": 31,
    "gebruikt": 32,
    "refurbished": 14050,
    "niet_werkend": 13940,
}

CONF_QUERY = "query"
# Marktplaats' zoek-API kan de zoekterm tegen alleen de titel matchen, of tegen
# titel EN advertentietekst (querystring-param searchInTitleAndDescription; het
# is exact de "Ook in advertentietekst zoeken"-optie op marktplaats.nl zelf).
# Standaard (False) zoekt in beide - het bredere, historische gedrag; True
# beperkt tot alleen de titel voor strakkere, maar minder, treffers.
CONF_TITLE_ONLY = "title_only"
CONF_POSTCODE = "postcode"
CONF_RADIUS_KM = "radius_km"
CONF_MIN_PRICE = "min_price"
CONF_MAX_PRICE = "max_price"
CONF_CONDITION = "condition"
CONF_L1_CATEGORY_ID = "l1_category_id"
CONF_L2_CATEGORY_ID = "l2_category_id"
CONF_SCAN_INTERVAL_MINUTES = "scan_interval_minutes"
# Bewust een losse notify-SERVICEnaam (bv. "mobile_app_telefoon"), geen
# entity_id via een EntitySelector: de moderne, entity-gebaseerde
# notify.send_message-service accepteert geen "data"-veld meer (empirisch
# geverifieerd tegen HA 2026.7.3 - vol.Invalid: "extra keys not allowed"),
# dus daarmee is een foto-bijlage niet mogelijk. Alleen de klassieke,
# per-doel notify-service (zoals mobile_app nog steeds registreert náást
# zijn entity) accepteert "data" en kan zo een foto meesturen.
CONF_NOTIFY_SERVICE = "notify_service"

DEFAULT_RADIUS_KM = 25
DEFAULT_SCAN_INTERVAL_MINUTES = 15
# Marktplaats blokkeert bekende scrapers op IP-niveau en hun voorwaarden
# verbieden systematisch/herhaald opvragen zonder toestemming - dit minimum
# geldt altijd, ook als een gebruiker een lagere waarde configureert.
MIN_SCAN_INTERVAL_MINUTES = 15

# Afremmen bij HTTP 429/5xx (zie coordinator.compute_backoff): zonder
# Retry-After verdubbelt de wachttijd per mislukte poll (2x, 4x, 8x het
# normale interval), tot maximaal MAX_BACKOFF_MINUTES. Een Retry-After van
# Marktplaats wordt gevolgd, maar nooit korter dan het normale interval en
# nooit langer dan MAX_RETRY_AFTER_MINUTES.
MAX_BACKOFF_MINUTES = 240
MAX_RETRY_AFTER_MINUTES = 24 * 60

# Instellingen die via het tandwiel (options flow) aan te passen zijn, zonder
# de zoekopdracht opnieuw toe te voegen. Zoekterm, postcode en naam lopen via
# "Opnieuw configureren" (reconfigure).
OPTION_KEYS: tuple[str, ...] = (
    CONF_TITLE_ONLY,
    CONF_RADIUS_KM,
    CONF_MIN_PRICE,
    CONF_MAX_PRICE,
    CONF_CONDITION,
    CONF_L1_CATEGORY_ID,
    CONF_L2_CATEGORY_ID,
    CONF_SCAN_INTERVAL_MINUTES,
    CONF_NOTIFY_SERVICE,
)

EVENT_NEW_LISTING = "marktplaats_new_listing"

# De zoek-API geeft nooit meer dan 30 advertenties per verzoek terug.
SEARCH_RESULT_LIMIT = 30

# Maximaal aantal bewaarde "geziene" advertentie-ID's per zoekopdracht. Ruim
# meer dan SEARCH_RESULT_LIMIT, zodat een advertentie die even uit de top-30
# valt en terugkomt niet opnieuw als "nieuw" gemeld wordt.
MAX_SEEN_IDS = 1000
# Aantal recente nieuwe advertenties in het sensor-attribuut.
MAX_RECENT_NEW_LISTINGS = 5
