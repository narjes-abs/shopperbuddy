# Live trend sources: outside numbers are read by code, never by the model

Trend cards may come from outside feeds and public pages, not only from the sample catalog. This extends ADR 0002 to numbers that come from outside: a price, a reference price or an end date is read by code from a structured field of the source, shown with its source and date, any arithmetic on it runs in pricing code, and the model never extracts, writes or changes a number. The model may drop an item and describe it in words; it writes no digits.

Fetching follows rules that live in one module, `fetching.py`, the only code that imports `httpx`, and that no API route imports (fetching happens in a refresh run, never on a request):

- A source is fetched only when its config entry has `terms_ok = true`; that is the owner's choice after reading the site's terms. Pictures need `images_ok` the same way.
- `robots.txt` is read once per host per run and obeyed; a 404 allows, any other failure skips the host.
- Public pages only: `https`, GET, no login, no cookies, no forms. Redirects are followed by hand, at most 3, only to `https` hosts on the source's `link_hosts`.
- One request per 2 seconds per host, with a generic user agent from the config file and no personal data in any request.
- A 403 or 429 leaves that host alone for the rest of the run.
- Limits: 1 MB per body, 10 seconds per request, 60 fetches per run.

We chose a single polite fetcher with injected transport over fetching wherever a source needs it, so the rules are tested once and no test sends a request. Crawl4AI and Bright Data stay later (see `intent.md`, section 9).

## Shipped source (checked 2026-11-23)

One source is on: the mydealz RSS feed `https://www.mydealz.de/rss/deals` (`terms_ok = true`, `images_ok = false`). Deciding quotes: robots.txt, `User-agent: *` starts with "Allow: /" and does not name `/rss`; the terms say nothing on bots, scraping or feeds (closest, Part A 7.1, "die unbefugte Verwendung auf fremden Webseiten ohne unsere vorherige Zustimmung", is about republishing). Pictures: no grant (Part A 7.2), so the feed's `media:content` is never shown. Only the title, link, `pepper:merchant` price and date are used. MediaMarkt and idealo stay off: no stable page with a structured price, and idealo was not readable.

## Amendment 2026-11-25: old price, category and shop from the deal feed

The mydealz feed has no structured old price, so every item failed the gate (`no_reference_price`) and the tab showed only sample cards. Two changes, both done by code, never by the model:

- **Old price from the description, narrowly.** A reference price (`kind = "was_price"`) is read only from "<deal price> statt <old price>" or "<deal price> (UVP <old price>)", where the deal price equals the structured `pepper:merchant` price and the old price is higher (`trend_feeds.was_price`). Any other number in the text is ignored. The saving is still computed in `pricing`.
- **Hot deals without an old price are kept.** A deal-feed item (`hot`) with a price but no old price passes the gate and is scored on time (posted today or yesterday 1, within 3 days 0.5) and featured, with no saving reason. Items without a price are still dropped. Shop feeds without a sale price still drop as before.

Also used now: the item's `<category>` (mapped to a household category in `trend_feeds.PEPPER_CATEGORIES`), the merchant name as the shop, and `pubDate` as `posted_at`.
