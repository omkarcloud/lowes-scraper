"""What a request announces about where it comes from: the Accept-Language a
session sends and the language / clock a Chrome page gets, derived from the
proxy's exit country so they agree with the IP (an exit in Germany
announcing en-US is a tell). The hosted service keeps a table of every
country; this copy carries the ones a Lowe's scraper meets."""
from typing import NamedTuple, Optional
import re

ACCEPT_LANGUAGE = {
    "us": "en-US,en;q=0.9",
    "gb": "en-GB,en;q=0.9",
    "ie": "en-IE,en;q=0.9",
    "ca": "en-CA,en;q=0.9,fr-CA;q=0.8",
    "au": "en-AU,en;q=0.9",
    "nz": "en-NZ,en;q=0.9",
    "de": "de-DE,de;q=0.9,en-US;q=0.8,en;q=0.7",
    "nl": "nl-NL,nl;q=0.9,en-US;q=0.8,en;q=0.7",
    "fr": "fr-FR,fr;q=0.9,en-US;q=0.8,en;q=0.7",
    "es": "es-ES,es;q=0.9,en-US;q=0.8,en;q=0.7",
    "it": "it-IT,it;q=0.9,en-US;q=0.8,en;q=0.7",
    "mx": "es-MX,es;q=0.9,en-US;q=0.8,en;q=0.7",
    "in": "en-IN,en-GB;q=0.9,en-US;q=0.8,en;q=0.7",
}
TIMEZONE = {"gb": "Europe/London", "ie": "Europe/Dublin", "de": "Europe/Berlin", "nl": "Europe/Amsterdam",
            "fr": "Europe/Paris", "es": "Europe/Madrid", "it": "Europe/Rome", "in": "Asia/Kolkata",
            "nz": "Pacific/Auckland"}
DIRECT_COUNTRY = "us"
# proxy providers that pin a country in the login: "__cr.gb" / "_country-gb"
_EXIT_COUNTRY_RE = re.compile(r"(?:__cr\.|_country-)([a-z]{2})", re.I)


class ExitProfile(NamedTuple):
    country: Optional[str]
    accept_language: Optional[str]
    languages: Optional[str]
    locale: Optional[str]
    timezone: Optional[str]
    source: Optional[str]


def _strip_q(accept):
    return ",".join(t.split(";")[0].strip() for t in accept.split(","))


def exit_country(proxy):
    """The country a proxy URL is pinned to, or None (direct / no tag)."""
    if not proxy:
        return None
    match = _EXIT_COUNTRY_RE.search(proxy)
    return match.group(1).lower() if match else None


def accept_language(proxy=None, country=None):
    cc = (country or exit_country(proxy) or DIRECT_COUNTRY).lower()
    return ACCEPT_LANGUAGE.get(cc) or f"en-{cc.upper()},en;q=0.9"


def languages_for(locale, accept=None):
    """navigator.languages / Chrome's --accept-lang for a locale: the full
    q-stripped list ("de-DE,de,en-US,en"), never a one-tag list."""
    if accept:
        return _strip_q(accept)
    if not locale:
        return None
    parts = locale.split("-")
    lang = parts[0].lower()
    if len(parts) == 1:
        for row in ACCEPT_LANGUAGE.values():
            if row.split(",")[0].split("-")[0].lower() == lang:
                return _strip_q(row)
        return f"{lang},en-US,en" if lang != "en" else "en-US,en"
    row = ACCEPT_LANGUAGE.get(parts[-1].lower(), "")
    if row and row.split(",")[0].lower() == locale.lower():
        return _strip_q(row)
    return f"{locale},{lang},en-US,en" if lang != "en" else f"{locale},en-US,en"


def exit_profile(proxy=None, *, geo=None, country=None):
    """The language and clock of the exit behind `proxy`: a geo lookup of the
    exit wins, then an explicit country, then the URL's country tag."""
    cc, source, zone = None, None, None
    if geo and geo.get("countryCode"):
        cc, source, zone = geo["countryCode"].lower(), "geo", geo.get("timezone")
    elif country:
        cc, source = country.lower(), "url"
    else:
        cc = exit_country(proxy)
        source = "url" if cc else None
    if not cc:
        return ExitProfile(None, None, None, None, None, None)
    accept = ACCEPT_LANGUAGE.get(cc) or f"en-{cc.upper()},en;q=0.9"
    return ExitProfile(country=cc, accept_language=accept, languages=_strip_q(accept),
                       locale=accept.split(",")[0], timezone=zone or TIMEZONE.get(cc), source=source)
