"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

import {
  fetchJson,
  formatDate,
  type Article,
  type FactualClaim,
  type PublicationAnalysis,
  type StoryArticle,
  type Topic,
} from "@/lib/api";

type TopicTab = "summary" | "analysis" | "article";
type ArticleVariant = "bias-minimised" | "detailed";

function Citations({
  articleIds,
  articles,
}: {
  articleIds: string[];
  articles: Article[];
}) {
  const articleById = useMemo(
    () => new Map(articles.map((article) => [article.article_id, article])),
    [articles],
  );

  if (!articleIds.length) return null;

  return (
    <span className="mt-2 flex flex-wrap gap-x-3 gap-y-1">
      {articleIds.map((articleId) => {
        const article = articleById.get(articleId);
        return article ? (
          <a
            key={articleId}
            href={article.canonical_url}
            target="_blank"
            rel="noopener noreferrer"
            className="text-xs font-semibold text-accent underline underline-offset-2"
          >
            {article.source_name} ↗
          </a>
        ) : (
          <span key={articleId} className="text-xs text-red-700">
            Citation unavailable
          </span>
        );
      })}
    </span>
  );
}

function CitedClaim({
  claim,
  articles,
}: {
  claim: FactualClaim;
  articles: Article[];
}) {
  return (
    <li className="border-b border-line py-4 last:border-b-0">
      <div className="flex flex-wrap items-center gap-2">
        <span className={`claim-state claim-${claim.status}`}>{claim.status}</span>
        <p className="font-medium leading-6">{claim.statement}</p>
      </div>
      {claim.explanation && (
        <p className="mt-2 text-sm leading-6 text-muted">{claim.explanation}</p>
      )}
      <Citations articleIds={claim.article_ids} articles={articles} />
    </li>
  );
}

function StoryArticleView({
  story,
  articles,
}: {
  story: StoryArticle;
  articles: Article[];
}) {
  const sections = [
    ["What happened", story.what_happened],
    ["Background and context", story.background_and_context],
    ["Different perspectives", story.different_perspectives],
    ["Implications", story.implications],
    ["What happens next?", story.what_happens_next],
  ] as const;

  return (
    <article className="max-w-3xl">
      <h2 className="font-serif text-3xl leading-tight tracking-[-0.035em]">
        {story.headline}
      </h2>
      <section className="mt-6 border-l-2 border-accent pl-5">
        <p className="font-serif text-lg leading-8">{story.introduction.text}</p>
        <Citations articleIds={story.introduction.article_ids} articles={articles} />
      </section>
      {sections.map(([heading, section]) => (
        <section key={heading} className="mt-8">
          <h3 className="font-serif text-xl">{heading}</h3>
          <p className="mt-3 whitespace-pre-line text-[15px] leading-7">
            {section.text}
          </p>
          <Citations articleIds={section.article_ids} articles={articles} />
        </section>
      ))}
      <section className="mt-10 border-t border-line pt-5">
        <h3 className="font-serif text-xl">Sources</h3>
        <Citations articleIds={story.sources_article_ids} articles={articles} />
      </section>
    </article>
  );
}

function SourceAnalysisCard({
  analysis,
  article,
}: {
  analysis: PublicationAnalysis;
  article?: Article;
}) {
  return (
    <article className="border-b border-line py-6 last:border-b-0">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h3 className="font-serif text-xl">
          {article?.source_name ?? "Publication"}
        </h3>
        <span className={`confidence confidence-${analysis.confidence}`}>
          {analysis.confidence} confidence
        </span>
      </div>
      {article && (
        <>
          <p className="mt-1 text-sm text-muted">{article.headline}</p>
          <p className="mt-1 text-xs text-muted">
            {article.content_kind === "feed_excerpt"
              ? "Assessment uses RSS excerpt only"
              : "Assessment uses extracted article text"}
            {" · "}
            {formatDate(article.published_at)}
          </p>
        </>
      )}
      <dl className="mt-5 grid gap-4 sm:grid-cols-2">
        {[
          ["Headline framing", analysis.headline_framing],
          ["Source selection", analysis.source_selection],
          ["Perspectives represented", analysis.perspectives_represented],
          ["Context in supplied text", analysis.context_included_or_not_visible],
          ["Fact and opinion", analysis.fact_and_opinion],
          ["Attribution of disputed claims", analysis.attribution_of_disputed_claims],
        ].map(([label, value]) => (
          <div key={label}>
            <dt className="text-[10px] font-bold uppercase tracking-[0.14em] text-muted">
              {label}
            </dt>
            <dd className="mt-1 text-sm leading-6">{value || "Not assessed"}</dd>
          </div>
        ))}
      </dl>
      {analysis.loaded_language_examples.length > 0 && (
        <div className="mt-5">
          <h4 className="text-[10px] font-bold uppercase tracking-[0.14em] text-muted">
            Examples from the supplied text
          </h4>
          <ul className="mt-2 space-y-3">
            {analysis.loaded_language_examples.map((example, index) => (
              <li key={`${example.exact_quote}-${index}`} className="text-sm leading-6">
                <blockquote className="border-l border-accent pl-3 font-serif italic">
                  “{example.exact_quote}”
                </blockquote>
                <p className="mt-1 pl-3 text-muted">{example.explanation}</p>
              </li>
            ))}
          </ul>
        </div>
      )}
      <p className="mt-4 text-xs leading-5 text-muted">
        Limitations: {analysis.limitations || "The assessment is based only on the supplied article text."}
      </p>
    </article>
  );
}

export default function TopicPage() {
  const params = useParams<{ id: string }>();
  const [topic, setTopic] = useState<Topic | null>(null);
  const [tab, setTab] = useState<TopicTab>("summary");
  const [articleVariant, setArticleVariant] =
    useState<ArticleVariant>("bias-minimised");
  const [error, setError] = useState("");

  useEffect(() => {
    if (!params.id) return;
    void fetchJson<Topic>(`/api/topics/${encodeURIComponent(params.id)}`)
      .then(setTopic)
      .catch((cause: unknown) => {
        setError(cause instanceof Error ? cause.message : "Could not load this story.");
      });
  }, [params.id]);

  const articleById = useMemo(
    () => new Map((topic?.articles ?? []).map((article) => [article.article_id, article])),
    [topic?.articles],
  );

  if (error) {
    return (
      <main className="mx-auto min-h-screen max-w-4xl px-5 pb-16 sm:px-8">
        <header className="border-b border-ink py-5">
          <Link href="/" className="font-serif text-xl font-bold tracking-[-0.04em]">
            The Briefing<span className="text-accent">.</span>
          </Link>
        </header>
        <p role="alert" className="mt-10 border-l-2 border-accent px-4 py-3 text-sm">
          {error}
        </p>
      </main>
    );
  }

  if (!topic) {
    return (
      <main className="mx-auto min-h-screen max-w-4xl px-5 pb-16 sm:px-8">
        <p className="mt-12 text-sm text-muted" aria-live="polite">
          Loading story…
        </p>
      </main>
    );
  }

  const articles = topic.articles ?? [];
  const detailedArticle = topic.detailed_article;
  const biasMinimisedArticle = topic.bias_minimised_article;
  const activeArticle =
    articleVariant === "bias-minimised"
      ? biasMinimisedArticle
      : detailedArticle;

  return (
    <main className="mx-auto min-h-screen max-w-5xl px-5 pb-16 sm:px-8">
      <header className="flex items-center justify-between border-b border-ink py-5">
        <Link href="/" className="font-serif text-xl font-bold tracking-[-0.04em]">
          The Briefing<span className="text-accent">.</span>
        </Link>
        <Link href="/" className="text-xs font-semibold text-muted hover:text-ink">
          ← All stories
        </Link>
      </header>

      <section className="border-b border-line py-9 sm:py-12">
        <p className="text-[10px] font-bold uppercase tracking-[0.17em] text-accent">
          {articles.length} source reports · News category: {topic.category}
        </p>
        <h1 className="mt-3 max-w-4xl font-serif text-[38px] leading-[1.08] tracking-[-0.045em] sm:text-[52px]">
          {topic.title}
        </h1>
        <p className="mt-4 text-xs text-muted">
          Local analysis by {topic.model} · Prompt {topic.prompt_version}
        </p>
      </section>

      {topic.status === "failed" ? (
        <div role="alert" className="mt-8 border-l-2 border-accent bg-white/70 px-4 py-3 text-sm leading-6">
          Analysis for this story failed: {topic.error}
        </div>
      ) : (
        <>
          <div className="mt-7 flex flex-wrap gap-2 border-b border-line" role="tablist" aria-label="Story views">
            {([
              ["summary", "Summary"],
              ["analysis", "Source Analysis"],
              ["article", "Bias-Minimised Article"],
            ] as const).map(([value, label]) => (
              <button
                key={value}
                type="button"
                role="tab"
                id={`tab-${value}`}
                aria-selected={tab === value}
                aria-controls={`panel-${value}`}
                onClick={() => setTab(value)}
                className={`border-b-2 px-3 py-3 text-xs font-semibold transition ${
                  tab === value
                    ? "border-accent text-ink"
                    : "border-transparent text-muted hover:text-ink"
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          <section
            id={`panel-${tab}`}
            role="tabpanel"
            aria-labelledby={`tab-${tab}`}
            className="py-8"
          >
            {tab === "summary" && (
              <div className="max-w-3xl">
                <p className="mb-5 text-[10px] font-bold uppercase tracking-[0.16em] text-muted">
                  Key points
                </p>
                <ol className="divide-y divide-line">
                  {topic.summary.map((point, index) => (
                    <li key={`${point.text}-${index}`} className="flex gap-4 py-5 first:pt-0">
                      <span className="font-serif text-xl text-accent">
                        {String(index + 1).padStart(2, "0")}
                      </span>
                      <div>
                        <p className="leading-7">{point.text}</p>
                        <Citations articleIds={point.article_ids} articles={articles} />
                      </div>
                    </li>
                  ))}
                </ol>
                <section className="mt-10 border-t border-line pt-6">
                  <h2 className="font-serif text-2xl">Claims and uncertainty</h2>
                  <ul className="mt-2 divide-y divide-line">
                    {topic.claims.map((claim, index) => (
                      <CitedClaim
                        key={`${claim.statement}-${index}`}
                        claim={claim}
                        articles={articles}
                      />
                    ))}
                  </ul>
                </section>
                <section className="mt-10 border-t border-line pt-6">
                  <h2 className="font-serif text-2xl">Reporting agrees and differs</h2>
                  {[
                    { label: "Agreements", claims: topic.comparison.agreements },
                    { label: "Disagreements", claims: topic.comparison.disagreements },
                    { label: "Unverified", claims: topic.comparison.unverified },
                  ].map(({ label, claims }) => (
                    <div key={label} className="mt-5">
                      <h3 className="text-[10px] font-bold uppercase tracking-[0.14em] text-muted">
                        {label}
                      </h3>
                      {claims.length ? (
                        <ul className="mt-1 divide-y divide-line">
                          {claims.map((claim, index) => (
                            <CitedClaim
                              key={`${claim.statement}-${index}`}
                              claim={claim}
                              articles={articles}
                            />
                          ))}
                        </ul>
                      ) : (
                        <p className="mt-2 text-sm text-muted">No items identified.</p>
                      )}
                    </div>
                  ))}
                </section>
              </div>
            )}

            {tab === "analysis" && (
              <div>
                <p className="max-w-3xl text-sm leading-6 text-muted">
                  This is an analysis of the supplied article text, not a verdict
                  about a publication’s overall political position. Context not
                  present in this material is not assumed to have been intentionally omitted.
                </p>
                <div className="mt-4 divide-y divide-line">
                  {topic.source_analyses.map((analysis) => (
                    <SourceAnalysisCard
                      key={analysis.article_id}
                      analysis={analysis}
                      article={articleById.get(analysis.article_id)}
                    />
                  ))}
                </div>
                <section className="mt-10 border-t border-line pt-6">
                  <h2 className="font-serif text-2xl">Source-by-source comparison</h2>
                  <div className="mt-4 grid gap-4 md:grid-cols-2">
                    {topic.comparison.per_source.map((source) => {
                      const article = articleById.get(source.article_id);
                      return (
                        <article key={source.article_id} className="border border-line bg-white/40 p-4">
                          <h3 className="font-semibold">{article?.source_name ?? "Publication"}</h3>
                          <p className="mt-1 text-xs leading-5 text-muted">{article?.headline}</p>
                          <dl className="mt-4 space-y-3 text-sm leading-6">
                            <div>
                              <dt className="font-semibold">Reported</dt>
                              <dd>{source.what_was_reported}</dd>
                            </div>
                            <div>
                              <dt className="font-semibold">Emphasis</dt>
                              <dd>{source.details_emphasized}</dd>
                            </div>
                            <div>
                              <dt className="font-semibold">Perspectives</dt>
                              <dd>{source.perspectives_represented}</dd>
                            </div>
                            <div>
                              <dt className="font-semibold">Context not visible in supplied text</dt>
                              <dd>{source.context_not_visible_in_supplied_text}</dd>
                            </div>
                          </dl>
                        </article>
                      );
                    })}
                  </div>
                </section>
              </div>
            )}

            {tab === "article" && (
              <div>
                <div className="mb-8 flex flex-wrap items-center justify-between gap-4">
                  <p className="max-w-2xl text-sm leading-6 text-muted">
                    Bias-minimised reporting preserves attributed claims,
                    competing perspectives, and uncertainty. It does not claim
                    to eliminate bias.
                  </p>
                  <div className="flex border border-line p-1" aria-label="Article version">
                    {([
                      ["bias-minimised", "Bias-minimised"],
                      ["detailed", "Detailed article"],
                    ] as const).map(([value, label]) => (
                      <button
                        key={value}
                        type="button"
                        aria-pressed={articleVariant === value}
                        onClick={() => setArticleVariant(value)}
                        className={`px-3 py-2 text-xs font-semibold ${
                          articleVariant === value
                            ? "bg-ink text-white"
                            : "text-muted hover:text-ink"
                        }`}
                      >
                        {label}
                      </button>
                    ))}
                  </div>
                </div>
                <StoryArticleView story={activeArticle} articles={articles} />
              </div>
            )}
          </section>
        </>
      )}
    </main>
  );
}
