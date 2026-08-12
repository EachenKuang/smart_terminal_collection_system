# Official-domain policy

The curated registry is `assets/official-domains-cn.json`. The verified set covers 19 China-market brands across mainstream phones and specialized terminals.

- A registered brand's formal `official_url` must use the exact registered host or one of its subdomains. `mi.com.evil.example` does not match `mi.com`.
- A site on a global domain may also declare `path_prefixes`. For example, `oneplus.com/cn/...` is China-scoped while `oneplus.com/us/...` is rejected even though the host belongs to the brand.
- The registry establishes that a site belongs to the brand; it does not establish that an arbitrary page proves a product identity or China event date.
- Prefer a specific China product, store, or launch page over a brand homepage. In particular, `mi.com` can redirect by visitor location, so use a concrete China store/product URL when possible.
- An unregistered brand is not automatically rejected. Validation emits a human-verification warning until the registry is independently extended.
- Before extending the registry, open the proposed entry, confirm its identity from brand-owned pages, update `verified_at`, and keep the canonical and packaged copies aligned.
