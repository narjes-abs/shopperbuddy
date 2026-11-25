# 10: Security guard

**What to build:** The assistant resists misuse and protects privacy: bad input is handled gracefully, personal details stay out of logs and traces, product text cannot steer it, memory writes stay in scope, it stops after a set number of steps, and a failing tool produces a polite message instead of a guess.

**Blocked by:** 08

**Status:** done (tests/test_security_guard.py)

- [ ] Input validation middleware (length, format, injection phrases)
- [ ] PII redaction before logs and traces
- [ ] Catalog and offer text treated as untrusted data
- [ ] Memory writes limited to their scope; product tools read-only
- [ ] Iteration limit from config enforced
- [ ] Tool failure yields a polite stop, never a guess
- [ ] API-seam tests: injection text in a product description is ignored; long input handled; iteration limit hit; tool failure
