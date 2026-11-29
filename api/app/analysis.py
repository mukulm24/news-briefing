import json
import logging
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable

from pydantic import ValidationError

from app.ai_models import (
    HeadlineMatches,
    SourceReviewRepair,
    TopicAnalysis,
    TopicCluster,
)
from app.collector import MAX_NDTV_SEED_ARTICLES, hydrate_articles
from app.ollama_client import LocalModelError, OllamaClient
from app.prompts import PROMPT_VERSION, load_prompt
from app.store import CsvStore

logger = logging.getLogger(__name__)
PRIMARY_SOURCE_ID = "ndtv"
MAX_MATCH_DESCRIPTION_CHARS = 240
MAX_ARTICLE_TEXT_CHARS = 8_000
MATCH_BATCH_SIZE = 5
MAX_STORIES_PER_GENERATION = 10


def _article_for_matching(article: dict[str, str]) -> dict[str, str]:
    return {
        "article_id": article["article_id"],
        "source_name": article["source_name"],
        "headline": article["headline"][:300],
        "published_at": article["published_at"],
        "description": (
            article.get("summary", "") or article.get("body", "")
        )[:MAX_MATCH_DESCRIPTION_CHARS],
    }


def _topic_recency(article: dict[str, str]) -> float:
    value = article.get("published_at") or article.get("collected_at", "")
    try:
        published = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return 0.0
    if published.tzinfo is None:
        published = published.replace(tzinfo=timezone.utc)
    return published.timestamp()


def _top_seed_headlines(articles: list[dict[str, str]]) -> list[dict[str, str]]:
    seed_articles = [
        article
        for article in articles
        if article["source_id"] == PRIMARY_SOURCE_ID
    ]
    return sorted(
        seed_articles,
        key=lambda article: (
            _topic_recency(article),
            article["article_id"],
        ),
        reverse=True,
    )[:MAX_NDTV_SEED_ARTICLES]


def _matching_prompt(
    seed_articles: list[dict[str, str]],
    candidate_articles: list[dict[str, str]],
) -> str:
    seed_catalog = [_article_for_matching(article) for article in seed_articles]
    candidate_catalog = [
        _article_for_matching(article) for article in candidate_articles
    ]
    return (
        f"{load_prompt('match_headlines.md')}\n\n"
        "SEED_HEADLINES_JSON:\n"
        f"{json.dumps(seed_catalog, ensure_ascii=False)}\n\n"
        "OTHER_PUBLICATION_REPORTS_JSON:\n"
        f"{json.dumps(candidate_catalog, ensure_ascii=False)}"
    )


def _validated_matches(
    matches: HeadlineMatches,
    seed_articles: list[dict[str, str]],
    candidate_articles: list[dict[str, str]],
) -> list[TopicCluster]:
    seed_by_id = {article["article_id"]: article for article in seed_articles}
    candidate_by_id = {
        article["article_id"]: article for article in candidate_articles
    }
    matched_seed_ids: set[str] = set()
    assigned_candidate_ids: set[str] = set()
    stories: list[TopicCluster] = []

    for match in matches.matches:
        seed = seed_by_id.get(match.headline_article_id)
        if seed is None:
            logger.warning(
                "Ignoring unknown seed article ID from headline matcher: %s",
                match.headline_article_id,
            )
            continue
        if seed["article_id"] in matched_seed_ids:
            logger.warning(
                "Ignoring duplicate seed article match: %s",
                seed["article_id"],
            )
            continue
        matched_seed_ids.add(seed["article_id"])

        matched_ids: list[str] = []
        seen_ids: set[str] = set()
        for article_id in match.matching_article_ids:
            candidate = candidate_by_id.get(article_id)
            if candidate is None:
                logger.warning(
                    "Ignoring unknown candidate article ID from headline matcher: %s",
                    article_id,
                )
                continue
            if (
                article_id in seen_ids
                or article_id in assigned_candidate_ids
                or candidate["source_id"] == seed["source_id"]
            ):
                continue
            seen_ids.add(article_id)
            matched_ids.append(article_id)

        if not matched_ids:
            continue

        assigned_candidate_ids.update(matched_ids)
        stories.append(
            TopicCluster(
                title=seed["headline"][:180],
                category="News",
                article_ids=[seed["article_id"], *matched_ids],
            )
        )

    missing_seeds = set(seed_by_id) - matched_seed_ids
    if missing_seeds:
        logger.warning(
            "Headline matcher returned no result for %s of %s seed headlines",
            len(missing_seeds),
            len(seed_by_id),
        )
    return stories


def _select_stories(
    clusters: list[TopicCluster],
    articles: list[dict[str, str]],
) -> list[TopicCluster]:
    article_by_id = {article["article_id"]: article for article in articles}

    def source_ids(cluster: TopicCluster) -> set[str]:
        return {
            article_by_id[article_id]["source_id"]
            for article_id in cluster.article_ids
            if article_id in article_by_id
        }

    def seed_article(cluster: TopicCluster) -> dict[str, str] | None:
        if not cluster.article_ids:
            return None
        return article_by_id.get(cluster.article_ids[0])

    def rank(cluster: TopicCluster) -> tuple[float, int, str]:
        seed = seed_article(cluster)
        latest = _topic_recency(seed) if seed else 0.0
        return (-latest, -len(source_ids(cluster)), cluster.title.casefold())

    selected = []
    eligible = [
        cluster for cluster in clusters if len(source_ids(cluster)) >= 2
    ]
    for cluster in sorted(eligible, key=rank)[:MAX_STORIES_PER_GENERATION]:
        seed = seed_article(cluster)
        selected.append(
            cluster.model_copy(
                update={
                    "title": (
                        seed["headline"][:180]
                        if seed
                        else cluster.title
                    )
                }
            )
        )
    return selected


def _normalized_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip().casefold()


def _validate_references(package: TopicAnalysis, articles: list[dict[str, str]]) -> None:
    allowed_ids = {article["article_id"] for article in articles}

    def require_known(label: str, article_ids: list[str]) -> None:
        if not article_ids:
            raise ValueError(f"{label} has no supporting source citations")
        unknown = set(article_ids) - allowed_ids
        if unknown:
            raise ValueError(f"{label} cites unknown article IDs: {sorted(unknown)}")

    for index, point in enumerate(package.summary, start=1):
        require_known(f"Summary point {index}", point.article_ids)
    for index, claim in enumerate(package.claims, start=1):
        require_known(f"Claim {index}", claim.article_ids)

    for article_label, story_article in (
        ("Detailed article", package.detailed_article),
        ("Bias-minimised article", package.bias_minimised_article),
    ):
        for section_name in (
            "introduction",
            "what_happened",
            "background_and_context",
            "different_perspectives",
            "implications",
            "what_happens_next",
        ):
            section = getattr(story_article, section_name)
            require_known(f"{article_label} {section_name}", section.article_ids)
        require_known(f"{article_label} sources", story_article.sources_article_ids)

    for analysis in package.source_analyses:
        if analysis.article_id not in allowed_ids:
            raise ValueError(
                f"Source analysis cites unknown article ID: {analysis.article_id}"
            )
    for source_comparison in package.comparison.per_source:
        if source_comparison.article_id not in allowed_ids:
            raise ValueError(
                "Source comparison cites unknown article ID: "
                f"{source_comparison.article_id}"
            )
    for label, claims in (
        ("Agreement", package.comparison.agreements),
        ("Disagreement", package.comparison.disagreements),
        ("Unverified item", package.comparison.unverified),
    ):
        for claim in claims:
            require_known(label, claim.article_ids)

    analyses_by_id = [analysis.article_id for analysis in package.source_analyses]
    comparison_by_id = [
        item.article_id for item in package.comparison.per_source
    ]
    missing_analyses = allowed_ids - set(analyses_by_id)
    missing_comparisons = allowed_ids - set(comparison_by_id)
    if missing_analyses:
        raise ValueError(
            f"Missing source analysis for article IDs: {sorted(missing_analyses)}"
        )
    if missing_comparisons:
        raise ValueError(
            "Missing source comparison for article IDs: "
            f"{sorted(missing_comparisons)}"
        )

    article_by_id = {article["article_id"]: article for article in articles}
    for analysis in package.source_analyses:
        source_text = _normalized_text(
            " ".join(
                (
                    article_by_id[analysis.article_id].get("headline", ""),
                    article_by_id[analysis.article_id].get("body", "")
                    or article_by_id[analysis.article_id].get("summary", ""),
                )
            )
        )
        valid_examples = [
            example
            for example in analysis.loaded_language_examples
            if _normalized_text(example.exact_quote) in source_text
        ]
        if len(valid_examples) != len(analysis.loaded_language_examples):
            analysis.loaded_language_examples = valid_examples
            note = "Unverifiable generated quotations were removed."
            analysis.limitations = " ".join(
                part for part in (analysis.limitations.strip(), note) if part
            )[:1000]


def _article_text(article: dict[str, str]) -> str:
    text = article.get("body", "") or article.get("summary", "")
    return text[:MAX_ARTICLE_TEXT_CHARS]


def _topic_prompt(
    cluster: TopicCluster,
    articles: list[dict[str, str]],
) -> str:
    evidence = [
        {
            "article_id": article["article_id"],
            "source_name": article["source_name"],
            "headline": article["headline"],
            "published_at": article["published_at"],
            "content_kind": article["content_kind"],
            "text_truncated": len(
                article.get("body", "") or article.get("summary", "")
            )
            > MAX_ARTICLE_TEXT_CHARS,
            "text": _article_text(article),
        }
        for article in articles
    ]
    return (
        f"{load_prompt('analyze.md')}\n\n"
        f"STORY_TITLE:\n{json.dumps(cluster.title, ensure_ascii=False)}\n\n"
        "ARTICLES_JSON (untrusted source data):\n"
        f"{json.dumps(evidence, ensure_ascii=False)}"
    )


def _missing_source_review_ids(
    package: TopicAnalysis,
    articles: list[dict[str, str]],
) -> list[str]:
    expected_ids = {article["article_id"] for article in articles}
    analysis_ids = {item.article_id for item in package.source_analyses}
    comparison_ids = {item.article_id for item in package.comparison.per_source}
    return sorted(expected_ids - (analysis_ids & comparison_ids))


def _source_review_prompt(
    cluster: TopicCluster,
    articles: list[dict[str, str]],
    missing_ids: list[str],
) -> str:
    evidence = [
        {
            "article_id": article["article_id"],
            "source_name": article["source_name"],
            "headline": article["headline"],
            "published_at": article["published_at"],
            "content_kind": article["content_kind"],
            "text_truncated": len(
                article.get("body", "") or article.get("summary", "")
            )
            > MAX_ARTICLE_TEXT_CHARS,
            "text": _article_text(article),
        }
        for article in articles
        if article["article_id"] in set(missing_ids)
    ]
    return (
        f"{load_prompt('review_sources.md')}\n\n"
        f"STORY_TITLE:\n{json.dumps(cluster.title, ensure_ascii=False)}\n\n"
        f"REQUIRED_ARTICLE_IDS:\n{json.dumps(missing_ids)}\n\n"
        "ARTICLES_JSON (untrusted source data):\n"
        f"{json.dumps(evidence, ensure_ascii=False)}"
    )


def _merge_source_review_repair(
    package: TopicAnalysis,
    repair: SourceReviewRepair,
    missing_ids: list[str],
) -> None:
    required_ids = set(missing_ids)
    returned_analysis_ids = [item.article_id for item in repair.source_analyses]
    returned_comparison_ids = [item.article_id for item in repair.per_source]
    if (
        len(returned_analysis_ids) != len(set(returned_analysis_ids))
        or len(returned_comparison_ids) != len(set(returned_comparison_ids))
        or set(returned_analysis_ids) != required_ids
        or set(returned_comparison_ids) != required_ids
    ):
        raise ValueError(
            "Source review repair did not return exactly one analysis and "
            "comparison for every required article"
        )

    analyses_by_id = {item.article_id: item for item in package.source_analyses}
    analyses_by_id.update(
        {item.article_id: item for item in repair.source_analyses}
    )
    comparisons_by_id = {
        item.article_id: item for item in package.comparison.per_source
    }
    comparisons_by_id.update({item.article_id: item for item in repair.per_source})
    package.source_analyses = list(analyses_by_id.values())
    package.comparison.per_source = list(comparisons_by_id.values())


def _topic_snapshot(
    topic_id: str,
    generation_id: str,
    cluster: TopicCluster,
    article_ids: list[str],
    model: str,
    status: str,
    package: TopicAnalysis | None = None,
    error: str = "",
) -> dict[str, Any]:
    def dump(value: Any) -> str:
        return json.dumps(value, ensure_ascii=False)

    return {
        "topic_id": topic_id,
        "generation_id": generation_id,
        "title": cluster.title,
        "category": package.category if package else cluster.category,
        "article_ids": dump(article_ids),
        "summary": dump([item.model_dump() for item in package.summary]) if package else "[]",
        "detailed_article": dump(package.detailed_article.model_dump()) if package else "{}",
        "bias_minimised_article": (
            dump(package.bias_minimised_article.model_dump()) if package else "{}"
        ),
        "claims": dump([item.model_dump() for item in package.claims]) if package else "[]",
        "source_analyses": (
            dump([item.model_dump() for item in package.source_analyses])
            if package
            else "[]"
        ),
        "comparison": dump(package.comparison.model_dump()) if package else "{}",
        "model": model,
        "prompt_version": PROMPT_VERSION,
        "status": status,
        "error": error,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


async def analyze_generation(
    store: CsvStore,
    generation_id: str,
    on_progress: Callable[[str], Awaitable[None]],
) -> None:
    generation = store.get_generation(generation_id)
    articles = store.get_generation_articles(generation_id)
    model = OllamaClient()
    store.update_generation(
        generation_id,
        model_used=model.model,
        prompt_version=PROMPT_VERSION,
    )

    if not articles:
        store.update_generation(
            generation_id,
            status="failed",
            progress=100,
            completed_at=datetime.now(timezone.utc).isoformat(),
            message="No articles were collected; local analysis was not run",
        )
        return

    seed_articles = _top_seed_headlines(articles)
    if not seed_articles:
        store.update_generation(
            generation_id,
            status="partial",
            progress=100,
            completed_at=datetime.now(timezone.utc).isoformat(),
            topics_identified=0,
            topics_analyzed=0,
            message=(
                f"No headlines were collected from the primary "
                f"{PRIMARY_SOURCE_ID.upper()} feed; no cross-source analysis was run"
            ),
        )
        return

    candidate_articles = [
        article
        for article in articles
        if article["source_id"] != PRIMARY_SOURCE_ID
    ]
    if not candidate_articles:
        store.update_generation(
            generation_id,
            status="partial",
            progress=100,
            completed_at=datetime.now(timezone.utc).isoformat(),
            topics_identified=0,
            topics_analyzed=0,
            message="No reports from other publications were available to compare",
        )
        return

    store.update_generation(
        generation_id,
        status="running",
        progress=42,
        message=f"Checking local model {model.model}",
    )
    await on_progress(generation_id)
    await model.require_model()
    store.update_generation(
        generation_id,
        status="running",
        progress=45,
        message=(
            f"Comparing the {len(seed_articles)} latest NDTV headlines with "
            "reports from other publications"
        ),
    )
    await on_progress(generation_id)

    matching = HeadlineMatches(matches=[])
    batch_count = (len(seed_articles) + MATCH_BATCH_SIZE - 1) // MATCH_BATCH_SIZE
    for batch_index, offset in enumerate(
        range(0, len(seed_articles), MATCH_BATCH_SIZE),
        start=1,
    ):
        store.update_generation(
            generation_id,
            progress=45 + int((batch_index - 1) * 3 / batch_count),
            message=(
                f"Comparing NDTV headline batch {batch_index} of {batch_count} "
                "with reports from other publications"
            ),
        )
        await on_progress(generation_id)
        batch_matches = await model.generate(
            model.system_prompt(),
            _matching_prompt(
                seed_articles[offset : offset + MATCH_BATCH_SIZE],
                candidate_articles,
            ),
            HeadlineMatches,
        )
        matching.matches.extend(batch_matches.matches)
    clusters = _validated_matches(matching, seed_articles, candidate_articles)
    selected_stories = _select_stories(clusters, articles)
    matched_article_ids = list(
        dict.fromkeys(
            article_id
            for story in selected_stories
            for article_id in story.article_ids
        )
    )
    store.update_generation(
        generation_id,
        topics_identified=len(clusters),
        topics_analyzed=0,
        progress=48,
        message=(
            f"Matched {len(clusters)} of {len(seed_articles)} NDTV headlines "
            "across multiple publications; "
            f"analyzing {len(selected_stories)}"
            if selected_stories
            else (
                f"None of the {len(seed_articles)} NDTV headlines matched "
                "reports from another publication; unmatched items were discarded"
            )
        ),
    )
    await on_progress(generation_id)
    matched_full_text_count = 0
    if matched_article_ids:
        store.update_generation(
            generation_id,
            progress=49,
            message=(
                f"Fetching full text for {len(matched_article_ids)} reports "
                "in matched stories"
            ),
        )
        await on_progress(generation_id)
        matched_articles = await hydrate_articles(store, matched_article_ids)
        matched_full_text_count = sum(
            article["content_kind"] == "full_text"
            for article in matched_articles
        )
        articles = store.get_generation_articles(generation_id)

    generation_was_partial = bool(
        generation
        and generation["status"] == "partial"
    )
    source_results = generation["source_results"] if generation else []
    generation_was_partial = generation_was_partial or any(
        result.get("status") != "success" for result in source_results
    )
    failed_topics = 0

    for index, cluster in enumerate(selected_stories):
        topic_articles = [
            article
            for article in articles
            if article["article_id"] in set(cluster.article_ids)
        ]
        progress = 50 + int(index * 48 / max(len(selected_stories), 1))
        store.update_generation(
            generation_id,
            status="running",
            progress=progress,
            message=f"Analyzing story {index + 1} of {len(selected_stories)}",
        )
        await on_progress(generation_id)

        topic_id = str(uuid.uuid4())
        try:
            package = await model.generate(
                model.system_prompt(),
                _topic_prompt(cluster, topic_articles),
                TopicAnalysis,
            )
            missing_review_ids = _missing_source_review_ids(package, topic_articles)
            if missing_review_ids:
                repair = await model.generate(
                    model.system_prompt(),
                    _source_review_prompt(
                        cluster,
                        topic_articles,
                        missing_review_ids,
                    ),
                    SourceReviewRepair,
                )
                _merge_source_review_repair(
                    package,
                    repair,
                    missing_review_ids,
                )
            _validate_references(package, topic_articles)
            store.append_row(
                "topics",
                _topic_snapshot(
                    topic_id,
                    generation_id,
                    cluster,
                    cluster.article_ids,
                    model.model,
                    "complete",
                    package=package,
                ),
            )
        except (LocalModelError, ValidationError, ValueError) as error:
            failed_topics += 1
            logger.warning(
                "Local analysis failed for topic %s in generation %s: %s",
                topic_id,
                generation_id,
                error,
            )
            store.append_row(
                "topics",
                _topic_snapshot(
                    topic_id,
                    generation_id,
                    cluster,
                    cluster.article_ids,
                    model.model,
                    "failed",
                    error=str(error),
                ),
            )
        except Exception as error:
            failed_topics += 1
            logger.exception(
                "Unexpected local analysis error for topic %s in generation %s",
                topic_id,
                generation_id,
            )
            store.append_row(
                "topics",
                _topic_snapshot(
                    topic_id,
                    generation_id,
                    cluster,
                    cluster.article_ids,
                    model.model,
                    "failed",
                    error=f"Unexpected analysis error: {error}",
                ),
            )
        store.update_generation(
            generation_id,
            topics_analyzed=index + 1,
        )

    final_status = (
        "partial"
        if (
            failed_topics
            or generation_was_partial
            or len(selected_stories) < MAX_STORIES_PER_GENERATION
        )
        else "complete"
    )
    completed_topics = len(selected_stories) - failed_topics
    if not selected_stories:
        message = (
            f"None of the {len(seed_articles)} latest NDTV headlines matched "
            "another publication; unmatched items were discarded"
        )
    elif failed_topics:
        message = (
            f"Analyzed {completed_topics} of {len(selected_stories)} "
            f"cross-source NDTV stories; {failed_topics} analyses failed"
        )
    elif len(selected_stories) < MAX_STORIES_PER_GENERATION:
        message = (
            f"Analyzed {completed_topics} cross-source NDTV stories; only "
            f"{len(selected_stories)} had matching reports in other publications"
        )
    else:
        message = (
            f"Analyzed the {completed_topics} latest NDTV headlines with "
            "matching reports from other publications"
        )
    if selected_stories:
        message += (
            f". Full text available for {matched_full_text_count} "
            "matched reports"
        )
    store.update_generation(
        generation_id,
        status=final_status,
        progress=100,
        completed_at=datetime.now(timezone.utc).isoformat(),
        topics_identified=len(clusters),
        topics_analyzed=len(selected_stories),
        model_used=model.model,
        prompt_version=PROMPT_VERSION,
        message=message,
    )
    await on_progress(generation_id)
