import logging
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any

from fastapi import BackgroundTasks, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from app.analysis import analyze_generation
from app.collector import collect_generation
from app.ollama_client import LocalModelError, OllamaClient
from app.prompts import PROMPT_VERSION
from app.store import CsvStore

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def _public_source(source: dict[str, str]) -> dict[str, Any]:
    return {
        **source,
        "enabled": (
            source["enabled"].strip().lower() == "true"
            and bool(source["feed_url"].strip())
        ),
    }


@asynccontextmanager
async def lifespan(_: FastAPI):
    CsvStore()
    yield


app = FastAPI(title="News Intelligence Pilot API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


def get_store() -> CsvStore:
    return CsvStore()


async def _update_generation(_: str) -> None:
    return None


async def _run_generation(generation_id: str) -> None:
    store = get_store()
    try:
        await collect_generation(store, generation_id, _update_generation)
        generation = store.get_generation(generation_id)
        if generation and generation["articles_collected"]:
            await analyze_generation(store, generation_id, _update_generation)
    except Exception as error:
        logger.exception("Generation %s failed", generation_id)
        store.update_generation(
            generation_id,
            status="failed",
            completed_at=datetime.now(timezone.utc).isoformat(),
            message=f"Generation failed: {error}",
        )


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/settings")
async def settings() -> dict[str, Any]:
    model = OllamaClient()
    try:
        available = await model.model_available()
        return {
            "ollama_status": "ready" if available else "model_missing",
            "model": model.model,
            "prompt_version": PROMPT_VERSION,
            "error": (
                ""
                if available
                else f"Run `ollama pull {model.model}` to install the configured model."
            ),
        }
    except LocalModelError as error:
        return {
            "ollama_status": "offline",
            "model": model.model,
            "prompt_version": PROMPT_VERSION,
            "error": str(error),
        }


@app.get("/api/sources")
def list_sources() -> list[dict[str, Any]]:
    return [_public_source(source) for source in get_store().read_rows("sources")]


@app.post("/api/generate", status_code=202)
def start_generation(background_tasks: BackgroundTasks) -> dict[str, Any]:
    store = get_store()
    enabled_count = sum(
        1
        for source in store.read_rows("sources")
        if source["enabled"].strip().lower() == "true" and source["feed_url"].strip()
    )
    generation_id = str(uuid.uuid4())
    store.append_row(
        "generations",
        {
            "generation_id": generation_id,
            "started_at": datetime.now(timezone.utc).isoformat(),
            "completed_at": "",
            "status": "running",
            "progress": 0,
            "message": "Starting feed collection",
            "sources_scanned": 0,
            "total_sources": enabled_count,
            "articles_collected": 0,
            "topics_identified": 0,
            "topics_analyzed": 0,
            "model_used": "",
            "prompt_version": "",
            "source_results": "[]",
        },
    )
    background_tasks.add_task(_run_generation, generation_id)
    return {"generation_id": generation_id, "status": "running"}


@app.get("/api/generations")
def list_generations() -> list[dict[str, Any]]:
    return get_store().list_generations()


@app.get("/api/generations/{generation_id}")
def get_generation(generation_id: str) -> dict[str, Any]:
    store = get_store()
    generation = store.get_generation(generation_id)
    if generation is None:
        raise HTTPException(status_code=404, detail="Generation not found")
    generation["articles"] = store.get_generation_articles(generation_id)
    generation["topics"] = store.get_generation_topics(generation_id)
    return generation


@app.get("/api/topics/{topic_id}")
def get_topic(topic_id: str) -> dict[str, Any]:
    store = get_store()
    topic = store.get_topic(topic_id)
    if topic is None:
        raise HTTPException(status_code=404, detail="Topic not found")
    topic["articles"] = [
        article
        for article_id in topic["article_ids"]
        if (article := store.get_article(article_id)) is not None
    ]
    return topic


@app.get("/api/topics/{topic_id}/analysis")
def get_topic_analysis(topic_id: str) -> dict[str, Any]:
    topic = get_store().get_topic(topic_id)
    if topic is None:
        raise HTTPException(status_code=404, detail="Topic not found")
    if topic["status"] != "complete":
        raise HTTPException(
            status_code=409,
            detail=topic["error"] or "Topic analysis is not available",
        )
    return {
        "source_analyses": topic["source_analyses"],
        "comparison": topic["comparison"],
        "claims": topic["claims"],
    }


@app.get("/api/topics/{topic_id}/article")
def get_topic_article(topic_id: str) -> dict[str, Any]:
    topic = get_store().get_topic(topic_id)
    if topic is None:
        raise HTTPException(status_code=404, detail="Topic not found")
    if topic["status"] != "complete":
        raise HTTPException(
            status_code=409,
            detail=topic["error"] or "Topic article is not available",
        )
    return {
        "detailed_article": topic["detailed_article"],
        "bias_minimised_article": topic["bias_minimised_article"],
    }


@app.get("/api/articles")
def list_articles() -> list[dict[str, str]]:
    return sorted(
        get_store().read_rows("articles"),
        key=lambda article: article["published_at"],
        reverse=True,
    )


@app.get("/api/articles/search")
def search_articles(
    q: str = Query(min_length=1, max_length=200),
    generation_id: str | None = None,
) -> list[dict[str, Any]]:
    store = get_store()
    articles = (
        store.get_generation_articles(generation_id)
        if generation_id
        else store.read_rows("articles")
    )
    term = q.casefold()
    return [
        article
        for article in articles
        if term
        in " ".join(
            (
                article.get("headline", ""),
                article.get("summary", ""),
                article.get("body", ""),
                article.get("source_name", ""),
            )
        ).casefold()
    ]


@app.get("/api/articles/{article_id}")
def get_article(article_id: str) -> dict[str, Any]:
    store = get_store()
    article = store.get_article(article_id)
    if article is None:
        raise HTTPException(status_code=404, detail="Article not found")
    article["related_topics"] = store.get_article_topics(article_id)
    return article
