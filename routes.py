"""The 14 Lowe's endpoints. Every path is served with and without the
`/lowes` prefix, so code generated against the hosted API on RapidAPI
(paths like /products/details) runs unchanged against this server.

Params are validated by the marshmallow schemas in lowes/schemas.py (the
same ones the hosted API uses): an unknown param, a bad value or a missing
required one is a 400 naming the field."""
import json
from urllib.parse import urlencode

from bottle import request, response, route

import config
from lowes import api, schemas
from schema_fields import load_query
from scraper_errors import BadRequest, Blocked, NotFound, UpstreamError


def json_response(data, status=200):
    response.status = status
    response.content_type = "application/json"
    return json.dumps(data, ensure_ascii=False)


def query_dict():
    """The request query as unicode strings (bottle 0.12's .get() hands back
    latin-1 decoded bytes, so a UTF-8 "Amélie" would arrive as "AmÃ©lie")."""
    return {key: request.query.getunicode(key) for key in request.query.keys()}


def _page_link(path, params, page):
    if not page:
        return None
    query = {k: v for k, v in params.items() if v not in (None, "", False)}
    query["page"] = page
    host = request.headers.get("Host") or f"localhost:{config.PORT}"
    return f"http://{host}{path}?{urlencode(query, doseq=True)}"


def paginate(result, path, raw_params):
    """Lift the scraper's `pagination` block ({page, items_per_page,
    total_pages, total_count}) into the flat shape the hosted API answers
    (count / per_page / current_page / total_pages / next / previous)."""
    pagination = result.pop("pagination", None) or {}
    result.pop("count", None)
    page = int(pagination.get("page") or raw_params.get("page") or 1)
    if "has_next" in pagination:
        has_next = bool(pagination["has_next"])
        total_pages = pagination.get("total_pages")
    else:
        total_pages = max(int(pagination.get("total_pages") or 0), 0)
        has_next = page < total_pages
    out = {
        "count": pagination.get("total_count"),
        "per_page": pagination.get("items_per_page"),
        "current_page": page,
        "total_pages": total_pages,
        "next": _page_link(path, raw_params, page + 1 if has_next else None),
        "previous": _page_link(path, raw_params, page - 1 if page > 1 else None),
    }
    out.update(result)
    return out


def call(path, schema, impl, paginated=False):
    """One handler body: validate, run, map the failure taxonomy to HTTP —
    bad params -> 400, missing entity -> 404, blocks / transport -> 502."""
    raw = query_dict()
    data, error = load_query(schema, raw)
    if error:
        return json_response(error, 400)
    try:
        result = impl(**data)
    except ValueError as e:
        return json_response({"error": str(e)}, 400)
    except BadRequest as e:
        return json_response({"error": f"Lowe's rejected the request: {e}"}, 400)
    except NotFound as e:
        return json_response({"error": str(e) or "not found"}, 404)
    except Blocked as e:
        return json_response({"error": f"Lowe's blocked the request, retry later: {e}"}, 502)
    except UpstreamError as e:
        return json_response({"error": f"lowes {path} failed: {e}"}, 502)
    except Exception as e:
        return json_response({"error": f"lowes {path} failed: {type(e).__name__}: {e}"}, 500)
    if paginated:
        result = paginate(result, path, raw)
    return json_response(result)


ENDPOINTS = [
    ("/products/details", schemas.ProductSchema, api.product_details, False),
    ("/suggest", schemas.SuggestSchema, api.suggest, False),
    ("/products/search", schemas.SearchSchema, api.products_search, True),
    ("/products/lookup", schemas.LookupSchema, api.products_lookup, False),
    ("/products/reviews", schemas.ReviewsSchema, api.product_reviews, True),
    ("/products/questions", schemas.QuestionsSchema, api.product_questions, True),
    ("/questions/details", schemas.QuestionSchema, api.question_details, False),
    ("/categories", schemas.CategoriesSchema, api.categories, False),
    ("/categories/products", schemas.CategoryProductsSchema, api.category_products, True),
    ("/categories/best_sellers", schemas.BestSellersSchema, api.category_best_sellers, False),
    ("/deals", schemas.DealsSchema, api.deals, True),
    ("/collections/details", schemas.CollectionSchema, api.collection_details, False),
    ("/stores/search", schemas.StoresSearchSchema, api.stores_search, False),
    ("/stores/details", schemas.StoreSchema, api.store_details, False),
]


def mount(path, schema, impl, paginated):
    """Serve a handler at /path and /lowes/path."""
    def handler():
        return call(path, schema, impl, paginated)
    handler.__name__ = "lowes_" + path.strip("/").replace("/", "_")
    route(path, method="GET")(handler)
    route("/lowes" + path, method="GET")(handler)


for _path, _schema, _impl, _paginated in ENDPOINTS:
    mount(_path, _schema, _impl, _paginated)


@route("/", method="GET")
@route("/health", method="GET")
def health():
    return json_response({"status": "ok", "endpoints": [p for p, _, _, _ in ENDPOINTS]})
