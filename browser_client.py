"""The Chrome pages the Akamai-walled surfaces run in. lowes/fetch.py asks
for a page through ExitPool.fetch_any() exactly as the hosted service does;
there the pages live on a separate browser box, here they are headed Chrome
pages in this process (patchright_driver.PatchrightDriver), one per slot.

Why a page: Akamai Bot Manager fronts www.lowes.com and answers every plain
HTTP request on the search, category, product, store and department surfaces
with "Access Denied" or a behavioural challenge, however good the TLS
fingerprint and even with a real browser's cookies replayed. A real Chrome
page that loaded the home page, moved the pointer until Akamai's `_abck`
sensor cookie validated, and then runs the request as an in-page fetch() is
served. So every slot keeps one such page parked on robots.txt and the
requests ride it.

Store localisation: Lowe's prices and stocks a listing for the store in its
`sn` cookie. fetch.py sends the store number as the `x-lowes-store` header;
the page turns it into `document.cookie` before the fetch (and clears it
when the header is absent), so the answer is priced for that store.

A 403 / 429 answer or the challenge page means Akamai refused the page's IP:
the page is closed, BoxRefused tells fetch.py which slot it was, and the next
request opens a fresh page (through a new proxy exit if LOWES_PROXY rotates
per connection — use a sticky proxy so a validated page keeps its IP).
"""
import threading
import time

import config

SITE = "https://www.lowes.com"
PARK_PATH = "/robots.txt"
STORE_HEADER = "x-lowes-store"
SENSOR_ROUNDS = 8
SENSOR_INTERVAL = 1.5
PROBE_ATTEMPTS = 5
PROBE_INTERVAL = 2.5
PROBE_PATH = "/wpd/5013207487/productdetail/undefined/Guest"   # a Kobalt drill, any product would do
CHALLENGE_MARKERS = ("sec-if-cpt-container", "sec-bc-tile-container", "/akam/13/pixel", "cpr_chlge")
PAGE_BLOCK_RESOURCES = ("image", "font", "media")
PAGE_BLOCK_HOSTS = ("*.doubleclick.net", "*.googletagmanager.com", "*.google-analytics.com", "*.adobedtm.com",
                    "*.demdex.net", "*.omtrdc.net", "*.sitelabweb.com", "*.wandzcdn.com", "*.liadm.com",
                    "*.flashtalking.com", "*.dotomi.com", "*.fireworktv.com", "*.fwcdn3.com", "*.kaltura.com",
                    "*.syndigo.com", "*.ecorebates.com", "*.pinterest.com", "*.bing.com", "*.twitter.com", "*.t.co",
                    "*.adsrvr.org", "*.nextdoor.com", "sli.lowes.com", "*.trustarc.com", "*.sjv.io", "*.3dmanager.app")
# headers a page-level fetch() must not carry (the browser sets its own)
_DROP_PREFIXES = ("sec-", "origin", "referer", "accept-language", "upgrade-", "host", "content-length",
                  "user-agent", "accept-encoding", "connection")
SET_COOKIE_JS = """([store]) => {
  if (store) {
    document.cookie = 'sn=' + store + '; path=/; domain=.lowes.com';
  } else {
    document.cookie = 'sn=; Max-Age=0; path=/; domain=.lowes.com';
    document.cookie = 'sd=; Max-Age=0; path=/; domain=.lowes.com';
    document.cookie = 'zipcode=; Max-Age=0; path=/; domain=.lowes.com';
  }
  return document.cookie.split('; ').filter(c => c.startsWith('sn=')).join(',');
}"""


class BoxUnavailable(Exception):
    """A page could not be opened or crashed (Chrome missing, display missing)."""

    def __init__(self, message="", candidate=None):
        super().__init__(message)
        self.candidate = candidate
        self.proxy = None


class BoxRefused(Exception):
    """Akamai refused the page's IP (or its warm-up never validated)."""

    def __init__(self, message="", candidate=None):
        super().__init__(message)
        self.candidate = candidate
        self.proxy = None


class RecipeError(Exception):
    """The page did not pass Lowe's."""


def _wiggle(page, step):
    """A little pointer + scroll activity for Akamai's sensor."""
    page.mouse.move(180 + step * 23, 260 + step * 7)
    page.mouse.move(420 + step * 5, 340 + step * 11, steps=10)
    page.mouse.wheel(0, 260)


def is_challenge(text):
    head = (text or "")[:6000]
    return any(m in head for m in CHALLENGE_MARKERS)


def is_refusal(status, text):
    """Akamai's verdicts: 403 "Access Denied", a 429, or the behavioural
    challenge page served as a 200."""
    return status in (403, 429) or (status == 200 and len(text or "") < 20000 and is_challenge(text))


def clean_headers(headers):
    return {k: v for k, v in (headers or {}).items() if not k.lower().startswith(_DROP_PREFIXES)}


class _Page:
    """One headed Chrome page on `proxy`: launched and warmed on first use,
    one request at a time, closed on a refusal or past LOWES_BROWSER_MAX_AGE."""

    def __init__(self, index, proxy):
        self.index = index
        self.proxy = proxy
        self.lock = threading.Lock()
        self.driver = None
        self.opened_at = 0.0

    def _launch(self):
        from patchright_driver import PatchrightDriver
        self.driver = PatchrightDriver(proxy_url=self.proxy, headless=False, block_resources=PAGE_BLOCK_RESOURCES,
                                       block_hosts=PAGE_BLOCK_HOSTS, geoip_timezone=bool(self.proxy))
        self.opened_at = time.monotonic()

    def _warm(self):
        """Load the home page, give the sensor pointer activity until `_abck`
        carries "~0~", then prove the page with a tiny product-JSON fetch."""
        driver = self.driver
        res = driver.nav(SITE + "/", referer="https://www.google.com/", mode="csr") or {}
        status = res.get("status")
        if status not in (None, 200):
            raise RecipeError(f"home page answered HTTP {status}; Akamai refuses this IP")
        for step in range(SENSOR_ROUNDS):
            driver.call(lambda page, s=step: _wiggle(page, s))
            time.sleep(SENSOR_INTERVAL)
            abck = next((c["value"] for c in driver.cookies()
                         if c.get("name") == "_abck" and "lowes.com" in (c.get("domain") or "")), "")
            if "~0~" in abck:
                break
        probe = 0
        for attempt in range(PROBE_ATTEMPTS):
            r = driver.get(SITE + PROBE_PATH, headers={"accept": "application/json, text/plain, */*"},
                           referrer=SITE + "/")
            probe = r.status_code
            if probe == 200 and (r.text or "").startswith("{"):
                return
            driver.call(lambda page, s=attempt: _wiggle(page, SENSOR_ROUNDS + s))
            time.sleep(PROBE_INTERVAL)
        raise RecipeError(f"probe fetch refused (HTTP {probe}); Akamai rejects this IP")

    def _park(self):
        try:
            self.driver.call(lambda page: page.goto(SITE + PARK_PATH, wait_until="domcontentloaded", timeout=30_000))
        except Exception:
            pass

    def close(self):
        driver, self.driver = self.driver, None
        if driver is not None:
            try:
                driver.close()
            except Exception:
                pass

    def fetch(self, url, method, headers, body):
        """One in-page fetch -> {status, headers, body, final_url}; a refusal
        closes the page and raises RecipeError."""
        if self.driver is not None and time.monotonic() - self.opened_at > config.LOWES_BROWSER_MAX_AGE:
            self.close()
        if self.driver is None:
            self._launch()
            try:
                self._warm()
            except Exception:
                self.close()
                raise
        headers = dict(headers or {})
        store = (headers.pop(STORE_HEADER, "") or "").strip() or None
        headers = clean_headers(headers)
        driver = self.driver
        try:
            driver.evaluate(SET_COOKIE_JS, [store])
            method = (method or "GET").upper()
            r = driver.get(url, headers=headers or None, referrer=SITE + "/") if method == "GET" \
                else driver.request(method, url, headers=headers or None, body=body, referrer=SITE + "/")
        except Exception:
            self.close()
            raise
        if not r.status_code and r.error:
            self.close()
            raise RecipeError(f"in-page fetch failed: {r.error}")
        out = {"status": r.status_code, "headers": dict(r.headers or {}), "body": r.text, "final_url": r.url or url}
        if is_refusal(out["status"], out["body"]):
            self.close()
            raise RecipeError(f"Akamai refused the request (HTTP {out['status']}); page dropped")
        self._park()
        return out


class ExitPool:
    """`size` Chrome pages, each on the proxy `mint()` returns (None = your
    own IP); fetch_any() runs a request on whichever page is free."""

    def __init__(self, site, mint, size=1, **kwargs):
        self.site = site
        self._mint = mint
        self._size = size
        self._lock = threading.Lock()
        self._pages = {}

    def _n(self):
        n = self._size() if callable(self._size) else self._size
        return max(1, int(n or 1))

    def _page(self, index):
        with self._lock:
            page = self._pages.get(index)
            if page is None:
                page = self._pages[index] = _Page(index, self._mint())
            return page

    def fetch_any(self, site, key="", sessions=None, url=None, urls=None, method="GET", headers=None, body=None,
                  variant="", timeout=None):
        """-> (the page's proxy, result). A refusal raises BoxRefused with
        `.candidate` = the page index and `.proxy`; a crash BoxUnavailable."""
        pages = [self._page(i) for i in range(self._n())]
        chosen = next((p for p in pages if p.lock.acquire(blocking=False)), None)
        if chosen is None:
            chosen = pages[0]
            chosen.lock.acquire()
        try:
            if urls:
                return chosen.proxy, [chosen.fetch(u, method, headers, body) for u in urls]
            return chosen.proxy, chosen.fetch(url, method, headers, body)
        except RecipeError as e:
            err = BoxRefused(f"lowes/fetch: {e}", chosen.index)
            err.proxy = chosen.proxy
            raise err from None
        except Exception as e:
            err = BoxUnavailable(f"lowes/fetch: {type(e).__name__}: {e}", chosen.index)
            err.proxy = chosen.proxy
            raise err from None
        finally:
            chosen.lock.release()

    def rotate(self, proxy, key=""):
        """A page was refused: give its slot a fresh proxy for the next open."""
        with self._lock:
            for index, page in self._pages.items():
                if page.proxy == proxy and page.driver is None:
                    page.proxy = self._mint()
                    return True
        return False

    def current(self, key=""):
        return [p.proxy for p in self._pages.values()]

    def reset(self, key=None):
        with self._lock:
            for page in self._pages.values():
                page.close()
            self._pages.clear()
