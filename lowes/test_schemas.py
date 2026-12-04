"""Every /lowes/* schema: the forms each param accepts (bare id, site
link), the forms it rejects, and the message a caller sees."""
import pytest
from marshmallow import ValidationError

from lowes import refs, schemas


def load(schema, **query):
    return schema().load({k: v for k, v in query.items() if v is not None})


def rejects(schema, field, **query):
    with pytest.raises(ValidationError) as info:
        load(schema, **query)
    messages = info.value.normalized_messages()
    assert field in messages, messages
    return " ".join(messages[field])


# ---- products/search -------------------------------------------------------------

def test_search_accepts_terms_links_and_filters():
    data = load(schemas.SearchSchema, query="cordless drill")
    assert data == {"query": "cordless drill", "page": 1, "sort": None, "min_price": None, "max_price": None,
                    "refinements": None, "store": None, "category": None}
    data = load(schemas.SearchSchema, query="https://www.lowes.com/search?searchTerm=cordless+drill&offset=24",
                page="3", sort="Top_Rated", min_price="50", max_price="199.99", refinements="4294926871, 4294815906",
                store="595", category="https://www.lowes.com/pl/power-tools/drills-drivers/drills/4294607722")
    assert data["query"] == "cordless drill" and data["page"] == 3 and data["sort"] == "top_rated"
    assert data["min_price"] == 50 and data["max_price"] == 199.99
    assert data["refinements"] == ["4294926871", "4294815906"]
    assert data["store"] == "0595" and data["category"] == "4294607722"
    assert load(schemas.SearchSchema, query="4913878")["query"] == "4913878"
    assert load(schemas.SearchSchema, query="x", store="28117")["store"] == "28117"
    assert load(schemas.SearchSchema, query="x", store="https://www.lowes.com/store/NC-Mooresville/0595")["store"] == "0595"


def test_search_rejects_bad_forms():
    assert "Must be one of" in rejects(schemas.SearchSchema, "sort", query="x", sort="cheapest")
    # the site no longer honours its price sorts, so they are not offered
    assert "Must be one of" in rejects(schemas.SearchSchema, "sort", query="x", sort="price_asc")
    assert "facet value ids" in rejects(schemas.SearchSchema, "refinements", query="x", refinements="dewalt")
    assert "Must be greater than or equal to 1 and less than or equal to 25" in rejects(schemas.SearchSchema, "page", query="x", page="26")
    assert "store number" in rejects(schemas.SearchSchema, "store", query="x", store="Mooresville")
    assert "lowes.com" in rejects(schemas.SearchSchema, "query", query="https://www.homedepot.com/s/drill")
    assert "search term" in rejects(schemas.SearchSchema, "query", query="https://www.lowes.com/pl/x/4294607728")
    rejects(schemas.SearchSchema, "query")
    rejects(schemas.SearchSchema, "bogus", query="x", bogus="1")


# ---- product refs ----------------------------------------------------------------

def test_product_ref_accepts_id_and_links():
    assert load(schemas.ProductSchema, product="5013207487")["product"] == "5013207487"
    assert load(schemas.ProductSchema, product="50354426")["product"] == "50354426"
    link = "https://www.lowes.com/pd/Kobalt-24-volt-Max-Cordless-Drill/5013207487?idProductFound=false"
    assert load(schemas.ProductSchema, product=link)["product"] == "5013207487"
    assert load(schemas.ProductSchema, product="www.lowes.com/pd/x/5013207487")["product"] == "5013207487"
    assert load(schemas.ProductSchema, product="https://www.lowes.com/wpd/5013207487/productdetail/0595/Guest")["product"] == "5013207487"
    assert load(schemas.ProductSchema, product="5013207487", store="90210")["store"] == "90210"


def test_product_ref_rejects_other_shapes():
    assert "product id" in rejects(schemas.ProductSchema, "product", product="KDD 2024A-03")
    assert "lowes.com" in rejects(schemas.ProductSchema, "product", product="https://www.amazon.com/dp/B0")
    assert "product link" in rejects(schemas.ProductSchema, "product", product="https://www.lowes.com/pl/x/4294607728")
    rejects(schemas.ProductSchema, "product")


def test_lookup_and_suggest():
    assert load(schemas.LookupSchema, query="KDD 2024A-03")["query"] == "KDD 2024A-03"
    rejects(schemas.LookupSchema, "query", query="x" * 81)
    assert load(schemas.SuggestSchema, query="cordless dr", store="0595") == {"query": "cordless dr", "store": "0595"}


# ---- reviews / questions ---------------------------------------------------------

def test_reviews_schema():
    data = load(schemas.ReviewsSchema, product="5013207487", page="2", sort="Photos", rating="5", search="battery")
    assert data == {"product": "5013207487", "page": 2, "sort": "photos", "rating": 5, "search": "battery"}
    assert load(schemas.ReviewsSchema, product="5013207487")["sort"] is None
    # an empty optional string is None, not a len(None) crash
    assert load(schemas.ReviewsSchema, product="5013207487", search="")["search"] is None
    assert load(schemas.ReviewsSchema, product="5013207487", search="   ")["search"] is None
    assert "Must be one of" in rejects(schemas.ReviewsSchema, "sort", product="5013207487", sort="helpful")
    # the seven orders of the site's own "Sort By" menu, each sent as the site's token
    for sort, token in [("most_helpful", "helpfulness"), ("highest_rating", "highestToLowest"),
                        ("lowest_rating", "lowestToHighest"), ("newest", "newestFirst")]:
        assert load(schemas.ReviewsSchema, product="5013207487", sort=sort)["sort"] == sort
        assert refs.REVIEW_SORTS[sort] == token
    rejects(schemas.ReviewsSchema, "rating", product="5013207487", rating="6")
    rejects(schemas.ReviewsSchema, "search", product="5013207487", search="x" * 101)


def test_questions_schema():
    assert load(schemas.QuestionsSchema, product="5013207487", page="4") == {"product": "5013207487", "page": 4}
    rejects(schemas.QuestionsSchema, "page", product="5013207487", page="0")


def test_question_ref_needs_the_product_too():
    qid = "eb2bfb3d-3d94-5aec-955c-1172eed6cfe7"
    assert load(schemas.QuestionSchema, question=f"5013207487/{qid}")["question"] == f"5013207487/{qid}"
    assert load(schemas.QuestionSchema, question=f"5013207487:{qid.upper()}")["question"] == f"5013207487/{qid}"
    link = f"https://www.lowes.com/questions/kobalt-kdd-2024a-03-drills/5013207487/{qid}"
    assert load(schemas.QuestionSchema, question=link)["question"] == f"5013207487/{qid}"
    assert "productId" in rejects(schemas.QuestionSchema, "question", question=qid)
    assert "question link" in rejects(schemas.QuestionSchema, "question", question="https://www.lowes.com/questions/x/5013207487")
    assert refs.split_question(f"5013207487/{qid}") == ("5013207487", qid)


# ---- categories ------------------------------------------------------------------

def test_category_ref_forms():
    assert load(schemas.CategoriesSchema)["category"] is None
    assert load(schemas.CategoriesSchema, category="4294607728")["category"] == "4294607728"
    assert load(schemas.CategoriesSchema, category="https://www.lowes.com/pl/power-tools/drills-drivers/4294607728?offset=24")["category"] == "4294607728"
    assert load(schemas.CategoriesSchema, category="https://www.lowes.com/pl/power-tools/drills-drivers/dewalt/4294607728-4294926871")["category"] == "4294607728-4294926871"
    assert load(schemas.CategoriesSchema, category="https://www.lowes.com/best-sellers/tools/power-tools/4294607842")["category"] == "4294607842"
    assert load(schemas.CategoriesSchema, category="https://www.lowes.com/c/Tools")["category"] == "/c/Tools"
    assert load(schemas.CategoriesSchema, category="/c/Hand-tools-Tools")["category"] == "/c/Hand-tools-Tools"
    assert refs.is_department_path("/c/Tools") and not refs.is_department_path("4294607728")
    assert "category id" in rejects(schemas.CategoriesSchema, "category", category="drills")
    assert "lowes.com" in rejects(schemas.CategoriesSchema, "category", category="https://www.homedepot.com/b/N-5yc1v")
    rejects(schemas.CategoryProductsSchema, "category")
    data = load(schemas.CategoryProductsSchema, category="4294607728", sort="best_sellers", store="1955", page="25")
    assert data["sort"] == "best_sellers" and data["store"] == "1955" and data["page"] == 25
    assert load(schemas.BestSellersSchema, category="4294607728")["store"] is None


def test_deals_schema_has_no_required_param():
    assert load(schemas.DealsSchema)["page"] == 1
    assert load(schemas.DealsSchema, refinements="4294926871")["refinements"] == ["4294926871"]


# ---- collections / stores ------------------------------------------------------------

def test_collection_ref():
    assert load(schemas.CollectionSchema, collection="gr_28003")["collection"] == "GR_28003"
    assert load(schemas.CollectionSchema, collection="https://www.lowes.com/collections/Kobalt-24V-Drill-Set/GR_28003")["collection"] == "GR_28003"
    assert "collection id" in rejects(schemas.CollectionSchema, "collection", collection="28003")


def test_store_schemas():
    assert load(schemas.StoreSchema, store="595")["store"] == "0595"
    assert load(schemas.StoreSchema, store="https://www.lowes.com/store/NC-Mooresville/0595")["store"] == "0595"
    assert "stores/search" in rejects(schemas.StoreSchema, "store", store="28117")
    assert "store number" in rejects(schemas.StoreSchema, "store", store="Mooresville")
    assert load(schemas.StoresSearchSchema, location="28117") == {"location": "28117", "limit": 10}
    assert load(schemas.StoresSearchSchema, location=" 35.22 , -80.84 ", limit="20")["location"] == "35.22,-80.84"
    assert "ZIP" in rejects(schemas.StoresSearchSchema, "location", location="Charlotte, NC")
    rejects(schemas.StoresSearchSchema, "limit", location="28117", limit="21")


# ---- store resolution before the cache key --------------------------------------------

def test_store_is_resolved_to_a_store_number_before_the_endpoint_cache(monkeypatch):
    from lowes import api
    seen = []
    monkeypatch.setattr(api, "_nearest_store", lambda zip_code: "0595")
    monkeypatch.setattr(api, "_search", lambda **kw: seen.append(kw) or {})
    monkeypatch.setattr(api, "_suggest", lambda **kw: seen.append(kw) or {})
    base = dict(query="x", page=1, sort=None, min_price=None, max_price=None, refinements=None, category=None)
    api.products_search(store="28117", **base)
    api.products_search(store=None, **base)
    api.suggest(query="x", store=None)
    api.suggest(query="x", store="28117")
    assert [s["store"] for s in seen] == ["0595", "0595", None, "0595"]


# ---- resolvers directly --------------------------------------------------------------

def test_resolvers_messages():
    with pytest.raises(ValueError, match="store number"):
        refs.resolve_store("abc")
    with pytest.raises(ValueError, match="lowes.com"):
        refs.resolve_collection("https://example.com/collections/GR_1")
    assert refs.resolve_search_query("//www.lowes.com/search?searchTerm=kitchen%20faucet") == "kitchen faucet"
    assert refs.pad_store("595") == "0595" and refs.pad_store(2300) == "2300"
    assert refs.absolute("/pd/x/1") == "https://www.lowes.com/pd/x/1" and refs.absolute(None) is None
    # /store/<number> alone is a 404 on lowes.com: links are /store/<ST>-<City>/<number>
    assert refs.store_link("2714", "/store/CA-Los Angeles/2714") == "https://www.lowes.com/store/CA-Los-Angeles/2714"
    assert refs.store_link("2714", state="ca", city="Los Angeles") == "https://www.lowes.com/store/CA-Los-Angeles/2714"
    assert refs.store_link("9999", "/store/undefined-undefined/undefined") is None and refs.store_link("595") is None
    # a number-only canonical is the same dead form: fall back to state + city, else None
    assert refs.store_link("595", "/store/0595", state="NC", city="Mooresville") == "https://www.lowes.com/store/NC-Mooresville/0595"
    assert refs.store_link("595", "https://www.lowes.com/store/0595/") is None
    assert refs.store_link("2714", "/store/CA-Los%20Angeles/2714") == "https://www.lowes.com/store/CA-Los-Angeles/2714"
    assert refs.image_link("/productimages/a/b.jpg") == "https://mobileimages.lowes.com/productimages/a/b.jpg"
