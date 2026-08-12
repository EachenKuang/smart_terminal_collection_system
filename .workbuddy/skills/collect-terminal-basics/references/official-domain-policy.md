# Official-domain policy

The curated registry is `assets/official-domains-cn.json`. The verified set covers 19 China-market brands across mainstream phones and specialized terminals.

- For a registered brand, an `official_product_page`, `official_store`, or `official_launch` observation must match a registered host with the corresponding role.
- Matching uses host boundaries: the exact host or a subdomain is allowed; a lookalike such as `oppo.com.evil.example` is rejected.
- Global domains can be narrowed with `path_prefixes`; a China-scoped `/cn/...` page is accepted while another market path on the same host is rejected.
- Domain registration proves site identity only. A `supports` observation must still carry a non-empty value that matches the resolved field value.
- Prefer the exact China product or specification URL over a brand homepage. Homepages and geo-redirecting entry pages are discovery aids, not sufficient field claims by themselves.
- Brands absent from the initial registry retain the existing human-verification path; add them only after independent confirmation.
