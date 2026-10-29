"""Marshmallow request schemas for every /lowes/* route.

ONE param per input (tripadvisor QueryOrIdField convention, never a sibling
`url`/`id` pair): every id-shaped param also takes the lowes.com link of the
same record (lowes/refs.py resolvers).

    query       a search term, an item number, a model number, or a
                lowes.com search link
    product     a product id OR a product link
    category    an nValue (optionally brand-narrowed) OR a listing /
                best-sellers / department link
    store       a store number, a store link, OR a 5-digit ZIP (listing
                params: the nearest store prices the page)
    collection  GR_<n> OR a collection link
    question    a question link OR <productId>/<questionId>
    location    a ZIP or "lat,lng" (stores/search)
"""
from marshmallow import ValidationError

from schema_fields import (BaseSchema, ChoiceField, CommaListField, LimitField, PageField, PositiveInt, Price,
                           QueryField, RefField, StrippedString)
from lowes import refs

REVIEW_MAX_PAGE = 1000      # 10 reviews a page; the site serves any offset (empty past the end)
QUESTION_MAX_PAGE = 500


def _max_length(n):
    """validate.Length(max=n) that tolerates the None StrippedString returns
    for an empty value (marshmallow runs validators on it; len(None) is a 500)."""
    def check(value):
        if value is not None and len(value) > n:
            raise ValidationError(f"Longer than maximum length {n}.")
    return check


class ProductRefField(RefField):
    """A Lowe's product id (the number ending a product link, e.g. 5013207487) or a lowes.com product link."""
    resolver = staticmethod(refs.resolve_product)


class CategoryRefField(RefField):
    """A category id (the number ending a listing link, e.g. 4294607728, or brand-narrowed
    4294607728-4294926871) or a lowes.com /pl/, /c/ or /best-sellers/ link."""
    resolver = staticmethod(refs.resolve_category)


class StoreRefField(RefField):
    """A store number (0595), a lowes.com store link, or a 5-digit US ZIP code (its nearest store)."""
    resolver = staticmethod(refs.resolve_store)


class StoreNumberRefField(RefField):
    """A store number (0595) or a lowes.com store link."""
    resolver = staticmethod(refs.resolve_store_number)


class CollectionRefField(RefField):
    """A collection id (GR_28003) or a lowes.com collection link."""
    resolver = staticmethod(refs.resolve_collection)


class QuestionRefField(RefField):
    """A question's lowes.com link, or <productId>/<questionId> as listed by /products/questions."""
    resolver = staticmethod(refs.resolve_question)


class LocationField(RefField):
    """A 5-digit US ZIP code (28117) or "latitude,longitude" (35.22,-80.84); city names are not searchable."""
    resolver = staticmethod(refs.resolve_location)


class ReviewTextField(StrippedString):
    """Only reviews whose text mentions this word or phrase."""


class SearchQueryField(QueryField):
    """Keywords, an item number, a model number, or a lowes.com search link (its searchTerm)."""

    def _deserialize(self, value, attr, data, **kwargs):
        value = super()._deserialize(value, attr, data, **kwargs)
        try:
            return refs.resolve_search_query(value)
        except ValueError as e:
            raise ValidationError(str(e))


class RefinementsField(CommaListField):
    """Facet value ids (navStateID) from a listing's `facets`, comma-separated."""

    def __init__(self, **kwargs):
        kwargs.setdefault("upper", False)
        kwargs.setdefault("max_items", 10)
        super().__init__(**kwargs)

    def _deserialize(self, value, attr, data, **kwargs):
        items = super()._deserialize(value, attr, data, **kwargs)
        if items and not all(i.isdigit() for i in items):
            raise ValidationError("Must be facet value ids (navStateID numbers from a listing's facets), "
                                  "comma-separated.")
        return items


def _sort_field():
    return ChoiceField(list(refs.SORTS), metadata={
        "description": "result order: featured (the site's default), best_sellers, top_rated, newest; Lowe's no "
                       "longer sorts listings by price"})


def _store_field():
    return StoreRefField(required=False, load_default=None, metadata={
        "description": "store number (0595), store link, or 5-digit ZIP (nearest store): prices and stock are "
                       "then that store's; omitted = store 0595 (Mooresville, NC), Lowe's own default store"})


class _ListingSchema(BaseSchema):
    page = PageField(max_page=refs.MAX_LISTING_PAGE, metadata={
        "description": f"1-based page of {refs.PAGE_SIZE} products; the site lists 600 products at most "
                       f"({refs.MAX_LISTING_PAGE} pages)"})
    sort = _sort_field()
    min_price = Price(metadata={"description": "minimum price in USD"})
    max_price = Price(metadata={"description": "maximum price in USD"})
    refinements = RefinementsField(metadata={
        "description": "comma-separated facet value ids (the `id` of values under `facets` in a listing "
                       "response, e.g. a brand or a voltage) to narrow the results"})
    store = _store_field()


class SearchSchema(_ListingSchema):
    query = SearchQueryField(metadata={
        "description": "what to search: keywords (cordless drill), an item number (4913878), a model number "
                       "(KDD 2024A-03), or a lowes.com search link; an item or model number resolves to that "
                       "one product"})
    category = CategoryRefField(required=False, load_default=None, metadata={
        "description": "limit the search to one category: its id (nValue, e.g. 4294607722) or a lowes.com "
                       "listing link"})


class CategoryProductsSchema(_ListingSchema):
    category = CategoryRefField(metadata={
        "description": "category id (the number ending a listing link, e.g. 4294607728; a brand-narrowed id "
                       "like 4294607728-4294926871 works too) or a lowes.com /pl/ or /c/ link"})


class DealsSchema(_ListingSchema):
    pass


class ProductSchema(BaseSchema):
    product = ProductRefField(metadata={
        "description": "product id (the number ending a product link, e.g. 5013207487) or a lowes.com product link"})
    store = _store_field()


class LookupSchema(BaseSchema):
    query = QueryField(max_length=80, metadata={
        "description": "an item number (4913878), a model number (KDD 2024A-03) or a UPC; resolves to the one "
                       "product the site redirects to"})


class ReviewsSchema(BaseSchema):
    product = ProductRefField(metadata={"description": "product id or a lowes.com product link"})
    page = PageField(max_page=REVIEW_MAX_PAGE, metadata={"description": f"1-based page of {refs.REVIEW_PAGE_SIZE} reviews"})
    sort = ChoiceField(list(refs.REVIEW_SORTS), metadata={
        "description": "newest (the site's default), oldest, relevance, photos (reviews with photos first)"})
    rating = PositiveInt(max_value=5, metadata={"description": "only reviews with this star rating (1-5)"})
    search = ReviewTextField(required=False, load_default=None, validate=_max_length(100), metadata={
        "description": "only reviews whose text mentions this word or phrase"})


class QuestionsSchema(BaseSchema):
    product = ProductRefField(metadata={"description": "product id or a lowes.com product link"})
    page = PageField(max_page=QUESTION_MAX_PAGE, metadata={
        "description": f"1-based page of {refs.QUESTION_PAGE_SIZE} questions"})


class QuestionSchema(BaseSchema):
    question = QuestionRefField(metadata={
        "description": "a question's lowes.com link, or <productId>/<questionId> as listed by "
                       "/lowes/products/questions (answers live on the question page)"})


class CategoriesSchema(BaseSchema):
    category = CategoryRefField(required=False, load_default=None, metadata={
        "description": "category id (nValue) or a lowes.com /pl/, /c/ or /best-sellers/ link; omitted = the "
                       "root with every department"})


class BestSellersSchema(BaseSchema):
    category = CategoryRefField(metadata={
        "description": "category id (nValue) or a lowes.com /pl/, /c/ or /best-sellers/ link"})
    store = _store_field()


class CollectionSchema(BaseSchema):
    collection = CollectionRefField(metadata={
        "description": "collection id (GR_28003) or a lowes.com collection link"})
    store = _store_field()


class StoresSearchSchema(BaseSchema):
    location = LocationField(metadata={
        "description": 'a 5-digit US ZIP code (28117) or "latitude,longitude" (35.22,-80.84); nearest stores first'})
    limit = LimitField(default=10, max_size=refs.STORE_SEARCH_MAX, metadata={
        "description": f"stores to return (1-{refs.STORE_SEARCH_MAX})"})


class StoreSchema(BaseSchema):
    store = StoreNumberRefField(metadata={
        "description": "store number (0595) or a lowes.com store link (https://www.lowes.com/store/NC-Mooresville/0595)"})


class SuggestSchema(BaseSchema):
    query = QueryField(max_length=100, metadata={"description": "the start of a search term (cordless dr)"})
    store = _store_field()
