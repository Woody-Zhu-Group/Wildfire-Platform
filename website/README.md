# Wildfire analysis workspace

Production website source. React / TypeScript / Vite build a static page
into `docs/` for GitHub Pages.

See the [root README](../README.md) for the service architecture, local backend
setup, warehouse prerequisites and historical model limitations.

## Frontend architecture

| Module | Responsibility |
|---|---|
| `src/App.tsx`, `src/state.tsx` | Workspace composition, independent panel settings and browser persistence |
| `src/panelViews.ts`, `src/PanelPicker.tsx` | Six categories and 24 implemented analysis presets (19 data views and 5 planning study views) |
| `src/PanelWorkspace.tsx`, `src/Controls.tsx` | Panel layout, expansion, filters and common controls |
| `src/api.ts`, `src/useRemote.ts` | Remote records, pagination, request state and streamed Ask responses |
| `src/workspaceAggregates.ts` | Configured SQL aggregation; record-based mode when the Data Query URL is empty |
| `src/agentContracts.ts`, `src/answerPanels.ts` | Agent wire contracts and the currently supported view adapters |
| `src/agentTrace.ts`, `src/ToolTrace.tsx` | Streamed and final service/tool activity in a collapsed disclosure |
| `src/PanelCaveats.tsx`, `src/caveats.ts` | Dataset notes in card headers and the shared CSV caveat catalog |
| `src/EventMap.tsx`, `src/MapEventPreview.tsx`, `src/spatial.ts` | Leaflet maps, event bubbles and location lookups |
| `src/HdwPlayer.tsx`, `src/weather.ts` | Yearly static weather cubes and daily playback |
| `src/playback.ts`, `src/PlaybackControls.tsx` | Day-by-day event playback on event maps (shared with HDW controls) |
| `src/globalFilters.ts`, `src/WorkspaceFilters.tsx`, `src/PanelYearPin.tsx` | Workspace year bar, year inheritance and per-panel year pins |
| `src/RiskSurfaceMap.tsx`, `src/ResidualMap.tsx`, `src/riskSurface.ts`, `src/residual.ts` | Modeled risk surface and residual grid maps from the Historical Risk API |
| `src/AnalysisCharts.tsx`, `src/YearComparison.tsx`, `src/RegionalSeries.tsx`, `src/SeasonalSeries.tsx` | Grouped and temporal visualizations |
| `src/AnswerComparison.tsx`, `src/comparisonGrid.ts` | Evidence-backed entity and period comparisons from Ask |
| `src/data.ts`, `src/stats.ts`, `src/annual.ts`, `src/temporal.ts` | Record normalization, counts and time aggregation |
| `src/RecordPanels.tsx` | Record tables and summary metrics |
| `src/ExportActions.tsx`, `src/exports.ts` | CSV and chart PNG exports |
| `src/access/` | Signed-in site for Pages and the same-origin accounts build: landing, sign-in dialog, request status, invitation, administrator console |
| `src/OptimizationStudy.tsx`, `src/studyData.ts` | Planning study panels over the static optimization grid in `data/optimization_grid/` |
| `src/AskHints.tsx`, `src/askHints.ts` | Example questions under the Ask box |
| `src/StudyCitation.tsx`, `src/citation.ts` | The planning study citation in the page footer |

Maps and records use the Visualization API; the risk surface and residual maps
use the Historical Risk API. The development and production build
profiles set `VITE_DATA_QUERY_URL`, so grouped comparisons, summary metrics and
regional time series use geometry-free Data Query aggregates. Calendar alignment
and seasonal profiles retain the existing daily time-series API. The browser does
not call the Comparison API directly. Ask uses Agent and its downstream services.

Ask comparison answers carry their exact values rather than refetching them.
Compatible primary counts for one dataset and the same remaining filters are
combined into one entity-by-period panel with grouped bars and an exact-value
table. Utility, region and period Comparison API results use the same display.
Each cell cites its tool result; the planner rejects mismatched values, scopes,
periods and missing-value reasons. Counts with different filters, duplicate
coordinates or incompatible datasets keep their individual cards.
Null or absent cells show a hatched `No data` placeholder with the reason in a
hover hint and accessible label, while a
real zero stays zero. These answer panels ignore the workspace year and retain
their cited values when reopened or duplicated. Change view clears the cited
comparison and opens the selected ordinary workspace analysis.

## Development

Use Node 24 (the tests use Node's built-in TypeScript support). From the
repository root:

```sh
cd website
npm ci
npm run dev
```

Development URL: `http://127.0.0.1:8771/`.

### Signed-in GitHub Pages

See [Pages rollout](../deploy/PAGES_ACCOUNTS.md) before publishing.
`npm run build:pages` writes a signed-in preview to `dist/pages/`.
`npm run build` and the freshness check use `pages.json` for the tracked
`docs/` build. The signed-in profile uses the AWS gateway for all API
requests. The project root and `?view=admin` work without rewrite rules.
Only the public project contact address goes into the static build.

### Same-origin accounts build

`npm run build:accounts` builds the site for one HTTPS origin behind the accounts
gateway (`services/accounts/`, `deploy/nginx/`) into `website/dist/accounts/`
(ignored by git). `.env.accounts` turns on `VITE_ACCOUNTS` and points every API
at a same-origin path (`/api/data-query`, `/api/visualization`,
`/api/risk-forecasting`, `/api/agent`). The legacy anonymous profile remains available while staging.

`src/access/AccountsRoot.tsx` reads `GET /api/auth/me` and picks the page
(`src/access/accessRoute.ts`):

| Account | Page |
|---|---|
| Signed out | Landing (`/`; `/workspace` and `/admin` return there after sign-in), or `/invite` to claim an emailed invitation |
| Pending or suspended | `/access-status`: request form, under review, declined with the reviewer's note, suspended |
| Signed in on `/invite` | Accepts the invitation bound to this sign-in |
| Active | Workspace (`/workspace`), with the account and sign-out in the header |
| Active administrator on `/admin` | Console: requests, invitations, members, audit |
| Anyone on `/sign-in-error` | Where a failed sign-in lands: the error code and a request to contact an administrator |

Sign-in and account creation are links to `GET /auth/login`, which continues on
the identity provider's page. Every write sends the session's CSRF token (Ask
included); a 401 from any call returns to the landing page with a notice, a 403
reads the account again, and sign-out reloads the page so open requests end. A
pending account's page reads the account again when it comes back into view and
every minute, so an approval opens the workspace without a reload. The
pages reuse the workspace tokens and components and follow both themes; field
limits and `return_to` paths come from the service (`tests/access-flow.test.ts`
and `tests/access-accounts.test.ts` compare them with `services/accounts/`).

The landing page draws California as the risk model's 824-cell grid
(`docs/assets/data/weather_anim/grid_cells.json`), shaded by CPUC ignitions per
cell, one hue per dataset with opacity for magnitude. Its Try it section is a
read-only map, monthly time series and comparison for 2022 to 2024. Asking a
question there opens the sign-in dialog, because answers come from the agent.
Visitors without an account never call a service: both read
`src/access/trySnapshot.json`, counts per grid cell, month and group written by
`node scripts/access-snapshot.ts` from the public services through the
workspace's own loaders. The script fails without writing when a year's map,
series and grouped totals disagree, and `tests/access-snapshot.test.ts` fails when
the snapshot no longer matches `shared/dataset_coverage.json`. Rerun the script
after a warehouse reload. The snapshot is public by design; it holds aggregates
only, no record ids, dates or coordinates.

Deploy it with the manual "Deploy accounts site" workflow
(`.github/workflows/deploy-accounts-site.yml`): tests, `build:accounts`, a check
that the CloudFront CSP allows the built page's inline script, then an upload to
the site bucket and a CloudFront invalidation. Setup and the distribution layout
are in `deploy/cloudfront/README.md`. The CSP allows the inline theme script in
`index.html` by its hash; `.gitattributes` keeps that file LF, and
`tests/cloudfront.test.ts` fails if the script changes without the hash, if a
page path would not load `index.html`, or if a map tile host is missing from the
CSP.

Preview the landing and request pages with sample accounts at
`http://127.0.0.1:8771/preview/access.html` (development server only). To run
the whole signed-in site with the real accounts service and gateway, use the
local staging harness described in `services/accounts/README.md`.
`src/index.css` keeps `src/access/` and `preview/` out of the Tailwind utility
scan; they use `src/access/access.css` instead.

The checked-in `.env.development` and `.env.production` set `VITE_DATA_QUERY_URL`
to `https://d3t70p3if3twy3.cloudfront.net/api/data-query`. Both profiles use PR #3's
SQL aggregates. Override the URL in `.env.development.local` or
`.env.production.local` for the corresponding mode, or in the build environment.
Set `VITE_DATA_QUERY_URL=` explicitly to use browser aggregation.

```sh
npm test
npm run build
```

The build runs TypeScript checking, uses a disposable OS-temp build directory,
then replaces `docs/index.html` and `docs/assets/workspace/`. It cleans its
temporary directory on success or failure. Other `docs/` assets are preserved.
Preview the actual generated page using the command in the
[Pages guide](../docs/README.md).

The deployed API defaults remain in `src/api.ts`. To use local services, copy
`website/.env.example` to `website/.env.development.local`, or set `VITE_VISUALIZATION_URL`,
`VITE_AGENT_URL`, `VITE_DATA_QUERY_URL` and `VITE_RISK_URL` in the build environment. Restart the development server or
rebuild after changing them. These are public browser URLs; do not put secrets
in `VITE_` variables. The repository-root `.env` configures Python services.
Ordinary website preview does not require a local database or model runtime.

The production build uses the verified HTTPS Data Query route. After the
CloudFront behavior and path rewrite were fixed, all three aggregate endpoints
passed the frontend response validators, filter query and CORS checks through
`/api/data-query`. The proxy forwards query strings and rewrites the prefix to
the service's unprefixed paths.
Source selection happens at build time: configured Data Query failures remain
visible and never trigger a runtime switch back to browser calculations.

## Connected panels

Add panel groups ready-to-use views under the six panel categories. Selecting
a view creates the configured panel immediately at the front of the workspace.
The 24 views, as defined in
`src/panelViews.ts`:

| Category | Views |
|---|---|
| Map | Wildfire events, Outage circuits, PSPS areas, Fire weather, Modeled ignition risk surface, Model residual map |
| Time series | Event trends, Year comparison, Regional trends, Seasonal profile, Cumulative acres burned within a season, Customers affected over time |
| Comparison | County ranking, Utility comparison, Cause breakdown |
| Record table | Event records |
| Stat card | Summary metrics, Risk model performance, Medical baseline and life support customers affected by EPSS outages |
| Planning study | Planning decisions map, Planning methods compared, Planning parameter sensitivity, Reliability budget use, Planning study summary |

Only implemented views appear. A fresh workspace opens one panel per data
category; Planning study panels are added from Add panel. Ask answers open the
19 data views; the Planning study views are marked `workspaceOnly` in
`src/panelViews.ts`, and `tests/answer-panel-reach.test.ts` checks that exactly
those five are.

### Planning study

The five Planning study views read the sectionalization and fast-trip
optimization grid of [arXiv:2604.01232](https://arxiv.org/abs/2604.01232),
written to `data/optimization_grid/` by
[`analysis/sectionalization/ingest.py`](../analysis/sectionalization/README.md):
`study.json` (137 setups x 5 replications x 8 methods, columnar), `circuits.json`
(803 HFTD circuits with simplified lines and platform circuit IDs), and one
`decisions/<setup>.json` per setup. Vite emits them as hashed assets; a decision
file is fetched only when its map is shown. The views call no service, ignore
the workspace year, and validate the files before drawing
(`validateStudy`, `validateCircuits`, `validateDecisions` in `src/studyData.ts`).

- **Setup:** one slider per swept parameter (sectionalization budget, fast-trip
  budget, SAIFI cap, fast-trip effectiveness, fast-trip SAIFI factor), stepping
  through the levels the grid ran. On the map they sit in a Setup card over the
  map (folded in the overview, open when expanded), so the map redraws as a
  slider moves; the other views open them in a Setup dialog. The grid is not a
  full factorial, so a move can carry other parameters to the nearest run setup
  (`snapSetup`), and a note names the ones it moved.
- **Planning methods compared:** one bar per method (mean of 5 replications,
  ticks for each replication) for the selected metric; gains are paired against
  the same setup and replication. Expanded view adds the replication table.
- **Planning parameter sensitivity:** a metric across one parameter's levels,
  one line per selected method. *Slice* holds the other four at the selected
  setup; *Matched average* averages each level over exactly the same set of
  other-parameter combinations (`matchedLevels`), so levels are never compared
  across different backgrounds, and levels outside that set show no data.
- **Reliability budget use:** each plan's share of the SAIFI cap spent on
  fast-trip and on test-year PSPS.
- **Planning decisions map** (first in the picker): circuits colored by
  decision (sectionalized, with fast-trip, shut off in the test year) for one
  method and replication, or by how many of the 5 replications sectionalize
  them.
- **Planning study summary:** the proposed method's results for the setup and
  its paired win rates across the whole grid.
- **As solved / Budget filled:** the grid's optimal plans often leave
  sectionalization budget unused, which is free in the model. Budget filled
  completes it by predicted exposure and re-solves the test-year PSPS response
  (`analysis/sectionalization/model.py`), which separates the value of the
  uncertainty set from how many circuits a plan sectionalized. Metrics that
  describe only the solved plan (shutoff counts, PSPS SAIFI, planned exposure)
  are not offered for filled plans.

The page footer has a **Citation** fold beside Data sources & coverage with the
study's reference, its BibTeX, and a copy button (`src/citation.ts`).

Method colors are CSS tokens (`--method-N`); the three methods shown by default
hold the palette's first three slots, which validate as an all-pairs set in
both themes, and the decision and replication colors were validated against the
panel and map surfaces.

**Risk model performance** reads the risk service's `GET /metrics` (`VITE_RISK_URL`) and shows
HPP, NHPP and cNHPP side by side: log-likelihood, AUC, top 5% and top 1% precision, and top 5%
lift. HPP's top-k values show as not applicable with the service's reason. The card states the
evaluation year and dates, the training years, cNHPP's xi, and the full parameter hash, and it
carries the cNHPP versus NHPP statistical tie caveat from `services/risk_forecasting/README.md`.
It ignores the workspace filters and year bar (the evaluation is one fixed held-out year). A 503
from `/metrics` shows "Model metrics unavailable" with the service's reason and a Retry button,
never numbers. A chat answer that opens the card records the cited evaluation (`metricsCitation`),
and the card says so if the service now reports a different one.

Use the header's Change view action to switch within a panel category. It retains
the panel's position, custom name, dates, supported filters and expansion state.
Changing source clears only filters that the new dataset cannot support.
Unavailable controls/options are disabled with a short reason underneath, such
as `PG&E only` (from measured coverage, `src/coverage.ts`). A dataset, utility,
and date range outside measured coverage (`shared/dataset_coverage.json`: for
example PSPS before 2021-10-11, Liberty in CPUC, untagged CPUC rows, or CAL FIRE
in 2011, a year with no CAL FIRE rows) shows the reason instead of fetching,
never a zero. Each dataset entry there measures the rows its default query
reads, which is what the workspace queries (CAL FIRE's default incident types;
its other definitions are under `definitions` and unused here). The workspace
year list (`WORKSPACE_YEARS`) is every year in which some dataset's default
query has rows, read from the same file (`workspaceYears` in
`src/coverage.ts`). A mixed trend containing EPSS also restricts utility selection;
EPSS cannot be enabled while an incompatible utility is selected. Cause breakdown
disables datasets without cause fields. Request validation remains in place.
Automatic names track the current view. The view
catalog is in `src/panelViews.ts`; future analyses can join their existing category.
Trend modes and comparison grouping are selected here instead of separate controls
in the chart body. Existing saved panels continue to load without a migration.

- **Map:** CPUC clusters, CAL FIRE acreage bubbles, PG&E EPSS circuit lines,
  PSPS polygons, and national ignition sample points; optional HFTD and IOU
  boundaries, with an always-visible legend for the active symbols and scales.
  Hover or keyboard-focus an individual event for a compact location bubble;
  click/tap to keep it open, then View details. Pointer exit dismisses transient
  previews; outside clicks and Escape close them. Clusters still zoom into
  their members. Event data and the basemap
  are fetched separately; a basemap failure does not hide event geometry.
- **Time series:** separate CPUC, EPSS and CAL FIRE counts. All intervals are
  calculated from full daily API buckets. Weeks start January 1 and are clipped
  at year/range boundaries, matching the existing site's week convention.
- **By year:** choose one dataset and up to five years. Daily curves align by
  month/day (including Feb 29 only when it exists); monthly/quarterly/week bins
  align by period. Source endpoint years are clipped to the recorded date range,
  marked with `*`, and never extended with future zeros. These endpoints are
  recorded event dates, not a guarantee of complete collection coverage.
- **Regional trends:** monthly, weekly, daily or quarterly EPSS outage counts
  grouped by PG&E `division`, with a shared vertical scale. The overview fits the
  highest-total divisions to the frame; View all expands every division. Missing
  division names remain a Not recorded group. CSV and PNG include every division,
  including those outside the overview. These are raw counts, not normalized rates.
- **Seasonal profile:** select one to five completed calendar years in Filters,
  inside the source's recorded date range. The mean uses 52 seven-day blocks from January 1,
  matching the existing January-1-based weekly convention. Leap days remain in
  their year's day-of-year sequence; trailing one or two days are excluded rather
  than mixed into a shorter final week. A year contributes to a week only when
  all seven daily buckets are present. Actual zero counts count toward the mean;
  missing days do not become zeros. Inspect a week for its contributing-year
  count. One selected year shows its weekly counts as a solid line; multiple
  years show individual dashed lines and a thicker solid mean. Their shared
  vertical scale includes the individual-year peaks; inspection shows both the
  mean and yearly values, and PNG exports retain these line styles.
  The collapsed Filters summary shows only the number of years. CSV includes
  the per-year counts and mean. Default years use the latest five eligible years,
  based on global source dates rather than filtered events.
  API-filled zero buckets describe recorded events, not audited collection
  completeness. CAL FIRE posting changes still limit across-year interpretation.
- **Modeled ignition risk surface:** the cNHPP hindcast for one historical date
  over the 824-cell grid, read from the Historical Risk API `GET /surface`. It is
  a statistical hindcast, not a forecast.
- **Model residual map:** observed CPUC ignitions against that hindcast, using the
  training cell assignment (`GET /observed-training`).
- **Cumulative acres burned within a season:** reported CAL FIRE acreage
  accumulated through the selected period.
- **Customers affected over time:** PSPS customer-event totals over time; these
  count customer-events, not unique customers.
- **Comparison:** count/share by cause, utility or county. CPUC/CAL FIRE have
  no cause field. A utility outside measured coverage for the period (EPSS for
  any utility but PG&E) is an explicit null bar with its reason, not a zero.
  Unknown and missing causes are separate categories.
- **Record table:** complete filtered records, local search, overview pages sized
  to the available height, 25-row pages in expanded view, and remote detail.
  Fixed column widths keep headers and values aligned across pages; headers stay
  visible while scrolling expanded records. A page change resets vertical table
  scrolling. Long names retain their full value on hover and in event details.
  Circuit IDs retain leading zeros. The existing detail dialog includes expandable
  EPSS outage records for circuits and affected-circuit records for PSPS events.
  An empty related-record list is distinct from a missing collection (`No data`).
- **Stat card:** record counts and known counties; CAL FIRE acreage; PSPS
  customer-event totals. Missing values are reported, not converted into zeros.
  The medical exposure card sums medical-baseline and life-support
  customer-events during PG&E EPSS outages.
- **Event location bubble:** coordinates, point-in-polygon against remote
  IOU/HFTD geometry, event-record county, and the saved 824-cell grid. Non-point
  geometry identifies the hovered/clicked map position, not an outage's origin.
  Boundary data loads on demand; failed lookups remain unavailable with Retry.
  This replaces the separate Spatial context panel and picker entry. Existing
  saved workspaces drop that retired panel while retaining other panels and filters.

A workspace **Year** bar above the grid (2014 to 2025, default 2024) sets the
date window that panels inherit. Each inheriting panel has a pin button: pinning
keeps its own dates and shows a `Pinned: YYYY` badge; editing a panel's dates away
from the workspace year pins it automatically. Year comparison, Seasonal profile
and agent scalar cards choose their own years and do not follow the bar. Panels
added from Ask arrive pinned to the dates the tools ran. Date inputs are not
limited to the workspace years. Recorded
date ranges come from full-dataset daily aggregates, not a page of records.
The warehouse does not expose authoritative ingestion/scrape timestamps.

Requests have timeouts; stale panel responses are ignored. Concurrent identical
GETs share a five-minute in-memory cache, capped at 32 request entries. Retry
clears it. Incomplete/inconsistent pagination fails instead of reporting a
partial total. Runtime API failures do not fall back to synthetic data.

Ask uses the deployed SSE endpoint and preserves the answer's qualifications.
It can add the supported harness-planned views at the front of the workspace,
in the answer's order, and can open each of the 18
workspace views; it does not execute render
instructions from model prose. A four-minute timeout or Cancel leaves the data
panels usable. Generated scalar answers are not saved across page refreshes.
Ranking comparisons (county, utility or cause), multi-dataset timelines and
risk/residual grid maps are adapted. Multiple-dataset map specs, non-ranking
comparisons (utilities, regions, periods) and spatial-context specs are not yet
ported; their answer text remains available, and the latter two add a small
`not supported here yet` notice in the conversation.

`src/agentContracts.ts` defines all six existing `ComponentSpec` types, including
their parameters, evidence IDs and artifact references. The complete answer,
including views, scope, qualifications and trace metadata, stays attached to the
conversation message in memory for later agent integration. Extend
`src/answerPanels.ts` when adding the remaining renderers; contract support alone
does not imply that those views already render. Conversation payloads are not
saved in browser storage.

Each answer has a default-collapsed **Tool chain** when routing or tool activity
is available. It shows services, tool names, executed arguments, status, timing
and evidence references. Activity is available while streaming and remains after
failure or cancellation. The final trajectory includes qualification calls and
replaces the streamed trace so completed calls are not duplicated. One line in
the Tool chain says who made the answer, clarify, or refuse decision, from the
agent's `decision_source`: "Decided by Jev (0.93)", "Safety rule: live data",
or "Router (Jev below confidence gate)" (`decisionSourceLabel` in
`src/agentTrace.ts`). It is taken from the streamed routing event until the
answer arrives, and it never appears in the answer text.

Seasonal inspection uses `No data` for incomplete weeks and missing yearly
values; observed zeros remain `0`. Detail fields retain a literal source
`Unknown` value and show `No data` for nulls.

## HDW playback and exports

Check **HDW** in the map's bottom layer row. The player uses the supplied
2020–2025 JSON cubes, loaded one year at a time. Available playback years/days
are intersected with the map's date filters. Play/Pause, speed and a day slider
control the surface; playback stops at the last available day and pauses when
the document becomes hidden. Map zoom and pan remain stable between frames.
Event overlays show **starts on the displayed day**, including outage starts
aggregated onto EPSS circuit lines. They do not represent all active incidents.

Without HDW, an event map can switch between **Full range** and **Day by day**.
Day by day adds the same Play/Pause, speed and day slider for the map's date
window and shows only events that started on the selected day (for PSPS, areas
that started that day, not areas still active). An empty day says so instead of
showing a blank map.

HDW is decoded using the supplied metadata (`value × 2`, hPa·m/s), on the
824-cell grid. It is a surface daily approximation, not an operational
lowest-500-m HDWI product or an ignition-risk forecast. Missing cells remain
transparent. December 2–31, 2020 is excluded pending independent verification
after the documented source-weather corruption. Source JSON files are unchanged.

The header download menu exports full filtered records or all chart categories,
including rows not currently visible in overview. CSV preserves nulls, identifiers
and UTF-8 text and neutralizes formula-leading strings; import circuit ID columns
as text in spreadsheet applications to retain leading zeros. Line/bar charts can
download PNG with titles, scope and legends. Maps export event CSV, not basemap
images or raw HDW cubes. Duplicate copies a panel's filters, layer settings and
year choices into independent state.

CPUC, CAL FIRE, EPSS and national-sample CSV exports prepend quoted `# Note:`
rows with the dataset definitions from `shared/dataset_caveats.json`, also used by Agent qualifications.
The same `datasetCaveats()` function supplies a collapsed information control in
applicable card headers. Its notes follow the active datasets; agent scalar cards
use their cited `source_dataset`, so a model-risk card does not inherit CPUC notes.
The disclosure overlays the card content without changing panel dimensions and
closes on Escape, outside interaction or a dataset change.
Readers importing these CSVs should skip those note rows before the column header.
Missing values remain empty fields, distinct from numeric zero.

Stat cards show all supported summary metrics together under one dataset and
filter scope: CPUC events/counties/utilities, CAL FIRE events/acres/counties,
EPSS outages/circuits/counties, and PSPS events/customer-event totals/utilities.
The national sample exposes its record count only. County counts split CAL FIRE's
comma-separated multi-county records before deduplication; circuits and utilities
are also distinct counts. Missing fields stay unavailable or are marked beside
partial totals. Stat CSV downloads include every displayed metric and its unit.

Panel settings use `wildfire-workspace-v1` in browser local storage; the workspace
year uses `wildfire-workspace-global-v1`. Storage
failure is visible; no chat text, credentials, or fetched datasets are saved.
Panel order is saved in the same workspace. New panels, from Add panel, an Ask
answer or an inline answer view, open first; Duplicate places its copy right after
the original. Drag an overview panel by its title
bar or grip; release it to insert at the closest grid slot while the intervening
panels shift in order. The page scrolls near the viewport edges during a drag.
Escape cancels the move. A simple title click still renames the panel, and header
actions, chart interactions and expanded panels do not start a drag.
Reordered panels settle into place over 180 ms, with brief opacity transitions for
panel/dialog entry and record-page changes. These effects respect the system's
reduced-motion preference and keep the mounted chart and map instances intact.

## Scrolling and expanded views

Overview panels remain 520px high and pass vertical scrolling to the page.
Filters open in a separate dialog, preserving the chart area. Comparison shows
as many ranked rows as fit, with an explicit View all button for the remainder;
table page sizes adapt to the rendered row/header heights and available space.

Each panel can expand into a modal workspace. Its top-right × or Escape returns to the
overview with the same component, selected filters and table position. The page
behind an expanded panel is inert and scroll-locked. Nested filters/details
close independently. Expanded charts and tables can scroll internally; expanded
maps support wheel zoom. Maps keep their instance, center and zoom when resized.
On coarse-pointer devices, overview touch gestures are reserved for page
scrolling; expand the map to pan and pinch-zoom.

## Validation

Run `npm test` and `npm run build` from this directory. The Node suite covers
pagination consistency, event counting, missing values, SSE parsing, spatial
lookups, weather decoding, annual alignment, regional API contracts, seasonal aggregation,
view switching and exports. These tests use local fixtures or mocked requests;
they do not require the live APIs. The build also checks TypeScript.

`tests/build-freshness.test.ts` rebuilds the site into a temporary directory
(the same build as `npm run build`, without touching `docs/`) and fails when
`docs/index.html` or `docs/assets/workspace/` differs from it, listing each
missing, stale, or changed file. `npm run check-build` runs the same check on
its own. Any change to website source must commit the rebuilt `docs/` in the
same PR.

The September 13, 2026 implementation verification passed 28 Node tests and the
build. Separate live-data and rendered-browser checks included:

- PG&E CPUC 2024: 532 attribute-tagged records; statewide CPUC 2024: 741.
  EPSS: 2,787 outages. CAL FIRE: 611 incidents and 1,025,720 known acres,
  with two records missing acreage. These are verification snapshots, not
  constants to hardcode into the UI.
- Regional EPSS: 18 divisions, 216 exported monthly rows and a total of 2,787
  outages. Exported PNGs were opened to check all divisions were included.
- Seasonal CPUC 2020–2024: week 27 counts of 20, 17, 22, 23 and 31 produce
  a mean of 22.6, checked against source records. Single-year rendering,
  dashed annual lines, solid means and exported images were inspected.
- Desktop and 390px layouts, independent panel settings, page scrolling,
  expanded views, nested dialogs, event bubbles and map resize persistence.
  CSV downloads and chart PNGs were inspected separately from unit tests.
- A live browser Ask for PG&E 2024 returned 532, included the 536 spatial-count
  qualification and appended grounded map and metric panels. This exercised
  the SSE endpoint rather than a mocked answer or direct render call.

Physical touchscreen gestures still need device testing. These checks do not
validate the entire 30-item roadmap or the scientific validity of model outputs.
The September 13 verification predates the risk surface, residual map, cumulative
acres, customer events and medical exposure views; those views are in the catalog
now, and roadmap analyses that are not in `src/panelViews.ts` (for example a model
performance card) are not implied.
