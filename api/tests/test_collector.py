import asyncio

import httpx

import app.collector as collector
from app.store import CsvStore
from app.collector import canonicalize_url, content_hash


def test_canonicalize_url_removes_tracking_query_and_fragment() -> None:
    assert canonicalize_url(
        "HTTPS://News.Example/story/?utm_source=feed&id=4#top"
    ) == "https://news.example/story?id=4"


def test_content_hash_ignores_whitespace_and_case() -> None:
    assert content_hash("A headline", "some  text") == content_hash(
        "a HEADLINE", "some text"
    )


def test_generation_article_link_is_idempotent(tmp_path) -> None:
    store = CsvStore(tmp_path)
    store.add_generation_article("generation", "article")
    store.add_generation_article("generation", "article")

    assert store.get_generation_articles("generation") == []
    assert store.read_rows("generation_articles") == [
        {"generation_id": "generation", "article_id": "article"}
    ]


def test_collection_keeps_successful_sources_when_another_feed_fails(
    tmp_path, monkeypatch
) -> None:
    store = CsvStore(tmp_path)
    store.replace_rows(
        "sources",
        [
            {
                "source_id": "working",
                "name": "Working Source",
                "feed_url": "https://feed.example/rss",
                "enabled": "true",
                "verification_note": "",
            },
            {
                "source_id": "offline",
                "name": "Offline Source",
                "feed_url": "https://offline.example/rss",
                "enabled": "true",
                "verification_note": "",
            },
        ],
    )
    store.append_row(
        "generations",
        {
            "generation_id": "generation",
            "started_at": "2026-01-01T00:00:00+00:00",
            "completed_at": "",
            "status": "running",
            "progress": 0,
            "message": "",
            "sources_scanned": 0,
            "total_sources": 2,
            "articles_collected": 0,
            "source_results": "[]",
        },
    )

    requested_urls = []

    class MockAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def get(self, url, **kwargs):
            requested_urls.append(url)
            if url == "https://offline.example/rss":
                request = httpx.Request("GET", url)
                raise httpx.ConnectError("feed is unavailable", request=request)
            if url == "https://feed.example/rss":
                return httpx.Response(
                    200,
                    request=httpx.Request("GET", url),
                    content=(
                        "<rss version='2.0'><channel><title>Test</title><link>https://feed.example/"
                        "</link><description>Test feed</description><item><title>A report</title>"
                        "<link>https://publisher.example/story?utm_source=rss</link>"
                        "<description>A source-provided report excerpt.</description>"
                        "<pubDate>Thu, 01 Jan 2026 00:00:00 GMT</pubDate></item></channel></rss>"
                    ),
                )
            return httpx.Response(
                200,
                request=httpx.Request("GET", url),
                text="<html><body>Article text</body></html>",
            )

    monkeypatch.setattr(collector.httpx, "AsyncClient", MockAsyncClient)

    async def report_progress(_generation_id: str) -> None:
        return None

    asyncio.run(
        collector.collect_generation(store, "generation", report_progress)
    )

    generation = store.get_generation("generation")
    assert generation is not None
    assert generation["status"] == "running"
    assert generation["sources_scanned"] == 2
    assert generation["articles_collected"] == 1
    assert [result["status"] for result in generation["source_results"]] == [
        "success",
        "error",
    ]
    articles = store.get_generation_articles("generation")
    assert len(articles) == 1
    assert articles[0]["content_kind"] == "feed_excerpt"
    assert articles[0]["body"] == "A source-provided report excerpt."
    assert requested_urls == [
        "https://feed.example/rss",
        "https://offline.example/rss",
    ]


def test_hydrate_articles_fetches_only_requested_report_text(
    tmp_path, monkeypatch
) -> None:
    store = CsvStore(tmp_path)
    for article_id, url in (
        ("matched", "https://publisher.example/matched"),
        ("unmatched", "https://publisher.example/unmatched"),
    ):
        store.append_row(
            "articles",
            {
                "article_id": article_id,
                "canonical_url": url,
                "content_hash": f"hash-{article_id}",
                "source_id": "publisher",
                "source_name": "Publisher",
                "headline": f"{article_id} headline",
                "published_at": "",
                "collected_at": "",
                "summary": f"{article_id} feed excerpt",
                "body": f"{article_id} feed excerpt",
                "content_kind": "feed_excerpt",
            },
        )

    requested_urls = []

    class MockAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def get(self, url, **kwargs):
            requested_urls.append(url)
            return httpx.Response(
                200,
                request=httpx.Request("GET", url),
                text="<html><body>Article page</body></html>",
            )

    monkeypatch.setattr(collector.httpx, "AsyncClient", MockAsyncClient)
    monkeypatch.setattr(
        collector.trafilatura,
        "extract",
        lambda *_args, **_kwargs: "Extracted article text " * 20,
    )

    hydrated = asyncio.run(collector.hydrate_articles(store, ["matched"]))

    assert requested_urls == ["https://publisher.example/matched"]
    assert hydrated[0]["content_kind"] == "full_text"
    assert store.get_article("matched")["content_kind"] == "full_text"
    assert store.get_article("unmatched")["content_kind"] == "feed_excerpt"


def test_ndtv_feed_is_limited_to_thirty_seed_headlines(tmp_path, monkeypatch) -> None:
    store = CsvStore(tmp_path)
    store.replace_rows(
        "sources",
        [
            {
                "source_id": "ndtv",
                "name": "NDTV",
                "feed_url": "https://ndtv.example/rss",
                "enabled": "true",
                "verification_note": "",
            }
        ],
    )
    store.append_row(
        "generations",
        {
            "generation_id": "generation",
            "started_at": "2026-01-01T00:00:00+00:00",
            "completed_at": "",
            "status": "running",
            "progress": 0,
            "message": "",
            "sources_scanned": 0,
            "total_sources": 1,
            "articles_collected": 0,
            "source_results": "[]",
        },
    )
    items = "".join(
        f"<item><title>Headline {index}</title>"
        f"<link>https://ndtv.example/story-{index}</link>"
        f"<description>Feed excerpt {index}</description></item>"
        for index in range(35)
    )
    feed = (
        "<rss version='2.0'><channel><title>NDTV</title>"
        "<link>https://ndtv.example/</link><description>News</description>"
        f"{items}</channel></rss>"
    )

    class MockAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def get(self, url, **kwargs):
            return httpx.Response(
                200,
                request=httpx.Request("GET", url),
                text=feed,
            )

    monkeypatch.setattr(collector.httpx, "AsyncClient", MockAsyncClient)

    async def report_progress(_generation_id: str) -> None:
        return None

    asyncio.run(
        collector.collect_generation(store, "generation", report_progress)
    )

    assert store.get_generation("generation")["articles_collected"] == 30
    assert len(store.get_generation_articles("generation")) == 30


def test_other_publication_feed_keeps_twenty_recent_reports(
    tmp_path, monkeypatch
) -> None:
    store = CsvStore(tmp_path)
    store.replace_rows(
        "sources",
        [
            {
                "source_id": "publisher",
                "name": "Publisher",
                "feed_url": "https://publisher.example/rss",
                "enabled": "true",
                "verification_note": "",
            }
        ],
    )
    store.append_row(
        "generations",
        {
            "generation_id": "generation",
            "started_at": "2026-01-01T00:00:00+00:00",
            "completed_at": "",
            "status": "running",
            "progress": 0,
            "message": "",
            "sources_scanned": 0,
            "total_sources": 1,
            "articles_collected": 0,
            "source_results": "[]",
        },
    )
    items = "".join(
        f"<item><title>Publisher headline {index}</title>"
        f"<link>https://publisher.example/story-{index}</link>"
        f"<description>Feed excerpt {index}</description></item>"
        for index in range(25)
    )
    feed = (
        "<rss version='2.0'><channel><title>Publisher</title>"
        "<link>https://publisher.example/</link><description>News</description>"
        f"{items}</channel></rss>"
    )

    class MockAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def get(self, url, **kwargs):
            return httpx.Response(
                200,
                request=httpx.Request("GET", url),
                text=feed,
            )

    monkeypatch.setattr(collector.httpx, "AsyncClient", MockAsyncClient)

    async def report_progress(_generation_id: str) -> None:
        return None

    asyncio.run(
        collector.collect_generation(store, "generation", report_progress)
    )

    assert store.get_generation("generation")["articles_collected"] == 20
    assert len(store.get_generation_articles("generation")) == 20
