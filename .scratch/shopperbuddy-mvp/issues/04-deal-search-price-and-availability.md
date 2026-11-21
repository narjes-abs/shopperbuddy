# 04: Deal search: price and availability

**What to build:** A shopper asks where to buy a specific product and gets the cheapest shop including shipping, with the date of every price, plus a "How?" view showing the steps and calculation. Works on a seeded sample catalog.

**Blocked by:** 02, 03

**Status:** ready-for-agent (partly built on branch `feat/flow-screens` on the sample catalog: `deal_search` tool, deal card with total cost, shop, arrival day and "How is this calculated?" breakdown, honest "not in the sample catalog" reply, API-seam tests. Still open: the separate `get_product` / `get_offers` / `compute_total_cost` tools named below)

- [ ] Seeded sample catalog: products, shops, offers
- [ ] Router sends Deal search requests to the Deal search branch
- [ ] Tools `get_product`, `get_offers` and `compute_total_cost` are used
- [ ] Answer is minimal: best shop, total cost, price date
- [ ] "How?" steps are returned by the API and shown in Streamlit
- [ ] Unknown product gives an honest "not in the catalog" reply, never an invented one
- [ ] API-seam tests with the fake model cover happy path and unknown product
