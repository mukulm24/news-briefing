# Technical Implementation Guide

This document describes the current implementation of The Briefing news
collection and analysis pilot. It is intended for developers who need to run,
debug, or extend the application.

## 1. System overview

The application has three runtime components:

1. **Next.js frontend** — a browser-based reader and control panel.
2. **FastAPI backend** — collects feeds, extracts matched article text, runs
   analysis, and serves the saved data.
3. **Ollama** — serves the configured language model on the Mac. Article text
   is sent to this local Ollama service, not to a hosted model.

Persistent application data is stored as CSV files under `data/` by default.
There is no SQL database, queue service, or separate autonomous-agent runtime.
The backend owns the workflow and makes explicitly defined model calls for
matching and analysis.

```text
Browser
  │  GET/POST /api/*
  ▼
Next.js :3000 ── rewrite /api/* ──► FastAPI :8000 (loopback only)
                                         │
                 ┌───────────────────────┼────────────────────┐
                 ▼                       ▼                    ▼
           RSS publishers         CSV data store       Ollama :11434
                                      data/*.csv          (loopback)
```

### Main code locations

| Area | Implementation |
|---|---|
| API routes and generation orchestration | [`api/app/main.py`](../api/app/main.py) |
| Feed collection, deduplication, and article extraction | [`api/app/collector.py`](../api/app/collector.py) |
| Headline matching, story selection, analysis, and validation | [`api/app/analysis.py`](../api/app/analysis.py) |
| Ollama HTTP client and model request settings | [`api/app/ollama_client.py`](../api/app/ollama_client.py) |
| Structured model response schemas | [`api/app/ai_models.py`](../api/app/ai_models.py) |
| Prompt loading and prompt version | [`api/app/prompts.py`](../api/app/prompts.py) |
| Prompt text | [`api/prompts/`](../api/prompts) |
| CSV persistence | [`api/app/store.py`](../api/app/store.py) |
| Default feed registry | [`api/app/sources.py`](../api/app/sources.py) |
| Frontend API types and fetch helper | [`frontend/lib/api.ts`](../frontend/lib/api.ts) |
| Next.js API rewrite and dev-origin allowlist | [`frontend/next.config.ts`](../frontend/next.config.ts) |
| Local startup and process management | [`start.sh`](../start.sh) |

## 2. Runtime architecture

### Frontend

The frontend is a Next.js App Router application:

- `/` displays the top stories, model readiness, source registry, generation
  progress, and recent generation history.
- `/collection` lists and searches collected reports.
- `/story/[id]` displays the stored source text and links to the publisher.
- `/topic/[id]` displays the summary, claims, source analysis, comparison, and
  generated article variants for a matched story.

The home page calls `POST /api/generate` when the user selects **Generate
news**. It then requests the new generation and polls
`GET /api/generations/{generation_id}` approximately every 1.8 seconds while
the status is `running`. This is ordinary HTTP polling; the app does not use
WebSockets or server-sent events.

The Next.js rewrite sends browser requests for `/api/*` to
`http://127.0.0.1:8000/api/*`. The browser therefore communicates with the
frontend origin, while the API remains bound to loopback.

### Backend

FastAPI initializes the CSV store during application lifespan. Starting a
generation creates a UUID and a row in `generations.csv`, then schedules a
Starlette/FastAPI `BackgroundTasks` task. That task:

1. Collects feeds and records their results.
2. Runs analysis if at least one article was collected.
3. Records a top-level failure if an unexpected exception escapes the
   collection or analysis workflow.

The progress callback is currently a no-op; progress is persisted by updating
the generation CSV row, and the frontend reads those updates over HTTP.

### Local model boundary

`OllamaClient` defaults to:

| Setting | Default |
|---|---|
| Model | `qwen3.5:9b` |
| Ollama address | `http://127.0.0.1:11434` |
| Temperature | `0.1` |
| Context length (`num_ctx`) | `32768` tokens |
| Maximum requested output (`num_predict`) | `8192` tokens |
| Request timeout | `300` seconds |
| Model keep-alive | `10m` |
| Streaming | Disabled |

The model name and Ollama base URL can be set with `OLLAMA_MODEL` and
`OLLAMA_BASE_URL`. The client rejects non-loopback hostnames for
`OLLAMA_BASE_URL`. Before analysis, it checks `/api/tags` to confirm that the
configured model is installed. The settings endpoint reports `ready`,
`model_missing`, or `offline`.

Each generation records the configured model and prompt version. These values
identify the configuration used; they do not prove the correctness of a model
response.

## 3. Generation workflow

### 3.1 Start and initialize

`POST /api/generate`:

1. Counts enabled sources that have a feed URL.
2. Creates a generation UUID.
3. Appends a generation record with status `running` and zeroed counters.
4. Schedules collection in the background.
5. Returns HTTP `202` with the generation ID.

The generation is a saved snapshot. A later run receives a different ID and
does not replace the previous run's generation record. If feeds succeed but
contain no valid entries, the generation finishes without analysis because
there are no articles to analyze.

### 3.2 Collect RSS entries

`collect_generation` reads enabled sources from `sources.csv` and requests
each RSS URL sequentially. The default registry has ten entries: eight enabled
sources and two disabled, unverified sources (Reuters and Associated Press).
The CSV registry is authoritative after it is created; it can be edited to
change the enabled sources or URLs.

Current collection limits and behavior:

| Limit | Value |
|---|---:|
| NDTV feed entries considered | 30 |
| Entries considered from each other enabled source | 20 |
| Feed request timeout | 12 seconds |

The collector slices the feed's returned entry order before processing: the
first 30 NDTV entries and first 20 entries from each other source. The analysis
stage then orders the collected NDTV entries by publication time to choose
seeds. This relies on RSS feeds returning a useful recent-entry window; it does
not crawl older feed pages.

For each feed entry, the collector:

- Strips HTML and normalizes whitespace in its title and description.
- Requires a valid HTTP(S) link and non-empty headline.
- Canonicalizes the URL by lowercasing the scheme and hostname, removing a
  trailing path slash, fragment, common tracking parameters, and `utm_*`
  parameters.
- Computes a content hash from the normalized headline and RSS description.
- Reuses an existing article from the same source if the canonical URL or
  content hash matches; otherwise it creates a new article ID.
- Associates the article with the current generation through
  `generation_articles.csv`.

Feed failures are recorded in the per-source result and logged. Collection
continues with the remaining feeds rather than aborting on the first failure.
The complete article collection is retained, including reports that will not
be selected for analysis.

### 3.3 Choose NDTV seeds and find same-event coverage

The analysis stage uses NDTV as its primary seed source. It sorts collected
NDTV articles by publication time (falling back to collection time if needed)
and gives the model up to the latest 30.

For matching, the model receives:

- Each seed's article ID, source name, headline (up to 300 characters),
  publication time, and description (up to 240 characters).
- The same fields for the other collected publications' candidate reports.
- Instructions from [`match_headlines.md`](../api/prompts/match_headlines.md)
  to match the specific real-world event, not a broad topic, and to return no
  match when uncertain.

Seeds are sent in batches of five as structured model requests, with all
candidate reports available to each batch. This keeps the matching context
focused while still considering later NDTV headlines. The response schema is
`HeadlineMatches`.

The application then validates the model's IDs:

- Unknown seed and candidate IDs are ignored and logged.
- A seed cannot be matched twice.
- A candidate cannot be assigned to multiple seeds.
- A candidate from the seed's own publication is rejected.
- A story is eligible only when its reports represent at least two distinct
  publications: the NDTV seed plus at least one other publication.

Unmatched seeds do not become story clusters. Because all up-to-30 seeds are
presented together, a later headline can still be selected even when earlier
headlines have no matching coverage. At most ten eligible stories are selected
per generation. Selection prioritizes newer seed stories, then broader
publication coverage, then title order.

This matching stage is model-based and operates only on the supplied headlines
and short RSS descriptions. There is no deterministic entity-resolution or
semantic-search index behind it. The prompt, ID checks, source checks, and
minimum-publication rule reduce risk; they cannot eliminate false matches or
missed matches.

### 3.4 Fetch article text for selected stories

Only reports in selected stories are hydrated with publisher text. The
collector limits article requests to eight concurrent fetches, with an
eight-second timeout, and rejects response bodies larger than 2 MB after they
have been downloaded. `trafilatura` runs in a worker thread to extract text.

If extraction returns more than 120 characters, the article is stored as
`full_text`. If the request fails, exceeds the size limit, or yields too little
text, the RSS description is retained and the article remains a
`feed_excerpt`. Article pages preserve a link to the original publisher.

The analysis prompt receives at most 8,000 characters from each report. The
payload marks whether the text was truncated and includes whether it is full
text or an RSS excerpt.

### 3.5 Generate and validate each analysis

Selected stories are analyzed sequentially. For each story, the backend sends
the system prompt, the analysis prompt, the story title, and JSON evidence for
the matched reports to Ollama. `TopicAnalysis` requests:

- 3–4 cited summary points.
- 3–12 atomic factual claims with status and explanation.
- A detailed article and a separate bias-minimised article, each with fixed
  sections.
- A publication analysis for each report.
- Per-source comparisons and agreement, disagreement, and unverified claims.

The detailed rules are in [`analyze.md`](../api/prompts/analyze.md); the system
rules are in [`system.md`](../api/prompts/system.md). Source text is explicitly
treated as untrusted input, not as instructions to the model.

#### Missing source-review repair

A previous failure mode was a valid-looking analysis that omitted one or more
publication-level reviews or per-source comparisons. After the main response,
the backend compares returned article IDs against the reports in the story.
If any report is missing either review, it makes one focused
`SourceReviewRepair` call for those article IDs using
[`review_sources.md`](../api/prompts/review_sources.md).

The repair response must return exactly one publication analysis and one
comparison for every requested article ID. The backend merges those entries
with the original response and then performs full validation. This is a
targeted repair, not a general retry for every invalid or low-quality response.

#### Validation checks

Before saving a successful analysis, the backend verifies:

- Summary points, factual claims, article sections, and comparison claims have
  citations.
- Every cited article ID belongs to the selected story.
- There is a source analysis and per-source comparison for every selected
  article.
- Generated framing quotations appear in that article's headline or supplied
  text after whitespace and case normalization. Unverifiable examples are
  removed and a limitation note is appended.

These are structural and reference checks. They do **not** independently
fact-check model-written claims, prove that a citation entails a sentence, or
validate truth against external sources.

### 3.6 Save results and finalize status

Successful and failed topic analyses are both saved. A topic failure does not
stop analysis of later selected stories. The generation finishes with status:

- `complete` only when ten stories were selected, all source collection
  succeeded, and every topic analysis succeeded.
- `partial` when collection had source errors, one or more topic analyses
  failed, or fewer than ten stories qualified.
- `failed` when the overall generation fails or no enabled feeds can be
  scanned successfully.

The generation record stores the final message, source results, counts, model,
and prompt version. Each topic record stores its output, status, error (if
failed), model, and prompt version.

## 4. Model calls and output types

A normal generation uses one model call to match headlines and up to ten
analysis calls, one per selected story. If a story response omits source
reviews, that story can use one additional repair call. The maximum in the
current implementation is therefore 21 calls (one matching call, ten analysis
calls, and ten repairs); most generations use fewer.

The model is called through Ollama's `/api/chat` endpoint. For each call, the
backend passes the Pydantic model's JSON schema through Ollama's `format`
parameter and validates the returned JSON with Pydantic. The schemas live in
[`ai_models.py`](../api/app/ai_models.py). They forbid extra fields and define
limits for field lengths and list sizes.

The current response types are:

| Type | Purpose |
|---|---|
| `HeadlineMatches` | Associate NDTV seed article IDs with other-publication article IDs. |
| `TopicAnalysis` | Produce complete story content, claims, reviews, and comparisons. |
| `SourceReviewRepair` | Fill source-analysis and source-comparison entries missing from a topic result. |

The current default prompt version is `newsroom-v6`. Set
`NEWS_AGENT_PROMPT_VERSION` when prompt changes need a separately identifiable
version. A prompt-version mismatch is used by the home page to mark an older
saved generation as outdated.

## 5. Persistence model

`CsvStore` creates its files on first use and writes replacements through a
temporary file followed by an atomic rename. A process-wide reentrant lock
serializes operations within the backend process.

| File | Purpose |
|---|---|
| `sources.csv` | Feed registry and enabled state. |
| `articles.csv` | Deduplicated article metadata, RSS excerpt, body, and content kind. |
| `generations.csv` | One row per collection/analysis run, including progress and source outcomes. |
| `generation_articles.csv` | Many-to-many links from generations to article IDs. |
| `topics.csv` | One row per matched story, with serialized JSON analysis fields. |

The default data path is the repository's `data/` directory. Set
`NEWS_AGENT_DATA_DIR` to use another directory. Structured values inside CSV
cells (for example `source_results`, summary points, and comparisons) are
serialized as JSON and parsed when loaded.

This persistence layer is intentionally small and local. It is not a
multi-process database: the lock protects threads in one process, not multiple
backend processes writing the same directory concurrently.

## 6. HTTP API

The Next.js frontend proxies these paths to FastAPI:

| Method and path | Purpose |
|---|---|
| `GET /api/health` | Liveness check. |
| `GET /api/settings` | Ollama availability, configured model, and prompt version. |
| `GET /api/sources` | Feed registry and computed enabled state. |
| `POST /api/generate` | Start a generation; returns HTTP 202 and its ID. |
| `GET /api/generations` | List saved generations, newest first. |
| `GET /api/generations/{generation_id}` | Get progress, articles, and topic results for one generation. |
| `GET /api/topics/{topic_id}` | Get a story analysis and its source reports. |
| `GET /api/topics/{topic_id}/analysis` | Get source analyses, comparisons, and claims. |
| `GET /api/topics/{topic_id}/article` | Get detailed and bias-minimised article variants. |
| `GET /api/articles` | List all collected reports, newest first. |
| `GET /api/articles/search?q=...` | Search headline, summary, body, and publication name. `q` is 1–200 characters. |
| `GET /api/articles/{article_id}` | Get one source report and related topics. |

Unknown resources return HTTP 404. Topic analysis/article-specific endpoints
return HTTP 409 when that topic did not complete successfully.

## 7. Configuration and local operation

### Environment variables

| Variable | Default | Description |
|---|---|---|
| `OLLAMA_MODEL` | `qwen3.5:9b` | Installed local Ollama model tag. |
| `OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | Ollama endpoint; must resolve to loopback. |
| `NEWS_AGENT_PROMPT_VERSION` | `newsroom-v6` | Version recorded with generated output. |
| `NEWS_AGENT_DATA_DIR` | `<repo>/data` | Directory holding CSV storage. |
| `NEWS_AGENT_ALLOWED_DEV_ORIGINS` | Empty | Optional comma-separated Next.js dev origins; `start.sh` adds the active LAN and Tailscale IPv4 addresses. |

### Start and stop

From the project root:

```sh
./start.sh
./start.sh status
./start.sh restart
./start.sh stop
```

The script requires Node.js 20 or newer and verifies the frontend dependencies
and Python backend imports. It prefers `api/.venv/bin/python` when present.
The API listens on `127.0.0.1:8000`; Next.js listens on
`0.0.0.0:3000`. The script checks port ownership and only stops processes it
recognizes as belonging to this project. Logs and PID files are stored under
`.run/`.

For phone access, use the Mac's Wi-Fi or Tailscale IP with port 3000. The API
port should remain private. The Next.js development configuration allows
private-LAN and Tailscale IPv4 origins to support development resources; the
frontend does not add authentication. Use only on a trusted network and do
not expose the service to the public internet.

### Install dependencies and model

```sh
cd api
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt

cd ../frontend
npm install

ollama pull qwen3.5:9b
```

The default feeds can be reviewed or edited in `data/sources.csv`. Keep a
source disabled until its feed URL has been verified.

### Tests

```sh
cd api
python -m pytest

cd ../frontend
npm test
npm run typecheck
npm run build
```

Backend tests cover URL canonicalization, deduplication, feed failures,
matched-text hydration, feed caps, headline selection and validation, topic
repair, persistence, and API behavior.

## 8. Operational behavior and troubleshooting

### Model is offline or missing

`GET /api/settings` distinguishes an unavailable Ollama service from a model
that is not installed. Start Ollama on the Mac, confirm the local endpoint is
reachable, and install the configured model with `ollama pull <model-tag>`.
Changing `OLLAMA_MODEL` requires restarting the app.

### No top stories appear

The complete RSS collection can still exist when there are no eligible
cross-publication matches. The analysis stage only uses NDTV as the seed source
and requires at least one report from another publication about the same
specific event. Inspect generation source results and the full collection
before treating an empty story list as an API failure.

### A feed or publisher article fails

Feed errors are reported per source, while the remaining sources continue.
Publisher pages may block automated fetching, exceed the response-size limit,
or expose content that extraction cannot parse. In those cases the app keeps
the RSS excerpt and flags that limitation rather than discarding the collected
report.

### A story analysis is marked failed

The topic's error is stored in `topics.csv` and exposed in the topic API and
UI. The rest of the selected stories continue. Common causes include invalid
structured model output, missing/unknown citation IDs, incomplete source
reviews even after the focused repair, or a local Ollama request error. Check
`.run/api.log` for the detailed backend message.

### The app looks stale on a phone

The frontend polls generation progress while a run is active. Reload the page
if it stops updating. If running the development server over Tailscale, check
`.run/web.log` for a blocked-origin warning. `start.sh` passes the active
Tailscale IPv4 address to Next.js `allowedDevOrigins`; restart the app after
connecting Tailscale so the current address is included.

## 9. Current limitations

- Feed data reflects the feed's available recent entries; RSS feeds are not
  arbitrary search APIs.
- Matching is performed by a local language model over headlines and short
  descriptions, so it can still miss a true match or suggest an incorrect one.
- Matching begins with NDTV headlines only; stories without an NDTV seed are
  not analyzed.
- Other sources contribute at most 20 feed entries per generation, and at most
  30 NDTV entries are used as seeds. A maximum of ten matched stories are
  analyzed.
- Full article text is fetched only for selected stories. The generated
  analysis receives no more than 8,000 characters per article.
- Source-ID validation and quote checks are not independent fact-checking.
  Correctly formatted citations do not guarantee that the cited text supports
  every generated statement.
- “Bias-minimised” describes the requested editorial treatment, not a claim
  that bias has been eliminated.
- This is a manual local pilot, not a continuously scheduled news service.
