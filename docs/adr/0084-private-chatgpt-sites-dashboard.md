# Private ChatGPT Sites dashboard

**Status:** Accepted. Extends [ADR 0060](0060-one-streamlit-dashboard.md) with hosted access.

Use private ChatGPT Site for Performance, Explorer, Research, Model Methodology, and synced Player Watchlist. Keep Python projection generation and solver operations in project runtime. Sites Worker serves exported projection snapshot, reads public Official FPL Entry data, and persists account-scoped preferences in R2.

**Trade-off:** Hosted Streamlit would reuse widgets and jobs but requires a Python host. Sites gives mobile access under ChatGPT identity. GitHub Actions fetches Official FPL inputs, precomputes default ten-Gameweek horizon and each individual Gameweek, and publishes projections and Dream Teams together. Horizon selection reads saved results. Incomplete batches leave previous snapshot active. Local dashboard retirement follows verified scheduled refresh and hosted horizon selection.

[Product and refresh guide](../product/chatgpt-sites-dashboard.md)
