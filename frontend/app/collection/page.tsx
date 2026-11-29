"use client";

import Link from "next/link";
import type { FormEvent } from "react";
import { useCallback, useEffect, useState } from "react";

import { fetchJson, formatDate, type Article } from "@/lib/api";

function ArticleCard({ article }: { article: Article }) {
  return (
    <Link
      href={`/story/${article.article_id}`}
      className="group block border-b border-line py-6 first:pt-1"
    >
      <div className="mb-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] font-semibold uppercase tracking-[0.14em] text-muted">
        <span className="text-accent">{article.source_name}</span>
        <span aria-hidden="true">·</span>
        <time dateTime={article.published_at || undefined}>
          {formatDate(article.published_at)}
        </time>
      </div>
      <h2 className="max-w-3xl font-serif text-[25px] leading-[1.2] tracking-[-0.025em] group-hover:text-accent sm:text-[30px]">
        {article.headline}
      </h2>
      {article.summary && (
        <p className="mt-3 max-w-2xl text-sm leading-6 text-muted">
          {article.summary}
        </p>
      )}
      <span className="mt-4 inline-flex items-center gap-2 text-xs font-semibold text-ink">
        Read source text <span aria-hidden="true">↗</span>
      </span>
    </Link>
  );
}

export default function CollectionPage() {
  const [articles, setArticles] = useState<Article[]>([]);
  const [searchResults, setSearchResults] = useState<Article[] | null>(null);
  const [query, setQuery] = useState("");
  const [loading, setLoading] = useState(true);
  const [loadFailed, setLoadFailed] = useState(false);
  const [error, setError] = useState("");

  const loadArticles = useCallback(async () => {
    const collected = await fetchJson<Article[]>("/api/articles");
    setArticles(collected);
  }, []);

  useEffect(() => {
    void loadArticles()
      .catch((cause: unknown) => {
        setError(cause instanceof Error ? cause.message : "Could not load collected reports.");
        setLoadFailed(true);
      })
      .finally(() => setLoading(false));
  }, [loadArticles]);

  async function retryLoad() {
    setError("");
    setLoadFailed(false);
    setLoading(true);
    try {
      await loadArticles();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not load collected reports.");
      setLoadFailed(true);
    } finally {
      setLoading(false);
    }
  }

  async function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const term = query.trim();
    if (!term) {
      setSearchResults(null);
      return;
    }
    setError("");
    try {
      const results = await fetchJson<Article[]>(
        `/api/articles/search?q=${encodeURIComponent(term)}`,
      );
      setSearchResults(results);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Search failed.");
    }
  }

  const visibleArticles = searchResults ?? articles;

  return (
    <main className="mx-auto min-h-screen max-w-7xl px-5 pb-16 sm:px-8 lg:px-12">
      <header className="flex items-center justify-between border-b border-ink py-5">
        <Link href="/" className="font-serif text-xl font-bold tracking-[-0.04em]">
          The Briefing<span className="text-accent">.</span>
        </Link>
        <Link href="/" className="text-xs font-semibold text-accent underline underline-offset-4">
          Back to top stories
        </Link>
      </header>

      <section className="border-b border-line py-10 sm:py-14">
        <p className="mb-4 text-[11px] font-bold uppercase tracking-[0.18em] text-accent">
          Source material
        </p>
        <div className="flex flex-col gap-6 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <h1 className="font-serif text-[43px] leading-[1.04] tracking-[-0.045em] sm:text-[58px]">
              The full collection
            </h1>
            <p className="mt-4 max-w-xl text-sm leading-6 text-muted">
              RSS reports from all publications, newest first. Full article text is fetched only
              for reports matched to an NDTV headline; other items remain available as feed excerpts.
            </p>
          </div>
          <p className="text-sm text-muted" aria-live="polite">
            {loading ? "Loading reports…" : `${visibleArticles.length} reports`}
          </p>
        </div>
      </section>

      <form
        onSubmit={(event) => void search(event)}
        className="mt-6 flex w-full max-w-xl border-b border-line focus-within:border-ink"
      >
        <label className="sr-only" htmlFor="collection-search">
          Search collected reports
        </label>
        <input
          id="collection-search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Search the complete collection"
          className="min-w-0 flex-1 bg-transparent py-3 text-sm outline-none placeholder:text-muted"
        />
        <button type="submit" className="px-3 text-xs font-semibold text-ink">
          Search
        </button>
        {searchResults !== null && (
          <button
            type="button"
            onClick={() => {
              setSearchResults(null);
              setQuery("");
            }}
            className="px-2 text-xs text-muted"
            aria-label="Clear search"
          >
            Clear
          </button>
        )}
      </form>

      {error && (
        <div role="alert" className="mt-6 border-l-2 border-accent bg-white/70 px-4 py-3 text-sm text-ink">
          {error}
          {loadFailed && (
            <button type="button" onClick={() => void retryLoad()} className="ml-3 font-semibold underline underline-offset-4">
              Retry
            </button>
          )}
        </div>
      )}

      {loading ? (
        <p className="py-12 text-sm text-muted">Loading collected reports…</p>
      ) : visibleArticles.length > 0 ? (
        <div className="mt-6">
          {searchResults !== null && (
            <p className="mb-2 text-xs text-muted">Matching reports</p>
          )}
          {visibleArticles.map((article) => (
            <ArticleCard key={article.article_id} article={article} />
          ))}
        </div>
      ) : (
        <div className="mt-8 border border-dashed border-line px-5 py-10 text-center sm:px-10">
          <p className="font-serif text-2xl">
            {searchResults !== null ? "No matching reports." : "No reports collected yet."}
          </p>
          <p className="mx-auto mt-3 max-w-md text-sm leading-6 text-muted">
            {searchResults !== null
              ? "Try another search term or clear your search."
              : "Start a collection from the top stories page to gather available reports."}
          </p>
          {searchResults === null && (
            <Link href="/" className="mt-5 inline-block text-sm font-semibold text-accent underline underline-offset-4">
              Go to top stories
            </Link>
          )}
        </div>
      )}
    </main>
  );
}
