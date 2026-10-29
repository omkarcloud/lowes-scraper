"""Lowe's transport: plain curl_cffi for the three surfaces Akamai leaves
open, and in-page fetches on a parked www.lowes.com page of the browser box
(recipes/lowes.py) for everything else. No account, no cookies kept on GKE.

Why this shape (research 2026-10-23/28, proof from the pod 2026-10-28):

  * OPEN (curl, the pod's own IP; probed 200 on direct, datacenter and
    residential from pod scrapers-patchright-depl-9697dc4b4-mxss6):
      /rnr/r/get-by-product/<id>?sortBy=..&offset=..   reviews JSON, 10 a page
      /rnr/q/get-by-product/<id>?offset=..             questions JSON, 10 a page
      /LowesSearchServices/resources/autocomplete/v2_0 search suggestions
  * WALLED (Akamai Bot Manager): /search, /pl/<path>/<nValue>, /pd/ and the
    /wpd/<id>/productdetail JSON, /store/api/*, /c/<Name>, /best-sellers/,
    /collections/api/*, the /questions/.. page. Every curl identity on
    every tier is answered 403 "Access Denied" or the behavioural challenge
    page (a UA x impersonation matrix from the pod, 2026-10-28), and a real
    browser's cookie jar replayed over curl from the browser's own IP does
    not pass the product JSON either, so these run as in-page fetch() on a
    parked, sensor-validated page on the Ubuntu box: box own IP 13/13
    surfaces, US residential exits 26/26 (private test worker, 2026-10-28).
    Since 2026-10-29 Akamai refuses the box IPs and US / datacenter exits
    (0/12 own IP, 0/6 US + datacenter) while UK residential passes (6/8),
    so the box browsers ride sticky GB exits (config.LOWES_BROWSER_EXIT).

Store localisation: the box recipe turns the `x-lowes-store` header into
the site's `sn` cookie before the fetch, so a listing is priced for that
store; the product JSON takes the store in its path. Without a store the
site assigns one from the exit's IP, so callers get a deterministic answer
only with a store, and every answer names the store it was priced for.

Egress: config.lowes_proxy() (knob LOWES_EXIT) for the curl surfaces,
one sticky exit per thread session, dropped on every retryable failure;
browser_client.ExitPool("lowe-s", ...) for the box browsers (knob
LOWES_BROWSER_EXIT), rotated on a refusal.

Failure taxonomy (scraper_errors, mapped to HTTP by route_glue):
  LowesUpstreamError  transport failure / 5xx / box unavailable   — retryable
  LowesBlocked        403 / 429 / challenge page / box refusal    — retryable
  LowesBadRequest     upstream 400                               — never retried
  LowesNotFound       unknown product / category / store / page  — never retried
"""
import json
import os
import sys
import threading
import time
from urllib.parse import quote, urlencode

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import browser_client
import config
import egress
from scraper_errors import BadRequest, Blocked, NotFound, UpstreamError
from lowes import parsers, refs
from lowes.refs import SITE

IMPERSONATE = "chrome"
JSON_TIMEOUT = 20
BOX_SITE = "lowe-s"
STORE_HEADER = "x-lowes-store"

JSON_HEADERS = {
    "accept": "application/json, text/plain, */*",
    "referer": SITE + "/",
}
PAGE_HEADERS = {"accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"}
BOX_JSON_HEADERS = {"accept": "application/json, text/plain, */*"}


class LowesUpstreamError(UpstreamError):
    """Transport failure, 5xx, a box outage or a malformed answer — retryable."""


class LowesBlocked(LowesUpstreamError, Blocked):
    """Akamai's 403 / 429 / challenge page, or the box refusing the exit — retryable on a fresh exit."""


class LowesBadRequest(BadRequest):
    """Upstream 400 — never retried."""


class LowesNotFound(NotFound):
    """Product / category / store / collection / question does not exist — never retried."""


# ---- curl sessions (the open JSON surfaces) ----------------------------------------
# One session per cheroot worker thread (a curl handle must not cross
# threads); keep-alive within the thread; dropped on every retryable
# failure so the retry rides a fresh exit.

_local = threading.local()


def _session():
    sess = getattr(_local, "session", None)
    if sess is None:
        from curl_cffi import requests as curl_requests
        sess = curl_requests.Session(impersonate=IMPERSONATE)
        proxy = config.lowes_proxy()
        if proxy:
            sess.proxies = {"http": proxy, "https": proxy}
        sess.headers["accept-language"] = egress.accept_language(proxy)
        _local.session = sess
    return sess


def _drop_session():
    sess = getattr(_local, "session", None)
    _local.session = None
    if sess is not None:
        try:
            sess.close()
        except Exception:
            pass


def _retrying(fn):
    """Run fn() under the shared retry policy (LowesUpstreamError only;
    NotFound / BadRequest surface immediately)."""
    last = None
    for attempt in range(1, config.MAX_RETRIES + 1):
        try:
            return fn()
        except LowesUpstreamError as e:
            last = e
            _drop_session()
            if attempt < config.MAX_RETRIES:
                time.sleep(config.RETRY_BACKOFF * attempt)
    raise last


def _curl_json(path, label, params=None):
    """GET one open JSON surface over curl -> parsed JSON."""
    def once():
        url = SITE + path + ("?" + urlencode(params) if params else "")
        try:
            resp = _session().get(url, headers=JSON_HEADERS, timeout=JSON_TIMEOUT)
        except Exception as e:
            raise LowesUpstreamError(f"request failed: {type(e).__name__}: {e}")
        text = resp.text or ""
        if resp.status_code in (403, 429) or parsers.is_access_denied(text):
            raise LowesBlocked(f"HTTP {resp.status_code} (Akamai) on {label}")
        if resp.status_code == 404:
            raise LowesNotFound(f"{label} not found")
        if resp.status_code == 400:
            raise LowesBadRequest(_rnr_error(text) or text[:200])
        if resp.status_code != 200:
            raise LowesUpstreamError(f"HTTP {resp.status_code} on {label}")
        try:
            payload = json.loads(text)
        except ValueError:
            raise LowesBlocked(f"non-JSON answer on {label}: {text[:120]!r}")
        if isinstance(payload, dict) and payload.get("isError"):
            # {"isError": true, "valErr": true}: the service rejected a parameter
            raise LowesBadRequest(f"Lowe's rejected the parameters of {label}")
        return payload
    return _retrying(once)


def _rnr_error(text):
    try:
        body = json.loads(text)
    except ValueError:
        return None
    return body.get("message") if isinstance(body, dict) else None


# ---- reviews / questions / suggestions (curl) --------------------------------------

def fetch_reviews(product_id, sort="newestFirst", offset=0, rating=None, search=None):
    """/rnr/r/get-by-product/<id> -> the reviews JSON (10 a page; `limit`
    is rejected by the service). A product with no reviews answers an
    empty list, not an error."""
    params = {"sortBy": sort or "newestFirst"}
    if offset:
        params["offset"] = int(offset)
    if rating:
        params["ratingValue"] = int(rating)
    if search:
        params["search"] = search
    return _curl_json(f"/rnr/r/get-by-product/{quote(str(product_id))}", f"reviews of {product_id}", params)


def fetch_questions(product_id, offset=0):
    """/rnr/q/get-by-product/<id> -> the questions JSON (10 a page; no sort)."""
    params = {"offset": int(offset)} if offset else None
    return _curl_json(f"/rnr/q/get-by-product/{quote(str(product_id))}", f"questions of {product_id}", params)


def fetch_suggestions(term, store=None):
    """The search box autocomplete -> {"terms": [...]}."""
    params = {"searchTerm": term, "store_location": store or "", "region": "", "userType": ""}
    return _curl_json("/LowesSearchServices/resources/autocomplete/v2_0", f"suggestions for {term!r}", params)


# ---- the browser box (walled surfaces) -----------------------------------------------
# The box keeps one browser per proxy URL; the SAME URL must reach every
# call that should land on that browser (browser_client.ExitPool), and a
# refusal (403 / 429 / challenge page inside the page) rotates the exit.

_EXITS = browser_client.ExitPool(BOX_SITE, config.lowes_browser_proxy, size=lambda: config.LOWES_BROWSER_SLOTS)


def _page_error(e):
    """A box 500 on a named browser: the page broke under the call (Akamai's
    challenge reloading the home page mid-warm-up, "Execution context was
    destroyed"; a slow exit timing out the home page) - an exit problem, not
    a box outage (503 busy / draining and unreachable boxes name no browser)."""
    return e.candidate is not None and "box answered 500" in str(e)


def _box_call(label, **kw):
    """A box fetch on whichever sticky exit's browser the box finds free
    (every exit is offered: ExitPool.fetch_any), rotating the one it used on
    a refusal or a page error (up to LOWES_BOX_ATTEMPTS); a box outage is
    retryable upstream."""
    last = None
    for _ in range(max(1, int(config.LOWES_BOX_ATTEMPTS))):
        try:
            return _EXITS.fetch_any(BOX_SITE, **kw)[1]
        except browser_client.BoxRefused as e:
            if e.candidate is not None:
                _EXITS.rotate(e.proxy)
            last = LowesBlocked(f"{label}: Akamai refused the exit in the box browser: {e}")
        except browser_client.BoxUnavailable as e:
            if not _page_error(e):
                raise LowesUpstreamError(f"{label}: browser box unavailable: {e}")
            _EXITS.rotate(e.proxy)
            last = LowesUpstreamError(f"{label}: the page broke in the box browser: {e}")
    raise last


def _box_headers(store=None, json_answer=False):
    headers = dict(BOX_JSON_HEADERS if json_answer else PAGE_HEADERS)
    if store:
        headers[STORE_HEADER] = refs.pad_store(store)
    return headers


def _status_check(res, label):
    status = int(res.get("status") or 0)
    body = res.get("body") or ""
    if status in (403, 429) or parsers.is_access_denied(body):
        raise LowesBlocked(f"HTTP {status} (Akamai) inside the box browser on {label}")
    if status == 404 or parsers.is_not_found_page(body):
        raise LowesNotFound(f"{label} not found")
    if status == 400:
        raise LowesBadRequest(_rnr_error(body) or f"Lowe's rejected {label}")
    if status >= 500 or status == 0:
        raise LowesUpstreamError(f"HTTP {status} inside the box browser on {label}")
    if status != 200:
        raise LowesUpstreamError(f"HTTP {status} inside the box browser on {label}: {body[:120]!r}")
    return body, res.get("final_url") or ""


def box_page(path, label, store=None, stateless_is_not_found=False):
    """One server-rendered page as an in-page fetch -> (state dict, final
    url). A page without the state blob is a transport surprise (the
    challenge page is caught by the recipe; a 404 shell is NotFound) —
    except where the site answers an unknown record with a stateless 200
    page (`stateless_is_not_found`: the question page)."""
    res = _box_call(label, url=SITE + path, method="GET", headers=_box_headers(store))
    body, final = _status_check(res, label)
    state = parsers.extract_state(body)
    if state is None:
        if stateless_is_not_found:
            raise LowesNotFound(f"{label} not found")
        raise LowesUpstreamError(f"{label}: page carried no state (title {parsers.page_title(body)!r})")
    return state, final


def box_json(path, label, store=None):
    """One JSON surface as an in-page fetch -> parsed JSON."""
    res = _box_call(label, url=SITE + path, method="GET", headers=_box_headers(store, json_answer=True))
    body, _ = _status_check(res, label)
    try:
        return json.loads(body)
    except ValueError:
        raise LowesUpstreamError(f"non-JSON answer inside the box browser on {label}: {body[:120]!r}")


# ---- listing pages -----------------------------------------------------------------

def listing_query(page=1, sort=None, min_price=None, max_price=None, refinements=None, extra=None):
    """The query string of a search / category listing (only the site's
    own parameter names: an unknown parameter is refused at the edge)."""
    params = dict(extra or {})
    if page and page > 1:
        params["offset"] = (page - 1) * refs.PAGE_SIZE
    if sort and sort != "featured":
        params["sortMethod"] = refs.SORTS.get(sort, sort)
    if min_price is not None:
        params["minPrice"] = int(min_price) if float(min_price).is_integer() else min_price
    if max_price is not None:
        params["maxPrice"] = int(max_price) if float(max_price).is_integer() else max_price
    if refinements:
        params["refinement"] = ",".join(refinements)
    return ("?" + urlencode(params)) if params else ""


def fetch_search_page(query, store=None, catalog=None, **listing):
    """/search?searchTerm=.. -> (state, final url). An item / model number
    search 302s to the product page: the state is then the product
    page's and the final url names the product."""
    extra = {"searchTerm": query}
    if catalog:
        extra["catalog"] = catalog
    path = "/search" + listing_query(extra=extra, **listing)
    return box_page(path, f"search {query!r}", store=store)


def fetch_category_page(nvalue, store=None, **listing):
    """/pl/<path>/<nValue> -> (state, final url). The path slug is not
    checked by the site; a brand-narrowed nValue (<n>-<brand>) works in
    the same position."""
    path = f"/pl/category/{nvalue}" + listing_query(**listing)
    return box_page(path, f"category {nvalue}", store=store)


def fetch_department_page(name):
    """/c/<Name> -> state (taxonomy)."""
    return box_page(f"/c/{quote(name)}", f"department {name}")[0]


def fetch_best_sellers_page(nvalue=None, store=None):
    """/best-sellers/<path>/<nValue> (root: /best-sellers/<rootNValue>) -> state."""
    path = f"/best-sellers/{refs.ROOT_NVALUE}" if not nvalue or nvalue == refs.ROOT_NVALUE else f"/best-sellers/category/{nvalue}"
    return box_page(path, f"category {nvalue or 'root'}", store=store)[0]


def fetch_question_page(product_id, question_id):
    """/questions/<slug>/<productId>/<questionId> -> state (the slug is not
    checked; an unknown question id answers a 200 page without state)."""
    return box_page(f"/questions/product/{product_id}/{question_id}", f"question {question_id}",
                    stateless_is_not_found=True)[0]


# ---- product / collection / store JSON (box) ---------------------------------------

def fetch_product(product_id, store=None, zip_code=None):
    """/wpd/<id>/productdetail/<store>/Guest[/<zip>] -> the product JSON.
    An unknown id answers the site's 404 shell (NotFound)."""
    store_segment = refs.pad_store(store) if store else "undefined"
    path = f"/wpd/{product_id}/productdetail/{store_segment}/Guest"
    if zip_code:
        path += f"/{zip_code}"
    if store:
        path += f"?nearByStore={refs.pad_store(store)}"
    return box_json(path, f"product {product_id}")


def fetch_group_detail(product_id, group_ids, store=None):
    """/wpd/groupDetail/<id>/<store>/Guest?groupIds=GR_x -> [collection, ...]."""
    if not group_ids:
        return []
    store_segment = refs.pad_store(store) if store else "undefined"
    path = f"/wpd/groupDetail/{product_id}/{store_segment}/Guest?groupIds={','.join(group_ids)}"
    try:
        payload = box_json(path, f"collections of {product_id}")
    except (LowesNotFound, LowesBadRequest):
        return []
    return payload if isinstance(payload, list) else []


def fetch_product_faq(product_id):
    """/product-faq-svc/faq/<id> -> [{question, answer}] (the site's AI FAQ), [] when none."""
    try:
        payload = box_json(f"/product-faq-svc/faq/{product_id}", f"FAQ of {product_id}")
    except (LowesNotFound, LowesBadRequest):
        return []
    return payload if isinstance(payload, list) else []


def fetch_collection(group_id, store=None):
    """/collections/api/items/GR_<n>/COLL_MANDATORY/<store>/Guest -> the set JSON."""
    store_number = refs.pad_store(store) if store else "0595"
    path = f"/collections/api/items/{group_id}/COLL_MANDATORY/{store_number}/Guest?nearByStoreNumber={store_number}"
    payload = box_json(path, f"collection {group_id}")
    if not isinstance(payload, dict) or not (payload.get("collectionDetails") or payload.get("normalizedCollectionItems")):
        raise LowesNotFound(f"collection {group_id} not found")
    return payload


def fetch_store_search(term, limit=10):
    """/store/api/search?searchTerm=<zip|lat,lng> -> {"stores": [...]}.
    The site rejects anything but a ZIP or coordinates (400)."""
    params = {"searchTerm": term, "maxResults": int(limit), "responseGroup": "large"}
    return box_json("/store/api/search?" + urlencode(params), f"stores near {term}")


def fetch_store(number):
    """/store/storedetails/<no> + /store/api/<no> (+ the store page state)
    -> (details, extra, page_state). An unknown number answers an empty
    shell (NotFound)."""
    number = refs.pad_store(number)
    extra = box_json(f"/store/api/{number}", f"store {number}")
    if parsers.is_empty_store(extra):
        raise LowesNotFound(f"store {number} not found")
    details = box_json(f"/store/storedetails/{number}", f"store {number} details")
    canonical = extra.get("canonicalStoreUrl") if isinstance(extra, dict) else None
    page_state = None
    if canonical:
        try:
            page_state = box_page(canonical, f"store {number} page")[0]
        except LowesUpstreamError:
            page_state = None
    return details, extra, page_state


if __name__ == "__main__":
    # Smoke test against the box (BROWSER_BOX_URLS) + the open curl surfaces.
    started = time.monotonic()
    state, _ = fetch_search_page("cordless drill", store="0595")
    print(f"search ({time.monotonic() - started:.1f}s): {state.get('itemCount')} items, store {state.get('selectedStoreNumber')!r}")
    started = time.monotonic()
    product = fetch_product("5013207487", store="0595", zip_code="28117")
    print(f"product ({time.monotonic() - started:.1f}s):", list(product.get("productDetails", {}))[:1])
    started = time.monotonic()
    reviews = fetch_reviews("5013207487")
    print(f"reviews ({time.monotonic() - started:.1f}s): {reviews.get('totalResults')} total")
