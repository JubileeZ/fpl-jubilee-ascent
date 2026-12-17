# Squad Fallback (Unauthenticated or Manual Input)

Use the credential preflight during live sync. Use the squad fallback when refresh cannot authenticate or the user supplies an Entry ID or squad. Never silently guess an Entry ID from git authors, repo owners, or test fixtures.

## Credential preflight

Check the effective credentials from the repository root using the same loader as `commands.refresh_data`. Non-empty process variables take precedence over the repository's optional `.env`.

```bash
uv run python -c 'import os; from clients.env_loader import load_env; load_env(); print("\n".join(f"{key}: " + ("set" if os.getenv(key, "").strip() else "missing") for key in ("FPL_TOKEN", "FPL_EMAIL", "FPL_PASSWORD", "FPL_ENTRY_ID")))'
```

- If a token or both email and password are set, let refresh authenticate using them. Presence alone does not establish that login or squad sync succeeded.
- If credentials are missing in Codex Cloud, check the selected environment under **Settings → Codex Cloud → Environments** and verify that the user-provided variables are available to the current task shell. Credentials configured in Antigravity apply to its shell and do not carry over to Codex Cloud. In either environment, an optional repository-root `.env` is also supported.
- Print only presence status. Keep email, password and token values out of chat, logs and commits.

## Codex Cloud browser preflight

When `CODEX_ENVIRONMENT_ID` is set and a complete email/password pair is available, prefer the Cloud-provided Chromium and proxy CA in the refresh shell. This avoids the untrusted default Chromium connection and the headless Firefox startup timeout seen in Cloud. Respect an explicitly configured `FPL_PLAYWRIGHT_BROWSER`.

```bash
if [ -n "${CODEX_ENVIRONMENT_ID:-}" ] && [ -z "${FPL_PLAYWRIGHT_BROWSER:-}" ] \
  && [ -n "${CODEX_PROXY_CERT:-}" ] && [ -f "$CODEX_PROXY_CERT" ] \
  && command -v chromium >/dev/null && command -v openssl >/dev/null; then
  export FPL_PLAYWRIGHT_BROWSER=chromium
  export FPL_PLAYWRIGHT_CA_CERT="${FPL_PLAYWRIGHT_CA_CERT:-$CODEX_PROXY_CERT}"
  export PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH="${PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH:-$(command -v chromium)}"
fi
```

Run this before the refresh and reuse the same shell. After a browser certificate error or startup or navigation timeout, use this configuration for one retry before asking for an Entry ID. When Cloud Chromium was already selected and the failure was a timeout, retry once with the same configuration. Keep the browser trust exception scoped to the configured CA.

Record the refresh start time. Before treating authenticated sync as successful, check that `data/raw/me.json`, its entry's `data/raw/my_team_<entry>.json`, and `data/processed/user_picks.parquet` were rewritten by that run. Check that the raw and processed picks match for the same entry and contain 15 distinct players. Report the verification without exposing account credentials or tokens.

## 1. Entry ID or Squad Missing After Auth Failure

Check `data/planner/preferences.json` and `FPL_ENTRY_ID` (environment / `.env`). Ask **once**:
- State whether the preflight found a complete credential set and, if it did, what prevented authenticated squad sync.
- **Saved Entry ID exists** — Ask whether to use the saved Entry ID, another Entry ID, or a 15-player User Squad.
- **No saved Entry ID** — Ask for the FPL Entry ID (`fantasy.premierleague.com/entry/{id}/event/...`) or the 15-player User Squad with optional Bank ITB, Free Transfers, and selling prices.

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
