import asyncio
import hashlib
import html
import json
import logging
import re
import uuid
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Awaitable, Callable
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import feedparser
import httpx
import trafilatura

from app.store import CsvStore

logger = logging.getLogger(__name__)
FEED_TIMEOUT_SECONDS = 12.0
ARTICLE_TIMEOUT_SECONDS = 8.0
MAX_ARTICLES_PER_SOURCE = 12
MAX_NDTV_SEED_ARTICLES = 30
MAX_ARTICLE_BYTES = 2_000_000
TRACKING_PARAMS = {"fbclid", "gclid", "mc_cid", "mc_eid"}


def canonicalize_url(raw_url: str) -> str:
    parts = urlsplit(raw_url.strip())
    query = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if not key.lower().startswith("utm_") and key.lower() not in TRACKING_PARAMS
    ]
    path = parts.path or "/"
    if path != "/":
        path = path.rstrip("/")
    return urlunsplit(
        (parts.scheme.lower(), parts.netloc.lower(), path, urlencode(query), "")
    )


def content_hash(headline: str, text: str) -> str:
    normalized = re.sub(r"\s+", " ", f"{headline} {text}").strip().casefold()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _plain_text(value: str) -> str:
    without_tags = re.sub(r"<[^>]+>", " ", value or "")
    return re.sub(r"\s+", " ", html.unescape(without_tags)).strip()


def _published_at(entry: Any) -> str:
    published = entry.get("published") or entry.get("updated")
    if not published:
        return ""
    try:
        parsed = parsedate_to_datetime(published)
    except (TypeError, ValueError, OverflowError):
        return ""
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat()


async def _extract_article(
    client: httpx.AsyncClient,
    semaphore: asyncio.Semaphore,
    url: str,
    fallback: str,
) -> tuple[str, str]:
    async with semaphore:
        try:
            response = await client.get(
                url,
                timeout=ARTICLE_TIMEOUT_SECONDS,
                follow_redirects=True,
                headers={"Accept": "text/html,application/xhtml+xml"},
            )
            response.raise_for_status()
            if len(response.content) > MAX_ARTICLE_BYTES:
                return fallback, "feed_excerpt"
            extracted = await asyncio.to_thread(
                trafilatura.extract,
                response.text,
                include_comments=False,
                include_tables=False,
                favor_precision=True,
            )
            if extracted and len(extracted.strip()) > 120:
                return extracted.strip(), "full_text"
        except (httpx.HTTPError, UnicodeError, ValueError) as error:
            logger.info("Article text extraction failed for %s: %s", url, error)
        except Exception:
            logger.exception("Unexpected article extraction error for %s", url)
        return fallback, "feed_excerpt"


async def hydrate_articles(
    store: CsvStore,
    article_ids: list[str],
) -> list[dict[str, str]]:
    articles_by_id = {
        article["article_id"]: article
        for article_id in article_ids
        if (article := store.get_article(article_id)) is not None
    }
    pending = [
        article
        for article in articles_by_id.values()
        if article["content_kind"] != "full_text"
    ]
    semaphore = asyncio.Semaphore(8)

    if pending:
        async with httpx.AsyncClient(
            timeout=ARTICLE_TIMEOUT_SECONDS,
            follow_redirects=True,
            headers={"User-Agent": "NewsIntelligencePilot/0.1 (RSS reader)"},
        ) as client:
            extracted = await asyncio.gather(
                *(
                    _extract_article(
                        client,
                        semaphore,
                        article["canonical_url"],
                        article.get("summary", ""),
                    )
                    for article in pending
                )
            )
        for article, (body, content_kind) in zip(pending, extracted, strict=True):
            updated = store.update_article(
                article["article_id"],
                body=body,
                content_kind=content_kind,
            )
            if updated is not None:
                articles_by_id[article["article_id"]] = updated

    return list(articles_by_id.values())


async def collect_generation(
    store: CsvStore,
    generation_id: str,
    on_progress: Callable[[str], Awaitable[None]],
) -> None:
    sources = [
        source
        for source in store.read_rows("sources")
        if source["enabled"].strip().lower() == "true" and source["feed_url"].strip()
    ]
    total_sources = len(sources)
    store.update_generation(
        generation_id,
        total_sources=total_sources,
        message="Connecting to news feeds",
    )
    results: list[dict[str, Any]] = []
    sources_scanned = 0
    articles_collected = 0

    async with httpx.AsyncClient(
        timeout=FEED_TIMEOUT_SECONDS,
        follow_redirects=True,
        headers={"User-Agent": "NewsIntelligencePilot/0.1 (RSS reader)"},
    ) as client:
        for source in sources:
            source_result: dict[str, Any] = {
                "source_id": source["source_id"],
                "name": source["name"],
                "status": "error",
                "articles_collected": 0,
                "error": "",
            }
            try:
                response = await client.get(source["feed_url"])
                response.raise_for_status()
                parsed_feed = feedparser.parse(response.content)
                if parsed_feed.bozo and not parsed_feed.entries:
                    raise ValueError(f"Feed could not be parsed: {parsed_feed.bozo_exception}")

                entries: list[dict[str, Any]] = []
                seen_urls: set[str] = set()
                entry_limit = (
                    MAX_NDTV_SEED_ARTICLES
                    if source["source_id"] == "ndtv"
                    else MAX_ARTICLES_PER_SOURCE
                )
                for entry in parsed_feed.entries[:entry_limit]:
                    link = canonicalize_url(entry.get("link", ""))
                    headline = _plain_text(entry.get("title", ""))
                    if not link.startswith(("http://", "https://")) or not headline:
                        continue
                    if link in seen_urls:
                        continue
                    seen_urls.add(link)
                    fallback = _plain_text(entry.get("summary", ""))
                    entries.append(
                        {
                            "url": link,
                            "headline": headline,
                            "summary": fallback,
                            "published_at": _published_at(entry),
                        }
                    )

                for item in entries:
                    body = item["summary"]
                    content_kind = "feed_excerpt"
                    fingerprint_text = body
                    fingerprint = content_hash(item["headline"], fingerprint_text)
                    existing = store.find_article(
                        source["source_id"], item["url"], fingerprint
                    )
                    if existing:
                        article_id = existing["article_id"]
                    else:
                        article_id = str(uuid.uuid4())
                        store.append_row(
                            "articles",
                            {
                                "article_id": article_id,
                                "canonical_url": item["url"],
                                "content_hash": fingerprint,
                                "source_id": source["source_id"],
                                "source_name": source["name"],
                                "headline": item["headline"],
                                "published_at": item["published_at"],
                                "collected_at": datetime.now(timezone.utc).isoformat(),
                                "summary": item["summary"],
                                "body": body,
                                "content_kind": content_kind,
                            },
                        )
                    store.add_generation_article(generation_id, article_id)
                    source_result["articles_collected"] += 1
                    articles_collected += 1
                source_result["status"] = "success"
            except (httpx.HTTPError, ValueError, TypeError) as error:
                source_result["error"] = str(error)
                logger.warning(
                    "Could not collect source %s: %s",
                    source["source_id"],
                    error,
                )
            except Exception as error:
                source_result["error"] = f"Unexpected collection error: {error}"
                logger.exception("Unexpected collection failure for %s", source["source_id"])
            results.append(source_result)
            sources_scanned += 1
            progress = round(sources_scanned * 40 / total_sources) if total_sources else 40
            store.update_generation(
                generation_id,
                progress=progress,
                sources_scanned=sources_scanned,
                articles_collected=articles_collected,
                source_results=json.dumps(results),
                message=f"Scanned {sources_scanned} of {total_sources} sources",
            )
            await on_progress(generation_id)

    errors = [result for result in results if result["status"] == "error"]
    status = "partial" if errors and sources_scanned > len(errors) else "failed" if errors else "complete"
    if total_sources == 0:
        status = "failed"
    if articles_collected:
        status = "running"
        message = "Collection complete; preparing local analysis"
        completed_at = ""
    elif errors:
        message = f"Collected from {sources_scanned - len(errors)} of {total_sources} sources"
        completed_at = datetime.now(timezone.utc).isoformat()
    elif total_sources:
        message = f"Collected {articles_collected} articles"
        completed_at = datetime.now(timezone.utc).isoformat()
    else:
        message = "No enabled sources have verified feed URLs"
        completed_at = datetime.now(timezone.utc).isoformat()
    store.update_generation(
        generation_id,
        completed_at=completed_at,
        status=status,
        progress=40,
        sources_scanned=sources_scanned,
        articles_collected=articles_collected,
        source_results=json.dumps(results),
        message=message,
    )
    await on_progress(generation_id)
