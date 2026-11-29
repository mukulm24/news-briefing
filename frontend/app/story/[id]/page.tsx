"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

import { fetchJson, formatDate, type Article } from "@/lib/api";

export default function StoryPage() {
  const params = useParams<{ id: string }>();
  const [article, setArticle] = useState<Article | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!params.id) return;
    void fetchJson<Article>(`/api/articles/${encodeURIComponent(params.id)}`)
      .then(setArticle)
      .catch((cause: unknown) => {
        setError(cause instanceof Error ? cause.message : "Could not load this article.");
      });
  }, [params.id]);

  return (
    <main className="mx-auto min-h-screen max-w-4xl px-5 pb-16 sm:px-8">
      <header className="flex items-center justify-between border-b border-ink py-5">
        <Link href="/" className="font-serif text-xl font-bold tracking-[-0.04em]">
          The Briefing<span className="text-accent">.</span>
        </Link>
        <Link href="/" className="text-xs font-semibold text-muted hover:text-ink">
          ← All reports
        </Link>
      </header>

      {error ? (
        <div role="alert" className="mt-12 border-l-2 border-accent bg-white/70 px-4 py-3 text-sm">
          {error}
        </div>
      ) : !article ? (
        <p className="mt-12 text-sm text-muted" aria-live="polite">Loading source report…</p>
      ) : (
        <article className="mx-auto max-w-3xl">
          <div className="mb-8 mt-12 border-b border-line pb-6">
            <p className="text-[11px] font-bold uppercase tracking-[0.17em] text-accent">
              {article.source_name}
            </p>
            <h1 className="mt-4 font-serif text-[38px] leading-[1.08] tracking-[-0.045em] sm:text-[56px]">
              {article.headline}
            </h1>
            <div className="mt-5 flex flex-wrap gap-x-4 gap-y-2 text-xs text-muted">
              <span>Published {formatDate(article.published_at)}</span>
              <span>Collected {formatDate(article.collected_at)}</span>
            </div>
          </div>

          <div className="mb-8 flex items-start gap-3 border border-line bg-white/55 p-4 text-sm leading-6">
            <span className="mt-0.5 text-accent" aria-hidden="true">i</span>
            <p>
              {article.content_kind === "full_text"
                ? "This is extracted text from the linked publication. Visit the original for the publisher’s complete article and presentation."
                : "Full text was not available. The excerpt below comes from the source’s RSS feed."}
            </p>
          </div>

          {article.summary && (
            <section className="mb-8 border-l-2 border-accent pl-5">
              <h2 className="text-[10px] font-bold uppercase tracking-[0.17em] text-muted">
                Feed description
              </h2>
              <p className="mt-3 text-base leading-7">{article.summary}</p>
            </section>
          )}

          <section>
            <h2 className="mb-4 font-serif text-2xl">Source text</h2>
            {article.body ? (
              <div className="whitespace-pre-line font-serif text-[17px] leading-[1.85] text-ink">
                {article.body}
              </div>
            ) : (
              <p className="text-sm leading-6 text-muted">
                The publisher did not provide extractable article text. The original source remains available below.
              </p>
            )}
          </section>

          <a
            href={article.canonical_url}
            target="_blank"
            rel="noreferrer"
            className="mt-10 inline-flex items-center gap-2 border-b border-accent pb-1 text-sm font-semibold text-accent hover:text-ink"
          >
            Open original at {article.source_name} <span aria-hidden="true">↗</span>
          </a>

          {article.related_topics && article.related_topics.length > 0 && (
            <section className="mt-12 border-t border-line pt-5">
              <h2 className="font-serif text-xl">Local story analysis</h2>
              <ul className="mt-3 space-y-3">
                {article.related_topics.map((topic) => (
                  <li key={`${topic.topic_id}-${topic.generation_id}`}>
                    <Link
                      href={`/topic/${topic.topic_id}`}
                      className="text-sm font-semibold text-accent underline underline-offset-4"
                    >
                      {topic.title} {topic.status === "failed" ? "(analysis failed)" : "→"}
                    </Link>
                    {topic.error && (
                      <p className="mt-1 text-xs leading-5 text-muted">{topic.error}</p>
                    )}
                  </li>
                ))}
              </ul>
            </section>
          )}
        </article>
      )}
    </main>
  );
}
