const escapeHtml = (value) =>
  String(value ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  })[c]);

const fmtNum = (value, digits = 2) => {
  const n = Number(value);
  return Number.isFinite(n) ? n.toFixed(digits) : null;
};

/**
 * Contextual help specifications for every major dashboard section.
 * Keep this file in sync whenever projection math, Champion model behavior,
 * Matchup Rating, Dream Team optimization, or Site metrics change.
 */
export const HELP_TOPICS = {
  "matchup-matrix": {
    title: "Matchup Rating Matrix",
    subtitle: "Head-to-head venue-blended xG, xGA & Net xGD across upcoming fixtures",
    summary:
      "Matchup Rating estimates each club’s expected attacking output (Exp xG), defensive exposure (Exp xGA), and net balance (Net xGD = Exp xG − Exp xGA) for each upcoming fixture using a rolling last-10-match window blended for home/away venue and adjusted against the opponent’s venue-matched rate. It is NOT a raw full-season average.",
    buildSections(ctx = {}) {
      const lxg = fmtNum(ctx.leagueXg, 2);
      const lxgc = fmtNum(ctx.leagueXgc, 2);
      const leagueNote = lxg && lxgc
        ? `Current snapshot league averages: ${lxg} xG for and ${lxgc} xGA against per club-fixture.`
        : "League averages are computed across all finished current-season club-fixture rows.";
      return [
        {
          heading: "1. Per-Fixture Club Inputs",
          bullets: [
            "Club xG = sum of player expected_goals across all players on that club in the finished fixture.",
            "Club xGA = maximum expected_goals_conceded among players on that club who played ≥ 60 minutes (0.0 if no player reached 60').",
            `League mean (${lxg ?? "league_xg"} xG / ${lxgc ?? "league_xgc"} xGA): season-to-date average across all finished club-fixture rows. ${leagueNote}`,
          ],
        },
        {
          heading: "2. Rolling Window, Venue Blend & Early-Season Shrinkage",
          formula:
`tail       = last k = 10 finished fixtures for the club (sorted by GW)
w_venue    = min(0.50, n_venue / 6)   // caps at 50% at 3+ venue matches
rate_mix   = (1 - w_venue) * rate_all + w_venue * rate_venue
w_sample   = min(1.00, n / 10)        // active only when n < 10
club_rate  = w_sample * rate_mix + (1 - w_sample) * league_avg`,
          bullets: [
            "If a club has 0 venue-matched games in its last 10 (n_venue = 0), rate_mix falls back to rate_all.",
            "The small baseline xG / xGA figure beneath each club name is the non-venue-split last-10 average with the same n / 10 shrinkage toward league average.",
          ],
        },
        {
          heading: "3. Head-to-Head Matchup Formulas",
          formula:
`Home exp_xg  = (H.home_xg * A.away_xga) / league_xgc
Home exp_xga = (A.away_xg * H.home_xga) / league_xg
Home net_xgd = Home exp_xg - Home exp_xga

Away exp_xg  = (A.away_xg * H.home_xga) / league_xgc
Away exp_xga = (H.home_xg * A.away_xga) / league_xg
Away net_xgd = Away exp_xg - Away exp_xga`,
          bullets: [
            "Using ratios against league average prevents double-counting league baseline scoring when pairing strong/weak attacks against weak/strong defences.",
          ],
        },
        {
          heading: "4. Double Gameweeks, Horizon Totals & Color Thresholds",
          bullets: [
            "Exp xG & Net xGD are SUMMED across fixtures in a DGW and across the Planning Horizon (additive attacking/overall value). Exp xGA is AVERAGED per match so clean-sheet risk stays on a per-fixture scale.",
            "DGW chip colors use per-match averages (avg_exp_xg, avg_net_xgd, exp_xga) so Double Gameweeks compare fairly against Single Gameweeks on difficulty.",
            "Fixed color thresholds — Overall (Net xGD): Green ≥ +0.40, Amber −0.40 to +0.40, Red < −0.40 · Attack (Exp xG): Green ≥ 1.70, Amber 1.20–1.70, Red < 1.20 · Defence (Exp xGA): Green ≤ 1.20, Amber 1.20–1.70, Red > 1.70.",
            "Blank Gameweeks (BGW) show no match and contribute 0 to match counts and horizon totals.",
          ],
        },
        {
          heading: "5. Cold-Start Fallback (Modified FDR)",
          formula: "Modified FDR = Official FPL Difficulty - 0.25 (Home) / + 0.25 (Away)",
          bullets: [
            "Before GW1 has finished xG data (or when league_xg / league_xgc ≤ 0), the matrix switches to Modified FDR only. Avg FDR colors: Easy ≤ 2.25, Mid 2.25–3.50, Hard > 3.50.",
          ],
        },
      ];
    },
    footer: (ctx = {}) => {
      const parts = [];
      if (ctx.leagueXg != null) parts.push(`League avg xG: ${fmtNum(ctx.leagueXg, 2)}`);
      if (ctx.leagueXgc != null) parts.push(`League avg xGA: ${fmtNum(ctx.leagueXgc, 2)}`);
      parts.push("Matchup Rating is club-level and distinct from player-level Matchup Share.");
      return parts.join(" · ");
    },
  },

  "club-xg-scatter": {
    title: "Club xG vs xGA",
    subtitle: "League-wide observed per-match xG and inverted xGA across completed fixtures",
    summary:
      "Club xG vs xGA plots every club’s unshrunk observed attacking output (xG per match) against defensive solidity (inverted xGA per match, lower on the right). It complements the forward Matchup Rating Matrix so you can compare underlying club quality alongside upcoming fixture difficulty.",
    buildSections() {
      return [
        {
          heading: "1. Per-Match Inputs & Windows",
          formula:
`xG / match  = mean(club xG across selected completed fixtures)
xGA / match = mean(club xGA across selected completed fixtures)
Net xGD / m = (xG / match) - (xGA / match)`,
          bullets: [
            "Strictly unshrunk observed fixture totals from completed current-season matches — distinct from the shrunk last-10 venue-blended Matchup Rating matrix.",
            "Full Season covers every completed fixture with valid xG/xGA. Last 6 takes each club’s 6 most recent completed matches; when Home or Away is also active, it takes the last 6 matches at that venue.",
            "If any club has < 6 matches in the active slice, the chart still renders and displays an amber small-sample warning badge.",
          ],
        },
        {
          heading: "2. Axes, Scale & Reference Guides",
          bullets: [
            "Y-axis = xG / match (Better Attack ↑). X-axis = inverted xGA / match (Better Defence →), so top-right clubs combine the strongest attack and defence.",
            "Equal-unit 1:1 square frame locked at 0.4–2.6 during normal league play so toggling Full Season ↔ Last 6 or All / Home / Away keeps clubs anchored in the same spatial field.",
            "Outlier handling uses Shift 1:1 Auto-Expand: whenever any club falls within 0.15 of the 0.4–2.6 border, only the overflowing side(s) expand in 0.2 steps (floored at 0.0) and the shorter axis matches that span so true 1:1 (45°) geometry is always preserved.",
            "Dashed crosshairs mark the active slice’s league-average xG and xGA. The faint diagonal marks xG = xGA (Net xGD = 0) and can be toggled on or off.",
          ],
        },
        {
          heading: "3. Semantic Quadrant Colors & Selection",
          bullets: [
            "Badge colors reflect each club’s quadrant relative to the active slice’s league average: emerald (Strong Attack · Strong Defence), blue (Strong Attack · Open Defence), amber (Low Attack · Strong Defence), coral (Struggling).",
            "Dots mark exact (xGA, xG) coordinates; thin leader lines appear only when a label is nudged slightly to prevent overlap.",
            "Hover any club to inspect exact xG/m, xGA/m, Net xGD/m, and actual GF/m & GA/m. Click a club badge to sync with the Matchup Rating Matrix highlight and Club Details below.",
          ],
        },
      ];
    },
    footer: () => "Observed completed-fixture averages only · Pre-GW1 cold start shows an empty state until GW1 completes.",
  },

  "club-details": {
    title: "Club Details & Attacking Share",
    subtitle: "Observed past Gameweek xG/xGA and true club-total attacking shares",
    summary:
      "Club Details shows actual completed current-season match results and each current-squad player’s observed share of the club’s attacking output. Unlike the forward Matchup Rating matrix above, these numbers are strictly historical and unshrunk.",
    buildSections() {
      return [
        {
          heading: "1. Past Gameweek Performance",
          bullets: [
            "Club xG = sum of expected_goals recorded by all players for that club in the finished fixture.",
            "Club xGA = maximum expected_goals_conceded among players on that club with ≥ 60 minutes played in that fixture.",
            "Net xGD = Club xG − Club xGA. Actual W/D/L and scoreline come from Official FPL fixture scores.",
            "Read scores with the selected club first. Result and Net xGD are colored independently. The chart shows the latest 5, 10 (default), 15 or all matches at the chosen venue. Scroll sideways for earlier matches. The log retains every matching fixture.",
            "The All / Home / Away filter slices both the xG vs xGA bar chart and the match log table without affecting the Attacking Share table.",
          ],
        },
        {
          heading: "2. Club Attacking Share Formula",
          formula:
`xGI       = expected_goals + expected_assists
xGI Share = 100 * player_xGI / club_total_xGI
xG Share  = 100 * player_xG  / club_total_xG
xA Share  = 100 * player_xA  / club_total_xA`,
          bullets: [
            "True club-total denominator: the denominator includes ALL players who played for that club in the selected window — including departed/transferred-out players and zero-minute/unlisted contributors — so percentages are NEVER artificially inflated by re-normalizing over current squad members only.",
            "Only players currently in the club’s squad appear as rows, so the displayed shares can legitimately sum to less than 100% if players have left.",
            "Actual G / A are shown beside expected metrics as a finishing/assisting reality check.",
          ],
        },
        {
          heading: "3. Windows & Difference vs Projection Model",
          bullets: [
            "Season covers every finished fixture with recorded player performance rows for the club. Last 6 covers the club’s 6 most recent completed fixtures.",
            "Model-side Matchup Share (used in projections) differs from this table: it applies Bayesian positional share priors (weight 4.0 xG/xA) to stabilize small samples for new signings and low-minute players.",
          ],
        },
      ];
    },
    footer: () => "Historical observed totals only · Forward xMins / GW and Horizon xP columns pull from the active projection snapshot.",
  },

  "explorer-projections": {
    title: "How Projections Work",
    subtitle: "Four-stage pipeline behind every xP, xMins, and component value",
    summary:
      "Every player projection is built causally from data strictly before the target Gameweek across four stages: Minutes & Availability, Shrunk Per-90 Rates, Opponent & Venue Adjustments, and Exact FPL Scoring Components. All numbers shown across Player Explorer and Projected Dream Teams share the exact same snapshot.",
    buildSections(ctx = {}) {
      const modelLabel = ctx.model || "active snapshot model";
      return [
        {
          heading: "1. Expected Minutes (xMins) & Availability",
          formula: "xMins = p_start * E[mins | start] + p_sub * E[mins | sub]",
          bullets: [
            "Estimates start probability and cameo/sub probability from trailing appearance history and conditional minutes, bounded to [0, 90] per fixture.",
            "Official FPL availability flags (injured, suspended, doubtful, chance-of-playing %) suppress or cap expected minutes when a player is flagged.",
            "Clean-sheet and −1 per 2 GC exposure track P(≥ 60') and expected minutes separately from raw appearance points.",
          ],
        },
        {
          heading: "2. Shrunk Per-90 Rates (Empirical Bayes)",
          formula: "shrunk_rate = (weighted_stat + K * position_prior / 90) / (weighted_mins + K) * 90",
          bullets: [
            "Small-sample per-90 spikes are pulled toward position-specific priors using pseudo-minutes weighting (K) and recency decay.",
            "In the schedule-adjusted defence model, player xGC uses recency decay 0.95 per GW with K = 360 pseudo-minutes shrunk toward the GKP/DEF position mean.",
          ],
        },
        {
          heading: "3. Opponent & Venue Adjustments",
          formula:
`// Attacking Matchup Share (rolling k = 10 finished club fixtures)
addon_g    = 0.40 * shrunk_share_xg * (opp_xga_venue - league_xgc)
addon_a    = 0.40 * shrunk_share_xa * (opp_xga_venue - league_xgc)

// Schedule-Adjusted Defence GLM (GKP / DEF)
log(mu)    = b0 + att[club] + def[opp] + b_home * is_home   // Ridge L2 = 15 (club), 10 (player)
w_pair     = n_min / (n_min + 8)   // n_min = min(club matches, opp matches)
final_xgc  = exp(w_pair * log(glm_xgc) + (1 - w_pair) * log(base_xgc))`,
          bullets: [
            "Matchup Share scales attacking addons using Bayesian positional share priors (weight 4.0; FWD 0.26/0.14, MID 0.14/0.18, DEF 0.03/0.07, GKP 0.00/0.01 xG/xA).",
            "For GKP/DEF, a Ridge Poisson GLM estimates club attacking strength, opponent defensive strength, and home advantage, then log-blends with the baseline rate as club sample size grows (weight 50% at n_min = 8 matches).",
            "Saves and Defensive Contribution (DefCon) remain decoupled from opponent xG scaling (neutral ×1.0).",
          ],
        },
        {
          heading: "4. Eight FPL Scoring Components & Scaling",
          formula:
`Total xP   = Mins + Goals + Assists + CS - GC + DefCon + Saves + Bonus
xP / GW    = Horizon xP / number_of_GWs_in_horizon
xP / 90    = Horizon xP / (Horizon xMins / 90)`,
          bullets: [
            "Exact FPL scoring rules: Minutes (+1 for 1–59', +2 for 60'+) · Goals (GKP +10, DEF +6, MID +5, FWD +4) · Assists (+3 all) · Clean Sheets (GKP/DEF +4, MID +1, FWD 0 via Poisson exp(−λ) × P(≥60')) · Goals Conceded (−1 per 2 GC, GKP/DEF) · Saves (+1 per 3 saves, GKP) · DefCon (+2 at 10 CBIT for DEF / 12 CBIRT for MID & FWD) · Bonus (expected BPS share).",
            "/ GW reflects total expected output per Gameweek (incorporating minutes & DGWs). / 90 isolates rate efficiency per 90 expected minutes; the two are equal when xMins averages 90 per GW.",
            `Active projection model: ${modelLabel}.`,
          ],
        },
      ];
    },
    footer: (ctx = {}) =>
      `Active projection model: ${ctx.model || "unknown"} · Snapshot horizons cover up to 10 open-deadline Gameweeks.`,
  },

  "explorer-chart": {
    title: "Value & Differential Landscape",
    subtitle: "Interactive 3D view of price, shared scoring metric, and ownership",
    summary:
      "The 3D landscape plots every eligible player in the filtered pool so you can spot underpriced value, low-owned differentials, and template picks at a glance. The Y-axis stays synced to the active Shared Metric and / GW vs / 90 toggle in the top rail.",
    buildSections() {
      return [
        {
          heading: "Axes & Encodings",
          bullets: [
            "X-axis: Current FPL selling/purchase price (£m).",
            "Y-axis: Active Shared Metric (Total xP, Attacking, Defensive, or Custom component subset) scaled either per Gameweek (/ GW) or per 90 expected minutes (/ 90).",
            "Z-axis: Official FPL Ownership (%).",
            "Dot area scales linearly with projected xMins / GW (capped at 90 minutes) so nailed starters stand out visually from cameo risks.",
          ],
        },
        {
          heading: "Outlines, Focus & Filtering Rules",
          bullets: [
            "Dream Team overlays (when available for the selected Planning Horizon): solid outline = Starting XI, dashed outline = Bench.",
            "Explorer includes an independent Dream Team budget selector on Overview (£100m default, £102m, £104m, £106m, Uncapped) using current prices, leaving the Dream Team tab’s selection unchanged.",
            "Selected comparison picks (up to 6 players) receive cyan highlight rings across all camera presets.",
            "Focus Dream Team dims non-Dream-Team players without changing axis ranges, coordinates, or hiding any selected compare picks.",
            "Zero-minute season players are hidden from the scatter plot by default to reduce clutter (toggleable via the zero-minute checkbox). They remain fully visible in the Overview and By Gameweek tables.",
          ],
        },
      ];
    },
    footer: () => "Use camera presets (3D, Value vs Price, Value vs Own, Own vs Price) or click any dot to toggle comparison selection.",
  },

  "explorer-reality-check": {
    title: "Reality Check & Defensive Contribution",
    subtitle: "Observed actuals vs underlying Opta expected vs forward projections",
    summary:
      "Reality Check compares three lenses on the same per-90 scale: what a player actually scored (Actuals), what their chances were worth (Opta Underlying Expected), and what the model expects over your chosen Planning Horizon (Forward Projection).",
    buildSections() {
      return [
        {
          heading: "1. Reality Check Triad & Variance Pills",
          formula:
`Per-90 Rate = (stat_total / actual_minutes) * 90
Variance    = Actual - Expected   (positive = overperforming xG / xA)`,
          bullets: [
            "Large positive finishing variance (G − xG ≫ 0) can signal hot finishing or mean-reversion risk; sustained underperformance with strong xG/90 often signals buy-low upside.",
            "Forward projection rates invert component xP back to event rates per 90 expected minutes using exact FPL position weights (e.g., MID goal xP ÷ 5, FWD goal xP ÷ 4, Assists xP ÷ 3, DEF/GKP CS xP ÷ 4).",
            "Each metric card uses an independent horizontal scale so low-volume events (goals, CS) and high-volume events (saves, xGI) remain legible.",
          ],
        },
        {
          heading: "2. Data Scope (Current Club vs Season Bootstrap)",
          bullets: [
            "When completed fixture-level history exists for the player’s current club, actuals and DefCon reflect completed fixtures at that club.",
            "If fixture-level history is unavailable (season_bootstrap fallback), totals reflect Official FPL season-to-date totals and per-appearance fields (apps, per-app rates, CS rate) display — to avoid mixing denominators.",
          ],
        },
        {
          heading: "3. Defensive Contribution (DefCon) Rules",
          formula: "DefCon Hit Rate = 100 * hits / completed_appearances (minutes ≥ 1)",
          bullets: [
            "Thresholds: DEF = 10 CBIT actions (clearances, blocks, interceptions, tackles) · MID / FWD = 12 CBIRT actions (CBIT + recoveries) · GKP = ineligible (—).",
            "Each completed appearance with minutes ≥ 1 counts once toward the denominator. DefCon per app averages raw actions per appearance.",
            "Observed DefCon hits and Hit Rate are strictly historical and displayed separately from projected DefCon xP (+2 pts per threshold hit).",
          ],
        },
        {
          heading: "4. Live Gameweeks & Blank / Double Fixtures",
          bullets: [
            "During an in-play Gameweek (deadline passed, overall GW unfinished), Actual (Live) rows appear only once a fixture is officially finished (final bonus confirmed). Unplayed, in-progress, and provisional fixtures show only the causal pre-GW Live (Projected) row.",
            "Live (Projected) stays visible as a full-GW pre-deadline forecast alongside any finished Actual (Live) rows until the whole Gameweek completes (no hybrid Actual + remaining-xP sums). In multi-player comparison, partial Live Double Gameweeks note progress like (1/2).",
            "Scheduled Blank Gameweeks (Live or Future) render BGW with 0.00 xP, reserving — for genuinely missing data. Last 6 keeps 6 completed prior fixtures/Gameweeks plus the full Live Gameweek.",
          ],
        },
      ];
    },
    footer: () => "Missing or inapplicable metrics display — rather than 0.",
  },

  "dream-team": {
    title: "Dream Team Optimization",
    subtitle: "Optimal legal 15-player squads across Launch Price and Budget Tiers",
    summary:
      "Dream Team solves for the highest-scoring legal 15-player FPL squad using Mixed-Integer Linear Programming (MILP). Switch between Season So Far (realized points, defaulting to £100.0m Launch Prices or toggling to Current Prices across Budget Tiers) and Projected horizons (forward xP at Current Prices across Budget Tiers).",
    buildSections(ctx = {}) {
      const modelLabel = ctx.model || "active snapshot model";
      return [
        {
          heading: "Shared Squad Legality & Budget Tiers",
          bullets: [
            "Five fixed Budget Tiers under Current Prices: £100m (default), £102m, £104m, £106m, and Uncapped (no spend ceiling).",
            "Exact 15-player composition: 2 GKP, 5 DEF, 5 MID, 3 FWD, maximum 3 players per club.",
            "Legal Starting XI formation: 1 GKP, ≥ 3 DEF, ≥ 2 MID, ≥ 1 FWD (11 starters + 4 bench).",
            "No Official FPL entry crawling or My Season Team ID coupling; every budget tier is deterministic and directly comparable across Gameweeks.",
          ],
        },
        {
          heading: "Season So Far (Realized Actuals)",
          bullets: [
            "Defaults to Start of Season Launch Prices (now_cost − cost_change_start) locked at £100.0m, showing what today’s best original squad is worth at current prices. Toggle to Current Prices to compare across £100m, £102m, £104m, £106m, and Uncapped.",
            "Includes departed/unavailable players who played or scored this season so hindsight totals remain accurate.",
            "Lexicographic exact MILP optimum: (1) maximize Starting XI total points including 2× captain bonus, (2) tie-break on total 15-player squad points, (3) tie-break on lowest total squad cost (highest ITB leftover).",
            "Bench auto-sub order places the backup GKP first, then outfield bench players sorted by highest season points.",
          ],
        },
        {
          heading: "Projected Horizons (Forward xP)",
          bullets: [
            `Pre-solved from the ${modelLabel} forecast CSV across the default contiguous window (up to 10 open-deadline Gameweeks, stopping at any schedule gap), each individual open Gameweek, and all five Budget Tiers (£100m, £102m, £104m, £106m, Uncapped).`,
            "Uses current FPL purchase prices and purchase-eligible players only (unavailable/removed players excluded).",
            "Uses zero-gap exact MILP (optimal proof) maximizing Starting XI + captain xP over the selected horizon with standard bench weight and vice-captain coverage.",
            "Dream Teams represent an unconstrained fresh greenfield wildcard build — distinct from your personal weekly Transfer Plan.",
          ],
        },
      ];
    },
    footer: (ctx = {}) =>
      `Active projection model: ${ctx.model || "unknown"} · Projected squads refresh atomically with each snapshot publish.`,
  },

  "my-season-chips": {
    title: "Chip Swing & Net Points",
    subtitle: "How transfer hits, weekly Δ vs field, and chip timing are scored",
    summary:
      "My Season separates raw points from transfer costs and evaluates your chips against your own regular-week pace relative to the global FPL average — so a strong regular week does not masquerade as chip value.",
    buildSections() {
      return [
        {
          heading: "1. Net Gameweek Points & Field Delta",
          formula:
`Net GW Points  = Gross GW Points - Transfer Hits (event_transfers_cost)
Δ vs FPL Avg   = Net GW Points - Official Global Average (average_entry_score)
Cum. Δ vs Avg  = Σ Δ vs FPL Avg across benchmark-covered Gameweeks`,
          bullets: [
            "Official Global Average, Highest Score, and Ranked Manager counts come from bootstrap-static event benchmarks.",
            "Hits are always subtracted inside Net GW Points before comparing against the field average.",
          ],
        },
        {
          heading: "2. Chip Swing Formula",
          formula:
`chip_delta     = Σ Δ vs FPL Avg   over benchmark-covered chip weeks
regular_mean   = (Σ Δ vs FPL Avg) / n_regular   over non-chip weeks
Chip Swing     = chip_delta - (regular_mean * n_chip_weeks)`,
          bullets: [
            "Positive Chip Swing means your chip Gameweeks outperformed your own typical non-chip weekly edge over the FPL average.",
            "Example: if you average +4 pts/GW vs the field in regular weeks and score +22 pts vs the field on a Bench Boost, Chip Swing for that chip is +22 − 4 = +18.0 pts.",
            "Requires at least 1 benchmark-covered chip week and 1 regular week; otherwise displays —.",
          ],
        },
        {
          heading: "3. Field Chip Adoption Chart",
          bullets: [
            "Stacked/line curves show the percentage of all FPL managers who activated Bench Boost (BB), Triple Captain (TC), Wildcard (WC), or Free Hit (FH) each Gameweek.",
            "Vertical dashed lines mark the Gameweeks where your entry played each chip so you can see whether you attacked template windows or played contrarian.",
          ],
        },
      ];
    },
    footer: () => "Entry History loads lazily from public Official FPL endpoints; no Team ID is stored.",
  },
};

export function helpButton(topicId, label) {
  return `<button type="button" class="help-btn" data-help="${escapeHtml(topicId)}" aria-label="How ${escapeHtml(label)} is calculated" title="How this is calculated">?</button>`;
}

export function renderHelpDialogHtml(topicId, ctx = {}) {
  const topic = Object.hasOwn(HELP_TOPICS, topicId) ? HELP_TOPICS[topicId] : null;
  if (!topic) return "";
  const sections = topic.buildSections(ctx);
  const footerText = typeof topic.footer === "function" ? topic.footer(ctx) : "";
  const sectionsHtml = sections.map((section) => `
    <section class="help-section">
      <h3>${escapeHtml(section.heading)}</h3>
      ${section.formula ? `<pre class="help-formula"><code>${escapeHtml(section.formula)}</code></pre>` : ""}
      ${section.bullets?.length ? `<ul class="help-list">${section.bullets.map((b) => `<li>${escapeHtml(b)}</li>`).join("")}</ul>` : ""}
    </section>`).join("");
  return `<div class="help-dialog-head">
      <div>
        <h2 id="help-dialog-title" class="help-dialog-title">${escapeHtml(topic.title)}</h2>
        ${topic.subtitle ? `<p class="muted help-dialog-sub">${escapeHtml(topic.subtitle)}</p>` : ""}
      </div>
      <button type="button" class="help-close" data-help-close aria-label="Close help dialog">×</button>
    </div>
    <div class="help-dialog-body">
      <p class="help-summary">${escapeHtml(topic.summary)}</p>
      ${sectionsHtml}
    </div>
    ${footerText ? `<footer class="help-dialog-footer">${escapeHtml(footerText)}</footer>` : ""}`;
}

let dialogEl = null;

export function initHelpDialog() {
  if (typeof document === "undefined") return null;
  if (dialogEl && dialogEl.isConnected) return dialogEl;
  const existing = document.querySelector("#help-dialog");
  if (existing) {
    dialogEl = existing;
    return dialogEl;
  }
  const dialog = document.createElement("dialog");
  dialog.id = "help-dialog";
  dialog.className = "help-dialog";
  dialog.setAttribute("aria-labelledby", "help-dialog-title");
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog || event.target.closest("[data-help-close]")) {
      dialog.close();
    }
  });
  document.body.appendChild(dialog);
  dialogEl = dialog;
  return dialog;
}

export function openHelpDialog(topicId, ctx = {}) {
  const html = renderHelpDialogHtml(topicId, ctx);
  if (!html) return false;
  const dialog = initHelpDialog();
  if (!dialog) return false;
  dialog.innerHTML = html;
  if (typeof dialog.showModal === "function") {
    if (!dialog.open) dialog.showModal();
  } else {
    dialog.setAttribute("open", "");
  }
  const closeBtn = dialog.querySelector("[data-help-close]");
  if (closeBtn) closeBtn.focus();
  return true;
}
