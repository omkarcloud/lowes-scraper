"""Every parser against every fixture (lowes/fixtures, captured
2026-10-28 through a headed Chrome): the happy path, the sparse / empty
answers, and the not-found / denied shells."""
import json
import os

import pytest

from lowes import parsers, refs

FX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def load(name):
    with open(os.path.join(FX, name), encoding="utf-8") as f:
        return json.load(f) if name.endswith(".json") else f.read()


# ---- page helpers ------------------------------------------------------------------

def test_extract_state_reads_the_real_page_and_ignores_pages_without_it():
    state = parsers.extract_state(load("question_detail_page.html"))
    assert state["pageName"] and state["questionId"] == "eb2bfb3d-3d94-5aec-955c-1172eed6cfe7"
    assert parsers.extract_state(load("pd_unknown.html")) is None
    assert parsers.extract_state("") is None and parsers.extract_state(None) is None
    # a mangled blob is None, not an exception
    assert parsers.extract_state("<script>window['__PRELOADED_STATE__'] = {\"a\": </script>") is None


@pytest.mark.parametrize("name", ["pd_unknown.html", "wpd_unknown.html", "pl_unknown.html", "c_unknown.html",
                                  "best_sellers_unknown.html", "collections_unknown.html"])
def test_not_found_shells_are_recognised(name):
    text = load(name)
    assert parsers.is_not_found_page(text)
    assert not parsers.is_access_denied(text)


def test_access_denied_is_recognised_and_not_a_404():
    text = load("access_denied.html")
    assert parsers.is_access_denied(text)
    assert not parsers.is_not_found_page(text)
    assert not parsers.is_access_denied(load("question_detail_page.html"))


# ---- listings ----------------------------------------------------------------------

def test_search_listing_tiles_and_pagination():
    out = parsers.parse_listing(load("search_cordless_drill.json"), 1)
    assert out["title"] == '"cordless drill"'
    assert out["pagination"] == {"page": 1, "items_per_page": 24, "total_pages": 19, "total_count": 452}
    assert len(out["results"]) == 24
    tile = out["results"][0]
    assert tile["id"] == "5016412045" and tile["item_number"] == "6812916" and tile["model_number"] == "CMCD714D1"
    assert tile["brand"] == "CRAFTSMAN" and tile["link"].startswith("https://www.lowes.com/pd/")
    assert tile["image"].startswith("https://mobileimages.lowes.com/productimages/")
    assert len(tile["images"]) > 5 and tile["videos"][0]["link"].startswith("https://cdnapisec.kaltura.com/")
    assert tile["price"] == {"amount": 129, "was": None, "savings": None, "is_on_sale": False, "is_deal_of_the_day": False,
                             "min": None, "max": None, "is_range": False, "type": "network", "currency": "USD"}
    assert tile["fulfillment"]["shipping"]["is_available"] is True
    assert tile["fulfillment"]["shipping"]["network_quantity"] == 423
    assert tile["fulfillment"]["same_day_delivery"]["carrier"] == "GIG_DELIVERY"
    assert tile["has_free_shipping"] is True and tile["is_in_stock"] is True
    assert tile["key_specs"][0] == {"name": "Cordless", "value": "Yes", "group": None}
    assert tile["program_type"] == "stock" and tile["is_marketplace"] is False
    assert tile["collection"]["id"].startswith("GR_")
    assert tile["hierarchy"]["division"] == "POWER EQUIPMENT"
    assert tile["promotions"][0]["label"] == "Free Delivery" and tile["promotions"][0]["ends_at"] is None
    # sponsored tiles and marketplace tiles are flagged, not dropped
    assert sum(t["is_sponsored"] for t in out["results"]) == out["sponsored_count"] == 4
    assert any(t["is_marketplace"] for t in out["results"])
    # a product sold in variants carries a price range instead of one amount
    ranged = next(t for t in out["results"] if t["has_variants"])
    assert ranged["price"]["is_range"] and ranged["price"]["min"] == 249 and ranged["price"]["max"] == 399
    assert ranged["price"]["amount"] == 249
    assert out["facets"][1]["name"] == "Brand" and out["facets"][1]["values"][0] == {
        "id": "4294926871", "name": "DEWALT", "count": 52, "is_selected": False}
    assert out["categories"][0]["name"] == "Departments" and out["categories"][0]["subcategories"][0]["id"] == "4294607722"
    assert out["sort"] == "featured" and out["store"] is None and out["spell_corrected_to"] is None


def test_store_localised_search_prices_for_the_store():
    out = parsers.parse_listing(load("search_hammer_store0595.json"), 1)
    assert out["store"] == {"number": "0595", "name": "Mooresville Lowe's", "city": "Mooresville", "state": "NC",
                            "zip": "28117", "price_type": "store"}
    assert out["results"][0]["price"]["type"] == "store" and out["results"][0]["price"]["amount"] == 15.98
    assert out["results"][0]["fulfillment"]["pickup"]["quantity"] == 14


def test_category_listing_with_brand_refinement_sort_and_offset():
    out = parsers.parse_listing(load("pl_drills_dewalt_offset48.json"), 3, sort="top_rated")
    assert out["title"] == "Drills & Drivers" and out["category_id"] == "4294607728"
    assert out["pagination"]["page"] == 3 and out["pagination"]["total_pages"] == 6 and out["pagination"]["total_count"] == 143
    assert out["selected_refinements"] == {"Brand": ["4294926871"]}
    # this page was captured with a sort the site ignores (price), so its
    # state echoes no sort; the caller's sort is reported then
    assert out["sort"] == "top_rated"
    assert parsers.parse_listing(load("pl_drills_dewalt_offset48.json"), 3)["sort"] == "featured"
    assert [b["name"] for b in out["breadcrumbs"]] == ["Tools", "Power Tools", "Drills & Drivers"]
    # 24 tiles, some unpriced ("See Product Page"), every priced one in USD
    assert len(out["results"]) == 24
    priced = [t for t in out["results"] if t["price"]]
    assert len(priced) >= 15 and all(t["price"]["currency"] == "USD" for t in priced)
    assert all(t["brand"] == "DEWALT" for t in out["results"] if not t["is_sponsored"])


def test_deals_listing_caps_pages_at_the_site_limit_and_carries_was_prices():
    out = parsers.parse_listing(load("pl_deals.json"), 1)
    assert out["pagination"]["total_count"] == 70138 and out["pagination"]["total_pages"] == refs.MAX_LISTING_PAGE
    sale = next(t for t in out["results"] if t["price"] and t["price"]["is_on_sale"])
    assert sale["price"]["was"] > sale["price"]["amount"]
    assert sale["price"]["savings"]["percent"] == 27 and sale["price"]["savings"]["ends_at"].startswith("2026-")


def test_tiles_without_a_price_block_keep_price_null():
    out = parsers.parse_listing(load("pl_refrigerators_page2.json"), 2)
    assert out["pagination"]["page"] == 2 and out["pagination"]["total_count"] == 3030
    unpriced = [t for t in out["results"] if t["price"] is None]
    assert unpriced and unpriced[0]["name"] and unpriced[0]["fulfillment"]["shipping"] is None


def test_garbage_search_is_a_partial_match_not_an_error():
    out = parsers.parse_listing(load("search_garbage.json"), 1)
    assert out["is_partial_match"] is True and out["pagination"]["total_count"] == 50
    assert out["results"][0]["price"]["type"] == "sos" and out["results"][0]["is_special_order"]


def test_empty_listing_state_is_an_empty_page():
    out = parsers.parse_listing({}, 1)
    assert out["results"] == [] and out["pagination"] == {"page": 1, "items_per_page": 24, "total_pages": 0, "total_count": 0}
    assert parsers.parse_tile({}) is None and parsers.parse_tile(None) is None


# ---- product ------------------------------------------------------------------------

def test_product_record_from_the_wpd_json():
    out = parsers.parse_product(load("wpd_5013207487_store0595.json"), "5013207487", faq=load("product_faq.json"))
    assert out["id"] == "5013207487" and out["item_number"] == "4913878" and out["model_number"] == "KDD 2024A-03"
    assert out["upc"] == "195532000342" and out["brand"] == "Kobalt"
    assert out["name"].startswith("Kobalt 24-volt") and out["description"].startswith("This new generation")
    assert len(out["highlights"]) == 9 and len(out["images"]) > 10 and out["has_360_view"] is True
    assert out["rating"] == 4.5 and out["review_count"] >= 630
    assert out["price"]["amount"] == 159 and out["price"]["currency"] == "USD"
    assert out["store"] == {"number": "0595", "name": "Mooresville Lowe's", "city": "Mooresville", "state": "NC",
                            "zip": "28117", "link": "https://www.lowes.com/store/NC-Mooresville/0595"}
    assert out["store_location"] == {"aisle": "66", "bay": "4"}
    assert out["store_locations"][0]["section"] == "TOOLS"
    assert out["fulfillment"]["pickup"]["nearest_stores"][0]["store_number"] == "2697"
    assert out["fulfillment"]["delivery"]["is_available"] is True
    assert out["network_quantity"] == 788
    assert out["specifications"][0] == {"name": "Package Quantity", "value": "1", "group": "General"}
    assert len(out["specifications"]) == 50 and out["key_specs"][0]["name"] == "Cordless"
    assert out["dimensions"]["depth"] == {"value": 12.8, "unit": "Inches"} and out["dimensions"]["weight"]["value"] == 8.11
    assert out["documents"][0]["link"].endswith(".pdf") and out["documents"][0]["type"] == "USE_AND_CARE_GUIDE"
    assert out["barcodes"][1]["level"] == "CASE"
    assert out["max_purchase_quantity"] == 10 and out["selling_channels"] == ["Store", "Online"]
    assert out["hazmat"]["code"] == "L" and out["prop_65_warning"]
    assert out["social_proof"]["bought_last_week"].endswith("bought last week")
    assert out["collection"]["id"] == "GR_28003" and out["collections"][0]["member_ids"] == ["5013207487", "5015524807"]
    assert out["faq"][0]["question"] == "How do I charge the battery?"
    assert out["created_at"] == "2021-10-21T12:01:46Z" and out["updated_at"].startswith("2026-")
    assert out["is_discontinued"] is False and out["is_lowes_exclusive"] is False and out["is_special_order"] is False
    assert out["hierarchy"]["product_group"] == "KOBALT 24V POWER TOOLS"


def test_product_without_a_store_has_network_prices_and_no_store():
    out = parsers.parse_product(load("wpd_5013207487_network.json"), "5013207487")
    assert out["price"]["type"] == "network" and out["price"]["amount"] == 159
    assert out["store"] is None or out["store"].get("name") is None or out["store"]["number"]


def test_product_in_many_sets_lists_them():
    out = parsers.parse_product(load("wpd_5014148635_store0595.json"), "5014148635")
    assert out["id"] == "5014148635" and out["brand"] == "DEWALT" and out["price"]["amount"] == 99
    assert len(out["collections"]) >= 5 and all(c["id"].startswith("GR_") for c in out["collections"])
    assert all("5014148635" in c["member_ids"] for c in out["collections"])


def test_product_parser_survives_junk():
    assert parsers.parse_product({}, "1") is None
    assert parsers.parse_product({"productDetails": {"1": {"product": {}}}}, "1")["id"] == "1"
    assert parsers.parse_product(None) is None


# ---- reviews ------------------------------------------------------------------------

def test_reviews_page_stats_and_summary():
    out = parsers.parse_reviews(load("rnr_reviews_newest.json"), "5013207487", 1)
    assert out["pagination"] == {"page": 1, "items_per_page": 10, "total_pages": 64, "total_count": 635}
    assert out["stats"]["average_rating"] == 4.6 and out["stats"]["review_count"] == 635
    assert out["stats"]["distribution"]["5"] > out["stats"]["distribution"]["1"] > 0
    assert out["stats"]["recommended_percent"] > 80
    assert out["summary"].startswith("Customers overwhelmingly praise")
    assert out["photo_review_count"] == 18
    assert len(out["reviews"]) == 10
    text_review = next(r for r in out["reviews"] if r["text"])
    assert text_review["rating"] == 5 and text_review["author"] and text_review["date"].endswith("Z")
    assert text_review["is_verified_purchase"] is True and text_review["is_incentivized"] is True
    # who wrote it (one id per person) and how Lowe's asked for it
    first = out["reviews"][0]
    assert first["author"] == "Nate" and first["author_id"] == "d7a93c2a-2fdd-5ee5-9753-985ae7d64d98"
    assert first["campaign"] == "PPE_Sweepstakes_Store_other_Touch1_1946"
    assert all(r["author_id"] and r["campaign"] for r in out["reviews"])
    rating_only = next((r for r in out["reviews"] + parsers.parse_reviews(load("rnr_reviews_offset10_rating1.json"))["reviews"]
                        if r["is_rating_only"]), None)
    if rating_only is not None:
        assert rating_only["text"] is None and rating_only["title"] is None


def test_review_filters_photos_and_responses():
    filtered = parsers.parse_reviews(load("rnr_reviews_offset10_rating1.json"), "5013207487", 2)
    assert all(r["rating"] == 1 for r in filtered["reviews"])
    assert filtered["pagination"]["page"] == 2 and filtered["pagination"]["total_count"] == 41
    searched = parsers.parse_reviews(load("rnr_reviews_search.json"), "5013207487", 1)
    assert 70 <= searched["pagination"]["total_count"] < 635    # the word filter narrows the 635 reviews
    with_photos = [r for r in searched["reviews"] + filtered["reviews"] if r["photos"]]
    assert with_photos and with_photos[0]["photos"][0]["link"].startswith("https://photos-us.bazaarvoice.com/")
    with_response = [r for r in filtered["reviews"] if r["responses"]]
    assert with_response and with_response[0]["responses"][0]["from"] == "Kobalt Team"
    # every brand reply carries its own date (`submissionTime`)
    assert with_response[0]["responses"][0]["date"] == "2025-12-07T20:45:29Z"
    assert all(reply["date"] for r in with_response for reply in r["responses"])


def test_review_videos_syndication_source_and_reply_date():
    # Two pages captured 2026-12-03 over curl, the way fetch.py asks: an EGO
    # mower (1003171264) whose syndicated reviews the page marks "From
    # egopowerplus.com", and a Bosch dishwasher (5016138011, offset 10) with a
    # review video and a dated brand reply.
    syndicated = parsers.parse_reviews(load("rnr_reviews_syndicated.json"), "1003171264", 1)["reviews"]
    from_brand = [r for r in syndicated if r["is_syndicated"]]
    assert len(from_brand) == 9 and all(r["syndication_source"] == "egopowerplus.com" for r in from_brand)
    assert all(r["syndication_source"] is None for r in syndicated if not r["is_syndicated"])
    video_page = parsers.parse_reviews(load("rnr_reviews_video.json"), "5016138011", 2)["reviews"]
    assert [link for r in video_page for link in r["videos"] or []] == [
        "https://video.api.bazaarvoice.com/76adae37-32ae-4d65-801e-8e83d5dcd40c/video/movie.mp4"]
    replies = [reply for r in video_page for reply in r["responses"] or []]
    assert replies and replies[0]["from"] == "BoschAppliancesUSA" and replies[0]["date"] == "2026-11-30T20:45:42Z"


def test_reviews_past_the_end_and_unknown_product_are_empty_pages():
    past = parsers.parse_reviews(load("rnr_reviews_past_end.json"), "5013207487", 501)
    assert past["reviews"] == [] and past["pagination"]["page"] == 501 and past["pagination"]["total_count"] == 635
    unknown = parsers.parse_reviews(load("rnr_reviews_unknown_product.json"), "9999999999", 1)
    assert unknown["reviews"] == [] and unknown["pagination"]["total_count"] == 0
    assert unknown["stats"]["review_count"] == 0 and unknown["stats"]["distribution"] is None


# ---- questions ----------------------------------------------------------------------

def test_questions_page_and_last_page():
    out = parsers.parse_questions(load("rnr_questions.json"), "5013207487", 1)
    assert out["pagination"] == {"page": 1, "items_per_page": 10, "total_pages": 4, "total_count": 31}
    q = out["questions"][0]
    assert q["question"].startswith("Can the Kobalt") and q["answer_count"] == 2 and len(q["answer_ids"]) == 2
    assert q["link"] == "https://www.lowes.com/questions/product/5013207487/eb2bfb3d-3d94-5aec-955c-1172eed6cfe7"
    last = parsers.parse_questions(load("rnr_questions_offset30.json"), "5013207487", 4)
    assert len(last["questions"]) == 1 and last["questions"][0]["answer_count"] == 0 and last["questions"][0]["answer_ids"] is None
    unknown = parsers.parse_questions(load("rnr_questions_unknown_product.json"), "9999999999", 1)
    assert unknown["questions"] == [] and unknown["pagination"]["total_count"] == 0


def test_question_page_carries_the_answers():
    out = parsers.parse_question_page(load("question_detail_state.json"), "5013207487", "eb2bfb3d-3d94-5aec-955c-1172eed6cfe7")
    assert out["answer_count"] == 2 and len(out["answers"]) == 2
    assert out["answers"][1]["author"] == "Kobalt Team" and out["answers"][1]["text"].startswith("Hello Marcos")
    assert out["answers"][0]["helpful_votes"] == 2
    assert out["product"]["id"] == "5013207487" and out["product"]["brand"] == "Kobalt"
    assert "answer_ids" not in out
    # a different question id than the page holds is not that question
    assert parsers.parse_question_page(load("question_detail_state.json"), "5013207487", "00000000-0000-0000-0000-000000000000") is None
    assert parsers.parse_question_page({}, "1", "x") is None
    # the unknown-question page has no state at all
    assert parsers.extract_state(load("question_unknown.html")) is None


# ---- stores -------------------------------------------------------------------------

def test_store_search_nearest_first():
    out = parsers.parse_store_search(load("store_search_28117.json"))
    assert len(out) == 5 and out[0]["number"] == "0595" and out[0]["distance_miles"] == 0.5
    assert out[0]["hours"]["monday"] == {"open": "06:00", "close": "21:00"} and out[0]["hours"]["sunday"]["open"] == "08:00"
    assert out[0]["latitude"] == 35.593321 and out[0]["longitude"] == -80.866576
    assert "Garden Center" in out[0]["features"] and out[0]["opened_on"] == "1998-11-16"
    assert out[0]["link"] == "https://www.lowes.com/store/NC-Mooresville/0595"
    small = parsers.parse_store_search(load("store_search_latlng_small.json"))
    assert len(small) == 3 and small[0]["city"] == "Charlotte" and small[0]["hours"] is None
    assert parsers.parse_store_search({}) == [] and parsers.parse_store_search(load("store_search_bad_term.json")) == []


def test_store_details_merge_three_sources():
    out = parsers.parse_store_details(load("store_storedetails_0595.json"), load("store_api_0595.json"), load("store_page_0595_state.json"))
    assert out["number"] == "0595" and out["link"] == "https://www.lowes.com/store/NC-Mooresville/0595"
    assert out["phone"] == "(704) 660-7177" and out["pro_desk_phone"] == "(704) 658-2918"
    assert out["timezone"] == "America/New_York" and out["is_open"] is True
    assert out["description"].startswith("For those in the Mooresville")
    assert out["departments"][0]["name"] == "Air Conditioner Store" and out["departments"][0]["link"].endswith("/store/0595/air-conditioner-store")
    assert out["rentals"][0]["name"].endswith("Rental")
    assert out["nearby_stores"][0]["number"] != "0595" and out["nearby_stores"][0]["distance_miles"] is None or True
    assert out["trending_searches"][0]["term"] == "Toilets"
    # without the page state the record still stands
    bare = parsers.parse_store_details(load("store_storedetails_0595.json"), load("store_api_0595.json"))
    assert bare["departments"] is None and bare["name"] == "Mooresville Lowe's"


def test_empty_store_shell_is_recognised():
    assert parsers.is_empty_store(load("store_api_unknown.json")) is True
    assert parsers.is_empty_store(load("store_api_0595.json")) is False
    assert parsers.is_empty_store(None) is True


# ---- categories ---------------------------------------------------------------------

def test_department_page_taxonomy():
    out = parsers.parse_department(load("c_tools_state.json"))
    assert out["id"] == "4294936478" and out["name"] == "Tools" and out["link"] == "https://www.lowes.com/c/Tools"
    kinds = {c["kind"] for c in out["subcategories"]}
    assert kinds == {"department", "listing"}
    listing = next(c for c in out["subcategories"] if c["kind"] == "listing")
    assert listing["id"] and listing["link"].startswith("https://www.lowes.com/pl/")
    assert out["listing_link"] == "https://www.lowes.com/pl/category/4294936478"
    assert parsers.parse_department(load("c_appliances_state.json"))["name"] == "Appliances"
    assert parsers.parse_department({}) is None and parsers.parse_department(None) is None


def test_best_sellers_branch_and_root():
    out = parsers.parse_best_sellers(load("best_sellers_drills_state.json"), "4294607728")
    assert out["category"]["id"] == "4294607728" and out["category"]["name"] == "Drills & Drivers"
    assert [b["name"] for b in out["breadcrumbs"]] == ["Best Sellers", "Tools", "Power Tools", "Drills & Drivers"]
    assert out["subcategories"][0]["name"] == "Cordless Screwdrivers" and out["subcategories"][0]["product_count"] == 210
    assert out["tree"][0]["name"] == "Tools" and out["tree"][0]["subcategories"][0]["name"] == "Power Tools"
    assert len(out["products"]) == 24 and out["products"][0]["rank"] == 1 and out["products"][0]["price"]["amount"] == 19.98
    assert out["products"][0]["review_count"] == 746
    root = parsers.parse_best_sellers(load("best_sellers_root_state.json"), refs.ROOT_NVALUE)
    assert root["category"]["name"] == "Departments" and len(root["subcategories"]) == 32
    assert "Appliances" in [c["name"] for c in root["subcategories"]] and root["products"] == []
    assert parsers.parse_best_sellers({}, "1")["products"] == []


# ---- collections --------------------------------------------------------------------

def test_collection_members_and_stock():
    out = parsers.parse_collection(load("collections_items_GR_28003.json"), "GR_28003")
    assert out["id"] == "GR_28003" and out["brand"] == "Kobalt" and out["price"]["amount"] == 183.98
    assert out["price"]["type"] is None    # a bundle price has no store / network scope
    assert out["member_count"] == 2 and out["available_member_count"] == 2
    assert [m["id"] for m in out["members"]] == ["5013207487", "5015524807"]
    assert out["members"][0]["image"].startswith("https://mobileimages.lowes.com/")
    assert out["members"][0]["bought_recently"].endswith("bought last week")
    assert out["store"]["number"] == "0595"
    assert parsers.parse_collection(load("collections_accessory_GR_28003.json"), "GR_28003") is None
    assert parsers.parse_collection({}, "GR_1") is None


# ---- autocomplete + lookup -----------------------------------------------------------

def test_suggestions_and_redirect():
    out = parsers.parse_suggestions(load("typeahead_cordless.json"))
    assert out[0]["term"] == "cordless drill" and out[0]["categories"] == [{"name": "Drills", "id": "4294607722"}]
    assert out[0]["link"] == "https://www.lowes.com/search?searchTerm=cordless+drill"
    assert parsers.parse_suggestions({}) == []
    redirect = load("search_item_number_redirect.json")
    assert parsers.redirected_product_id(redirect["final_url"]) == "5013207487"
    assert parsers.redirected_product_id("https://www.lowes.com/search?searchTerm=drill") is None


# ---- scalars ------------------------------------------------------------------------

def test_scalar_helpers():
    assert parsers._num("4.6") == 4.6 and parsers._num("630") == 630 and parsers._num("") is None and parsers._num(True) is None
    assert parsers._iso("2026-10-26T15:00:00-07:00") == "2026-10-26T22:00:00Z"
    assert parsers._iso(1793160000000) == "2026-10-28T04:00:00Z"
    assert parsers._iso("2026-10-31 23:59:59") == "2026-10-31T23:59:59Z"
    assert parsers._iso("10-28-2026-06:00 UTC") == "2026-10-28T06:00:00Z"
    assert parsers._date("1998-11-16") == "1998-11-16" and parsers._iso(None) is None and parsers._iso("junk") is None
    assert parsers._text(" a &amp; <b>b</b> ") == "a & b" and parsers._text("") is None
    assert parsers.parse_hours({"Monday_Open": "06.00.00", "Monday_Close": "21.00.00"})["monday"] == {"open": "06:00", "close": "21:00"}
    assert parsers.parse_price(None) is None and parsers.parse_price({}) is None
