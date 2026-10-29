"""Use the scraper straight from Python — no server needed.

    python main.py

Every function returns the same JSON the API does; results are written to
output/*.json. The first call opens a Chrome page on lowes.com (about 30 s);
the calls after it take a few seconds.
"""
import json
import os

from lowes.api import product_details, product_reviews, products_search

os.makedirs("output", exist_ok=True)


def save(name, data):
    path = os.path.join("output", name)
    with open(path, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"saved {path}")


if __name__ == "__main__":
    # a product id or any lowes.com product link; `store` prices it for one store
    save("product_5014148635.json", product_details(product="5014148635", store="90210"))

    # 24 products a page with the store's price and stock, facets and categories
    save("search_cordless_drill.json", products_search(query="cordless drill", store="0595", page=1, sort="top_rated",
                                                       min_price=None, max_price=None, refinements=None, category=None))

    # 10 reviews a page, newest first
    save("reviews_5014148635.json", product_reviews(product="5014148635", page=1, sort="newest", rating=None, search=None))
