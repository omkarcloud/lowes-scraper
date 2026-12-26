# 🔧 Lowe's Scraper

Lowe's Scraper is a **free and open-source** scraper that gets you **unlimited** detailed Lowe's data for free.

## ✨ What Can I Get?

- 📦 **Full details on any Lowe's product** — price, savings, 50+ specs, images, videos, UPC & case barcodes
- 🔍 **Search & browse every category** — 24 products a page, facets, price filters, best sellers and top rated first
- 🏬 **Priced and stocked for the store you pick** — pass a store number or ZIP code and get that store's price, shelf quantity, aisle & bay, pickup and delivery dates
- ⭐ **Reviews, Q&A, deals & best sellers** — star distribution, brand responses, every answer, today's deals with their savings

## 🧰 Example: A Full Lowe's Product

```json
{
  "id": "5014148635",
  "item_number": "5220845",
  "model_number": "DCD793D1",
  "upc": "885911904919",
  "name": "DEWALT 20-volt Max 1/2-in Keyless Brushless Cordless Drill 1 -Battery and Charger Included",
  "brand": "DEWALT",
  "link": "https://www.lowes.com/pd/DEWALT-20-volt-Max-Brushless-Drill-1-Battery-Included-Charger-Included-and-Soft-Bag-included/5014148635",
  "highlights": [
    "Over 2-in shorter in length at 6.38-in (tool head length only) to tackle tough jobs",
    "Get up to 16% more power with 404 UWO and up to 1,650 RPMs no load for a variety of drilling applications"
  ],
  "image": "https://mobileimages.lowes.com/productimages/00257ce0-26b9-42f6-97ae-c8d32e4c96c4/74509365.tiff",
  "videos": [{ "title": "Product Marketing Video", "duration_seconds": 32 }],
  "has_360_view": true,
  "rating": 4.5,
  "review_count": 858,
  "price": { "amount": 99, "was": null, "savings": null, "is_on_sale": false, "currency": "USD" },
  "store": { "number": "0595", "name": "Mooresville Lowe's", "city": "Mooresville", "state": "NC", "zip": "28117" },
  "is_in_stock": true,
  "store_quantity": 35,
  "network_quantity": 57,
  "store_location": { "aisle": "69", "bay": "1" },
  "fulfillment": {
    "shipping": { "is_available": true, "quantity": 68, "lead_time_days": 2, "earliest_date": "2026-12-05" },
    "pickup": { "is_available": false, "quantity": 35, "earliest_date": "2026-12-04" },
    "delivery": { "is_available": true, "lead_time_days": 2, "earliest_date": "2026-12-04" }
  },
  "promotions": [{ "label": "Free Delivery", "name": "Free Parcel Shipping $25 Guest Customers - UPS" }],
  "key_specs": [{ "name": "Cordless", "value": "Yes" }, { "name": "Brushless", "value": "Yes" }],
  "specifications": [{ "name": "Package Quantity", "value": "1", "group": "General" }],
  "dimensions": { "weight": { "value": 5, "unit": "lbs." }, "width": { "value": 3.25, "unit": "Inches" } },
  "barcodes": [{ "code": "10198706012537", "level": "CASE", "quantity": 3 }],
  "is_buyable": true,
  "is_marketplace": false
}
```

*Trimmed for readability.*

## 🚀 Unlimited Free Lowe's Data — Get It in 60 Seconds

1️⃣ Clone and install:
```bash
git clone https://github.com/omkarcloud/lowes-scraper
cd lowes-scraper
python -m pip install -r requirements.txt
```

2️⃣ Start the API:
```bash
python run.py
```

The first request opens Google Chrome for about 30 seconds to pass Lowe's bot check. Every product, search, category and store request then runs inside that Chrome page, so you need Google Chrome installed, or use `docker compose up`. Reviews, questions and suggestions are plain HTTP and need no Chrome.

3️⃣ Get your first data:
```bash
curl "http://localhost:8000/products/details?product=5014148635"
```

```json
{
  "id": "5014148635",
  "item_number": "5220845",
  "model_number": "DCD793D1",
  "name": "DEWALT 20-volt Max 1/2-in Keyless Brushless Cordless Drill 1 -Battery and Charger Included",
  "brand": "DEWALT",
  "rating": 4.5,
  "review_count": 858,
  "price": { "amount": 99, "is_on_sale": false, "currency": "USD" },
  "store": { "number": "0595", "name": "Mooresville Lowe's", "city": "Mooresville", "state": "NC" },
  "is_in_stock": true,
  "store_quantity": 35,
  "store_location": { "aisle": "69", "bay": "1" }
}
```

All 14 endpoints are now live at `http://localhost:8000`.

## 📚 Endpoints

14 endpoints cover everything you need.

| Endpoint | Path | Returns |
|---|---|---|
| Product Details | `/products/details` | Full product record: store price, savings, shelf stock with aisle and bay, fulfillment, 50+ specs |
| Product Search | `/products/search` | 24 products a page with the store's price, stock, ratings, specs and facets |
| Product Lookup | `/products/lookup` | The one product an item number, model number or UPC names, in full |
| Product Reviews | `/products/reviews` | 10 reviews a page, 7 sorts: rating, text, reviewer, verified flags, photos, videos, dated brand replies, star distribution |
| Product Questions | `/products/questions` | 10 customer questions a page with votes, answer counts and answer IDs |
| Question Answers | `/questions/details` | One question with every answer, brand and expert answers flagged |
| Categories | `/categories` | The category tree: a department or category with its subcategories, IDs and product counts |
| Category Products | `/categories/products` | A category's products, 24 a page, priced for a store, with facets and sorts |
| Category Best Sellers | `/categories/best_sellers` | A category's best sellers, ranked, with price, rating and review count |
| Deals | `/deals` | Lowe's current deals, 24 a page: was-price, savings, sale end date, stock |
| Collection Details | `/collections/details` | A bundle: its bundle price, rating and every member product with price and stock |
| Store Search | `/stores/search` | Stores nearest a ZIP code or coordinates: address, phone, hours, distance, services |
| Store Details | `/stores/details` | One store: address, phones, hours, services, departments, rentals, nearby stores |
| Search Suggestions | `/suggest` | Lowe's own search-box suggestions for a partial term, each with its category |

## 🔍 Exploring Parameters

The same API is hosted on Omkar Cloud, and its playground is the easiest place to try parameters and see raw responses. Once a request looks right, run it locally for **unlimited free** data.

1. [Try the endpoints in the playground](https://www.omkar.cloud/tools/lowes-scraper/playground?utm_source=github&utm_medium=readme&utm_campaign=lowes-scraper&utm_content=exploring-parameters). Every parameter is pre-filled, so you see real data in one click. No sign-up needed.
2. [Sign up free](https://www.omkar.cloud/auth/sign-up?redirect=/tools/lowes-scraper/playground&utm_source=github&utm_medium=readme&utm_campaign=lowes-scraper&utm_content=exploring-parameters-sign-up) for 200 calls every month, no credit card.
3. Open the **Code** tab, copy the code, replace `https://lowes-scraper.omkar.cloud` with `http://localhost:8000` and drop the `API-Key` header. It now runs against your local API.

```python
import requests

# copied from the playground, host swapped for the local API
response = requests.get(
    "http://localhost:8000/products/details",
    params={"product": "5014148635", "store": "90210"},
)
print(response.json())
```

## 💬 Have Questions? We Have Answers.

You're a developer — we know how hard completing a project can be. So we offer full support: just message us and we'll reply ✅ with a solution within 1 working day.

[![Message Us on WhatsApp about Lowe's Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/whatsapp-us.png)](https://www.omkar.cloud/l/lowes-scraper-github-whatsapp)

[![Ask Us by Email about Lowe's Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/ask-on-email.png)](mailto:happy.to.help@omkar.cloud?subject=Help%20with%20Lowe%27s%20Scraper%20API&body=I%20need%20help%20using%20the%20Lowe%27s%20Scraper%20API.)

## ⚡ Popular Scrapers by Omkar Cloud

- [**Google Maps Scraper (3,100+ GitHub Stars)**](https://www.omkar.cloud/tools/google-maps-scraper) — type "dentists in New York", get every business as a ready-to-call lead list: phones, emails, websites & reviews. Up to 100K free leads/month.
- [**G2 Scraper**](https://www.omkar.cloud/tools/g2-scraper) — G2 product details, ratings & AI-found contacts
- [**Website Email Contact Scraper**](https://www.omkar.cloud/tools/website-email-contact-scraper) — emails, phones & socials from any website
- [**AliExpress Scraper**](https://www.omkar.cloud/tools/aliexpress-scraper-api) — live product details, SKU variants, stock & shipping
- [**Booking Scraper**](https://www.omkar.cloud/tools/booking-scraper) — Booking.com hotels: prices, ratings, rooms & amenities
- [**Etsy Scraper**](https://www.omkar.cloud/tools/etsy-scraper) — Etsy products: prices, discounts, shops & variations

## ⭐ Love It? [Star It ⭐!](https://github.com/omkarcloud/lowes-scraper)

Star the repo ⭐ and become my star hero!

It's just 1 click, but it means the world to me.

[![Star us on GitHub](https://raw.githubusercontent.com/omkarcloud/google-maps-scraper/master/screenshots/star-us.png)](https://github.com/omkarcloud/lowes-scraper)
