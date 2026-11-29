# The Briefing — News Intelligence Pilot

A local-first, manual RSS collection and news analysis pilot with a
mobile-friendly reader. Ollama runs the selected language model on this Mac;
article text is not sent to a hosted model.

## What works in this pilot

- Manually collect RSS items from sources with verified, enabled feeds.
- Extract article text when a publisher makes it available; otherwise preserve
  and clearly label the RSS excerpt.
- Deduplicate collected items by canonical URL and content hash per publication.
- Save sources, articles, collection history, and article-to-collection links as
  CSV files under `data/`.
- Track per-feed errors and collection progress without failing the entire run.
- Use up to 30 recent NDTV headlines as seed stories, then match them against up
  to 12 recent RSS headlines and descriptions from each other enabled publication.
  RSS feeds generally do not support arbitrary headline searches, so their
  recent feed entries must be screened to find possible matches. Unmatched or
  ambiguous seeds are skipped so later headlines can still be considered.
  Fetch full article text only for NDTV seeds with a clear cross-publication
  match and their matching reports. Analyze only exact same-event matches;
  unmatched or ambiguous items remain in the full collection as RSS excerpts.
  Categories such as technology or politics are metadata, never analysis groups.
- Generate 3–4 cited summary points, source framing analysis, claim comparisons,
  a detailed article, and a separate bias-minimised article for each selected
  story.
- Browse a concise top-stories dashboard, then open a separate searchable page
  for every collected report, story analysis, and original source text.

The pilot does not scrape paywalls, infer a publication's political leaning,
or claim that bias is removed. It screens headlines and RSS descriptions for
matching, then supplies up to 8,000 characters per matched article to story analysis.
Model citations are checked against the articles in the generation, and
unverifiable framing quotations are discarded; this does not guarantee that
every generated claim is true. Collection history remains append-only; each run
is a separate snapshot.

## Verified feeds

The BBC, Guardian, Times of India, Al Jazeera, The Hindu, Indian Express, NDTV,
and Economic Times feed URLs responded successfully during setup. Reuters and
Associated Press remain in the source registry but disabled: candidate URLs
could not be verified (Reuters returned 404 and AP returned 403). Do not enable
them until a working official feed URL is confirmed.

Edit `data/sources.csv` to configure the source registry. Keep `enabled` set to
`false` until the feed URL is verified. The CSV is created on first backend
start.

## Local model

Install the pilot model once and make sure Ollama is running:

```sh
ollama pull qwen3:8b
ollama list
```

The backend defaults to `OLLAMA_MODEL=qwen3:8b` and
`OLLAMA_BASE_URL=http://127.0.0.1:11434`. The base URL must remain on this Mac.
Set `OLLAMA_MODEL` to another locally installed Ollama tag if you change models.
For a stronger local-model trial on a Mac with sufficient memory, install
`qwen3.5:9b` with `ollama pull qwen3.5:9b`, then start the app with
`OLLAMA_MODEL=qwen3.5:9b ./start.sh`. Compare its citation and source-coverage
results with `qwen3:8b` before making it the default; a larger model cannot
replace evidence checks or guarantee factual accuracy.

You can edit the system and analysis prompts in `api/prompts/`; set
`NEWS_AGENT_PROMPT_VERSION` when you revise them so generation history records
the prompt version used.

## Run locally

Requires Python 3.11+, Node.js 20+, and a locally installed Ollama model.

For architecture, API contracts, collection and analysis workflow, persistence,
validation, configuration, and troubleshooting, see the
[technical implementation guide](./docs/technical-implementation.md).

If Node.js is not installed on macOS, install it with `brew install node`
(or use the installer at https://nodejs.org/en/download), then run
`cd frontend && npm install`.

For one-command start/restart, run `./start.sh` from the project root. It
restarts this project's servers if they already occupy ports 8000/3000, but
will refuse to stop unrelated processes. Use `./start.sh status` or
`./start.sh stop` as needed. Logs and PID files are stored under `.run/`.

To start the services manually instead:

1. Start the API:

   ```sh
   cd api
   python3 -m venv .venv
   . .venv/bin/activate
   python -m pip install -r requirements.txt
   uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```

2. In another terminal, start the web app:

   ```sh
   cd frontend
   npm install
   npm run dev
   ```

3. Open `http://localhost:3000`. To open it from a phone on the same Wi-Fi,
   use the Mac's local network address with port `3000`; over Tailscale, use
   the Mac's Tailscale IP with port `3000`. The Next.js server proxies API
   requests to the API bound on loopback; do not expose port `8000` to the
   network.

The web server is reachable on the local network without authentication. Use
only on a trusted private network and do not forward its port to the internet.

## Data and checks

CSV files are written to the project `data/` directory by default. Set
`NEWS_AGENT_DATA_DIR` to use another directory. To run backend checks:

```sh
cd api
python -m pytest
```

Frontend checks:

```sh
cd frontend
npm test
npm run typecheck
npm run build
```
