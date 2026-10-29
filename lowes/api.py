"""The /lowes/* endpoint functions (route_glue's route_table calls them
with the schema's loaded kwargs). Every endpoint caches its own result
through cache.cached_call keyed on the validated params; a ZIP given as
`store` is resolved to the nearest store number first (cached a day) so
two ZIPs served by one store share its cache rows.

`store` defaults to Lowe's own default store, 0595 (Mooresville, NC, the
company's home store and the one every Lowe's scraper defaults to):
without a store cookie the site assigns a store from the exit's IP, which
would make an uncached answer differ from a cached one. Every answer that
carries prices names the store it was priced for.
"""
from cache import cached_call
from lowes import cache_config as ttl
from lowes import parsers, refs
from lowes import fetch as F

DEFAULT_STORE = "0595"


# ---- store resolution ---------------------------------------------------------------

def _nearest_store(zip_code):
    stores = parsers.parse_store_search(F.fetch_store_search(zip_code, limit=1))
    if not stores:
        raise F.LowesNotFound(f"no Lowe's store near ZIP {zip_code}")
    return stores[0]["number"]


def _store_number(store):
    """A validated `store` (4-digit number or ZIP, or None) -> the store number."""
    if not store:
        return DEFAULT_STORE
    if refs.is_zip(store):
        return cached_call("lowes.nearest_store", {"zip_code": store}, _nearest_store, ttl.STORES_CACHE)
    return refs.pad_store(store)


def _with_store(data, keep_none=False):
    """The validated kwargs with `store` resolved to its store number (a ZIP
    to the nearest store, None to DEFAULT_STORE) BEFORE the endpoint's
    cache lookup, so the cache key is the store that priced the answer and
    ZIPs served by one store share its rows. `keep_none` leaves an omitted
    store as None (suggest: no store cookie at all)."""
    store = data.get("store")
    if store is None and keep_none:
        return data
    return {**data, "store": _store_number(store)}


# ---- products/search ----------------------------------------------------------------

def _listing(state, page, extra=None, sort=None):
    out = parsers.parse_listing(state, page, sort=sort)
    if extra:
        out = {**extra, **out}
    return out


def _search(query, page, sort, min_price, max_price, refinements, store, category):
    store_number = _store_number(store)
    if refs.is_department_path(category):
        department = parsers.parse_department(F.fetch_department_page(category[3:]))
        if department is None or not department.get("id"):
            raise F.LowesNotFound(f"department {category} not found")
        category = department["id"]
    catalog = None if category is None else category.split("-")[0]
    state, final = F.fetch_search_page(query, store=store_number, catalog=catalog, page=page, sort=sort,
                                       min_price=min_price, max_price=max_price, refinements=refinements)
    product_id = parsers.redirected_product_id(final)
    if product_id:
        # an item / model number: the site answered the product page itself
        record = _product_record(product_id, store_number)
        return {"query": query, "resolved_product": record, "results": [record] if record else [],
                "facets": None, "categories": None, "store": record.get("store") if record else None,
                "pagination": {"page": 1, "items_per_page": refs.PAGE_SIZE, "total_pages": 1, "total_count": 1 if record else 0}}
    return _listing(state, page, {"query": query, "resolved_product": None}, sort=sort)


def products_search(**data):
    """Search Lowe's products by keyword, item number or model number: 24 products a page with the
    store's price, was-price and savings, stock per fulfillment method (shipping, pickup, delivery,
    same-day), rating, review count, key specs and images, plus the facets and category tree that
    narrow the results. An item or model number resolves to that one product."""
    return cached_call("lowes.search", _with_store(data), _search, ttl.LISTING_CACHE)


# ---- products/lookup ----------------------------------------------------------------

def _lookup(query):
    state, final = F.fetch_search_page(query, store=DEFAULT_STORE)
    product_id = parsers.redirected_product_id(final)
    if not product_id:
        raise F.LowesNotFound(f"no Lowe's product matches {query!r} as an item, model or UPC number")
    record = _product_record(product_id, DEFAULT_STORE)
    return {"query": query, "product_id": product_id, "product": record}


def products_lookup(**data):
    """Resolve an item number, model number or UPC to the one Lowe's product it names, with its
    full product record."""
    return cached_call("lowes.lookup", data, _lookup, ttl.LOOKUP_CACHE)


# ---- products/details ---------------------------------------------------------------

def _product_record(product_id, store_number, zip_code=None):
    payload = F.fetch_product(product_id, store=store_number, zip_code=zip_code)
    record = parsers.parse_product(payload, product_id)
    if record is None:
        raise F.LowesNotFound(f"product {product_id} not found")
    return record


def _details(product, store):
    store_number = _store_number(store)
    payload = F.fetch_product(product, store=store_number)
    groups = payload.get("groupDetail") if isinstance(payload, dict) else None
    group_ids = [g.get("id") for g in ((payload.get("productDetails") or {}).get(str(product)) or {}).get("product", {}).get("groups", []) if isinstance(g, dict) and g.get("id")] if isinstance(payload, dict) else []
    if group_ids and not (isinstance(groups, dict) and groups.get("data")):
        groups = F.fetch_group_detail(product, group_ids, store=store_number)
    faq = F.fetch_product_faq(product)
    record = parsers.parse_product(payload, product, group_detail=groups, faq=faq)
    if record is None:
        raise F.LowesNotFound(f"product {product} not found")
    return record


def product_details(**data):
    """The full product record: the store's price, was-price, savings and promotions, shelf
    quantity with aisle and bay, stock at the nearest stores, every fulfillment option, 50+
    specifications, UPC, dimensions, manuals, images, videos, the collections it belongs to and the
    site's own product FAQ."""
    return cached_call("lowes.product", _with_store(data), _details, ttl.PRODUCT_CACHE)


# ---- products/reviews ---------------------------------------------------------------

def _reviews(product, page, sort, rating, search):
    offset = (page - 1) * refs.REVIEW_PAGE_SIZE
    payload = F.fetch_reviews(product, sort=refs.REVIEW_SORTS.get(sort or "newest", "newestFirst"),
                              offset=offset, rating=rating, search=search)
    out = parsers.parse_reviews(payload, product, page)
    out["pagination"]["page"] = page
    return out


def product_reviews(**data):
    """A product's reviews, 10 a page: rating, title, text, author, date, verified-purchase and
    incentivized flags, helpful votes, photos and brand responses, plus the star distribution,
    recommend rate and Lowe's AI review summary."""
    return cached_call("lowes.reviews", data, _reviews, ttl.REVIEWS_CACHE)


# ---- products/questions -------------------------------------------------------------

def _questions(product, page):
    payload = F.fetch_questions(product, offset=(page - 1) * refs.QUESTION_PAGE_SIZE)
    out = parsers.parse_questions(payload, product, page)
    out["pagination"]["page"] = page
    return out


def product_questions(**data):
    """A product's customer questions, 10 a page: question, author, date, votes and answer count,
    each with the id /questions/details takes."""
    return cached_call("lowes.questions", data, _questions, ttl.QUESTIONS_CACHE)


# ---- questions/details --------------------------------------------------------------

def _question(question):
    product_id, question_id = refs.split_question(question)
    state = F.fetch_question_page(product_id, question_id)
    out = parsers.parse_question_page(state, product_id, question_id)
    if out is None:
        raise F.LowesNotFound(f"question {question_id} not found on product {product_id}")
    return out


def question_details(**data):
    """One customer question with every answer: text, author, date, helpful votes and whether the
    brand or an expert answered."""
    return cached_call("lowes.question", data, _question, ttl.QUESTION_CACHE)


# ---- categories ---------------------------------------------------------------------

def _best_sellers_state(category, store):
    """The best-sellers page of a category (cached parse shared by
    /categories and /categories/best_sellers; the cache key names are the
    keyword arguments)."""
    return parsers.parse_best_sellers(F.fetch_best_sellers_page(category, store=store), category)


def _best_sellers_page(nvalue, store_number):
    return cached_call("lowes.best_sellers_page", {"category": nvalue, "store": store_number},
                       _best_sellers_state, ttl.BEST_SELLERS_CACHE)


def _categories(category):
    if refs.is_department_path(category):
        department = parsers.parse_department(F.fetch_department_page(category[3:]))
        if department is None:
            raise F.LowesNotFound(f"department {category} not found")
        tree = _best_sellers_page(department["id"], DEFAULT_STORE) if department.get("id") else None
        return {**department, "subcategories": (tree or {}).get("subcategories") or department["subcategories"],
                "tree": (tree or {}).get("tree")}
    nvalue = (category or refs.ROOT_NVALUE).split("-")[0]
    page = _best_sellers_page(nvalue, DEFAULT_STORE)
    return {**page["category"], "breadcrumbs": page["breadcrumbs"], "subcategories": page["subcategories"],
            "tree": page["tree"]}


def categories(**data):
    """The Lowe's category tree: a department or category with its subcategories (ids, names,
    links, product counts); no category returns every department."""
    return cached_call("lowes.categories", data, _categories, ttl.CATEGORIES_CACHE)


def _category_products(category, page, sort, min_price, max_price, refinements, store):
    if refs.is_department_path(category):
        department = parsers.parse_department(F.fetch_department_page(category[3:]))
        if department is None or not department.get("id"):
            raise F.LowesNotFound(f"department {category} not found")
        category = department["id"]
    store_number = _store_number(store)
    state, _ = F.fetch_category_page(category, store=store_number, page=page, sort=sort, min_price=min_price,
                                     max_price=max_price, refinements=refinements)
    return _listing(state, page, {"category": category}, sort=sort)


def category_products(**data):
    """A category's products, 24 a page, priced for a store: the same product tiles, facets,
    filters and sorts as search."""
    return cached_call("lowes.category_products", _with_store(data), _category_products, ttl.LISTING_CACHE)


def _best_sellers(category, store):
    if refs.is_department_path(category):
        department = parsers.parse_department(F.fetch_department_page(category[3:]))
        if department is None or not department.get("id"):
            raise F.LowesNotFound(f"department {category} not found")
        category = department["id"]
    page = _best_sellers_page(category.split("-")[0], _store_number(store))
    return {**page["category"], "breadcrumbs": page["breadcrumbs"], "products": page["products"],
            "count": len(page["products"])}


def category_best_sellers(**data):
    """The best-selling products of a category, ranked, with price, rating and review count."""
    return cached_call("lowes.best_sellers", _with_store(data), _best_sellers, ttl.BEST_SELLERS_CACHE)


# ---- deals --------------------------------------------------------------------------

def _deals(page, sort, min_price, max_price, refinements, store):
    store_number = _store_number(store)
    state, _ = F.fetch_category_page(refs.DEALS_NVALUE, store=store_number, page=page, sort=sort, min_price=min_price,
                                     max_price=max_price, refinements=refinements)
    return _listing(state, page, sort=sort)


def deals(**data):
    """Lowe's current deals, 24 a page, priced for a store: was-price, savings, the date each sale
    ends, stock and ratings."""
    return cached_call("lowes.deals", _with_store(data), _deals, ttl.LISTING_CACHE)


# ---- collections --------------------------------------------------------------------

def _collection(collection, store):
    store_number = _store_number(store)
    out = parsers.parse_collection(F.fetch_collection(collection, store=store_number), collection)
    if out is None:
        raise F.LowesNotFound(f"collection {collection} not found")
    return out


def collection_details(**data):
    """A Lowe's collection (a bundle or set): its bundle price, rating, and every member product
    with the store's price and stock."""
    return cached_call("lowes.collection", _with_store(data), _collection, ttl.COLLECTION_CACHE)


# ---- stores -------------------------------------------------------------------------

def _stores_search(location, limit):
    stores = parsers.parse_store_search(F.fetch_store_search(location, limit=limit))[:limit]
    return {"location": location, "count": len(stores), "results": stores}


def stores_search(**data):
    """Lowe's stores nearest a ZIP code or coordinates: address, phone, opening hours, coordinates,
    distance and services."""
    return cached_call("lowes.stores", data, _stores_search, ttl.STORES_CACHE)


def _store(store):
    details, extra, page_state = F.fetch_store(store)
    out = parsers.parse_store_details(details, extra, page_state)
    if out is None:
        raise F.LowesNotFound(f"store {store} not found")
    return out


def store_details(**data):
    """One Lowe's store: address, phones (pro desk too), opening hours, coordinates, services,
    departments, rentals, nearby stores and trending searches."""
    return cached_call("lowes.store", data, _store, ttl.STORE_CACHE)


# ---- suggest ------------------------------------------------------------------------

def _suggest(query, store):
    suggestions = parsers.parse_suggestions(F.fetch_suggestions(query, store=refs.pad_store(store) if store and not refs.is_zip(store) else None))
    return {"query": query, "count": len(suggestions), "results": suggestions}


def suggest(**data):
    """Search-box suggestions for a partial term, each with the category it points to."""
    return cached_call("lowes.suggest", _with_store(data, keep_none=True), _suggest, ttl.SUGGEST_CACHE)
