"""lowes.com payloads -> clean dicts. Pure functions, no I/O.

Inputs (lowes/fixtures, captured 2026-10-28 through a headed Chrome):
  * listing pages (/search, /pl/<path>/<nValue>): the server-rendered
    `window['__PRELOADED_STATE__']` blob (extract_state), 24 tiles in
    `itemList` with the store-or-network price and the fulfillment
    inventory per tile, facets, the category subtree, sort methods
  * /wpd/<id>/productdetail/<store>/Guest[/<zip>]: the product JSON the
    product page is built from (94 product fields, store price, stock per
    method with the nearest stores, aisle/bay, promotions, collection)
  * /rnr/r/get-by-product and /rnr/q/get-by-product: reviews / questions
    JSON (10 a page; the question page state carries the answers)
  * /store/api/search, /store/storedetails/<no>: the store locator
  * /c/<Name>, /best-sellers/<path>/<nValue>: department taxonomy, the
    best-seller tree + products
  * /collections/api/items/GR_<n>/COLL_MANDATORY/<store>/Guest: a set's members
  * the autocomplete and product-FAQ JSON

Key naming: snake_case, `link` for URLs, booleans as questions, prices as
numbers + `currency`, dates ISO, null for absent values. Nothing here
raises on a partial payload."""
import html as html_lib
import json
import re
from datetime import datetime, timezone
from urllib.parse import quote_plus

from lowes import refs

_STATE_RE = re.compile(r"window\[\s*['\"]__PRELOADED_STATE__['\"]\s*\]\s*=\s*", re.S)
_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.S | re.I)
_TAG_RE = re.compile(r"<[^>]+>")
CURRENCY = "USD"


# ---- page helpers ----------------------------------------------------------------

def extract_state(page_html):
    """The page's __PRELOADED_STATE__ dict, or None when the page has none."""
    if not page_html:
        return None
    match = _STATE_RE.search(page_html)
    if not match:
        return None
    try:
        obj, _ = json.JSONDecoder().raw_decode(page_html, match.end())
    except ValueError:
        return None
    return obj if isinstance(obj, dict) else None


def page_title(page_html):
    match = _TITLE_RE.search(page_html or "")
    return html_lib.unescape(match.group(1)).strip() if match else ""


def is_not_found_page(page_html):
    """The site's own 404 shell (served as HTTP 404 at /notfound, /404, or
    under the requested path)."""
    title = page_title(page_html)
    return "404" in title and "not found" in title.lower()


def is_access_denied(page_html):
    head = (page_html or "")[:1500]
    return "<TITLE>Access Denied</TITLE>" in head or "<title>Access Denied</title>" in head


# ---- scalars ---------------------------------------------------------------------

def _num(value):
    """"4.6" -> 4.6, "630" -> 630, 129 -> 129; None / "" / junk -> None."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value
    text = str(value).strip().replace(",", "").replace("$", "")
    if not text:
        return None
    try:
        return int(text)
    except ValueError:
        try:
            return float(text)
        except ValueError:
            return None


def _int(value):
    n = _num(value)
    return int(n) if isinstance(n, (int, float)) else None


def _text(value):
    """Collapsed, entity-decoded text; None when empty."""
    if value is None:
        return None
    text = html_lib.unescape(str(value))
    text = _TAG_RE.sub(" ", text)
    text = " ".join(text.split())
    return text or None


def _flag(value):
    """"Y"/"N", "true"/"false", 1/0 -> bool; None when unknown."""
    if isinstance(value, bool):
        return value
    if value is None:
        return None
    low = str(value).strip().lower()
    if low in ("y", "yes", "true", "1"):
        return True
    if low in ("n", "no", "false", "0"):
        return False
    return None


def _iso(value):
    """ISO instant / "2026-10-26T15:00:00-07:00" / epoch ms / epoch s /
    "2026-10-31 23:59:59" -> ISO 8601 (UTC for instants); None otherwise."""
    if value in (None, "", 0):
        return None
    if isinstance(value, (int, float)):
        seconds = value / 1000 if value > 10_000_000_000 else value
        try:
            return datetime.fromtimestamp(seconds, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        except (OverflowError, OSError, ValueError):
            return None
    text = str(value).strip()
    for fmt in ("%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M%z",
                "%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%m-%d-%Y-%H:%M UTC", "%m/%d/%Y"):
        try:
            parsed = datetime.strptime(text, fmt)
        except ValueError:
            continue
        if parsed.tzinfo is not None:
            return parsed.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        if fmt in ("%Y-%m-%d", "%m/%d/%Y"):
            return parsed.strftime("%Y-%m-%d")
        return parsed.strftime("%Y-%m-%dT%H:%M:%SZ")
    return None


def _date(value):
    iso = _iso(value)
    return iso[:10] if iso else None


def _first(items):
    return items[0] if isinstance(items, list) and items else None


# ---- prices ----------------------------------------------------------------------

def parse_price(price):
    """A tile's / product's `location.price` -> {amount, was, savings,
    is_on_sale, type, min, max, is_range, currency, ...}. Lowe's prices a
    page for a store ("STORE"), nationally ("NETWORK") or as special order
    ("SOS"); a product sold in variants carries a range instead of one
    amount; tiles the site cannot price have no block at all."""
    if not isinstance(price, dict) or not price:
        return None
    rows = price.get("pricingDataList") or []
    selling = next((r for r in rows if isinstance(r, dict) and r.get("usageType") == "SELLING"), None) \
        or (rows[0] if rows and isinstance(rows[0], dict) else {})
    amount = _num(price.get("sellingPrice"))
    if amount is None:
        amount = _num(selling.get("finalPrice"))
    was = None
    display = (price.get("displayType") or selling.get("displayType") or "").upper()
    if display == "WAS":
        was = _num(selling.get("basePrice"))
        if was is not None and amount is not None and was <= amount:
            was = None
    savings = selling.get("savings") if isinstance(selling.get("savings"), dict) else {}
    saving_amount = _num(savings.get("totalAmount") or savings.get("amount"))
    if saving_amount is None and was is not None and amount is not None:
        saving_amount = round(was - amount, 2)
    saving_percent = _num(savings.get("totalPercentage") or savings.get("percentage"))
    if saving_percent is None and was and amount is not None and was > 0:
        saving_percent = round((was - amount) / was * 100)
    lo, hi = _num(price.get("minPrice")), _num(price.get("maxPrice"))
    return {
        "amount": amount if amount is not None else lo,
        "was": was,
        "savings": {"amount": saving_amount, "percent": saving_percent,
                    "ends_at": _iso(savings.get("endDateTime") or savings.get("endDate"))}
        if (was is not None or saving_amount) else None,
        "is_on_sale": was is not None,
        "is_deal_of_the_day": bool(selling.get("dotd")),
        "min": lo, "max": hi, "is_range": lo is not None and hi is not None and lo != hi,
        "type": _price_type(price),      # store | network | sos
        "currency": CURRENCY,
    }


def _price_type(price):
    """STORE (the selected store's price), NETWORK (national) or SOS
    (special order / marketplace); other internal codes (PCR for a set's
    bundle price) are not a scope and read as null."""
    value = (price.get("type") or "").lower()
    return value if value in ("store", "network", "sos") else None


def parse_price_per_unit(ppu):
    if not isinstance(ppu, dict) or not ppu:
        return None
    amount = _num(ppu.get("price") or ppu.get("unitPrice") or ppu.get("sellingPrice"))
    unit = _text(ppu.get("unit") or ppu.get("uom") or ppu.get("unitOfMeasure"))
    if amount is None and unit is None:
        return None
    return {"amount": amount, "unit": unit, "currency": CURRENCY}


# ---- fulfillment -----------------------------------------------------------------

_METHODS = {"Parcel": "shipping", "Pickup": "pickup", "Delivery": "delivery", "ExpeditedDelivery": "same_day_delivery"}


def _promise_date(method):
    dates = method.get("parcelDates") or []
    standard = next((d for d in dates if isinstance(d, dict) and d.get("carrierType") == "STANDARD"), None)
    chosen = standard or _first(dates)
    return _date(chosen.get("promiseDate")) if isinstance(chosen, dict) else None


def _method(entry):
    if not isinstance(entry, dict):
        return None
    lead_days = _int(entry.get("itmLdTmDays"))
    out = {
        "is_available": bool(entry.get("isAvlSts")),
        "quantity": _int(entry.get("onhandQty")),
        "network_quantity": _int(entry.get("totalQty")),
        "lead_time_days": lead_days,
        "earliest_date": _promise_date(entry) or _date(entry.get("itmLdTm") or entry.get("availabilityDate")),
    }
    name = (entry.get("fullMtdMsg") or "").lower()
    if name == "pickup":
        out["nearest_stores"] = [{
            "store_number": refs.pad_store(s["lctNbr"]) if s.get("lctNbr") is not None else None,
            "distance_miles": _num(s.get("distance")),
            "is_available": bool(s.get("isAvlSts")),
            "quantity": _int(s.get("onhandQty")),
        } for s in (entry.get("nearestStores") or []) if isinstance(s, dict)] or None
    if name == "expediteddelivery":
        out["carrier"] = _text(entry.get("fullCarrier"))
    return out


def parse_fulfillment(avail_list):
    """`itemInventory.itemAvailList` (tile) or the analyticsData methods
    (product) -> {shipping, pickup, delivery, same_day_delivery}."""
    out = {key: None for key in _METHODS.values()}
    for entry in avail_list or []:
        if not isinstance(entry, dict):
            continue
        key = _METHODS.get(entry.get("fullMtdMsg"))
        if key:
            out[key] = _method(entry)
    return out


def _availability(promo_obj, fulfillment):
    """A tile's one-line availability verdict."""
    flags = [m["is_available"] for m in fulfillment.values() if isinstance(m, dict)]
    if not flags:
        return None
    return any(flags)


# ---- promotions ------------------------------------------------------------------

def parse_promotions(promotion):
    """`location.promotion` -> the shipping / finance promotions with their
    labels and dates (the message blocks are mostly empty strings)."""
    if not isinstance(promotion, dict):
        return []
    out = []
    for group in ("shippingPromotions", "financePromotions", "promotions", "productPromotions"):
        for promo in promotion.get(group) or []:
            if not isinstance(promo, dict):
                continue
            label = _text((promo.get("listingPageMessage") or {}).get("label")) if isinstance(promo.get("listingPageMessage"), dict) else None
            short = _text((promo.get("detailPageMessage") or {}).get("shortDescription")) if isinstance(promo.get("detailPageMessage"), dict) else None
            ends = promo.get("endDateTime")
            out.append({
                "id": promo.get("promoId"),
                "name": _text(promo.get("promoName")),
                "label": label or short or _text((promo.get("message") or {}).get("shortDescription")) if isinstance(promo.get("message"), dict) else label,
                "kind": _text(promo.get("promoType")),
                "group": _text(promo.get("promoGroupCode")) or group,
                "starts_at": _iso(promo.get("startDateTime")),
                "ends_at": None if str(ends or "").startswith("9999") else _iso(ends),
            })
    return out


# ---- product tiles (listings) ----------------------------------------------------

def _images(epc, main_image):
    urls = []
    if main_image:
        urls.append(refs.image_link(main_image))
    for img in (epc or {}).get("additionalImages") or []:
        if isinstance(img, dict) and img.get("baseUrl"):
            link = refs.image_link(img["baseUrl"])
            if link not in urls:
                urls.append(link)
    return urls


def _videos(epc):
    out = []
    for video in (epc or {}).get("videoStreams") or []:
        if not isinstance(video, dict):
            continue
        out.append({
            "title": _text(video.get("view") or video.get("name")),
            "link": video.get("url"),
            "thumbnail": video.get("thumbnailLoc"),
            "duration_seconds": round(_num(video.get("duration")) / 1000) if _num(video.get("duration")) else None,
        })
    return out


def _specs(rows):
    out = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        key = _text(row.get("key"))
        if not key:
            continue
        out.append({"name": key.rstrip(":"), "value": _text(row.get("value")), "group": _text(row.get("group"))})
    return out


def _hierarchy(merch):
    if not isinstance(merch, dict) or not merch:
        return None
    return {
        "business_area": _text(merch.get("businessAreaDescription")),
        "division": _text(merch.get("divisionDescription")),
        "sub_division": _text(merch.get("subDivisionDescription")),
        "product_group": _text(merch.get("productGroupDescription")),
        "assortment": _text(merch.get("assortmentDescription")),
    }


def _program(product):
    program = product.get("programType")
    value = program.get("value") if isinstance(program, dict) else program
    value = _text(value) or _text(_first(product.get("programTypes")))
    return value.lower().replace("consumer-", "").replace(" ", "_") if value else None


def _collection_ref(product):
    group = product.get("collection") if isinstance(product.get("collection"), dict) else _first(product.get("groups"))
    if not isinstance(group, dict) or not group.get("id"):
        return None
    return {"id": group.get("id"), "type": _text(group.get("type")), "link": refs.absolute(group.get("url"))}


def _variants(item, product):
    group = item.get("swatchVariationGroup") if isinstance(item, dict) else None
    variants = []
    if isinstance(group, dict):
        for v in group.get("variants") or group.get("items") or []:
            if isinstance(v, dict):
                pid = v.get("omniItemId") or v.get("productId")
                variants.append({"id": pid, "name": _text(v.get("name") or v.get("description") or v.get("value")),
                                 "link": refs.product_link(pid, v.get("pdURL")) if pid else None,
                                 "image": refs.image_link(v.get("imageUrl") or v.get("swatchImage"))})
    return {"has_variants": bool(product.get("showVariants")) or bool(variants), "variants": variants or None}


def parse_tile(item):
    """One `itemList` entry -> product summary (price and stock for the
    store the page was priced for)."""
    if not isinstance(item, dict):
        return None
    product = item.get("product") or {}
    location = item.get("location") or {}
    pid = product.get("omniItemId")
    if not pid:
        return None
    epc = product.get("epc") or {}
    fulfillment = parse_fulfillment((location.get("itemInventory") or {}).get("itemAvailList"))
    promo_obj = location.get("promotionObj") or {}
    badge = location.get("badge")
    badges = [_text(b.get("name") or b.get("label") or b.get("badgeName")) for b in badge.values() if isinstance(b, dict)] if isinstance(badge, dict) else \
        [_text(b.get("name") or b.get("label")) if isinstance(b, dict) else _text(b) for b in badge] if isinstance(badge, list) else []
    badges = [b for b in badges if b]
    main_image = product.get("imageUrl")
    if not main_image and isinstance(_first(product.get("imageUrls")), dict):
        main_image = _first(product.get("imageUrls")).get("value")
    out = {
        "id": str(pid),
        "item_number": _text(product.get("itemNumber") or product.get("lin")),
        "model_number": _text(product.get("modelId")),
        "name": _text(product.get("description")),
        "brand": _text(product.get("brand")),
        "link": refs.product_link(pid, product.get("pdURL")),
        "image": refs.image_link(main_image),
        "images": _images(epc, main_image),
        "videos": _videos(epc) or None,
        "rating": _num(product.get("rating")),
        "review_count": _int(product.get("reviewCount")),
        "price": parse_price(location.get("price")),
        "price_per_unit": parse_price_per_unit(product.get("pricePerUnit")),
        "is_in_stock": _availability(promo_obj, fulfillment),
        "has_free_shipping": bool(promo_obj.get("freeShipping")) if promo_obj else None,
        "fulfillment": fulfillment,
        "promotions": parse_promotions(location.get("promotion")) or None,
        "badges": badges or None,
        "key_specs": _specs(product.get("productSpecs")) or None,
        "package_quantity": _int(product.get("packageQuantity")),
        "program_type": _program(product),
        "is_marketplace": bool(product.get("marketplace")),
        "is_sponsored": bool(product.get("sponsored")),
        "is_buyable": _flag(product.get("isBuyable")),
        "is_special_order": bool(location.get("sosVendorDirect")) or _program(product) == "sos"
        or _price_type(location.get("price") or {}) == "sos",
        "is_live_goods": bool(product.get("isLiveGoods")),
        **_variants(item, product),
        "collection": _collection_ref(product),
        "category_id": _first(list((product.get("categories") or {}).keys())) if isinstance(product.get("categories"), dict) else None,
        "hierarchy": _hierarchy(product.get("merchandisingHierarchy")),
    }
    return out


def _facet_values(values):
    out = []
    for v in values or []:
        if not isinstance(v, dict):
            continue
        out.append({"id": v.get("navStateID") or v.get("id"), "name": _text(v.get("name") or v.get("value")),
                    "count": _int(v.get("itemCount") or v.get("count")),
                    "is_selected": bool(v.get("selected") or v.get("isSelected"))})
    return out


def parse_facets(facets):
    out = []
    for facet in facets or []:
        if not isinstance(facet, dict):
            continue
        values = _facet_values(facet.get("facetValues"))
        if not values:
            continue
        out.append({"name": _text(facet.get("name")), "values": values})
    return out


def _category_node(node, link_prefix=None):
    if not isinstance(node, dict):
        return None
    url = node.get("url") or node.get("ctaUrl")
    nvalue = node.get("nValue") or node.get("nvalue")
    return {
        "id": nvalue,
        "name": _text(node.get("name") or node.get("linkText") or node.get("displayName")),
        "link": refs.absolute(url) if url else (refs.listing_link(nvalue) if nvalue else None),
        "product_count": _int(node.get("productCount")),
        "is_leaf": bool(node.get("leaf")) if node.get("leaf") is not None else None,
        "subcategories": [c for c in (_category_node(s) for s in node.get("subCategories") or []) if c] or None,
    }


def parse_listing(state, page=1, sort=None):
    """A search / category listing state -> results + facets + categories +
    store context + a `pagination` block. `page` is the caller's page (the
    state's offset is authoritative when present); `sort` is the caller's
    sort, reported when the state does not echo one (it echoes the sort
    only for some pages)."""
    state = state or {}
    items = [t for t in (parse_tile(i) for i in state.get("itemList") or []) if t]
    total = _int(state.get("itemCount")) or _int(state.get("productCount")) or 0
    pagination = state.get("pagination") if isinstance(state.get("pagination"), dict) else {}
    offset = _int(state.get("offset"))
    current = (offset // refs.PAGE_SIZE + 1) if offset is not None else (_int(pagination.get("page")) or page)
    site_pages = _int(pagination.get("pageCount"))
    if site_pages is None:
        site_pages = -(-total // refs.PAGE_SIZE) if total else 0
    total_pages = min(site_pages, refs.MAX_LISTING_PAGE)
    selected = state.get("selectedStore") if isinstance(state.get("selectedStore"), dict) else {}
    selected_store = selected.get("store") if isinstance(selected.get("store"), dict) else selected
    store_number = state.get("selectedStoreNumber") or state.get("sn") or selected.get("storeNumber") or (selected_store or {}).get("id")
    categories = state.get("categories") or []
    tree = [c for c in (_category_node(n) for n in categories) if c]
    breadcrumbs = [{"name": _text(b.get("name")), "id": b.get("nValue"), "link": refs.absolute(b.get("url"))}
                   for b in state.get("breadcrumbs") or [] if isinstance(b, dict)]
    selected_facets = state.get("selectedFacets") if isinstance(state.get("selectedFacets"), dict) else {}
    return {
        "title": _text(state.get("title")),
        "category_id": state.get("nValue") or (breadcrumbs[-1]["id"] if breadcrumbs and breadcrumbs[-1].get("id") else None),
        "breadcrumbs": breadcrumbs or None,
        "spell_corrected_to": _text(state.get("spellCorrectedTerms")),
        "is_partial_match": bool(state.get("partialMatch")),
        "sponsored_count": _int(state.get("sponsoredItemCount")),
        "store": {
            "number": refs.pad_store(store_number) if store_number else None,
            "name": _text((selected_store or {}).get("storeName") or (selected_store or {}).get("store_name")),
            "city": _text(state.get("city") or (selected_store or {}).get("city")),
            "state": _text(state.get("state") or (selected_store or {}).get("state")),
            "zip": _text(state.get("zipcode") or (selected_store or {}).get("zip")),
            "price_type": (items[0]["price"] or {}).get("type") if items and items[0].get("price") else None,
        } if store_number else None,
        "results": items,
        "facets": parse_facets(state.get("facets")) or None,
        "selected_refinements": {k: v for k, v in selected_facets.items()} or None,
        "sort": next((k for k, v in refs.SORTS.items() if v == state.get("selectedSortMethod")), None) or sort or "featured",
        "categories": tree or None,
        "pagination": {"page": current, "items_per_page": refs.PAGE_SIZE, "total_pages": total_pages,
                       "total_count": total},
    }


# ---- the product record (/wpd/) ---------------------------------------------------

def _measure(block):
    if not isinstance(block, dict) or block.get("value") in (None, ""):
        return None
    return {"value": _num(block.get("value")), "unit": _text(block.get("uom"))}


def _dimensions(product):
    m = product.get("measurements") if isinstance(product.get("measurements"), dict) else {}
    dims = {
        "width": _measure(m.get("width")) or ({"value": _num(product.get("itemWidthMeasure")), "unit": "Inches"} if _num(product.get("itemWidthMeasure")) else None),
        "height": _measure(m.get("height")) or ({"value": _num(product.get("itemHeightMeasure")), "unit": "Inches"} if _num(product.get("itemHeightMeasure")) else None),
        "depth": _measure(m.get("depth")) or ({"value": _num(product.get("itemDepthMeasure")), "unit": "Inches"} if _num(product.get("itemDepthMeasure")) else None),
        "weight": _measure(m.get("grossWeight")) or _measure(m.get("netWeight")) or ({"value": _num(product.get("weight") or product.get("itemWeightMeasure")), "unit": "Pounds"} if _num(product.get("weight") or product.get("itemWeightMeasure")) else None),
        "volume": _measure(m.get("cube")) or ({"value": _num(product.get("itemCubeMeasure")), "unit": "Cubic Feet"} if _num(product.get("itemCubeMeasure")) else None),
        "net_content": _measure(m.get("netContent")),
    }
    return dims if any(dims.values()) else None


def _documents(product):
    out = []
    for guide in product.get("guides") or []:
        if isinstance(guide, dict) and guide.get("url"):
            out.append({"title": _text(guide.get("guideTitle")), "type": _text(guide.get("type")), "link": guide.get("url")})
    return out


def _barcodes(product):
    out = []
    for row in product.get("barcodes") or []:
        if isinstance(row, dict) and row.get("code"):
            out.append({"code": str(row["code"]), "level": _text(row.get("hierarchyLevel")), "quantity": _int(row.get("qty"))})
    return out


def _bullets(product):
    out = []
    for row in product.get("marketingBullets") or []:
        text = _text(row.get("value")) if isinstance(row, dict) else _text(row)
        if text:
            out.append(text)
    return out


def _aisle_bay(detail):
    inv = detail.get("itemInventory") if isinstance(detail.get("itemInventory"), dict) else {}
    loc = inv.get("productLocation") if isinstance(inv.get("productLocation"), dict) else {}
    locations = []
    locator = (detail.get("location") or {}).get("locator") if isinstance(detail.get("location"), dict) else None
    for store in (locator or {}).get("storeProductLocations") or []:
        for spot in (store.get("productLocation") or []) if isinstance(store, dict) else []:
            if isinstance(spot, dict):
                locations.append({"aisle": _text(spot.get("aisle")), "bay": _text(spot.get("bay")), "section": _text(spot.get("level"))})
    primary = {"aisle": _text(loc.get("aisle")), "bay": _text(loc.get("bay"))} if loc else (locations[0] if locations else None)
    return primary, locations or None


def _product_fulfillment(detail):
    inv = detail.get("itemInventory") if isinstance(detail.get("itemInventory"), dict) else {}
    analytics = inv.get("analyticsData") if isinstance(inv.get("analyticsData"), dict) else {}
    methods = [analytics.get(k) for k in ("parcel", "pickup", "truck", "delivery", "expeditedDelivery") if isinstance(analytics.get(k), dict)]
    if methods:
        return parse_fulfillment(methods)
    location = detail.get("location") if isinstance(detail.get("location"), dict) else {}
    return parse_fulfillment((location.get("itemInventory") or {}).get("itemAvailList"))


def _social_proof(messages):
    if not isinstance(messages, dict):
        return None
    out = {
        "bought_last_week": _text(messages.get("socialProofingMessage")),
        "bought_last_month": _text(messages.get("socialProofingMessageLastMonth")),
        "pros_bought_last_week": _text(messages.get("socialProofingMessageProLastWeek")),
        "pros_bought_last_month": _text(messages.get("socialProofingMessageProLastMonth")),
        "repeat_buyers": _text(messages.get("reOrderMessageLastYear")),
    }
    return out if any(out.values()) else None


def _store_block(store):
    """The store a /wpd/ answer was priced for (storeDetails)."""
    if not isinstance(store, dict) or not (store.get("id") or store.get("storeNumber")):
        return None
    number = store.get("id") or store.get("storeNumber")
    city, state = _text(store.get("city")), _text(store.get("state"))
    return {"number": refs.pad_store(number), "name": _text(store.get("storeName") or store.get("store_name")),
            "city": city, "state": state, "zip": _text(store.get("zip")),
            "link": refs.store_link(number, store.get("canonicalStoreUrl") or store.get("pageUrl"), state, city)}


def _group_members(group_detail):
    """`groupDetail.data` (the collections a product belongs to)."""
    data = group_detail.get("data") if isinstance(group_detail, dict) else group_detail
    out = []
    for group in data or []:
        if not isinstance(group, dict) or not group.get("omniItemId"):
            continue
        price = group.get("price") if isinstance(group.get("price"), dict) else {}
        extra = price.get("additionalData") if isinstance(price.get("additionalData"), dict) else {}
        out.append({
            "id": group.get("omniItemId"),
            "name": _text(group.get("description")),
            "brand": _text(group.get("brand")),
            "type": _text(group.get("groupType")),
            "link": refs.collection_link(group.get("omniItemId"), group.get("pdURL")),
            "image": refs.image_link((_first(group.get("imageUrls")) or {}).get("value")) if isinstance(_first(group.get("imageUrls")), dict) else None,
            "price": {"amount": _num(extra.get("sellingPrice")) or _num(price.get("finalPriceForUi")), "was": _num(extra.get("retailPrice")) if _num(extra.get("retailPrice")) not in (None, _num(extra.get("sellingPrice"))) else None, "currency": CURRENCY} if price else None,
            "member_ids": [p for p in str(group.get("items") or "").split(",") if p] or None,
            "is_available": group.get("isAvailable"),
        })
    return out


def _hazmat(product):
    info = product.get("enhancedHazmatInfo")
    if not isinstance(info, dict) or not info.get("code"):
        return None
    return {"code": _text(info.get("code")), "description": _text(info.get("desc"))}


def parse_product(payload, product_id=None, group_detail=None, faq=None):
    """The /wpd/<id>/productdetail JSON (+ optional groupDetail and FAQ
    answers) -> the full product record."""
    payload = payload if isinstance(payload, dict) else {}
    details = payload.get("productDetails") if isinstance(payload.get("productDetails"), dict) else {}
    pid = product_id or payload.get("productId") or _first(list(details.keys()))
    detail = details.get(str(pid)) if pid is not None else None
    if not isinstance(detail, dict):
        detail = _first(list(details.values())) if details else None
    if not isinstance(detail, dict) or not isinstance(detail.get("product"), dict):
        return None
    product = detail["product"]
    location = detail.get("location") if isinstance(detail.get("location"), dict) else {}
    epc = product.get("epc") if isinstance(product.get("epc"), dict) else {}
    ratings = (payload.get("ratings") or {}).get(str(pid)) if isinstance(payload.get("ratings"), dict) else None
    ratings = ratings if isinstance(ratings, dict) else {}
    inv = detail.get("itemInventory") if isinstance(detail.get("itemInventory"), dict) else {}
    primary_location, all_locations = _aisle_bay(detail)
    fulfillment = _product_fulfillment(detail)
    promotion = location.get("promotion") if isinstance(location.get("promotion"), dict) else {}
    groups = _group_members(group_detail if group_detail is not None else payload.get("groupDetail"))
    pid = str(product.get("omniItemId") or pid)
    return {
        "id": pid,
        "item_number": _text(product.get("itemNumber") or product.get("lin")),
        "model_number": _text(product.get("modelId") or product.get("sellableModelNumber")),
        "upc": _text(product.get("barcode")),
        "name": _text(product.get("title") or product.get("description")),
        "brand": _text(product.get("brand")),
        "link": refs.product_link(pid, product.get("pdURL")),
        "description": _text(product.get("romanceCopy")),
        "short_description": _text(product.get("description")),
        "highlights": _bullets(product) or None,
        "image": refs.image_link((_first(product.get("imageUrls")) or {}).get("value")) if isinstance(_first(product.get("imageUrls")), dict) else refs.image_link(product.get("imageUrl")),
        "images": _images(epc, (_first(product.get("imageUrls")) or {}).get("value") if isinstance(_first(product.get("imageUrls")), dict) else product.get("imageUrl")),
        "videos": _videos(epc) or None,
        "has_360_view": bool(epc.get("spinSetsV2")),
        "rating": _num(ratings.get("rating")) if ratings.get("rating") is not None else _num(product.get("rating")),
        "review_count": _int(ratings.get("reviewCount")) if ratings.get("reviewCount") is not None else _int(product.get("reviewCount")),
        "brand_rating": _num(product.get("brandRating")),
        "brand_review_count": _int(product.get("brandReviewCount")),
        "price": parse_price(location.get("price")),
        "price_per_unit": parse_price_per_unit(product.get("pricePerUnit")),
        "store": _store_block(payload.get("storeDetails")) or ({"number": refs.pad_store(location["storeNumber"])} if location.get("storeNumber") not in (None, "", 0, "0") else None),
        "is_in_stock": _availability(None, fulfillment) if any(fulfillment.values()) else (not bool(product.get("isOOS")) if product.get("isOOS") is not None else None),
        "store_quantity": _int((fulfillment.get("pickup") or {}).get("quantity")) if fulfillment.get("pickup") else _int(inv.get("pickupQuantity")),
        "network_quantity": _int(inv.get("totalAvailableQty")),
        "store_location": primary_location,
        "store_locations": all_locations,
        "fulfillment": fulfillment,
        "has_free_delivery": bool(promotion.get("freeDelivery")) if promotion else None,
        "promotions": parse_promotions(promotion) or None,
        "max_purchase_quantity": _int(product.get("maxPurQty")) or None,
        "specifications": _specs(product.get("specs")) or None,
        "key_specs": _specs(product.get("featuredSpecs")) or None,
        "dimensions": _dimensions(product),
        "documents": _documents(product) or None,
        "barcodes": _barcodes(product) or None,
        "program_type": _program(product),
        "selling_channels": [_text(c) for c in product.get("sellingChannel") or [] if _text(c)] or None,
        "is_buyable": _flag(product.get("isBuyable")),
        "is_special_order": bool(product.get("isSOS")) or bool(location.get("sosVendorDirect")),
        "is_marketplace": _program(product) == "marketplace",
        "is_lowes_exclusive": bool(product.get("lowesExclusive")) or bool(product.get("isExclusive")),
        "is_energy_star": bool(product.get("energyStar")),
        "is_discontinued": (product.get("status") or "").upper() not in ("", "ACTIVE") or bool(product.get("isArchived")),
        "status": _text(product.get("status")),
        "hazmat": _hazmat(product),
        "prop_65_warning": _text((product.get("props65") or {}).get("value")) if isinstance(product.get("props65"), dict) else None,
        "social_proof": _social_proof(detail.get("socialProofingMessages")),
        "collection": _collection_ref(product),
        "collections": groups or None,
        "faq": [{"question": _text(f.get("question")), "answer": _text(f.get("answer"))} for f in (faq or []) if isinstance(f, dict) and f.get("question")] or None,
        "category_id": _first(list((product.get("categories") or {}).keys())) if isinstance(product.get("categories"), dict) else None,
        "hierarchy": _hierarchy(product.get("merchandisingHierarchy")),
        "vendor_number": _text(product.get("vendorNumber")),
        "created_at": _iso(product.get("createdDate")),
        "updated_at": _iso(product.get("lastModifiedDate")),
    }


# ---- reviews -----------------------------------------------------------------------

def _photos(photos):
    out = []
    for photo in photos or []:
        if not isinstance(photo, dict):
            continue
        sizes = photo.get("sizes") if isinstance(photo.get("sizes"), dict) else {}
        large = sizes.get("large") or sizes.get("normal") or sizes.get("medium") or {}
        thumb = sizes.get("thumbnail") or {}
        link = large.get("url") if isinstance(large, dict) else None
        if link or photo.get("url"):
            out.append({"link": link or photo.get("url"), "thumbnail": thumb.get("url") if isinstance(thumb, dict) else None,
                        "caption": _text(photo.get("caption"))})
    return out


def _context(review, key):
    values = review.get("contextDataValues") if isinstance(review.get("contextDataValues"), dict) else {}
    entry = values.get(key)
    return _flag(entry.get("value")) if isinstance(entry, dict) else None


def _video_link(video):
    """A review video's link: Lowe's sends it as `rawUrlInput` (the mp4 on
    video.api.bazaarvoice.com); `videoUrl` / `url` are older spellings."""
    if not isinstance(video, dict):
        return None
    return video.get("rawUrlInput") or video.get("videoUrl") or video.get("url")


def parse_review(review):
    if not isinstance(review, dict) or not review.get("id"):
        return None
    # a brand reply is dated by its own `submissionTime`
    responses = [{"from": _text(r.get("department") or r.get("name")), "text": _text(r.get("response")),
                  "date": _iso(r.get("submissionTime") or r.get("date"))}
                 for r in review.get("clientResponses") or [] if isinstance(r, dict)]
    verified = review.get("verifiedPurchaser")
    if verified is None:
        verified = _context(review, "VerifiedPurchaserCDV")
    incentivized = review.get("incentivizedReview")
    if incentivized is None:
        incentivized = _context(review, "IncentivizedReview")
    syndication = review.get("syndicationSourceReference") if isinstance(review.get("syndicationSourceReference"), dict) else {}
    dims = review.get("ratingDimensions") if isinstance(review.get("ratingDimensions"), dict) else None
    author = review.get("authorReference") if isinstance(review.get("authorReference"), dict) else {}
    return {
        "id": review.get("id"),
        "product_id": str(review.get("productId")) if review.get("productId") else None,
        "rating": _int(review.get("rating")),
        "title": _text(review.get("title")),
        "text": _text(review.get("reviewText")),
        "author": _text(review.get("userNickname")),
        # the reviewer's id at the site that collected the review: one person, one id
        "author_id": _text(author.get("id")),
        "date": _iso(review.get("submissionTime")),
        # how the review was asked for, in Lowe's own code: a post-purchase
        # email ("PPE_Sweepstakes_Store_ereceipt_Touch1_0590"), the product page
        # ("WriteAReview_PDP_DT"), order history, the app ("iOS")
        "campaign": _text(review.get("campaignId")),
        "is_recommended": review.get("isRecommended"),
        "is_verified_purchase": bool(verified) if verified is not None else None,
        "is_incentivized": bool(incentivized) if incentivized is not None else None,
        "is_rating_only": bool(review.get("isRatingsOnly")),
        "is_syndicated": bool(review.get("isSyndicated")),
        # the site a syndicated review was first posted on, as the page shows it
        # ("From egopowerplus.com"): `clientName`; syndicationSourceReference is empty
        "syndication_source": _text(review.get("clientName") or syndication.get("clientId") or syndication.get("name")),
        "is_expert_reviewer": bool(review.get("isExpertReviewer")),
        "is_employee_reviewer": bool(review.get("isEmployeeReviewer")),
        "helpful_votes": _int(review.get("helpfulVoteCount")),
        "not_helpful_votes": _int(review.get("notHelpfulVoteCount")),
        "photos": _photos(review.get("photos")) or None,
        "videos": [link for link in (_video_link(v) for v in review.get("videos") or []) if link] or None,
        "sub_ratings": {k: _num(v.get("value") if isinstance(v, dict) else v) for k, v in dims.items()} if dims else None,
        "responses": responses or None,
    }


def parse_review_stats(stats):
    if not isinstance(stats, dict):
        return None
    distribution = {}
    for row in stats.get("ratingDistribution") or []:
        if isinstance(row, dict) and row.get("ratingValue") is not None:
            distribution[str(row["ratingValue"])] = _int(row.get("reviewCount"))
    recommended = _int(stats.get("recommendedCount"))
    if recommended is None:
        recommended = _int(stats.get("totalRecommendedCount"))
    not_recommended = _int(stats.get("notRecommendedCount"))
    answered = (recommended or 0) + (not_recommended or 0)
    return {
        "average_rating": _num(stats.get("averageOverallRating")),
        "review_count": _int(stats.get("totalReviewCount")),
        "rating_only_count": _int(stats.get("ratingsOnlyReviewCount")),
        "recommended_count": recommended,
        "not_recommended_count": not_recommended,
        "recommended_percent": round(recommended / answered * 100) if answered and recommended is not None else None,
        "distribution": {str(star): distribution.get(str(star), 0) for star in (5, 4, 3, 2, 1)} if distribution else None,
    }


def parse_reviews(payload, product_id=None, page=1):
    payload = payload if isinstance(payload, dict) else {}
    reviews = [r for r in (parse_review(x) for x in payload.get("results") or []) if r]
    total = _int(payload.get("totalResults")) or 0
    offset = _int(payload.get("offset"))
    current = (offset // refs.REVIEW_PAGE_SIZE + 1) if offset is not None else page
    photo_block = payload.get("imageResponse") if isinstance(payload.get("imageResponse"), dict) else {}
    return {
        "product_id": str(product_id) if product_id else None,
        "link": refs.reviews_link(product_id) if product_id else None,
        "summary": _text(payload.get("reviewSummary")),
        "stats": parse_review_stats(payload.get("reviewStatistics")),
        "photo_review_count": _int(photo_block.get("totalResults")),
        "reviews": reviews,
        "pagination": {"page": current, "items_per_page": refs.REVIEW_PAGE_SIZE,
                       "total_pages": -(-total // refs.REVIEW_PAGE_SIZE), "total_count": total},
    }


# ---- questions & answers -------------------------------------------------------------

def parse_question(question, product_id=None):
    if not isinstance(question, dict) or not question.get("id"):
        return None
    pid = str(question.get("productId") or product_id or "") or None
    answers = question.get("answers")
    answer_ids = [a if isinstance(a, str) else a.get("id") for a in answers or [] if a] if isinstance(answers, list) else []
    return {
        "id": question.get("id"),
        "product_id": pid,
        "question": _text(question.get("questionSummary") or question.get("questionDetails")),
        "details": _text(question.get("questionDetails")) if question.get("questionDetails") and question.get("questionSummary") else None,
        "author": _text(question.get("userNickname")),
        "date": _iso(question.get("submissionTime")),
        "answer_count": _int(question.get("answerCount")) or 0,
        "answer_ids": answer_ids or None,
        "helpful_votes": _int(question.get("helpfulVoteCount")),
        "not_helpful_votes": _int(question.get("notHelpfulVoteCount")),
        "is_expert_question": bool(question.get("isExpertQuestion")),
        "is_syndicated": bool(question.get("isSyndicated")),
        "link": refs.question_link(pid, question["id"]) if pid else None,
    }


def parse_questions(payload, product_id=None, page=1):
    payload = payload if isinstance(payload, dict) else {}
    questions = [q for q in (parse_question(x, product_id) for x in payload.get("results") or []) if q]
    total = _int(payload.get("totalResults")) or 0
    offset = _int(payload.get("offset"))
    current = (offset // refs.QUESTION_PAGE_SIZE + 1) if offset is not None else page
    return {
        "product_id": str(product_id) if product_id else None,
        "questions": questions,
        "pagination": {"page": current, "items_per_page": refs.QUESTION_PAGE_SIZE,
                       "total_pages": -(-total // refs.QUESTION_PAGE_SIZE), "total_count": total},
    }


def parse_answer(answer):
    if not isinstance(answer, dict) or not (answer.get("answerText") or answer.get("id")):
        return None
    return {
        "id": answer.get("id"),
        "text": _text(answer.get("answerText")),
        "author": _text(answer.get("userNickname")),
        "date": _iso(answer.get("submissionTime")),
        "is_expert_answer": bool(answer.get("isExpertAnswer")),
        "is_brand_answer": bool(answer.get("clientName")) or bool(answer.get("isBrandAnswer")),
        "is_syndicated": bool(answer.get("isSyndicated")),
        "helpful_votes": _int(answer.get("helpfulVoteCount")),
        "not_helpful_votes": _int(answer.get("notHelpfulVoteCount")),
    }


def parse_question_page(state, product_id=None, question_id=None):
    """The question page's state -> the question with its answers, or None
    when the page has no such question."""
    state = state or {}
    block = state.get("cgcQnAList") if isinstance(state.get("cgcQnAList"), dict) else {}
    question = block.get("cgcAnsList") if isinstance(block.get("cgcAnsList"), dict) else None
    if not question or not question.get("id"):
        return None
    if question_id and str(question.get("id")).lower() != str(question_id).lower():
        return None
    response = question.get("response") if isinstance(question.get("response"), dict) else {}
    answers = [a for a in (parse_answer(x) for x in response.get("include") or []) if a]
    out = parse_question(question, product_id or state.get("productId"))
    out.pop("answer_ids", None)
    out["answers"] = answers
    out["answer_count"] = _int(question.get("answerCount")) or len(answers)
    details = state.get("productDetails") if isinstance(state.get("productDetails"), dict) else {}
    product = ((details.get(str(out.get("product_id"))) or {}).get("product")) if out.get("product_id") else None
    if isinstance(product, dict):
        out["product"] = {"id": out["product_id"], "name": _text(product.get("title") or product.get("description")),
                          "brand": _text(product.get("brand")), "link": refs.product_link(out["product_id"], product.get("pdURL"))}
    return out


# ---- stores ----------------------------------------------------------------------

_DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def _clock(value):
    """"06.00.00" -> "06:00"; None for blanks."""
    if not value or not isinstance(value, str):
        return None
    parts = value.split(".")
    if len(parts) < 2 or not parts[0].isdigit():
        return None
    return f"{int(parts[0]):02d}:{parts[1][:2]}"


def parse_hours(rows):
    """[{day: {day, open, close}}] (or the flat {Monday_Open: ..} map) ->
    {monday: {open, close}, ...}, Monday first."""
    hours = {}
    if isinstance(rows, dict):
        for day in _DAYS:
            o, c = rows.get(f"{day}_Open"), rows.get(f"{day}_Close")
            if o or c:
                hours[day.lower()] = {"open": _clock(o), "close": _clock(c)}
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        day = row.get("day") if isinstance(row.get("day"), dict) else row
        name = _text(day.get("day") or row.get("label"))
        if not name:
            continue
        hours[name.lower()] = {"open": _clock(day.get("open")), "close": _clock(day.get("close"))}
    if not hours:
        return None
    return {d.lower(): hours.get(d.lower()) for d in _DAYS}


def _features(value):
    if isinstance(value, list):
        return [_text(v) for v in value if _text(v)] or None
    return [f.strip() for f in str(value).split(",") if f.strip()] if value else None


def parse_store(store, distance=None):
    """A store record (store locator row, storedetails, /store/api/<no>) ->
    one shape."""
    if not isinstance(store, dict):
        return None
    number = store.get("id") or store.get("storeNumber") or store.get("number") or store.get("KEY")
    if not number:
        return None
    number = refs.pad_store(number)
    lat = _num(store.get("lat") or store.get("latitude") or store.get("llat") or store.get("LLAT"))
    lng = _num(store.get("long") or store.get("longitude") or store.get("llong") or store.get("LLON"))
    city = _text(store.get("city") or store.get("CITY"))
    state = _text(store.get("state") or store.get("STATE"))
    return {
        "number": number,
        "name": _text(store.get("storeName") or store.get("store_name")),
        "legal_name": _text(store.get("bisName") or store.get("bis_name")),
        "link": refs.store_link(number, store.get("canonicalStoreUrl") or store.get("pageUrl"), state, city),
        "address": _text(store.get("address") or store.get("ADDRESS") or store.get("address1")),
        "city": city,
        "state": state,
        "zip": _text(store.get("zip") or store.get("ZIP")),
        "country": _text(store.get("country") or store.get("COUNTRY")) or "US",
        "phone": _text(store.get("phone") or store.get("PHONE")),
        "fax": _text(store.get("fax") or store.get("COMMFAX")),
        "pro_desk_phone": _text(store.get("proServicesDesk") or store.get("proPhone") or store.get("PROPHONE")),
        "pro_desk_fax": _text(store.get("proFax") or store.get("PROFAX")),
        "latitude": lat if lat not in (0, 0.0) else None,
        "longitude": lng if lng not in (0, 0.0) else None,
        "timezone": _text(store.get("timeZone")),
        "distance_miles": _num(distance),
        "hours": parse_hours(store.get("storeHours") or store.get("dailyHours") or store.get("StoreHours")),
        "features": _features(store.get("storeFeature")),
        "description": _text(store.get("storeDescription")),
        "opened_on": _date(store.get("openDate")),
        "store_type": _text(store.get("storeType")),
        "is_open": store.get("storeStatusCd") in (None, "", "1", 1) if store.get("storeStatusCd") is not None else None,
    }


def parse_store_search(payload):
    """/store/api/search -> [store, ...] nearest first."""
    out = []
    for row in (payload or {}).get("stores") or [] if isinstance(payload, dict) else []:
        if not isinstance(row, dict):
            continue
        store = parse_store(row.get("store") or row, row.get("distance"))
        if store:
            out.append(store)
    return out


def is_empty_store(payload):
    """/store/api/<no> for an unknown number answers a shell with
    canonicalStoreUrl "/store/undefined-undefined/undefined"."""
    if not isinstance(payload, dict):
        return True
    return "undefined" in str(payload.get("canonicalStoreUrl") or "") or not (payload.get("storeName") or payload.get("number") or payload.get("storeNumber"))


def parse_store_details(details, extra=None, page_state=None):
    """/store/storedetails/<no> (`suggestions`) + /store/api/<no> (coords
    and the canonical link) + the store page state (offerings, rentals,
    nearby stores) -> one store record."""
    details = details.get("suggestions") if isinstance(details, dict) and isinstance(details.get("suggestions"), dict) else details
    details = details if isinstance(details, dict) else {}
    extra = extra if isinstance(extra, dict) else {}
    merged = dict(details)
    for key in ("canonicalStoreUrl", "longitude", "latitude", "llong", "llat", "proPhone"):
        if extra.get(key) and not merged.get(key):
            merged[key] = extra[key]
    if not merged.get("id") and (merged.get("storeNumber") or extra.get("storeNumber") or extra.get("number")):
        merged["id"] = merged.get("storeNumber") or extra.get("storeNumber") or extra.get("number")
    store = parse_store(merged)
    if store is None:
        return None
    state = page_state or {}
    departments, rentals = [], []
    for block in state.get("teslaStoreOfferings") or []:
        props = block.get("props") if isinstance(block, dict) and isinstance(block.get("props"), dict) else {}
        for row in props.get("data") or []:
            if isinstance(row, dict) and row.get("listItem"):
                departments.append({"name": _text(row["listItem"]), "id": row.get("nvalue"),
                                    "link": f"{refs.SITE}/store/{store['number']}/{row['seoSlug']}" if row.get("seoSlug") else None})
    rental_block = state.get("teslaStoreRentals")
    props = rental_block.get("props") if isinstance(rental_block, dict) and isinstance(rental_block.get("props"), dict) else {}
    for row in props.get("data") or []:
        if isinstance(row, dict) and row.get("listItem"):
            rentals.append({"name": _text(row["listItem"]), "id": row.get("nvalue")})
    nearby = []
    for row in state.get("nearByStoresServer") or []:
        if isinstance(row, dict):
            near = parse_store(row.get("store") or row, row.get("distance"))
            if near and near["number"] != store["number"]:
                nearby.append({k: near[k] for k in ("number", "name", "link", "address", "city", "state", "zip", "phone", "distance_miles", "hours")})
    store["departments"] = departments or None
    store["rentals"] = rentals or None
    store["nearby_stores"] = nearby or None
    trends = [{"term": _text(t.get("displayableSearchTerm") or t.get("term")), "link": refs.absolute(t.get("url"))}
              for t in state.get("storeRelatedTrends") or [] if isinstance(t, dict)]
    store["trending_searches"] = trends or None
    return store


# ---- categories --------------------------------------------------------------------

def parse_department(state):
    """A /c/<Name> page state -> the department node with its subcategory
    links (a mix of /c/ departments and /pl/ listings)."""
    taxonomy = (state or {}).get("taxonomy") if isinstance(state, dict) else None
    if not isinstance(taxonomy, dict):
        return None
    data = taxonomy.get("data") if isinstance(taxonomy.get("data"), dict) else {}
    nvalue = data.get("nId") or data.get("lowesNId")
    if not nvalue and not data.get("displayName"):
        return None
    children = []
    for sub in taxonomy.get("subcategories") or []:
        if not isinstance(sub, dict):
            continue
        link = sub.get("ctaUrl") or sub.get("url")
        match = re.search(r"/(\d{6,16})(?:\?|$)", link or "")
        children.append({"id": match.group(1) if match else None, "name": _text(sub.get("linkText") or sub.get("name")),
                         "link": refs.absolute(link), "kind": "department" if (link or "").startswith("/c/") else "listing"})
    crumbs = [{"name": _text(b.get("name")), "id": b.get("nvalue") or b.get("nValue"), "link": refs.absolute(b.get("url"))}
              for b in taxonomy.get("breadcrumb") or [] if isinstance(b, dict)]
    return {
        "id": nvalue,
        "name": _text(data.get("displayName")),
        "link": refs.absolute(f"/c/{data['seoPath']}") if data.get("seoPath") else (refs.absolute(crumbs[-1]["link"]) if crumbs and crumbs[-1].get("link") else None),
        "path": _text(data.get("path")),
        "is_leaf": _flag(data.get("leaf")),
        "breadcrumbs": crumbs or None,
        "subcategories": children or None,
        # the page's own redirect target carries affiliate tracking params;
        # the listing is reachable by nValue alone
        "listing_link": refs.listing_link(nvalue) if nvalue else None,
    }


def _tree_node(node):
    if not isinstance(node, dict):
        return None
    nvalue = node.get("nValue") or node.get("nvalue")
    return {
        "id": nvalue,
        "name": _text(node.get("name")),
        "link": refs.absolute(node.get("url")) if node.get("url") else (refs.listing_link(nvalue) if nvalue else None),
        "listing_link": refs.listing_link(nvalue) if nvalue else None,
        "product_count": _int(node.get("productCount")),
        "is_leaf": bool(node.get("leaf")) if node.get("leaf") is not None else None,
        "subcategories": [c for c in (_tree_node(s) for s in node.get("subCategories") or []) if c] or None,
    }


def parse_best_sellers(state, nvalue=None):
    """A /best-sellers/<path>/<nValue> page state -> {category, breadcrumbs,
    tree (the branch's subcategory tree), products (the best sellers)}."""
    state = state if isinstance(state, dict) else {}
    crumbs = [{"name": _text(b.get("label") or b.get("name")), "id": (b.get("nvalue") or b.get("nValue")) or None,
               "link": refs.absolute(b.get("to") or b.get("url"))} for b in state.get("breadcrumbs") or [] if isinstance(b, dict)]
    departments = [n for n in (_tree_node(d) for d in state.get("departments") or []) if n]
    tree = [n for n in (_tree_node(d) for d in state.get("flattenedTreeDataArray") or []) if n]
    block = state.get("productListCommonNormalizedPageSpecificProducts") if isinstance(state.get("productListCommonNormalizedPageSpecificProducts"), dict) else {}
    plist = block.get("productList") if isinstance(block.get("productList"), dict) else {}
    products = []
    for rank, row in enumerate(plist.get("products") or [], start=1):
        if not isinstance(row, dict):
            continue
        product = row.get("product") if isinstance(row.get("product"), dict) else {}
        price = row.get("price") if isinstance(row.get("price"), dict) else {}
        match = re.search(r"/(\d{5,12})(?:\?|$)", product.get("pdURL") or "")
        pid = match.group(1) if match else None
        if not pid:
            continue
        image = (_first(product.get("imageUrls")) or {}).get("value") if isinstance(_first(product.get("imageUrls")), dict) else product.get("imageUrl")
        products.append({
            "rank": rank, "id": pid,
            "name": _text(product.get("description")), "brand": _text(product.get("brand")),
            "link": refs.product_link(pid, product.get("pdURL")), "image": refs.image_link(image),
            "rating": _num(product.get("rating")), "review_count": _int(product.get("count") or product.get("reviewCount")),
            "price": {"amount": _num(price.get("finalPriceCentForUi") if price.get("finalPriceCentForUi") is not None else price.get("finalPriceForUi")), "currency": CURRENCY} if price else None,
        })
    current = state.get("nValue") or nvalue
    name = crumbs[-1]["name"] if crumbs else ("Departments" if current == refs.ROOT_NVALUE else None)
    return {
        "category": {"id": current, "name": name, "link": refs.listing_link(current) if current else None,
                     "is_leaf": bool(state.get("isLeaf")) if state.get("isLeaf") is not None else None},
        "breadcrumbs": crumbs or None,
        "subcategories": departments[0]["subcategories"] if len(departments) == 1 and departments[0].get("id") == current else (departments or None),
        "tree": tree or None,
        "products": products,
    }


# ---- collections --------------------------------------------------------------------

def parse_collection(payload, group_id=None):
    """/collections/api/items/GR_<n>/COLL_MANDATORY/<store>/Guest -> the set
    with its members priced for that store."""
    payload = payload if isinstance(payload, dict) else {}
    details = payload.get("collectionDetails") if isinstance(payload.get("collectionDetails"), dict) else {}
    gid = group_id or _first(list(details.keys()))
    head = details.get(gid) if gid else None
    head = head if isinstance(head, dict) else (_first(list(details.values())) or {})
    product = head.get("product") if isinstance(head.get("product"), dict) else {}
    location = head.get("location") if isinstance(head.get("location"), dict) else {}
    members = [t for t in (parse_tile(i) for i in payload.get("normalizedCollectionItems") or []) if t]
    stock = payload.get("itemStockDetails") if isinstance(payload.get("itemStockDetails"), dict) else {}
    social = {s.get("omniItemId"): _text(s.get("socialProofingMessage")) for s in payload.get("socialProofData") or [] if isinstance(s, dict)}
    for member in members:
        member["bought_recently"] = social.get(member["id"])
    gid = str(product.get("omniItemId") or gid)
    image = (_first(product.get("imageUrls")) or {}).get("value") if isinstance(_first(product.get("imageUrls")), dict) else product.get("imageUrl")
    if not product and not members:
        return None
    return {
        "id": gid,
        "name": _text(product.get("description")),
        "brand": _text(product.get("brand")),
        "link": refs.collection_link(gid, product.get("pdURL")),
        "image": refs.image_link(image),
        "rating": _num(product.get("rating")),
        "review_count": _int(product.get("reviewCount")),
        "price": parse_price(location.get("price")) or parse_price((head.get("mfePrice") or {}).get("price") if isinstance(head.get("mfePrice"), dict) else None),
        "bought_recently": social.get(gid),
        "store": _store_block(payload.get("storeDetails")),
        "member_count": len(members),
        "available_member_count": _int(stock.get("availableCount")),
        "unavailable_member_ids": [str(i) for i in (stock.get("outOfStockOrUnavailableItems") or [])] or None,
        "members": members,
    }


# ---- autocomplete + lookup -----------------------------------------------------------

def parse_suggestions(payload):
    out = []
    for term in (payload or {}).get("terms") or [] if isinstance(payload, dict) else []:
        if not isinstance(term, dict) or not term.get("name"):
            continue
        categories = []
        for cat in term.get("categories") or []:
            if not isinstance(cat, dict):
                continue
            match = re.search(r"catalog=(\d+)", cat.get("url") or "")
            categories.append({"name": _text(cat.get("category")), "id": match.group(1) if match else None})
        out.append({"term": _text(term["name"]),
                    "link": f"{refs.SITE}/search?searchTerm={quote_plus(term['name'])}",
                    "categories": categories or None})
    return out


def redirected_product_id(final_url):
    """A search that resolved an item / model number lands on the product
    page: the product id from that URL, or None."""
    match = re.search(r"/pd/[^/?#]+/([0-9]{5,12})", final_url or "")
    return match.group(1) if match else None
