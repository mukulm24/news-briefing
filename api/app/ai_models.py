from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TopicCluster(StrictModel):
    title: str = Field(min_length=3, max_length=180)
    category: str = Field(min_length=2, max_length=60)
    article_ids: list[str] = Field(min_length=1)


class HeadlineMatch(StrictModel):
    headline_article_id: str
    matching_article_ids: list[str]


class HeadlineMatches(StrictModel):
    matches: list[HeadlineMatch]


class SummaryPoint(StrictModel):
    text: str = Field(min_length=12, max_length=400)
    article_ids: list[str] = Field(min_length=1)


class ArticleSection(StrictModel):
    text: str = Field(min_length=1, max_length=5000)
    article_ids: list[str] = Field(min_length=1)


class StoryArticle(StrictModel):
    headline: str = Field(min_length=5, max_length=240)
    introduction: ArticleSection
    what_happened: ArticleSection
    background_and_context: ArticleSection
    different_perspectives: ArticleSection
    implications: ArticleSection
    what_happens_next: ArticleSection
    sources_article_ids: list[str] = Field(min_length=1)


class FactualClaim(StrictModel):
    statement: str = Field(min_length=8, max_length=500)
    status: Literal["corroborated", "reported", "disputed", "unverified"]
    article_ids: list[str] = Field(min_length=1)
    explanation: str = Field(max_length=1000)


class FramingExample(StrictModel):
    exact_quote: str = Field(min_length=3, max_length=300)
    explanation: str = Field(min_length=5, max_length=500)


class PublicationAnalysis(StrictModel):
    article_id: str
    headline_framing: str = Field(max_length=1000)
    loaded_language_examples: list[FramingExample]
    source_selection: str = Field(max_length=1000)
    perspectives_represented: str = Field(max_length=1000)
    context_included_or_not_visible: str = Field(max_length=1000)
    fact_and_opinion: str = Field(max_length=1000)
    attribution_of_disputed_claims: str = Field(max_length=1000)
    confidence: Literal["low", "medium", "high"]
    limitations: str = Field(max_length=1000)


class SourceComparison(StrictModel):
    article_id: str
    what_was_reported: str = Field(max_length=1000)
    details_emphasized: str = Field(max_length=1000)
    perspectives_represented: str = Field(max_length=1000)
    context_not_visible_in_supplied_text: str = Field(max_length=1000)


class StoryComparison(StrictModel):
    per_source: list[SourceComparison]
    agreements: list[FactualClaim]
    disagreements: list[FactualClaim]
    unverified: list[FactualClaim]


class TopicAnalysis(StrictModel):
    category: str = Field(min_length=2, max_length=60)
    summary: list[SummaryPoint] = Field(min_length=3, max_length=4)
    claims: list[FactualClaim] = Field(min_length=3, max_length=12)
    detailed_article: StoryArticle
    bias_minimised_article: StoryArticle
    source_analyses: list[PublicationAnalysis]
    comparison: StoryComparison


class SourceReviewRepair(StrictModel):
    source_analyses: list[PublicationAnalysis] = Field(min_length=1)
    per_source: list[SourceComparison] = Field(min_length=1)
