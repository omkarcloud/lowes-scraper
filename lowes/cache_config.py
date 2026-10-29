"""Cache TTL per /lowes/* endpoint (cache.py, keyed on the validated
params). Prices and stock are per store and move daily (deals end on a
date, shelf counts change through the day), so anything carrying a price
is cached for hours, not days; catalog structure (categories, store
records) for a day."""
from datetime import timedelta

# Search / category / deals listings: store prices + shelf counts per tile.
LISTING_CACHE = timedelta(hours=6)
# The product record (price, promotion end, stock per fulfillment method).
PRODUCT_CACHE = timedelta(hours=6)
# Item / model number -> product id: the mapping never changes.
LOOKUP_CACHE = timedelta(days=7)
# Reviews / questions arrive slowly; a page a few hours old is fine.
REVIEWS_CACHE = timedelta(hours=12)
QUESTIONS_CACHE = timedelta(hours=12)
# One question's answers.
QUESTION_CACHE = timedelta(hours=24)
# The category tree is rebuilt by Lowe's merchandising, rarely.
CATEGORIES_CACHE = timedelta(hours=24)
# Best sellers reorder with sales; prices on the tiles.
BEST_SELLERS_CACHE = timedelta(hours=12)
# Collection members and their store stock.
COLLECTION_CACHE = timedelta(hours=6)
# Stores open and close rarely; hours change seasonally.
STORES_CACHE = timedelta(hours=24)
STORE_CACHE = timedelta(hours=24)
# Autocomplete suggestions are popularity-ranked, slow-moving.
SUGGEST_CACHE = timedelta(hours=24)
