# Private ChatGPT Sites dashboard

**Status:** Accepted. Supersedes [ADR 0060](0060-one-streamlit-dashboard.md) (Streamlit UI and skill retired; Apple-utility aesthetic retained on Site).

Use private ChatGPT Site for Performance, Explorer, Research, Model Methodology, and synced Player Watchlist. Pure inline-SVG charts, tactical Dream Team pitch view, FDR/heatmap encoding, and full FPL attribution metrics run client-side with zero external CDN scripts. Keep Python projection generation and solver operations in project runtime; credentialed Transfer Planner stays on local CLI (`commands.solve`). Sites Worker serves exported projection snapshot, reads public Official FPL Entry data, and persists account-scoped preferences in R2.

**Trade-off:** Hosted Streamlit would reuse widgets and jobs but requires a Python host. Sites gives mobile access under ChatGPT identity. GitHub Actions fetches Official FPL inputs, precomputes default ten-Gameweek horizon and each individual Gameweek, and publishes projections and Dream Teams (with lineup/bench/captain metadata) together. Horizon selection reads saved results. Incomplete batches leave previous snapshot active.

[Product and refresh guide](../product/chatgpt-sites-dashboard.md)
