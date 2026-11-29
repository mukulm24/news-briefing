import csv
import json
import os
import tempfile
import threading
from pathlib import Path
from typing import Any, ClassVar

from app.sources import DEFAULT_SOURCES

SOURCE_FIELDS = (
    "source_id",
    "name",
    "feed_url",
    "enabled",
    "verification_note",
)
ARTICLE_FIELDS = (
    "article_id",
    "canonical_url",
    "content_hash",
    "source_id",
    "source_name",
    "headline",
    "published_at",
    "collected_at",
    "summary",
    "body",
    "content_kind",
)
GENERATION_FIELDS = (
    "generation_id",
    "started_at",
    "completed_at",
    "status",
    "progress",
    "message",
    "sources_scanned",
    "total_sources",
    "articles_collected",
    "topics_identified",
    "topics_analyzed",
    "model_used",
    "prompt_version",
    "source_results",
)
GENERATION_ARTICLE_FIELDS = ("generation_id", "article_id")
TOPIC_FIELDS = (
    "topic_id",
    "generation_id",
    "title",
    "category",
    "article_ids",
    "summary",
    "detailed_article",
    "bias_minimised_article",
    "claims",
    "source_analyses",
    "comparison",
    "model",
    "prompt_version",
    "status",
    "error",
    "created_at",
)


class CsvStore:
    _lock: ClassVar[threading.RLock] = threading.RLock()

    def __init__(self, data_dir: Path | None = None) -> None:
        configured_dir = data_dir or Path(
            os.environ.get(
                "NEWS_AGENT_DATA_DIR",
                Path(__file__).resolve().parents[2] / "data",
            )
        )
        self.data_dir = configured_dir
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._ensure_files()

    def _path(self, name: str) -> Path:
        return self.data_dir / f"{name}.csv"

    def _ensure_files(self) -> None:
        with self._lock:
            for name, fields in (
                ("sources", SOURCE_FIELDS),
                ("articles", ARTICLE_FIELDS),
                ("generations", GENERATION_FIELDS),
                ("generation_articles", GENERATION_ARTICLE_FIELDS),
                ("topics", TOPIC_FIELDS),
            ):
                path = self._path(name)
                if not path.exists():
                    self._write_rows(path, fields, [])
            if not self.read_rows("sources"):
                self.replace_rows(
                    "sources",
                    [
                        {
                            "source_id": source.source_id,
                            "name": source.name,
                            "feed_url": source.feed_url,
                            "enabled": str(source.enabled).lower(),
                            "verification_note": source.verification_note,
                        }
                        for source in DEFAULT_SOURCES
                    ],
                )

    @staticmethod
    def _write_rows(path: Path, fields: tuple[str, ...], rows: list[dict[str, Any]]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            "w",
            newline="",
            encoding="utf-8",
            dir=path.parent,
            delete=False,
        ) as temp_file:
            writer = csv.DictWriter(temp_file, fieldnames=fields, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
            temp_path = Path(temp_file.name)
        temp_path.replace(path)

    def read_rows(self, name: str) -> list[dict[str, str]]:
        with self._lock, self._path(name).open(
            newline="",
            encoding="utf-8",
        ) as csv_file:
            return list(csv.DictReader(csv_file))

    def replace_rows(self, name: str, rows: list[dict[str, Any]]) -> None:
        fields = {
            "sources": SOURCE_FIELDS,
            "articles": ARTICLE_FIELDS,
            "generations": GENERATION_FIELDS,
            "generation_articles": GENERATION_ARTICLE_FIELDS,
            "topics": TOPIC_FIELDS,
        }[name]
        with self._lock:
            self._write_rows(self._path(name), fields, rows)

    def append_row(self, name: str, row: dict[str, Any]) -> None:
        fields = {
            "sources": SOURCE_FIELDS,
            "articles": ARTICLE_FIELDS,
            "generations": GENERATION_FIELDS,
            "generation_articles": GENERATION_ARTICLE_FIELDS,
            "topics": TOPIC_FIELDS,
        }[name]
        with self._lock:
            rows = self.read_rows(name)
            rows.append(row)
            self._write_rows(self._path(name), fields, rows)

    def update_generation(self, generation_id: str, **updates: Any) -> dict[str, Any] | None:
        with self._lock:
            rows = self.read_rows("generations")
            updated: dict[str, Any] | None = None
            for row in rows:
                if row["generation_id"] == generation_id:
                    row.update(updates)
                    updated = self._generation_record(row)
                    break
            if updated is not None:
                self.replace_rows("generations", rows)
            return updated

    def add_generation_article(self, generation_id: str, article_id: str) -> None:
        with self._lock:
            existing = self.read_rows("generation_articles")
            if any(
                row["generation_id"] == generation_id and row["article_id"] == article_id
                for row in existing
            ):
                return
            existing.append(
                {"generation_id": generation_id, "article_id": article_id}
            )
            self.replace_rows("generation_articles", existing)

    def find_article(self, source_id: str, canonical_url: str, content_hash: str) -> dict[str, str] | None:
        for article in self.read_rows("articles"):
            if article["source_id"] == source_id and (
                article["canonical_url"] == canonical_url
                or article["content_hash"] == content_hash
            ):
                return article
        return None

    def update_article(
        self,
        article_id: str,
        **updates: Any,
    ) -> dict[str, str] | None:
        with self._lock:
            rows = self.read_rows("articles")
            updated: dict[str, str] | None = None
            for row in rows:
                if row["article_id"] == article_id:
                    row.update(updates)
                    updated = row
                    break
            if updated is not None:
                self.replace_rows("articles", rows)
            return updated

    @staticmethod
    def _generation_record(row: dict[str, Any]) -> dict[str, Any]:
        record = dict(row)
        for key in (
            "sources_scanned",
            "total_sources",
            "articles_collected",
            "topics_identified",
            "topics_analyzed",
            "progress",
        ):
            record[key] = int(record.get(key) or 0)
        record.setdefault("model_used", "")
        record.setdefault("prompt_version", "")
        try:
            record["source_results"] = json.loads(record["source_results"] or "[]")
        except (TypeError, json.JSONDecodeError):
            record["source_results"] = []
        return record

    def get_generation(self, generation_id: str) -> dict[str, Any] | None:
        for row in self.read_rows("generations"):
            if row["generation_id"] == generation_id:
                return self._generation_record(row)
        return None

    def list_generations(self) -> list[dict[str, Any]]:
        records = [self._generation_record(row) for row in self.read_rows("generations")]
        return sorted(records, key=lambda row: row["started_at"], reverse=True)

    @staticmethod
    def _topic_record(row: dict[str, str]) -> dict[str, Any]:
        record: dict[str, Any] = dict(row)
        for key, default in (
            ("article_ids", "[]"),
            ("summary", "[]"),
            ("detailed_article", "{}"),
            ("bias_minimised_article", "{}"),
            ("claims", "[]"),
            ("source_analyses", "[]"),
            ("comparison", "{}"),
        ):
            record[key] = json.loads(record[key] or default)
        return record

    def get_generation_topics(self, generation_id: str) -> list[dict[str, Any]]:
        topics = [
            self._topic_record(row)
            for row in self.read_rows("topics")
            if row["generation_id"] == generation_id
        ]
        return topics

    def get_topic(self, topic_id: str) -> dict[str, Any] | None:
        for row in self.read_rows("topics"):
            if row["topic_id"] == topic_id:
                return self._topic_record(row)
        return None

    def get_article_topics(self, article_id: str) -> list[dict[str, str]]:
        related: list[dict[str, str]] = []
        for row in self.read_rows("topics"):
            if article_id in json.loads(row["article_ids"] or "[]"):
                related.append(
                    {
                        "topic_id": row["topic_id"],
                        "generation_id": row["generation_id"],
                        "title": row["title"],
                        "status": row["status"],
                        "error": row["error"],
                    }
                )
        return sorted(related, key=lambda row: row["generation_id"], reverse=True)

    def get_generation_articles(self, generation_id: str) -> list[dict[str, str]]:
        article_ids = {
            row["article_id"]
            for row in self.read_rows("generation_articles")
            if row["generation_id"] == generation_id
        }
        articles = [
            row for row in self.read_rows("articles") if row["article_id"] in article_ids
        ]
        return sorted(articles, key=lambda row: row["published_at"], reverse=True)

    def get_article(self, article_id: str) -> dict[str, Any] | None:
        return next(
            (
                article
                for article in self.read_rows("articles")
                if article["article_id"] == article_id
            ),
            None,
        )
