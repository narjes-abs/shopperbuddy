# 08: Long-term memory

**What to build:** The assistant remembers the shopper across conversations at three memory scopes (profile, category, product) and uses it in both jobs. The shopper gives profile facts once (benefits held, brands to avoid, default metrics that do not matter), country and currency come from the client locale, and the shopper can view and delete what is remembered.

**Blocked by:** 05, 07

**Status:** done (tests/test_memory.py)

- [ ] Tools `recall` and `remember` take scope and confidence
- [ ] Long-term memory stored in the app SQLite file
- [ ] Profile facts asked once and reused
- [ ] Country and currency inferred from locale, not asked
- [ ] Dynamic metrics and weights remembered per category; short list and choice per product
- [ ] API and Streamlit show and delete remembered facts
- [ ] API-seam tests: a fact from one conversation is used in a new one; delete removes it
