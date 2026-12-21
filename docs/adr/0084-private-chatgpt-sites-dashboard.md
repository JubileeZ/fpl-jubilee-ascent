# Private ChatGPT Sites dashboard

**Status:** Accepted. Supersedes [ADR 0060](0060-one-streamlit-dashboard.md) (Streamlit UI and skill retired; Apple-utility aesthetic retained on Site).

Use private ChatGPT Site for My Season, Player Explorer, Research, How Projections Work, and synced Player Watchlist. Client-side charts include 3D Explorer, Dream Team Pitch, Schedule Heatmap, and My Season attribution. Keep Python projection generation and solver operations in project runtime; credentialed Transfer Planner stays on local CLI (`commands.solve`). Sites Worker serves exported projection snapshot, reads public Official FPL Entry data, and persists the account-scoped Watchlist in R2. My Season Team ID starts blank on each visit.

**Trade-off:** Hosted Streamlit would reuse widgets and jobs but requires a Python host. Sites gives mobile access under ChatGPT identity. Twice-daily GitHub Actions refresh fetches Official FPL inputs and precomputes the default contiguous horizon of up to ten Gameweeks and each individual Gameweek, and publishes projections and Dream Teams (with lineup/bench/captain metadata) together. Horizon selection reads saved results. Incomplete batches leave previous snapshot active.

[Product and refresh guide](../product/chatgpt-sites-dashboard.md)
