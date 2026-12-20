# Private ChatGPT Sites dashboard

**Status:** Accepted. Extends [ADR 0060](0060-one-streamlit-dashboard.md) with hosted access.

Use private ChatGPT Site for Performance, Explorer, Research, Model Methodology, and synced Player Watchlist. Keep Python projection generation and solver operations in project runtime. Sites Worker serves exported projection snapshot, reads public Official FPL Entry data, and persists account-scoped preferences in R2.

**Trade-off:** Hosted Streamlit would reuse all widgets and jobs but requires a Python host. Sites gives mobile access under ChatGPT identity with smaller cross-device feature set. GitHub Actions fetches Official FPL inputs and publishes snapshot to private Site storage without UI redeploy. Store exact solver inputs beside snapshot for on-demand Dream Team. Local dashboard retirement follows verified scheduled refresh and hosted solve.

[Product and refresh guide](../product/chatgpt-sites-dashboard.md)
