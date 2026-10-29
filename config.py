"""Configuration for the Lowe's Scraper. Everything can be set with an
environment variable; the defaults work out of the box.

    PORT                 port the API listens on (default 8000)
    LOWES_PROXY          proxy URL for the Chrome pages and every request, e.g.
                         http://user:pass@host:port (default: none — your own
                         IP). Lowe's (Akamai) judges the IP a page runs on:
                         residential IPs pass, datacenter ranges are refused,
                         and a verdict sticks to an IP, so use a STICKY proxy,
                         never a rotating one. Set it when your own IP gets
                         "Akamai refused" errors.
    LOWES_BROWSER_PAGES  Chrome pages serving requests at once (default 2)
    LOWES_STORE          store number that prices listings and product pages
                         when a request names none (default 0595, Mooresville NC)

Everything else below is a plain constant with a working default — edit it
here if you need to.
"""
import os

PORT = int(os.environ.get("PORT", "8000"))

# Retry policy for transport errors and blocks (every request).
MAX_RETRIES = 3
RETRY_BACKOFF = 2          # seconds, multiplied by the attempt number

LOWES_PROXY = os.environ.get("LOWES_PROXY") or None

# Search, category, product, store and department pages are Akamai-walled:
# each runs as an in-page fetch inside a headed Chrome page parked on
# lowes.com (browser_client.py). Up to LOWES_BROWSER_PAGES pages (one Chrome
# each) open on demand, each serving one request at a time; a page is
# replaced when Lowe's refuses it or past LOWES_BROWSER_MAX_AGE.
LOWES_BROWSER_SLOTS = int(os.environ.get("LOWES_BROWSER_PAGES", "2"))
LOWES_BROWSER_MAX_AGE = 30 * 60      # seconds
LOWES_BOX_ATTEMPTS = 3               # pages tried per request when Lowe's refuses one
LOWES_BROWSER_EXIT = LOWES_PROXY     # the pages' egress (None = your own IP)

LOWES_DEFAULT_STORE = os.environ.get("LOWES_STORE", "0595")


def lowes_proxy():
    """Proxy for the plain HTTP requests (reviews, questions, suggestions)."""
    return LOWES_PROXY


def lowes_browser_proxy():
    """Proxy for a Chrome page (the same one; sticky, see the module docstring)."""
    return LOWES_PROXY


def exit_geo(proxy, timeout=12):
    """Country and timezone of a proxy's exit IP, looked up THROUGH the proxy,
    so the Chrome page's clock and language match where it appears to be.
    None on any failure (the page then keeps the system's)."""
    try:
        from curl_cffi import requests
        geo = requests.get("http://ip-api.com/json/?fields=status,countryCode,regionName,city,timezone,query",
                           proxies={"http": proxy, "https": proxy}, timeout=timeout).json()
        if geo.get("status") == "success" and geo.get("timezone"):
            return geo
    except Exception:
        pass
    return None
