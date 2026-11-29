import asyncio
from datetime import date, timedelta

from app.ai_models import (
    ArticleSection,
    FactualClaim,
    FramingExample,
    HeadlineMatch,
    HeadlineMatches,
    PublicationAnalysis,
    StoryArticle,
    StoryComparison,
    SourceComparison,
    SourceReviewRepair,
    SummaryPoint,
    TopicAnalysis,
    TopicCluster,
)
from app.analysis import (
    _select_stories,
    _top_seed_headlines,
    _validated_matches,
    analyze_generation,
)
from app.store import CsvStore


def _article_section(article_id: str) -> ArticleSection:
    return ArticleSection(
        text="Local authorities announced the measure on Tuesday.",
        article_ids=[article_id],
    )


def _topic_analysis(*article_ids: str) -> TopicAnalysis:
    primary_article_id = article_ids[0]
    story = StoryArticle(
        headline="Authorities announce a new measure",
        introduction=_article_section(primary_article_id),
        what_happened=_article_section(primary_article_id),
        background_and_context=_article_section(primary_article_id),
        different_perspectives=_article_section(primary_article_id),
        implications=_article_section(primary_article_id),
        what_happens_next=_article_section(primary_article_id),
        sources_article_ids=list(article_ids),
    )
    return TopicAnalysis(
        category="Politics",
        summary=[
            SummaryPoint(
                text=f"Authorities announced the measure, point {index}.",
                article_ids=[primary_article_id],
            )
            for index in range(1, 4)
        ],
        claims=[
            FactualClaim(
                statement=f"Authorities announced measure detail {index}.",
                status="reported",
                article_ids=[primary_article_id],
                explanation="The supplied report attributes this detail to authorities.",
            )
            for index in range(1, 4)
        ],
        detailed_article=story,
        bias_minimised_article=story,
        source_analyses=[
            PublicationAnalysis(
                article_id=article_id,
                headline_framing="The headline is direct.",
                loaded_language_examples=[
                    FramingExample(
                        exact_quote="invented quote",
                        explanation="This wording is framed emotionally.",
                    )
                ],
                source_selection="The article quotes officials.",
                perspectives_represented="The supplied text includes the officials' view.",
                context_included_or_not_visible="Some background is provided.",
                fact_and_opinion="The reported announcement is attributed.",
                attribution_of_disputed_claims="No disputed claim was identified.",
                confidence="medium",
                limitations="Only one source was supplied.",
            )
            for article_id in article_ids
        ],
        comparison=StoryComparison(
            per_source=[
                SourceComparison(
                    article_id=article_id,
                    what_was_reported="The announcement was reported.",
                    details_emphasized="The date was emphasized.",
                    perspectives_represented="Officials were quoted.",
                    context_not_visible_in_supplied_text="No additional context is visible.",
                )
                for article_id in article_ids
            ],
            agreements=[],
            disagreements=[],
            unverified=[],
        ),
    )


def test_local_analysis_saves_cited_topic_snapshot(tmp_path, monkeypatch) -> None:
    store = CsvStore(tmp_path)
    store.append_row(
        "generations",
        {
            "generation_id": "generation-1",
            "started_at": "2026-01-01T00:00:00+00:00",
            "completed_at": "",
            "status": "running",
            "progress": 40,
            "message": "",
            "sources_scanned": 1,
            "total_sources": 1,
            "articles_collected": 1,
            "source_results": "[]",
        },
    )
    store.append_row(
        "articles",
        {
            "article_id": "article-1",
            "canonical_url": "https://news.example/story",
            "content_hash": "hash",
            "source_id": "ndtv",
            "source_name": "Example News",
            "headline": "Authorities announce a measure",
            "published_at": "2026-01-01T00:00:00+00:00",
            "collected_at": "2026-01-01T00:00:00+00:00",
            "summary": "A useful exact quotation appears in the source text.",
            "body": "A useful exact quotation appears in the source text.",
            "content_kind": "full_text",
        },
    )
    store.add_generation_article("generation-1", "article-1")
    store.append_row(
        "articles",
        {
            "article_id": "article-2",
            "canonical_url": "https://other.example/story",
            "content_hash": "other-hash",
            "source_id": "source-2",
            "source_name": "Other News",
            "headline": "Another report on the measure",
            "published_at": "2026-01-01T00:00:00+00:00",
            "collected_at": "2026-01-01T00:00:00+00:00",
            "summary": "A second publication reported the measure.",
            "body": "A second publication reported the measure.",
            "content_kind": "full_text",
        },
    )
    store.add_generation_article("generation-1", "article-2")

    class FakeOllamaClient:
        model = "qwen3.5:9b"
        response_models = []

        @staticmethod
        def system_prompt() -> str:
            return "Use supplied article evidence only."

        async def require_model(self) -> None:
            return None

        async def generate(self, _system, _user, response_model):
            self.response_models.append(response_model)
            if response_model is HeadlineMatches:
                return HeadlineMatches(
                    matches=[
                        HeadlineMatch(
                            headline_article_id="article-1",
                            matching_article_ids=["article-2"],
                        )
                    ]
                )
            if response_model is TopicAnalysis:
                package = _topic_analysis("article-1", "article-2")
                package.source_analyses = package.source_analyses[:1]
                package.comparison.per_source = package.comparison.per_source[:1]
                return package
            assert response_model is SourceReviewRepair
            return SourceReviewRepair(
                source_analyses=[
                    PublicationAnalysis(
                        article_id="article-2",
                        headline_framing="The headline reports the announcement.",
                        loaded_language_examples=[],
                        source_selection="The report attributes details to officials.",
                        perspectives_represented="The supplied text includes officials.",
                        context_included_or_not_visible="Some context is visible.",
                        fact_and_opinion="The announcement is attributed.",
                        attribution_of_disputed_claims="No disputed claim is visible.",
                        confidence="medium",
                        limitations="Review is limited to the supplied report.",
                    )
                ],
                per_source=[
                    SourceComparison(
                        article_id="article-2",
                        what_was_reported="The measure was announced.",
                        details_emphasized="The report describes the measure.",
                        perspectives_represented="Officials' perspectives are included.",
                        context_not_visible_in_supplied_text=(
                            "No additional context is visible in the supplied text."
                        ),
                    )
                ],
            )

    monkeypatch.setattr("app.analysis.OllamaClient", FakeOllamaClient)
    hydrated_ids = []

    async def fake_hydrate_articles(_store, article_ids):
        hydrated_ids.extend(article_ids)
        return []

    monkeypatch.setattr("app.analysis.hydrate_articles", fake_hydrate_articles)

    async def report_progress(_generation_id: str) -> None:
        return None

    asyncio.run(analyze_generation(store, "generation-1", report_progress))

    generation = store.get_generation("generation-1")
    assert generation is not None
    assert generation["status"] == "partial"
    assert "only 1 had matching reports in other publications" in generation["message"]
    assert generation["topics_identified"] == 1
    assert generation["topics_analyzed"] == 1
    assert hydrated_ids == ["article-1", "article-2"]
    topics = store.get_generation_topics("generation-1")
    assert len(topics) == 1
    assert topics[0]["status"] == "complete"
    assert len(topics[0]["summary"]) == 3
    assert len(topics[0]["claims"]) == 3
    assert {item["article_id"] for item in topics[0]["source_analyses"]} == {
        "article-1",
        "article-2",
    }
    assert {item["article_id"] for item in topics[0]["comparison"]["per_source"]} == {
        "article-1",
        "article-2",
    }
    assert FakeOllamaClient.response_models == [
        HeadlineMatches,
        TopicAnalysis,
        SourceReviewRepair,
    ]
    analysis = topics[0]["source_analyses"][0]
    assert analysis["loaded_language_examples"] == []
    assert "Unverifiable generated quotations were removed" in analysis["limitations"]


def test_seed_headlines_include_fallback_items_beyond_the_top_ten() -> None:
    articles = [
        {
            "article_id": f"ndtv-{index}",
            "source_id": "ndtv",
            "headline": f"NDTV headline {index}",
            "published_at": (
                f"{date(2026, 1, 1) + timedelta(days=index)}T00:00:00+00:00"
            ),
            "collected_at": "",
        }
        for index in range(35)
    ]
    articles.append(
        {
            "article_id": "newest-other-source",
            "source_id": "bbc",
            "headline": "Newer but not an NDTV seed",
            "published_at": "2026-01-31T00:00:00+00:00",
            "collected_at": "",
        }
    )

    seeds = _top_seed_headlines(articles)

    assert len(seeds) == 30
    assert seeds[0]["article_id"] == "ndtv-34"
    assert seeds[-1]["article_id"] == "ndtv-5"
    assert all(article["source_id"] == "ndtv" for article in seeds)

    fallback_report = {
        "article_id": "fallback-report",
        "source_id": "bbc",
        "headline": "A report matching a later NDTV seed",
        "published_at": "2026-01-20T00:00:00+00:00",
    }
    matches = _validated_matches(
        HeadlineMatches(
            matches=[
                HeadlineMatch(
                    headline_article_id=seeds[-1]["article_id"],
                    matching_article_ids=["fallback-report"],
                )
            ]
        ),
        seeds,
        [fallback_report],
    )
    selected = _select_stories(matches, [*articles, fallback_report])

    assert len(selected) == 1
    assert selected[0].title == "NDTV headline 5"


def test_matcher_processes_seed_headlines_in_small_batches(tmp_path, monkeypatch) -> None:
    store = CsvStore(tmp_path)
    seed_articles = [
        {
            "article_id": f"seed-{index}",
            "source_id": "ndtv",
            "source_name": "NDTV",
            "headline": f"Headline {index}",
            "published_at": "",
            "summary": "",
            "body": "",
        }
        for index in range(12)
    ]
    candidate_articles = [
        {
            "article_id": "candidate",
            "source_id": "bbc",
            "source_name": "BBC",
            "headline": "Candidate report",
            "published_at": "",
            "summary": "",
            "body": "",
        }
    ]
    store.append_row(
        "generations",
        {
            "generation_id": "generation",
            "started_at": "2026-01-01T00:00:00+00:00",
            "completed_at": "",
            "status": "running",
            "progress": 0,
            "message": "",
            "sources_scanned": 1,
            "total_sources": 1,
            "articles_collected": 13,
            "source_results": "[]",
        },
    )
    for article in [*seed_articles, *candidate_articles]:
        store.append_row(
            "articles",
            {
                **article,
                "canonical_url": f"https://news.example/{article['article_id']}",
                "content_hash": article["article_id"],
                "collected_at": "",
                "content_kind": "feed_excerpt",
            },
        )
        store.add_generation_article("generation", article["article_id"])

    class FakeOllamaClient:
        model = "qwen3.5:9b"

        @staticmethod
        def system_prompt() -> str:
            return "Use supplied article evidence only."

        async def require_model(self) -> None:
            return None

        async def generate(self, _system, _user, response_model):
            assert response_model is HeadlineMatches
            return HeadlineMatches(matches=[])

    progress_updates = []
    batch_sizes = []

    async def report_progress(generation_id: str) -> None:
        progress_updates.append(store.get_generation(generation_id)["message"])

    def matching_prompt(seeds, _candidates):
        batch_sizes.append(len(seeds))
        return "matching batch"

    monkeypatch.setattr("app.analysis.OllamaClient", FakeOllamaClient)
    monkeypatch.setattr(
        "app.analysis._top_seed_headlines",
        lambda _articles: seed_articles,
    )
    monkeypatch.setattr(
        "app.analysis._matching_prompt",
        matching_prompt,
    )

    async def no_op_analysis(*_args, **_kwargs):
        raise AssertionError("No matching stories should be analyzed")

    monkeypatch.setattr("app.analysis.hydrate_articles", no_op_analysis)

    asyncio.run(
        analyze_generation(store, "generation", report_progress)
    )

    batch_updates = [
        message
        for message in progress_updates
        if "Comparing NDTV headline batch" in message
    ]
    assert len(batch_updates) == 3
    assert batch_sizes == [5, 5, 2]
    assert all(
        f"batch {index} of 3" in message
        for index, message in enumerate(batch_updates, 1)
    )


def test_headline_matching_keeps_exact_seed_and_drops_unmatched_ids() -> None:
    seed = {
        "article_id": "seed",
        "source_id": "ndtv",
        "headline": "NDTV's original headline",
    }
    candidates = [
        {
            "article_id": "matching",
            "source_id": "bbc",
            "headline": "A matching report",
        },
        {
            "article_id": "same-source",
            "source_id": "ndtv",
            "headline": "A second NDTV report",
        },
    ]

    stories = _validated_matches(
        HeadlineMatches(
            matches=[
                HeadlineMatch(
                    headline_article_id="seed",
                    matching_article_ids=[
                        "matching",
                        "same-source",
                        "not-an-article",
                    ],
                )
            ]
        ),
        [seed],
        candidates,
    )

    assert len(stories) == 1
    assert stories[0].title == "NDTV's original headline"
    assert stories[0].article_ids == ["seed", "matching"]


def test_story_selection_discards_single_source_and_caps_at_ten() -> None:
    articles = []
    clusters = []
    for story_index in range(12):
        article_ids = []
        for source_index in range(2):
            article_id = f"story-{story_index}-source-{source_index}"
            article_ids.append(article_id)
            articles.append(
                {
                    "article_id": article_id,
                    "source_id": f"source-{source_index}",
                    "headline": (
                        f"Actual news headline {story_index} from source "
                        f"{source_index}"
                    ),
                    "published_at": (
                        f"2026-01-{story_index + 1:02d}T00:00:00+00:00"
                    ),
                    "collected_at": "",
                }
            )
        clusters.append(
            TopicCluster(
                title=f"Broad category {story_index}",
                category="World",
                article_ids=article_ids,
            )
        )

    articles.append(
        {
            "article_id": "single-source",
            "source_id": "source-only",
            "headline": "Latest single-source headline",
            "published_at": "2026-01-31T00:00:00+00:00",
            "collected_at": "",
        }
    )
    clusters.append(
        TopicCluster(
            title="Latest single-source headline",
            category="World",
            article_ids=["single-source"],
        )
    )

    selected = _select_stories(clusters, articles)

    assert len(selected) == 10
    assert selected[0].title == "Actual news headline 11 from source 0"
    assert all(story.title.startswith("Actual news headline") for story in selected)
    selected_articles = {
        article["article_id"]: article
        for article in articles
    }
    assert all(
        len(
            {
                selected_articles[article_id]["source_id"]
                for article_id in story.article_ids
            }
        )
        >= 2
        for story in selected
    )


def test_generation_stories_keep_selection_order(tmp_path) -> None:
    store = CsvStore(tmp_path)
    for topic_id, title in (
        ("topic-1", "Most recent headline"),
        ("topic-2", "Second headline"),
    ):
        store.append_row(
            "topics",
            {
                "topic_id": topic_id,
                "generation_id": "generation-1",
                "title": title,
            },
        )

    stories = store.get_generation_topics("generation-1")

    assert [story["title"] for story in stories] == [
        "Most recent headline",
        "Second headline",
    ]
