export type Source = {
  source_id: string;
  name: string;
  feed_url: string;
  enabled: boolean;
  verification_note: string;
};

export type Article = {
  article_id: string;
  canonical_url: string;
  source_id: string;
  source_name: string;
  headline: string;
  published_at: string;
  collected_at: string;
  summary: string;
  body: string;
  content_kind: "full_text" | "feed_excerpt";
  related_topics?: {
    topic_id: string;
    generation_id: string;
    title: string;
    status: "complete" | "failed";
    error: string;
  }[];
};

export type SourceResult = {
  source_id: string;
  name: string;
  status: "success" | "error";
  articles_collected: number;
  error: string;
};

export type SummaryPoint = {
  text: string;
  article_ids: string[];
};

export type ArticleSection = {
  text: string;
  article_ids: string[];
};

export type StoryArticle = {
  headline: string;
  introduction: ArticleSection;
  what_happened: ArticleSection;
  background_and_context: ArticleSection;
  different_perspectives: ArticleSection;
  implications: ArticleSection;
  what_happens_next: ArticleSection;
  sources_article_ids: string[];
};

export type FactualClaim = {
  statement: string;
  status: "corroborated" | "reported" | "disputed" | "unverified";
  article_ids: string[];
  explanation: string;
};

export type PublicationAnalysis = {
  article_id: string;
  headline_framing: string;
  loaded_language_examples: { exact_quote: string; explanation: string }[];
  source_selection: string;
  perspectives_represented: string;
  context_included_or_not_visible: string;
  fact_and_opinion: string;
  attribution_of_disputed_claims: string;
  confidence: "low" | "medium" | "high";
  limitations: string;
};

export type StoryComparison = {
  per_source: {
    article_id: string;
    what_was_reported: string;
    details_emphasized: string;
    perspectives_represented: string;
    context_not_visible_in_supplied_text: string;
  }[];
  agreements: FactualClaim[];
  disagreements: FactualClaim[];
  unverified: FactualClaim[];
};

export type Topic = {
  topic_id: string;
  generation_id: string;
  title: string;
  category: string;
  article_ids: string[];
  summary: SummaryPoint[];
  detailed_article: StoryArticle;
  bias_minimised_article: StoryArticle;
  claims: FactualClaim[];
  source_analyses: PublicationAnalysis[];
  comparison: StoryComparison;
  model: string;
  prompt_version: string;
  status: "complete" | "failed";
  error: string;
  created_at: string;
  articles?: Article[];
};

export type Generation = {
  generation_id: string;
  started_at: string;
  completed_at: string;
  status: "running" | "complete" | "partial" | "failed";
  progress: number;
  message: string;
  sources_scanned: number;
  total_sources: number;
  articles_collected: number;
  topics_identified: number;
  topics_analyzed: number;
  model_used: string;
  prompt_version: string;
  source_results: SourceResult[];
  articles?: Article[];
  topics?: Topic[];
};

export type ModelSettings = {
  ollama_status: "ready" | "model_missing" | "offline";
  model: string;
  prompt_version: string;
  error: string;
};

export async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: {
      Accept: "application/json",
      ...init?.headers,
    },
  });
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const payload = (await response.json()) as { detail?: string };
      if (payload.detail) message = payload.detail;
    } catch {
      // Retain the HTTP status when the server does not return JSON.
    }
    throw new Error(message);
  }
  return (await response.json()) as T;
}

export function formatDate(value: string): string {
  if (!value) return "Date not provided";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Date not provided";
  return new Intl.DateTimeFormat("en", {
    dateStyle: "medium",
    timeZone: "UTC",
  }).format(date);
}
