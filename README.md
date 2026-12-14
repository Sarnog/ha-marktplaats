  <a href="#nl">NL</a> | <a href="#en">EN</a>

<div align="center">
  <!-- align="center" centreert alles binnen deze div -->
  <h1>
    <!-- h1 = grootste kop, standaard al dikgedrukt en groot -->
    <ins>Marktplaats</ins>
    <!-- ins = onderstreepte tekst op GitHub -->
  </h1>
</div>


##### <ins>NL</ins>

Een integratie voor Home Assistant om structureel naar items of diensten te zoeken op marktplaats.

<!-- Tabel zodat de labels en de knoppen in twee nette, uitgelijnde kolommen
     staan die zich op elk scherm aanpassen. -->
<table>
  <tr>
    <td>Integratie toevoegen:</td>
    <td><a href="https://my.home-assistant.io/redirect/hacs_repository/?owner=Sarnog&amp;repository=ha-marktplaats&amp;category=integration"><img src="https://my.home-assistant.io/badges/hacs_repository.svg" alt="Open your Home Assistant instance and open this repository in the Marketplace (or HACS on Home Assistant 2026.10 and older)."></a></td>
  </tr>
  <tr>
    <td>Blueprint (Android):</td>
    <td><a href="https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FSarnog%2Fha-marktplaats%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fmarktplaats%2Fnew_listing_notify.yaml"><img src="https://my.home-assistant.io/badges/blueprint_import.svg" alt="Open your Home Assistant instance and show the blueprint import dialog for the Android notification blueprint."></a></td>
  </tr>
  <tr>
    <td>Blueprint (iOS):</td>
    <td><a href="https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FSarnog%2Fha-marktplaats%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fmarktplaats%2Fnew_listing_notify_ios.yaml"><img src="https://my.home-assistant.io/badges/blueprint_import.svg" alt="Open your Home Assistant instance and show the blueprint import dialog for the iOS notification blueprint."></a></td>
  </tr>
</table>

**Te installeren via de Marketplace (HA 2026.11+) of HACS als custom repository, of handmatig - zie [Installatie](#installatie).**

### Wat doet dit

Je stelt een of meer zoekopdrachten in (elk een aparte Home Assistant-integratie-entry).
Zodra er een nieuwe advertentie op marktplaats.nl verschijnt die aan een zoekopdracht
voldoet, krijg je dat te weten via een event op de HA event bus - zo bouw je zelf een
notificatie-automation naar je telefoon.

Alleen de zoekterm is verplicht. Optioneel: minimum-/maximumprijs, conditie, categorie,
een zoekradius (standaard je Home Assistant-thuislocatie, met een straal in km) en het
zoekinterval (minimaal 15 minuten - zie "Bekende risico's").

Marktplaats heeft geen publieke "zoeken als koper"-API; deze integratie gebruikt het
interne (niet-officiële, reverse-engineered) zoek-endpoint dat de website zelf ook
aanroept. Zie "Bekende risico's" hieronder.

### Installatie

**Vereist:** Home Assistant **2024.11** of nieuwer. De integratie gebruikt de
reconfigure-hulpfuncties van de config flow (`_get_reconfigure_entry`) en
`config_entry=` in de coordinator, die sinds 2024.11 bestaan.

**Via de Marketplace of HACS** (aanbevolen): klik de badge "Integratie toevoegen" bovenaan
dit bestand. Die opent op HA 2026.11 en nieuwer de Marketplace en op oudere versies HACS.
Of voeg deze repository handmatig toe:

- **HA 2026.11 en nieuwer:** **Instellingen > Marketplace > Add from link**, vul
  `Sarnog/ha-marktplaats` in en kies **Add**.
- **HA 2026.10 en ouder:** als **custom repository** in HACS (HACS > drie puntjes >
  Aangepaste repositories > deze GitHub-URL, categorie "Integratie").

**Handmatig**, als alternatief:

1. Kopieer de map `custom_components/marktplaats` naar de `custom_components`-map van
   je Home Assistant-configuratie.
2. Herstart Home Assistant.
3. **Instellingen > Apparaten & diensten > Integratie toevoegen** en zoek naar
   "Marktplaats".

### Een zoekopdracht toevoegen

Elke zoekopdracht is een aparte integratie-entry - voeg de integratie dus opnieuw toe
voor elk item of elke dienst waar je apart een melding van wilt.

- **Zoekterm** - verplicht, de rest is optioneel.
- **Alleen in de titel zoeken** - standaard doorzoekt Marktplaats zowel de titel als de
  advertentietekst (dezelfde "Ook in advertentietekst zoeken"-optie als op marktplaats.nl
  zelf). Zet dit aan om alleen op de titel te matchen: preciezere, maar minder treffers.
- **Postcode** - laat leeg om automatisch je Home Assistant-thuislocatie te gebruiken
  (via reverse-geocoding met OpenStreetMap Nominatim, want Marktplaats' API filtert
  alleen daadwerkelijk op afstand met een postcode, niet met lat/lon). Vul zelf een
  postcode in om een andere locatie te doorzoeken.
- **Straal in km**, **min-/maximumprijs**, **conditie**, **categorie-ID's** - allemaal
  optioneel.
- **Zoekinterval in minuten** - minimaal 15, wel trager instelbaar. Bij het opslaan wordt
  meteen een test-zoekopdracht uitgevoerd om te controleren dat de combinatie werkt.

Een bestaande zoekopdracht aanpassen kan op twee manieren, zonder hem opnieuw toe te
voegen (de sensor en zijn historie blijven bestaan):

- **Tandwiel (opties)** op de integratie-entry: interval, straal, min-/maximumprijs,
  conditie, categorieën, "alleen titel" en notify-service.
- **Herconfigureren**: daarnaast ook zoekterm, postcode en naam.

Wijzig je de zoekcriteria (zoekterm, locatie of filters), dan telt dat als een nieuwe
zoekopdracht: eerder geziene advertenties worden niet meegenomen, zodat je niet in één
keer overspoeld wordt met "nieuwe" meldingen voor advertenties die er al stonden. Alleen
het interval of de notify-service aanpassen houdt de geziene advertenties wel vast.

Geeft Marktplaats een HTTP 429 (te veel verzoeken) of een 5xx-storing, dan remt de
integratie zelf af: een `Retry-After` van Marktplaats wordt gevolgd, anders verdubbelt
de wachttijd per mislukte poll (30, 60, 120 minuten, maximaal 4 uur). Zodra het weer
lukt, gaat het normale interval weer in. In het log verschijnt één nette regel, geen
stacktrace.

### Meldingen ontvangen

Er zijn drie manieren, van simpel naar flexibel:

1. **Ingebouwd, geen automation nodig.** Vul bij het (her)instellen van een
   zoekopdracht een **notify-servicenaam** in (bv. `mobile_app_telefoon` -
   te vinden via **Ontwikkelaarstools > Acties**, zoek op "notify", de naam
   ná de punt is de servicenaam; een volledig `notify.xxx` mag ook, de
   `notify.`-prefix wordt automatisch gestript). De integratie stuurt dan
   zelf bij elke nieuwe advertentie een melding met titel, prijs, locatie,
   link én foto - tikken op de melding zelf opent de advertentie (in de
   Marktplaats-app indien geïnstalleerd, anders in de browser). **Let op:**
   dit moet een klassieke, per-doel notify-service zijn (zoals de HA Companion
   App die registreert), geen notify-entity: alleen zo'n klassieke service kan
   de foto als bijlage meesturen (de entity-gebaseerde `notify.send_message`
   ondersteunt geen foto-bijlage). Werkt de opgegeven service niet, dan wordt
   dat alleen als waarschuwing gelogd - de sensor en het event hieronder
   blijven gewoon werken.
2. **Kant-en-klare blueprint**, voor wie liever een keuzemenu met toestellen
   heeft, of de automation verder wil aanpassen. Titel, prijs, locatie, link
   en foto worden automatisch ingevuld, geen sjablonen zelf typen nodig, en
   tikken op de melding zelf opent de advertentie (in de Marktplaats-app
   indien geïnstalleerd, anders in de browser). Twee varianten, functioneel
   verder identiek:
   - [`new_listing_notify.yaml`](blueprints/automation/marktplaats/new_listing_notify.yaml)
     (Android) - klik de **Blueprint (Android)**-badge bovenaan dit bestand
     om 'm te importeren.
   - [`new_listing_notify_ios.yaml`](blueprints/automation/marktplaats/new_listing_notify_ios.yaml)
     (iOS) - klik de **Blueprint (iOS)**-badge.
   - **Telefoon**: een keuzemenu met je toestellen die de HA Companion App
     draaien (Home Assistant's ingebouwde "device notify"-actie - lost zelf
     de juiste, klassieke notify-service voor dat toestel op, inclusief
     foto-ondersteuning).
   - **Meldingskanaal** (optioneel, alleen Android): naam van een kanaal dat
     je al in de Companion App gebruikt, voor een eigen ringtone/prioriteit
     specifiek voor Marktplaats-meldingen.
   - **Aangepast geluid** (optioneel, alleen iOS): iOS kent geen
     meldingskanalen zoals Android; de bestandsnaam van een aangepast
     geluid dat je al via de Companion App hebt toegevoegd (Instellingen >
     Meldingen > Geluiden) is het dichtstbijzijnde alternatief.
   - Optioneel te beperken tot één specifieke zoekopdracht.
   - Home Assistant vraagt bij het opslaan zelf om een naam voor de
     automation. Krijg je die vraag niet, of hebben meerdere automations van
     deze blueprint dezelfde naam: geef ze een eigen naam via het **⋮-menu >
     Naam wijzigen** in de automation-editor.
3. **Zelf een automation bouwen**, voor volledige controle. Voor elke nieuwe
   advertentie wordt het event `marktplaats_new_listing` gevuurd, met in
   `event_data`: `entry_id`, `query`, `item_id`, `title`, `price_cents`,
   `price_type`, `url`, `location`, `image_url`. `price_cents` is leeg (`None`)
   als er geen vaste prijs is, bijvoorbeeld bij "Bieden" of "Zie omschrijving".

Daarnaast krijgt elke zoekopdracht een sensor (`sensor.<naam>_advertenties`) met als
waarde het aantal momenteel matchende advertenties, en als attributen het aantal nieuwe
advertenties bij de laatste poll plus de laatste paar nieuwe advertenties - handig voor
een dashboard.

### Bekende risico's

- Geen officiële ondersteuning: het endpoint kan zonder aankondiging wijzigen.
- Marktplaats' gebruikersvoorwaarden verbieden systematisch/herhaald opvragen van hun
  database zonder toestemming; ze blokkeren bekende scrapers op IP-niveau. Daarom een
  hard minimum van 15 minuten tussen zoekopdrachten, ook als je een lagere waarde
  invult.
- Marktplaats retourneert maximaal de 30 nieuwste advertenties per zoekopdracht (de
  sensorwaarde zelf toont wel het echte totaal aantal treffers, dat is niet afgekapt);
  bij een zeer brede zoekterm en een lange tijd zonder poll (HA uit geweest,
  netwerkstoring) kunnen advertenties tussen de 30 nieuwste "doorheen glippen" zonder
  melding.
- Advertenties verschijnen en verdwijnen continu op Marktplaats - het aantal treffers
  kan dus al bij de volgende poll weer anders zijn, ook al is er niets aan je
  zoekopdracht veranderd.
- De locatie-fallback gebruikt OpenStreetMap Nominatim (gratis, geen API-key) om
  lat/lon om te zetten naar een postcode; dit gebeurt alleen bij het instellen/
  herconfigureren van een zoekopdracht, niet bij elke poll.

### Zonder Home Assistant testen

`poc/search.py` is een losstaand script om de Marktplaats-zoekopdracht rechtstreeks
vanaf de opdrachtregel te testen, zonder Home Assistant - handig om snel een
zoekterm/filters uit te proberen.

```bash
cd poc
pip install -r requirements.txt
cp config.example.py config.py   # vul je eigen postcode/zoekterm/filters in
python search.py --once          # eenmalige test
python search.py                 # blijft draaien, elke INTERVAL_MINUTES (min. 15)
```

### Architectuur

De interne opzet van de integratie — de lagen, hun verantwoordelijkheden en de
conventies — staat in [ARCHITECTURE.md](ARCHITECTURE.md).

### Ideeën en geschiedenis

Toekomstige uitbreidingen en ideeën staan in [`ROADMAP.md`](ROADMAP.md). De
wijzigingsgeschiedenis per versie staat in de
[release notes](https://github.com/Sarnog/ha-marktplaats/releases).

### Steun dit project ☕

Vind je deze integratie nuttig? Een kleine bijdrage houdt de koffie warm
en de commits komend. Volledig vrijblijvend natuurlijk!

<!-- Ko-fi badge via shields.io, geen externe tracking -->
[![Koop me een koffie op Ko-fi](https://img.shields.io/badge/Ko--fi-Koop%20me%20een%20koffie-FF5E5B?style=for-the-badge&logo=kofi&logoColor=white)](https://ko-fi.com/sarnog)

<!-- GitHub Sponsors badge, toont live het aantal sponsors -->
[![Sponsor via GitHub](https://img.shields.io/github/sponsors/sarnog?style=for-the-badge&logo=github&label=Sponsors&color=EA4AAA)](https://github.com/sponsors/sarnog)


---



##### <ins>EN</ins>

A Home Assistant integration for structurally searching for items or services on Marktplaats.

<!-- Table so the labels and the buttons sit in two neat, aligned columns
     that adapt to any screen size. -->
<table>
  <tr>
    <td>Add integration:</td>
    <td><a href="https://my.home-assistant.io/redirect/hacs_repository/?owner=Sarnog&amp;repository=ha-marktplaats&amp;category=integration"><img src="https://my.home-assistant.io/badges/hacs_repository.svg" alt="Open your Home Assistant instance and open this repository in the Marketplace (or HACS on Home Assistant 2026.10 and older)."></a></td>
  </tr>
  <tr>
    <td>Blueprint (Android):</td>
    <td><a href="https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FSarnog%2Fha-marktplaats%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fmarktplaats%2Fnew_listing_notify.yaml"><img src="https://my.home-assistant.io/badges/blueprint_import.svg" alt="Open your Home Assistant instance and show the blueprint import dialog for the Android notification blueprint."></a></td>
  </tr>
  <tr>
    <td>Blueprint (iOS):</td>
    <td><a href="https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FSarnog%2Fha-marktplaats%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fmarktplaats%2Fnew_listing_notify_ios.yaml"><img src="https://my.home-assistant.io/badges/blueprint_import.svg" alt="Open your Home Assistant instance and show the blueprint import dialog for the iOS notification blueprint."></a></td>
  </tr>
</table>

**Install via the Marketplace (HA 2026.11+) or HACS as a custom repository, or manually - see [Installation](#installation).**

### What this does

You configure one or more searches (each its own Home Assistant integration entry). As
soon as a new listing appears on marktplaats.nl matching a search, you're notified via
an event on the HA event bus - build your own notification automation to your phone from
there.

Only the search term is required. Optional: minimum/maximum price, condition, category,
a search radius (defaults to your Home Assistant home location, radius in km), and the
poll interval (15 minutes minimum - see "Known risks").

Marktplaats has no public "search as a buyer" API; this integration uses the internal
(unofficial, reverse-engineered) search endpoint the website itself calls. See "Known
risks" below.

### Installation

**Requires:** Home Assistant **2024.11** or newer. The integration uses the
config flow reconfigure helpers (`_get_reconfigure_entry`) and `config_entry=`
on the coordinator, which exist since 2024.11.

**Via the Marketplace or HACS** (recommended): click the "Add integration" badge at the
top of this file. On HA 2026.11 and newer it opens the Marketplace, on older versions HACS.
Or add this repository manually:

- **HA 2026.11 and newer:** **Settings > Marketplace > Add from link**, enter
  `Sarnog/ha-marktplaats` and select **Add**.
- **HA 2026.10 and older:** as a **custom repository** in HACS (HACS > three dots >
  Custom repositories > this GitHub URL, category "Integration").

**Manually**, as an alternative:

1. Copy the `custom_components/marktplaats` folder into your Home Assistant
   configuration's `custom_components` folder.
2. Restart Home Assistant.
3. **Settings > Devices & services > Add integration** and search for "Marktplaats".

### Adding a search

Each search is a separate integration entry - add the integration again for each item
or service you want a separate notification for.

- **Search term** - required, everything else is optional.
- **Search in the title only** - by default Marktplaats searches both the title and the
  listing description (the same "Also search the listing description" option as on
  marktplaats.nl itself). Enable this to match on the title only: tighter, but fewer hits.
- **Postcode** - leave empty to automatically use your Home Assistant home location (via
  reverse geocoding with OpenStreetMap Nominatim, since Marktplaats' API only actually
  filters by distance with a postcode, not lat/lon). Fill in your own postcode to search
  around a different location.
- **Radius in km**, **min/max price**, **condition**, **category IDs** - all optional.
- **Search interval in minutes** - 15 minimum, can be set slower. Saving runs a live test
  search to confirm the combination works.

You can edit an existing search in two ways, without adding it again (the sensor and
its history are kept):

- **Gear icon (options)** on the integration entry: interval, radius, min/max price,
  condition, categories, "title only" and notify service.
- **Reconfigure**: also the search term, postcode and name.

Changing the search criteria (term, location or filters) counts as a new search:
previously-seen listings aren't carried over, so you don't get flooded with "new"
notifications for listings that were already there. Changing only the interval or notify
service keeps the seen listings.

When Marktplaats returns HTTP 429 (too many requests) or a 5xx outage, the integration
backs off by itself: a `Retry-After` from Marktplaats is honoured, otherwise the wait
doubles per failed poll (30, 60, 120 minutes, up to 4 hours). Once it works again, the
normal interval resumes. The log shows one clean line, no stack trace.

### Getting notified

There are three ways, from simple to flexible:

1. **Built in, no automation needed.** When (re)configuring a search, fill in a
   **notify service name** (e.g. `mobile_app_phone` - found under **Developer
   Tools > Actions**, search for "notify"; the part after the dot is the
   service name; a full `notify.xxx` also works, the `notify.` prefix is
   stripped automatically). The integration then sends a notification itself
   for every new listing, with title, price, location, link, and photo -
   tapping the notification itself opens the listing (in the Marktplaats app
   if installed, otherwise in the browser). **Note:** this must be a
   classic, per-target notify service (like the one the HA Companion App
   registers), not a notify entity: only such a classic service can attach
   the photo (the entity-based `notify.send_message` service doesn't support
   a photo attachment). If the configured service stops working, it's only
   logged as a warning - the sensor and the event below keep working
   regardless.
2. **Ready-made blueprint**, for a device picker instead of typing a service
   name, or to customize the automation further. Title, price, location,
   link, and photo are filled in automatically - no templates to write
   yourself - and tapping the notification itself opens the listing (in the
   Marktplaats app if installed, otherwise in the browser). Two variants,
   otherwise functionally identical:
   - [`new_listing_notify.yaml`](blueprints/automation/marktplaats/new_listing_notify.yaml)
     (Android) - click the **Blueprint (Android)** badge at the top of this
     file to import it.
   - [`new_listing_notify_ios.yaml`](blueprints/automation/marktplaats/new_listing_notify_ios.yaml)
     (iOS) - click the **Blueprint (iOS)** badge.
   - **Phone**: a picker listing your devices running the HA Companion App
     (Home Assistant's built-in "device notify" action - resolves the right
     classic notify service for that device itself, including photo
     support).
   - **Notification channel** (optional, Android only): the name of a
     channel you already use in the Companion App, for a dedicated
     ringtone/priority just for Marktplaats notifications.
   - **Custom sound** (optional, iOS only): iOS has no notification channels
     like Android; the filename of a custom sound you've already added via
     the Companion App (Settings > Notifications > Sounds) is the closest
     equivalent.
   - Optionally restrict it to a single search.
   - Home Assistant itself prompts you for a name when saving. If it doesn't,
     or if multiple automations from this blueprint end up with the same
     name, give them their own name via the **⋮ menu > Rename** in the
     automation editor.
3. **Build your own automation**, for full control. For every new listing, the
   `marktplaats_new_listing` event fires, with in `event_data`: `entry_id`,
   `query`, `item_id`, `title`, `price_cents`, `price_type`, `url`,
   `location`, `image_url`. `price_cents` is empty (`None`) when there is no
   fixed price, for example with "Bieden" (bidding) or "Zie omschrijving".

Each search also gets a sensor (`sensor.<name>_listings`) whose state is the number of
currently matching listings, with attributes for the number of new listings in the last
poll plus the latest few new listings - handy for a dashboard.

### Known risks

- No official support: the endpoint can change without warning.
- Marktplaats' terms of use prohibit systematic/repeated querying of their database
  without permission; they IP-block known scrapers. Hence a hard 15-minute minimum
  between searches, even if you configure a lower value.
- Marktplaats returns at most the 30 newest listings per search (the sensor's state
  itself shows the real total match count, that isn't capped); with a very broad
  search term and a long gap without polling (HA down, network outage), listings beyond
  the newest 30 can slip through without a notification.
- Listings on Marktplaats constantly appear and disappear - the match count can
  legitimately differ from one poll to the next even if your search hasn't changed.
- The location fallback uses OpenStreetMap Nominatim (free, no API key) to resolve
  lat/lon to a postcode; this only happens when setting up/reconfiguring a search, not
  on every poll.

### Testing without Home Assistant

`poc/search.py` is a standalone script to test the Marktplaats search directly from the
command line, without Home Assistant - handy for quickly trying out a search term/filters.

```bash
cd poc
pip install -r requirements.txt
cp config.example.py config.py   # fill in your own postcode/search term/filters
python search.py --once          # one-off test
python search.py                 # runs continuously, every INTERVAL_MINUTES (min. 15)
```

### Architecture

The integration's internal structure — the layers, their responsibilities and the
conventions — is documented in [ARCHITECTURE.md](ARCHITECTURE.md).

### Ideas and history

Future additions and ideas live in [`ROADMAP.md`](ROADMAP.md). The per-version change
history is in the [release notes](https://github.com/Sarnog/ha-marktplaats/releases).

### Support this project ☕

Do you find this integration useful? A small contribution keeps the coffee
warm and the commits coming. Entirely optional, of course!

<!-- Ko-fi badge via shields.io, no external tracking -->
[![Buy me a coffee on Ko-fi](https://img.shields.io/badge/Ko--fi-Buy%20me%20a%20coffee-FF5E5B?style=for-the-badge&logo=kofi&logoColor=white)](https://ko-fi.com/sarnog)

<!-- GitHub Sponsors badge, shows the sponsor count live -->
[![Sponsor via GitHub](https://img.shields.io/github/sponsors/sarnog?style=for-the-badge&logo=github&label=Sponsors&color=EA4AAA)](https://github.com/sponsors/sarnog)
