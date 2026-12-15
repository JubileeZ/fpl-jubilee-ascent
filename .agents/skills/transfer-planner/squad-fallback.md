# Squad Fallback (Unauthenticated or Manual Input)

Load only when `commands.refresh_data` fails auth or the user supplies an Entry ID / 15-player squad directly. Never silently guess an Entry ID from git authors, repo owners, or test fixtures.

## 1. Entry ID or Squad Missing After Auth Failure

Check `data/planner/preferences.json` and `FPL_ENTRY_ID` (environment / `.env`). Ask **once**:
- **Saved Entry ID exists:** *"No FPL credentials in environment or `.env`. Found saved Entry ID: `#{id}`. Use this Entry ID, enter another Entry ID, or paste your 15-player User Squad?"*
- **No saved Entry ID:** *"FPL credentials are not configured. Provide either your **FPL Entry ID** (`fantasy.premierleague.com/entry/{id}/event/...`) or your **15-player User Squad** (plus optional Bank ITB, Free Transfers, and selling prices)."*

## 2. Entry ID Provided or Confirmed

Run:
```bash
uv run python -m commands.refresh_data --entry-id <entry_id>
```
Reconstructs User Squad from latest locked deadline via public endpoints, purchase/selling prices, `Chip Set 1/2`, and accrued Free Transfers. Proceed directly to Step 2 without a second confirmation pause, and include reconstructed squad, Bank ITB, FTs, and selling prices in the final report (Section 1). Apply any explicit post-deadline overrides the user gave in the prompt.

## 3. Direct 15-Player User Squad Provided

1. Parse 15 players (`2 GKP`, `5 DEF`, `5 MID`, `3 FWD`) against `data/processed/players.parquet`.
2. For any omitted field, apply defaults silently without pausing and list assumed defaults in Section 1 of the final report:
   - Bank ITB: `£0.0m`
   - Free Transfers: `1 FT`
   - Selling prices: current `now_cost` for all 15 players
3. Write `data/raw/my_team_0.json` and `data/raw/me.json` (`{"player": {"entry": 0}}` so `features.processor.process_directory` parses `entry_id=0` cleanly), then run `process_directory` to write `user_picks.parquet`, `user_state.parquet`, and `user_chips.parquet`.
