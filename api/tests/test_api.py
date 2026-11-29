from fastapi.testclient import TestClient

from app.main import app
from app.store import CsvStore


def test_health_endpoint() -> None:
    with TestClient(app) as client:
        response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_source_without_feed_url_is_not_reported_ready(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("NEWS_AGENT_DATA_DIR", str(tmp_path))

    with TestClient(app) as client:
        sources = client.get("/api/sources").json()

    reuters = next(source for source in sources if source["source_id"] == "reuters")
    assert reuters["enabled"] is False
    assert reuters["feed_url"] == ""


def test_list_articles_returns_the_complete_collection_newest_first(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("NEWS_AGENT_DATA_DIR", str(tmp_path))
    store = CsvStore(tmp_path)
    for article_id, headline, published_at in (
        ("article-old", "Older report", "2026-01-01T00:00:00+00:00"),
        ("article-new", "Newer report", "2026-01-02T00:00:00+00:00"),
    ):
        store.append_row(
            "articles",
            {
                "article_id": article_id,
                "headline": headline,
                "published_at": published_at,
            },
        )

    with TestClient(app) as client:
        response = client.get("/api/articles")

    assert response.status_code == 200
    assert [article["headline"] for article in response.json()] == [
        "Newer report",
        "Older report",
    ]


def test_missing_generation_returns_not_found(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("NEWS_AGENT_DATA_DIR", str(tmp_path))

    with TestClient(app) as client:
        response = client.get("/api/generations/not-found")

    assert response.status_code == 404


def test_generate_saves_a_historical_snapshot(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("NEWS_AGENT_DATA_DIR", str(tmp_path))
    store = CsvStore(tmp_path)
    sources = store.read_rows("sources")
    for source in sources:
        source["enabled"] = "false"
    store.replace_rows("sources", sources)

    with TestClient(app) as client:
        started = client.post("/api/generate")
        generation_id = started.json()["generation_id"]
        details = client.get(f"/api/generations/{generation_id}")

    assert started.status_code == 202
    assert started.json()["status"] == "running"
    assert details.status_code == 200
    assert details.json()["status"] == "failed"
    assert details.json()["message"] == "No enabled sources have verified feed URLs"
