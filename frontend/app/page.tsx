"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import {
  fetchJson,
  formatDate,
  type Generation,
  type ModelSettings,
  type Source,
  type Topic,
} from "@/lib/api";

function StatusPill({ status }: { status: Generation["status"] }) {
  const label =
    status === "partial"
      ? "Partial"
      : status === "running"
        ? "In progress"
        : status;
  return (
    <span className={`status-pill status-${status}`} aria-label={`Status: ${label}`}>
      {label}
    </span>
  );
}

function TopicCard({ topic }: { topic: Topic }) {
  return (
    <Link
      href={`/topic/${topic.topic_id}`}
      className="group block border-b border-line py-6 first:pt-1"
    >
      <div className="mb-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] font-semibold uppercase tracking-[0.14em] text-muted">
        <span className="text-accent">News story</span>
        <span aria-hidden="true">·</span>
        <span>{topic.article_ids.length} source reports</span>
      </div>
      <h3 className="max-w-3xl font-serif text-[25px] leading-[1.2] tracking-[-0.025em] group-hover:text-accent sm:text-[30px]">
        {topic.title}
      </h3>
      {topic.status === "complete" ? (
        <ul className="mt-4 space-y-2">
          {topic.summary.slice(0, 3).map((point, index) => (
            <li
              key={`${topic.topic_id}-${index}`}
              className="flex gap-3 text-sm leading-6 text-muted"
            >
              <span className="text-accent" aria-hidden="true">•</span>
              <span>{point.text}</span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-3 text-sm text-accent">
          Local analysis failed: {topic.error}
        </p>
      )}
      <span className="mt-4 inline-flex items-center gap-2 text-xs font-semibold text-ink">
        Open story <span aria-hidden="true">→</span>
      </span>
    </Link>
  );
}

export default function HomePage() {
  const [sources, setSources] = useState<Source[]>([]);
  const [modelSettings, setModelSettings] = useState<ModelSettings | null>(null);
  const [generations, setGenerations] = useState<Generation[]>([]);
  const [current, setCurrent] = useState<Generation | null>(null);
  const [error, setError] = useState("");
  const [loadingDashboard, setLoadingDashboard] = useState(true);
  const [dashboardLoadFailed, setDashboardLoadFailed] = useState(false);
  const [starting, setStarting] = useState(false);

  const refresh = useCallback(async () => {
    const [sourceRows, history, settings] = await Promise.all([
      fetchJson<Source[]>("/api/sources"),
      fetchJson<Generation[]>("/api/generations"),
      fetchJson<ModelSettings>("/api/settings"),
    ]);
    setSources(sourceRows);
    setModelSettings(settings);
    setGenerations(history);
    if (history[0]) {
      const latest = await fetchJson<Generation>(
        `/api/generations/${history[0].generation_id}`,
      );
      setCurrent(latest);
    } else {
      setCurrent(null);
    }
  }, []);

  useEffect(() => {
    void refresh().catch((cause: unknown) => {
      setError(cause instanceof Error ? cause.message : "Could not load the news feed.");
      setDashboardLoadFailed(true);
    }).finally(() => setLoadingDashboard(false));
  }, [refresh]);

  useEffect(() => {
    if (current?.status !== "running") return;
    const timer = window.setInterval(() => {
      void fetchJson<Generation>(`/api/generations/${current.generation_id}`)
        .then((updated) => {
          setCurrent(updated);
          if (updated.status !== "running") {
            setGenerations((previous) => [
              updated,
              ...previous.filter(
                (item) => item.generation_id !== updated.generation_id,
              ),
            ]);
          }
        })
        .catch((cause: unknown) => {
          setError(cause instanceof Error ? cause.message : "Could not refresh progress.");
        });
    }, 1800);
    return () => window.clearInterval(timer);
  }, [current?.generation_id, current?.status]);

  useEffect(() => {
    if (current?.status !== "running") setStarting(false);
  }, [current?.status]);

  const enabledSources = sources.filter((source) => source.enabled);

  async function generateNews() {
    setError("");
    setStarting(true);
    try {
      const result = await fetchJson<{ generation_id: string; status: "running" }>(
        "/api/generate",
        { method: "POST" },
      );
      const generation = await fetchJson<Generation>(
        `/api/generations/${result.generation_id}`,
      );
      setCurrent(generation);
      setGenerations((previous) => [generation, ...previous]);
    } catch (cause) {
      setStarting(false);
      setError(cause instanceof Error ? cause.message : "Could not start collection.");
    }
  }

  async function retryDashboardLoad() {
    setError("");
    setDashboardLoadFailed(false);
    setLoadingDashboard(true);
    try {
      await refresh();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not load the news feed.");
      setDashboardLoadFailed(true);
    } finally {
      setLoadingDashboard(false);
    }
  }

  async function openGeneration(generationId: string) {
    setError("");
    try {
      const generation = await fetchJson<Generation>(
        `/api/generations/${generationId}`,
      );
      setCurrent(generation);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not open this collection.");
    }
  }

  const generationRulesOutdated = Boolean(
    current &&
      current.status !== "running" &&
      current.prompt_version &&
      modelSettings?.prompt_version &&
      current.prompt_version !== modelSettings.prompt_version,
  );
  const topics = generationRulesOutdated ? [] : current?.topics ?? [];
  const storiesAnalyzed = generationRulesOutdated
    ? "—"
    : current?.topics_analyzed ?? 0;
  const matchedArticleIds = new Set(
    (current?.topics ?? []).flatMap((topic) => topic.article_ids),
  );
  const matchedFullTextCount = (current?.articles ?? []).filter(
    (article) =>
      matchedArticleIds.has(article.article_id) &&
      article.content_kind === "full_text",
  ).length;

  return (
    <main className="mx-auto min-h-screen max-w-7xl px-5 pb-16 sm:px-8 lg:px-12">
      <header className="flex items-center justify-between border-b border-ink py-5">
        <Link href="/" className="font-serif text-xl font-bold tracking-[-0.04em]">
          The Briefing<span className="text-accent">.</span>
        </Link>
        <nav className="flex items-center gap-4">
          <Link href="/collection" className="text-xs font-semibold text-accent underline underline-offset-4">
            Full collection
          </Link>
          <div className="hidden text-right text-[10px] font-semibold uppercase tracking-[0.16em] text-muted sm:block">
            <span className="block">A source-first pilot</span>
            <span className="mt-1 block">Local collection · V1</span>
          </div>
        </nav>
      </header>

      <section className="grid gap-8 border-b border-line py-10 md:grid-cols-[1fr_auto] md:items-end md:py-14">
        <div>
          <p className="mb-4 text-[11px] font-bold uppercase tracking-[0.18em] text-accent">
            Your daily reading desk
          </p>
          <h1 className="max-w-3xl font-serif text-[43px] leading-[1.04] tracking-[-0.045em] sm:text-[58px]">
            The news, gathered.
            <br />
            <span className="text-muted">Without the noise.</span>
          </h1>
          <p className="mt-5 max-w-xl text-sm leading-6 text-muted sm:text-base">
            Read what each publication has reported, with the original source kept
            close. Compare reporting and read a cited, bias-minimised synthesis
            generated by your local model.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void generateNews()}
          disabled={loadingDashboard || starting || current?.status === "running" || enabledSources.length === 0}
          className="inline-flex h-12 items-center justify-center gap-3 bg-ink px-5 text-sm font-semibold text-white transition hover:bg-accent disabled:cursor-not-allowed disabled:opacity-50"
        >
          {starting || current?.status === "running" ? (
            <>
              <span className="loading-dot" aria-hidden="true" />
              Gathering reports
            </>
          ) : (
            <>
              Generate news <span aria-hidden="true">→</span>
            </>
          )}
        </button>
      </section>

      {modelSettings && (
        <section
          className="flex flex-col gap-2 border-b border-line py-4 text-xs sm:flex-row sm:items-center sm:justify-between"
          aria-live="polite"
        >
          <p>
            <span className="font-semibold">Local model</span>
            <span className="mx-2 text-line" aria-hidden="true">|</span>
            <span>{modelSettings.model}</span>
          </p>
          <p className={modelSettings.ollama_status === "ready" ? "text-emerald-800" : "text-accent"}>
            {modelSettings.ollama_status === "ready"
              ? "Ready on this Mac"
              : modelSettings.error}
          </p>
        </section>
      )}

      {generationRulesOutdated && (
        <div className="mt-6 border-l-2 border-accent bg-white/70 px-4 py-3 text-sm leading-6 text-ink">
          This saved generation used older selection rules. New runs only analyze stories reported by at least two publications; single-source reports remain in the full collection.
        </div>
      )}

      <section
        className="grid grid-cols-2 border-b border-line sm:grid-cols-4"
        aria-label="Collection overview"
      >
        <div className="border-r border-line py-5 pr-4 sm:py-6">
          <p className="text-[10px] font-bold uppercase tracking-[0.16em] text-muted">Sources ready</p>
          <p className="mt-2 font-serif text-3xl">
            {loadingDashboard ? "Loading" : <>{enabledSources.length}<span className="text-muted"> / {sources.length}</span></>}
          </p>
        </div>
        <div className="border-line py-5 pl-4 sm:border-r sm:px-6 sm:py-6">
          <p className="text-[10px] font-bold uppercase tracking-[0.16em] text-muted">RSS items screened</p>
          <p className="mt-2 font-serif text-3xl">{current?.articles_collected ?? 0}</p>
          <p className="mt-1 text-[11px] text-muted">
            Full text available for {matchedFullTextCount} matched reports
          </p>
        </div>
        <div className="border-r border-t border-line py-5 pr-4 sm:border-t-0 sm:px-6 sm:py-6">
          <p className="text-[10px] font-bold uppercase tracking-[0.16em] text-muted">Multi-source stories analyzed</p>
          <p className="mt-2 font-serif text-3xl">{storiesAnalyzed}<span className="text-muted"> / 10</span></p>
        </div>
        <div className="border-t border-line py-5 pl-4 sm:border-t-0 sm:pl-6 sm:py-6">
          <p className="text-[10px] font-bold uppercase tracking-[0.16em] text-muted">Last generation</p>
          <p className="mt-2 text-sm">{current ? formatDate(current.started_at) : "Not yet run"}</p>
          <div className="mt-2">{current ? <StatusPill status={current.status} /> : <span className="text-sm text-muted">Waiting</span>}</div>
        </div>
      </section>

      {error && (
        <div role="alert" className="mt-6 border-l-2 border-accent bg-white/70 px-4 py-3 text-sm text-ink">
          {error}
          {dashboardLoadFailed && (
            <button type="button" onClick={() => void retryDashboardLoad()} className="ml-3 font-semibold underline underline-offset-4">
              Retry
            </button>
          )}
        </div>
      )}

      {current && current.status !== "running" && current.status !== "complete" && (
        <div role="alert" className="mt-6 border-l-2 border-accent bg-white/70 px-4 py-3 text-sm leading-6 text-ink">
          {current.message}
        </div>
      )}

      {current?.status === "running" && (
        <section className="mt-6 border border-line bg-white/60 p-4 sm:p-5" aria-live="polite">
          <div className="flex items-center justify-between gap-4 text-sm">
            <span>{current.message}</span>
            <span className="tabular-nums text-muted">{current.progress}%</span>
          </div>
          <div className="mt-3 h-1 w-full bg-line">
            <div className="h-full bg-accent transition-all" style={{ width: `${current.progress}%` }} />
          </div>
          <p className="mt-2 text-xs text-muted">
            {current.sources_scanned} of {current.total_sources} feeds checked
          </p>
        </section>
      )}

      {current && current.source_results.some((source) => source.status === "error") && (
        <details className="mt-4 border border-line bg-white/50 px-4 py-3">
          <summary className="cursor-pointer text-sm font-semibold">
            {current.source_results.filter((source) => source.status === "error").length} feed
            {current.source_results.filter((source) => source.status === "error").length === 1 ? "" : "s"}
            could not be collected
          </summary>
          <ul className="mt-3 space-y-2 text-sm leading-6 text-muted">
            {current.source_results
              .filter((source) => source.status === "error")
              .map((source) => (
                <li key={source.source_id}>
                  <span className="font-semibold text-ink">{source.name}:</span> {source.error}
                </li>
              ))}
          </ul>
        </details>
      )}

      <div className="mt-10 grid gap-12 lg:grid-cols-[minmax(0,1fr)_280px]">
        <section>
          {topics.length > 0 && (
            <section className="mb-12">
              <div className="mb-6 border-b border-ink pb-4">
                <p className="text-[10px] font-bold uppercase tracking-[0.17em] text-accent">
                  NDTV headlines · matched across sources
                </p>
                <h2 className="mt-2 font-serif text-3xl tracking-[-0.035em]">Top news headlines</h2>
              </div>
              <div>
                {topics.map((topic) => (
                  <TopicCard key={topic.topic_id} topic={topic} />
                ))}
              </div>
            </section>
          )}

          {!loadingDashboard && topics.length === 0 && (
            <section className="mb-12 border-b border-line pb-8">
              <p className="text-[10px] font-bold uppercase tracking-[0.17em] text-accent">
                Top news headlines
              </p>
              <h2 className="mt-2 font-serif text-2xl">
                {generationRulesOutdated ? "New coverage rules are ready" : "No multi-source stories yet"}
              </h2>
              <p className="mt-2 max-w-xl text-sm leading-6 text-muted">
                {generationRulesOutdated
                  ? "Start a new collection to see source headlines covered by at least two publications."
                  : "Start a collection to find recent headlines that more than one publication reports."}
              </p>
            </section>
          )}

          <section className="border border-line bg-white/60 p-5 sm:p-7">
            <p className="text-[10px] font-bold uppercase tracking-[0.17em] text-accent">
              Source material
            </p>
            <h2 className="mt-2 font-serif text-2xl">Every collected report</h2>
            <p className="mt-2 text-sm leading-6 text-muted">
              Browse and search RSS reports from all publications. Full article text is fetched only for stories matched across sources.
            </p>
            <Link
              href="/collection"
              className="mt-5 inline-flex items-center gap-2 text-sm font-semibold text-ink underline underline-offset-4 hover:text-accent"
            >
              Open the full collection
              {current && <span className="text-muted">({current.articles_collected} RSS items in this run)</span>}
              <span aria-hidden="true">→</span>
            </Link>
          </section>
        </section>

        <aside className="space-y-9">
          <section>
            <div className="border-b border-ink pb-3">
              <p className="text-[10px] font-bold uppercase tracking-[0.17em] text-accent">Feed registry</p>
              <h2 className="mt-2 font-serif text-2xl">Publication desk</h2>
            </div>
            <ul className="divide-y divide-line">
              {loadingDashboard ? (
                <li className="py-3 text-sm text-muted">Loading publication feeds…</li>
              ) : sources.map((source) => (
                <li key={source.source_id} className="flex items-start justify-between gap-3 py-3">
                  <span className="text-sm">{source.name}</span>
                  <span className={`source-state ${source.enabled ? "source-active" : "source-paused"}`}>
                    {source.enabled ? "Ready" : "Unverified"}
                  </span>
                </li>
              ))}
            </ul>
            <p className="mt-3 text-xs leading-5 text-muted">
              Unverified feeds stay disabled. You can update feed URLs in{" "}
              <code className="font-mono text-[11px]">data/sources.csv</code>.
            </p>
          </section>

          {generations.length > 0 && (
            <section>
              <div className="border-b border-ink pb-3">
                <p className="text-[10px] font-bold uppercase tracking-[0.17em] text-accent">Archive</p>
                <h2 className="mt-2 font-serif text-2xl">Generation history</h2>
              </div>
              <ul className="divide-y divide-line">
                {generations.slice(0, 5).map((generation) => (
                  <li key={generation.generation_id} className="flex items-center justify-between gap-3 py-3">
                    <button
                      type="button"
                      onClick={() => void openGeneration(generation.generation_id)}
                      className="text-left text-sm underline-offset-2 hover:underline"
                    >
                      {formatDate(generation.started_at)}
                    </button>
                    <span className="text-xs text-muted">
                      {generation.topics_analyzed} analyzed · {generation.articles_collected} RSS items
                    </span>
                  </li>
                ))}
              </ul>
              <p className="mt-3 text-xs leading-5 text-muted">
                Each collection remains saved as a separate snapshot.
              </p>
            </section>
          )}
        </aside>
      </div>

    </main>
  );
}
