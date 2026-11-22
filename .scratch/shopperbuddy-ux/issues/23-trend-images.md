# 23: Trend images

**What to build:** When a source allows its pictures, the refresh downloads the picture of each live card into a local image cache, within strict limits, and `GET /trends/{id}/image` serves it. The card and the trend page show it; every other card keeps the tinted tile with the category icon.

**Blocked by:** 17a and 17b (polite fetcher and cache), 19 (live cards and picture URLs).

**Status:** ready-for-agent. Open Question 1 was decided on 2026-11-22 (`decisions.md`): pictures stay off until the owner allows them per source.

**Door:** API change (new endpoint `GET /trends/{id}/image`; `picture.image` on a trend card is filled) and files (a new image folder under `data/`). One-way-door classes in `.claude/rules/flow-project.md`: stop for the owner's yes. Blast radius: this branch; `data/` is local and git-ignored; picture requests go only to sources with `images_ok = true`. Undo: remove the endpoint, delete the image folder; cards fall back to the tinted tile.

**Spec:** stories 36; Screen Requirements, "Trend page" (picture); Content Rules 6; Data Shapes, "Trend card" (`picture.image`); caching table, row "Images"; API additions. **Links:** UX 13 (the card drawing), UX 21 (the trend page).

## Decided 2026-11-22

Every source starts with `images_ok = false` (UX 18). This ticket builds the cache and the endpoint; a picture shows only after the owner sets `images_ok = true` for a source.

## Rules

- Files: new `src/shopperbuddy/trend_images.py`, the refresh of UX 16 (download after the set is picked), `src/shopperbuddy/api.py` (endpoint), `src/shopperbuddy/config.py` (`[trends] images_dir` default `data/images`, `image_max_bytes` 500 KB, `images_max_total` 200 MB, `image_days` 7), `clients/streamlit/api_client.py` (`trend_image(id) -> bytes | None`), the card drawing of UX 08 and the trend page of UX 21 (show it), `README.md` (API table row).
- Seams: seam 6 (`httpx.MockTransport`, image files under `tests/fixtures/images/`), seam 5 (clock for the 7 days), seam 1, seam 3.
- Tests: new `tests/test_trend_images.py`.
- The picture URL comes from a structured field only (the feed's image field, the schema.org `image`). Downloaded in the refresh, never when a page loads; through the polite fetcher, so robots, rate and host rules apply.
- Only when the card's source has `images_ok = true`.
- Kept only when: at most 500 KB (larger is not used); JPEG, PNG or WebP, judged by the file's first bytes, not by its name or header. SVG and every other type are refused.
- Stored as one file per image URL, named by a hash of the URL; kept 7 days; 200 MB in all, oldest out first.
- `picture.image` on the card is the API path `/trends/{id}/image` when the file is cached, else null. The client fetches the bytes through `ApiClient` (ADR 0001: the client talks only to the API).
- `GET /trends/{id}/image`: the bytes with their content type; 404 when the card has no cached picture, its source does not allow pictures, or the card is past `expires_at`.

## Existing tests this changes

None. Sample cards keep `"image": null` and the UX 13 tests stay green.

## Acceptance

Each line is a test or a command.

- [ ] `uv run pytest -q` and `uv run mypy` pass.
- [ ] Unit: a source with `images_ok = false` causes no image request (the `MockTransport` records none) and its cards have `picture.image` null.
- [ ] Unit: a 20 KB PNG from an allowed source is cached and the card's `picture.image` is `/trends/<id>/image`.
- [ ] Unit: a 600 KB JPEG is not used; the card keeps `picture.image` null.
- [ ] Unit: a GIF and an SVG are refused, even when served as `image/png`.
- [ ] Unit: with the fake clock 8 days later, the file is gone after the next refresh.
- [ ] Unit: with the total cap set low in a test, the oldest file is removed first.
- [ ] API: `GET /trends/<id>/image` returns the PNG bytes with `content-type` `image/png`; an id with no picture answers 404; the same id past `expires_at` answers 404.
- [ ] Client (AppTest): a live card with a cached picture shows an image element; a card without one shows the tinted tile.

## Look at by eye (evidence, not acceptance)

- Home and the trend page at 420 px width, light and dark: pictures keep their aspect ratio inside the card, a missing picture leaves the tinted tile at the same size, no layout jump when pictures load.

## Size

About 260 changed lines.
