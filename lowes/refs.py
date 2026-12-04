"""Reference resolvers + the site constants the /lowes/* schemas need.

ONE param per input (tripadvisor QueryOrIdField convention, never a sibling
`url`/`id` pair). Each resolver takes the raw string and returns the key
the fetchers use, or raises ValueError with a user-facing message (RefField
turns it into a 400).

Identifiers on lowes.com (captured 2026-10-23/28):
  * product     the number ending a product link, /pd/<slug>/<productId>
                (5013207487; older items are 8 digits, 50354426). The
                "Item #" on the page (4913878) and the model number are
                NOT product ids: a search for either redirects to the
                product page, which /lowes/products/lookup uses.
  * category    the nValue ending a listing link, /pl/<path>/<nValue>
                (4294607728), optionally narrowed to a brand as
                /pl/<path>/<brand>/<nValue>-<brandNavStateID>; department
                landing pages are /c/<Name> (no nValue in the link, the
                page state carries it); best-seller pages are
                /best-sellers/<path>/<nValue>.
  * store       the 4-digit store number ending /store/<ST>-<City>/<no>
                (0595, leading zeros optional on the site); a 5-digit ZIP
                picks the nearest store (listing params only).
  * collection  GR_<n>, ending /collections/<slug>/GR_<n>.
  * question    a UUID, but its page needs the product id too:
                /questions/<slug>/<productId>/<questionId>, so the param
                takes that link or "<productId>/<questionId>".
"""
import re
from urllib.parse import unquote, urlparse

SITE = "https://www.lowes.com"

ROOT_NVALUE = "4294937087"          # "Departments": every department under it
DEALS_NVALUE = "1611079983848"      # /pl/Deals/<nValue>: the site's deals listing
PAGE_SIZE = 24                      # products per listing page (sites.maxProductPerPage)
MAX_LISTING_PAGE = 25               # the site lists 600 products at most (offset >= 696 is refused outright)
REVIEW_PAGE_SIZE = 10               # /rnr/r: fixed, `limit` is rejected
QUESTION_PAGE_SIZE = 10             # /rnr/q: fixed
STORE_SEARCH_MAX = 20

# public sort name -> the site's sortMethod token. The state lists seven
# sortMethods, but measured on a fresh session 2026-10-28 the server
# honours only these four: sortBy_priceLowToHigh / HighToLow fall back to
# featured (the site's own menu no longer offers a price sort) and
# sortBy_brand answers a page without state, so they are not exposed.
SORTS = {
    "featured": "sortBy_featured",
    "best_sellers": "sortBy_bestSellers",
    "top_rated": "sortBy_highestRated",
    "newest": "sortBy_newestArrivals",
}
# public review sort -> /rnr/r sortBy: the seven tokens of the site's own
# "Sort By" menu on a reviews page (read 2026-12-03). Other spellings
# (mostHelpful, highestRating, lowestRating) answer 400 isError.
REVIEW_SORTS = {
    "newest": "newestFirst",
    "oldest": "oldestFirst",
    "relevance": "relevancy",
    "photos": "photoReviews",
    "most_helpful": "helpfulness",
    "highest_rating": "highestToLowest",
    "lowest_rating": "lowestToHighest",
}

PRODUCT_ID_RE = re.compile(r"^[0-9]{5,12}$")
NVALUE_RE = re.compile(r"^[0-9]{6,16}(?:-[0-9]{6,16})?$")
STORE_RE = re.compile(r"^[0-9]{1,4}$")
ZIP_RE = re.compile(r"^[0-9]{5}$")
LATLNG_RE = re.compile(r"^-?[0-9]{1,3}(?:\.[0-9]+)?\s*,\s*-?[0-9]{1,3}(?:\.[0-9]+)?$")
COLLECTION_RE = re.compile(r"^GR_[0-9]+$", re.I)
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)

_LINK_PRODUCT_RE = re.compile(r"/(?:pd|wpd)/(?:[^/?#]+/)?([0-9]{5,12})(?:/|\?|#|$)")
_LINK_LISTING_RE = re.compile(r"/(?:pl|best-sellers)/(?:[^?#]*?/)?([0-9]{6,16}(?:-[0-9]{6,16})?)(?:/|\?|#|$)")
_LINK_DEPARTMENT_RE = re.compile(r"/c/([^/?#]+)")
_LINK_STORE_RE = re.compile(r"/store/(?:[^/?#]+/)?([0-9]{1,4})(?:/|\?|#|$)")
_LINK_COLLECTION_RE = re.compile(r"/collections/(?:[^/?#]+/)?(GR_[0-9]+)", re.I)
_LINK_QUESTION_RE = re.compile(r"/questions/[^/?#]+/([0-9]{5,12})/([0-9a-f-]{36})", re.I)
_LINK_SEARCH_RE = re.compile(r"[?&]searchTerm=([^&#]+)")


def _is_link(value):
    return value.startswith(("http://", "https://", "//", "www.lowes.com/", "lowes.com/"))


def _as_url(value):
    if value.startswith("//"):
        return "https:" + value
    if value.startswith(("www.lowes.com/", "lowes.com/")):
        return "https://" + value
    return value


def _host_ok(url):
    host = (urlparse(url).hostname or "").lower()
    return host == "lowes.com" or host.endswith(".lowes.com")


def _link(value, label):
    """The URL when `value` is a lowes.com link, None when it is not a link;
    ValueError for another site's link."""
    if not _is_link(value):
        return None
    url = _as_url(value)
    if not _host_ok(url):
        raise ValueError(f"Must be a lowes.com {label} link.")
    return url


def resolve_product(value):
    """Bare product id OR a lowes.com product link -> the product id."""
    value = (value or "").strip()
    url = _link(value, "product")
    if url is None:
        if PRODUCT_ID_RE.match(value):
            return value
        raise ValueError("Must be a Lowe's product id (the number ending a product link, e.g. 5013207487) "
                         "or a lowes.com product link (https://www.lowes.com/pd/<name>/<id>).")
    match = _LINK_PRODUCT_RE.search(url)
    if match:
        return match.group(1)
    raise ValueError("Must be a lowes.com product link (https://www.lowes.com/pd/<name>/<id>).")


def resolve_search_query(value):
    """A search term, or a lowes.com search link -> its searchTerm."""
    value = (value or "").strip()
    url = _link(value, "search") if _is_link(value) else None
    if url is None:
        return value
    match = _LINK_SEARCH_RE.search(url)
    if match:
        term = unquote(match.group(1).replace("+", " ")).strip()
        if term:
            return term
    raise ValueError("Must be a search term or a lowes.com search link (https://www.lowes.com/search?searchTerm=...).")


def resolve_category(value):
    """nValue (optionally brand-narrowed, "4294607728-4294926871") OR a
    lowes.com listing / best-sellers / department link -> the nValue, or the
    department path ("/c/Tools") for a department link, whose nValue only
    the page knows."""
    value = (value or "").strip()
    url = _link(value, "category")
    if url is None:
        if NVALUE_RE.match(value):
            return value
        if value.lower().startswith("/c/"):
            return "/c/" + value[3:].strip("/")
        raise ValueError("Must be a Lowe's category id (the number ending a listing link, e.g. 4294607728) or a "
                         "lowes.com category link (https://www.lowes.com/pl/<path>/<id>, /c/<Department> or "
                         "/best-sellers/<path>/<id>).")
    match = _LINK_LISTING_RE.search(url)
    if match:
        return match.group(1)
    match = _LINK_DEPARTMENT_RE.search(url)
    if match:
        return "/c/" + unquote(match.group(1))
    raise ValueError("Must be a lowes.com category link (https://www.lowes.com/pl/<path>/<id>, /c/<Department> "
                     "or /best-sellers/<path>/<id>).")


def is_department_path(category):
    return isinstance(category, str) and category.startswith("/c/")


def pad_store(number):
    """Lowe's store numbers are 4 digits with leading zeros ("0595")."""
    return str(int(number)).zfill(4)


def resolve_store(value):
    """Store number (0595 / 595) OR a lowes.com store link -> the 4-digit
    number; a 5-digit ZIP -> the ZIP (callers pick the nearest store)."""
    value = (value or "").strip()
    url = _link(value, "store")
    if url is None:
        if STORE_RE.match(value):
            return pad_store(value)
        if ZIP_RE.match(value):
            return value
        raise ValueError("Must be a Lowe's store number (e.g. 0595), a 5-digit US ZIP code, or a lowes.com store "
                         "link (https://www.lowes.com/store/<ST>-<City>/<number>).")
    match = _LINK_STORE_RE.search(url)
    if match:
        return pad_store(match.group(1))
    raise ValueError("Must be a lowes.com store link (https://www.lowes.com/store/<ST>-<City>/<number>).")


def resolve_store_number(value):
    """Store number OR store link only (no ZIP): for /stores/details."""
    value = (value or "").strip()
    if ZIP_RE.match(value) and not _is_link(value):
        raise ValueError("Must be a Lowe's store number (e.g. 0595) or a lowes.com store link; "
                         "use /lowes/stores/search to find stores near a ZIP code.")
    return resolve_store(value)


def is_zip(value):
    return isinstance(value, str) and bool(ZIP_RE.match(value))


def resolve_location(value):
    """A 5-digit ZIP or "lat,lng" -> the store locator's searchTerm. City
    names are rejected by the site ("Invalid search term")."""
    value = (value or "").strip()
    if ZIP_RE.match(value):
        return value
    if LATLNG_RE.match(value):
        lat, lng = [p.strip() for p in value.split(",")]
        return f"{lat},{lng}"
    raise ValueError('Must be a 5-digit US ZIP code (28117) or "latitude,longitude" (35.22,-80.84); '
                     "the store locator does not search city names.")


def resolve_collection(value):
    """GR_<n> OR a lowes.com collection link -> GR_<n>."""
    value = (value or "").strip()
    url = _link(value, "collection")
    if url is None:
        if COLLECTION_RE.match(value):
            return "GR_" + value[3:]
        raise ValueError("Must be a Lowe's collection id (GR_28003) or a lowes.com collection link "
                         "(https://www.lowes.com/collections/<name>/GR_<id>).")
    match = _LINK_COLLECTION_RE.search(url)
    if match:
        return "GR_" + match.group(1)[3:]
    raise ValueError("Must be a lowes.com collection link (https://www.lowes.com/collections/<name>/GR_<id>).")


def resolve_question(value):
    """A question link (/questions/<slug>/<productId>/<questionId>) OR
    "<productId>/<questionId>" -> (product_id, question_id) as one string
    "productId/questionId"."""
    value = (value or "").strip()
    url = _link(value, "question")
    if url is not None:
        match = _LINK_QUESTION_RE.search(url)
        if match and UUID_RE.match(match.group(2)):
            return f"{match.group(1)}/{match.group(2).lower()}"
        raise ValueError("Must be a lowes.com question link "
                         "(https://www.lowes.com/questions/<name>/<productId>/<questionId>).")
    parts = re.split(r"[/:]", value)
    if len(parts) == 2 and PRODUCT_ID_RE.match(parts[0]) and UUID_RE.match(parts[1]):
        return f"{parts[0]}/{parts[1].lower()}"
    raise ValueError("Must be a lowes.com question link (https://www.lowes.com/questions/<name>/<productId>/"
                     "<questionId>) or <productId>/<questionId> as listed by /lowes/products/questions.")


def split_question(ref):
    product_id, question_id = ref.split("/", 1)
    return product_id, question_id


# ---- link builders ---------------------------------------------------------------

def absolute(path):
    """A site-relative path -> absolute link (None stays None)."""
    if not path:
        return None
    if path.startswith(("http://", "https://")):
        return path
    if path.startswith("//"):
        return "https:" + path
    return SITE + (path if path.startswith("/") else "/" + path)


def image_link(path):
    """Product images come as absolute mobileimages.lowes.com URLs or as
    /productimages/<uuid>/<n>.jpg paths of that host."""
    if not path:
        return None
    if path.startswith(("http://", "https://")):
        return path
    if path.startswith("//"):
        return "https:" + path
    return "https://mobileimages.lowes.com" + (path if path.startswith("/") else "/" + path)


def product_link(product_id, pd_url=None):
    return absolute(pd_url) if pd_url else f"{SITE}/pd/product/{product_id}"


def listing_link(nvalue, path=None):
    return absolute(path) if path else f"{SITE}/pl/category/{nvalue}"


_STORE_NUMBER_ONLY_RE = re.compile(r"/store/\d+/?$")   # the dead /store/<number> form


def store_link(number, canonical=None, state=None, city=None):
    """A store's page: /store/<ST>-<City>/<number>, spaces in the city as
    hyphens (the form lowes.com links; its own canonicalStoreUrl keeps the
    space, "/store/CA-Los Angeles/2714"). /store/<number> alone is a 404
    (measured 2026-10-29), so without a canonical URL or the state and
    city the link is None rather than a dead one."""
    if canonical and "undefined" not in canonical and not _STORE_NUMBER_ONLY_RE.search(canonical):
        return absolute(re.sub(r"(?:\s|%20)+", "-", canonical.strip()))
    if state and city:
        return f"{SITE}/store/{state.strip().upper()}-{'-'.join(city.split())}/{pad_store(number)}"
    return None


def collection_link(group_id, pd_url=None):
    return absolute(pd_url) if pd_url else f"{SITE}/collections/collection/{group_id}"


def question_link(product_id, question_id):
    return f"{SITE}/questions/product/{product_id}/{question_id}"


def reviews_link(product_id):
    return f"{SITE}/reviews/product/{product_id}"
