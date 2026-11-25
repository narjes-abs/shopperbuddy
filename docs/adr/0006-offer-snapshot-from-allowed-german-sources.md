# Offer snapshot from allowed German sources only

Status: Accepted (2026-11-24), updated the same day after the owner's decision (below).

Deal search can read its offers from a static snapshot file instead of the sample catalog. `scripts/snapshot_deals.py` builds it from the feeds in `[[snapshot.sources]]`, fetched by the polite fetcher under ADR 0005, and `[paths] snapshot` switches the catalog to it. Products, categories and benefits stay the sample's. Snapshot offers never mix with the sample's made-up shops. Total cost is computed as before (ADR 0002).

The owner asked for idealo, mydealz and Google Shopping (Germany). Checked 2026-11-24:

- **mydealz**: public RSS group feeds (`/rss/gruppe/<slug>`); robots.txt allows `/rss/`, and the AGB (Stand 16. Juni 2026) have no bot or feed clause. Teil A 4.1 and 7.1 need mydealz's consent before their content is shown to other people, so the snapshot stays in `data/`, which is never committed. Built.
- **idealo**: Nutzungsbedingungen 10.2 forbid automated access ("Dies umfasst vor allem Scraping"); the Partner Web Service is only for a shop's own offers. Not built. The legitimate route is a publisher feed or written consent from idealo.
- **Google Shopping**: the Merchant API covers only a merchant's own products, the Custom Search JSON API is closed to new customers, and robots.txt disallows `/search`. Not built. Paid SERP APIs exist, but they scrape Google themselves.

Each snapshot source has `terms_ok = false` until the owner switches it on. A feed item becomes an offer only when code matches its full title to a catalog product (`Catalog.find_product`), the title shows no used, accessory or other-generation item and no members-only price, the structured `pepper:merchant` price is within half to one and a half times the sample's typical price, and the item has a shop and a date. The feed has no shipping cost and no delivery time, so both stay null. The total then counts shipping as 0.00 and the card JSON carries `shipping_confirmed: false` and `arrives_on: null`, the way ADR 0002 marks unconfirmed stacking. The Streamlit client does not draw either yet, so `[paths] snapshot` stays off until it does. Catalog trend cards come from the sample only; with a snapshot on, the feeds reach trends as live trend sources. A run merges by product and shop, newest price first, drops offers older than 30 days, and leaves the file untouched when nothing changed. `/health` returns `catalog_version`, a hash of the offers, so a client can tell that new offers arrived. The API reads the snapshot once at start.

## Update 2026-11-24: owner decision, search per product, fetch budget

The owner accepted the terms and ban risk for local development ("if you can fetch and read, that's fine") and asked for all three sites, with hard limits: no CAPTCHA solving, no proxy or IP rotation, no fingerprint spoofing or other bot-detection evasion, and a stop for a site that blocks.

- **mydealz**: the feeds have `terms_ok = true` (owner's switch). A new `kind = "search"` source reads `https://www.mydealz.de/search?q={query}` once per catalog product query (the name, then a longer alias the name lacks). robots.txt disallows `/search` (`Disallow: /search` under `User-agent: *`, after an `Allow: /`). The fetcher had read it as allowed: Python's `robotparser` takes the first matching line, so the early `Allow: /` hid every later Disallow. The fetcher now matches robots.txt as RFC 9309 says (longest pattern wins), and the search source carries `ignore_robots = true`, a per-source owner switch that defaults to false. Every other source still obeys robots.txt. The app sends its own user agent, not a browser's. The search page carries each deal card as JSON in `data-vue3`; code reads only title, price, shipping, shop, date, link, and the expired and local flags (`Listing`). No page text reaches a model.
- **idealo**: one plain request with a browser user agent got HTTP 403 (an error page with a reference id). Stopped; nothing built.
- **Google Shopping**: a plain request got a JavaScript page; one headless Chromium try was sent to Google's unusual-traffic check (`google.com/sorry`, a CAPTCHA) before any consent dialog. Stopped; nothing built.

New drop reasons: `expired`, `other_model` (a number of the product name missing, or another number right after it: "QC Ultra 2", "MacBook Air 13 M4"), `bundle`, `local_only`, `foreign_shop` (another Amazon, a shop marked with another country, AliExpress), `too_old`, and cashback prices ("Shoop", "cashback") as `conditional_price`. Shipping is kept when the card states it (free, or a price); otherwise it stays null.

Every run has a fetch budget in `[snapshot]`: `min_interval_s` 3 (at least 3), `max_requests_per_source` 20, `max_products` 10, `max_pages_per_product` 2, `max_body_bytes` 1 MiB, `run_timeout_s` 180. The run stops cleanly at the first one it hits and prints its name. Bodies are reused from the fetch cache for 6 hours.

First run (2026-11-24, before the robots fix, so `/search` was fetched as if allowed): 12 search pages and 3 feeds, 0 requests refused. Of 243 cards, 116 were expired deals and 117 named no catalog product; one offer was kept (Lenovo Yoga Slim 7i at Cyberport, 774.00, shipping not stated). mydealz is a deal board: most product threads are old and expired, so it gives few current prices.

## Update 2026-11-24: CHECK24, cashback portals, source roles

Every snapshot source now has a `role`: "price" (offers for products) or "cashback" (a rate per shop), fixed by its `kind`, which names the page format it is parsed as (`feed`, `pepper_search`, `check24_compare`, `topcashback_rates`, `payback_rates`; the mydealz search kind was renamed from `search`). The snapshot file (format 2) lists each source with its kind and role, and holds a `cashback` list next to `offers`. The catalog reads it into `Catalog.cashback` and answers `cashback_for(shop)` by exact shop name (case, punctuation and a trailing ".de" ignored), so "Otto" never gets "OTTO Office"'s rate. Rates keep the unit the portal states (percent, euro, points per euro, points, or other); points are not turned into euro, and no rate enters Total cost. `catalog_version` hashes offers and rates.

- **CHECK24** (price): the search page (`/suche/`, disallowed by robots.txt, so `ignore_robots = true`) embeds its results as JSON; the first result that names the catalog product and whose lowest price is in the price band is opened on `preisvergleich.check24.de` (allowed). Its page data lists every shop with price, shipping and delivery days; used offers are left out. The product URL is taken from the redirect's `url=` parameter without its query, and no clickout link is kept. A product page replaces that product's earlier CHECK24 rows. Some searches redirect to a results page that loads its products by JavaScript; those products get no CHECK24 offer (no headless browser).
- **TopCashback** (cashback): category pages list about 25 shops each with their rate; eight pages are read.
- **PAYBACK** (cashback): the online shop A-Z page carries every partner shop (709 on 2026-11-24) with its points rate.
- **Shoop**: a Cloudflare JavaScript challenge; stopped, not built.

The terms of CHECK24, TopCashback and PAYBACK were not read; the owner accepted the risk for local use. A parser returns "page not recognised" for a page in another format (a consent or challenge page), so a blocked source is never reported as zero offers. The budget spaces requests per source as well as per host, since a CHECK24 source spans two hosts.
