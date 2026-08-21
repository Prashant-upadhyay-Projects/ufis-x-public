"""
UNSTRUCTURED INTELLIGENCE PIPE — INGESTION
==========================================

Loads narrative / text material — SEC filings, earnings call transcripts,
news headlines, analyst snippets, social posts — and shapes it into the
inputs the IFL engines need:

- DriftWindow                : (timestamp, text, label)
- camp_documents             : dict[str, list[str]] keyed by camp
- same_window_documents      : list[str]
- DocumentMetadata           : per-document retrievable metadata

Corpus layout on disk:

    data/sample_filings/        # institutional camp
        ABC_10Q_2024Q1.txt
        ABC_10Q_2024Q2.txt
        ...
    data/sample_calls/          # institutional camp (earnings calls)
        ABC_Q2_2024.txt
        ABC_Q3_2024.txt
        ...
    data/sample_news/           # media camp
        2024-08-05_reuters_*.txt
        2024-08-05_ft_*.txt
        ...
    data/sample_social/         # retail camp (optional)
        2024-08-05_reddit_*.txt

A simple `manifest.csv` may sit alongside any folder to override
timestamps / camps / source labels:

    filename,timestamp,camp,source,regime
    ABC_Q2_2024.txt,2024-07-31,institutional,earnings_call,carry_stress
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from ..information_friction.information_decay import DocumentMetadata
from ..information_friction.narrative_drift import DriftWindow


@dataclass
class UnstructuredCorpus:
    """A bundle of unstructured material grouped for IFL consumption."""

    drift_windows: list[DriftWindow] = field(default_factory=list)
    camp_documents: dict[str, list[str]] = field(default_factory=dict)
    same_window_documents: list[str] = field(default_factory=list)
    retrievable_documents: list[DocumentMetadata] = field(default_factory=list)
    primary_document: str | None = None  # newest institutional doc by default


class UnstructuredIngestor:
    """Filesystem-based loader for narrative corpora."""

    # Default folder -> camp mapping. Add more as the corpus grows.
    FOLDER_TO_CAMP: dict[str, str] = {
        "sample_filings": "institutional",
        "sample_calls": "institutional",
        "sample_news": "media",
        "sample_social": "retail",
        "sample_retail": "retail",
    }
    # Leading marker on every synthetic fixture file. Stripped at ingest by
    # _strip_fixture_banner so on-disk disclosure costs nothing in scoring.
    FIXTURE_BANNER_PREFIX: str = "[SYNTHETIC-FIXTURE]"

    # NOTE: the sample_* folders hold SYNTHETIC fixtures (see data/README.md).
    # They are deliberately mapped to generic tier keys rather than real
    # outlet names, so nothing in the corpus claims to be published by an
    # organisation that did not publish it. `wire_service` and `social_forum`
    # carry the same quality prior as the named outlets they replace (0.85 /
    # 0.35 in InformationDecayEngine.DEFAULT_SOURCE_QUALITY), so scoring is
    # unchanged. Real publisher names are still used for live documents.
    FOLDER_TO_SOURCE: dict[str, str] = {
        "sample_filings": "sec_edgar",
        "sample_calls": "earnings_call",
        "sample_news": "wire_service",
        "sample_social": "social_forum",
        "sample_retail": "social_forum",
    }

    def __init__(self, data_dir: str | Path) -> None:
        self.data_dir = Path(data_dir)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def load_corpus(self, asof_window_days: int = 30) -> UnstructuredCorpus:
        """Load the full corpus, returning a structured bundle.

        `asof_window_days` controls the same-window grouping: documents
        timestamped within the last N days of the newest document are
        treated as belonging to the same time window (used by the
        Narrative Cohesion Engine).
        """
        records = list(self._scan_all_folders())
        if not records:
            return UnstructuredCorpus()

        # Build drift windows — group institutional docs by timestamp.
        institutional = sorted(
            (r for r in records if r["camp"] == "institutional"),
            key=lambda r: r["timestamp"],
        )
        drift_windows = [
            DriftWindow(
                timestamp=r["timestamp"],
                text=r["text"],
                label=Path(r["filename"]).stem,
            )
            for r in institutional
        ]

        # Camp documents — full text per camp, used by Contradiction.
        camp_documents: dict[str, list[str]] = {}
        for r in records:
            camp_documents.setdefault(r["camp"], []).append(r["text"])

        # Same-window documents — used by Cohesion. Take all docs within
        # asof_window_days of the newest document.
        newest = max(r["timestamp"] for r in records)
        threshold_seconds = asof_window_days * 86400
        same_window = [
            r["text"]
            for r in records
            if (newest - r["timestamp"]).total_seconds() <= threshold_seconds
        ]

        # Retrievable documents — for Information Decay reranking.
        retrievable = [
            DocumentMetadata(
                doc_id=Path(r["filename"]).stem,
                timestamp=r["timestamp"],
                semantic_similarity=1.0,  # default 1.0; pipeline rescores
                regime_when_written=r.get("regime"),
                source=r["source"],
                historical_relevance=1.0,
            )
            for r in records
        ]

        # Primary document — newest institutional doc, fed into Executive
        # Confidence engine. Prefer earnings_call source since calls carry
        # richer confidence/hedging signal than 10-Q risk-factor text.
        primary: str | None = None
        calls = [r for r in institutional if r.get("source") == "earnings_call"]
        if calls:
            primary = calls[-1]["text"]
        elif institutional:
            primary = institutional[-1]["text"]

        return UnstructuredCorpus(
            drift_windows=drift_windows,
            camp_documents=camp_documents,
            same_window_documents=same_window,
            retrievable_documents=retrievable,
            primary_document=primary,
        )

    # ------------------------------------------------------------------
    # Filesystem traversal
    # ------------------------------------------------------------------

    def _scan_all_folders(self):
        if not self.data_dir.exists():
            return
        for folder in self.data_dir.iterdir():
            if not folder.is_dir() or folder.name not in self.FOLDER_TO_CAMP:
                continue
            yield from self._scan_folder(folder)

    def _scan_folder(self, folder: Path):
        camp = self.FOLDER_TO_CAMP[folder.name]
        source = self.FOLDER_TO_SOURCE[folder.name]
        manifest = self._load_manifest(folder / "manifest.csv")

        for file in sorted(folder.glob("*.txt")):
            meta = manifest.get(file.name, {})
            ts = self._parse_timestamp(meta.get("timestamp")) or self._fallback_timestamp(file)
            raw = file.read_text(encoding="utf-8", errors="ignore")
            yield {
                "filename": file.name,
                "text": self._strip_fixture_banner(raw),
                "timestamp": ts,
                "camp": meta.get("camp", camp),
                "source": meta.get("source", source),
                "regime": meta.get("regime"),
            }

    @classmethod
    def _strip_fixture_banner(cls, text: str) -> str:
        """Remove the on-disk synthetic-fixture disclosure from ingested text.

        Fixture files under data/sample_* open with a banner line marking
        them as generated test data (see data/README.md). The banner exists
        so that no file on disk can be mistaken for a genuine publication,
        but it is metadata about the corpus rather than part of it — the
        friction engines score narrative content, and several of them
        normalise by document length, so an ingested banner would perturb
        every score. Stripping it here keeps the disclosure visible to any
        human reading the repository while leaving the pipeline's view of
        the corpus byte-identical to the un-bannered original.
        """
        if not text.startswith(cls.FIXTURE_BANNER_PREFIX):
            return text
        _, sep, rest = text.partition("\n")
        if not sep:
            return ""
        # Drop exactly one blank separator line if the banner is followed by one.
        return rest[1:] if rest.startswith("\n") else rest

    @staticmethod
    def _load_manifest(path: Path) -> dict[str, dict]:
        if not path.exists():
            return {}
        out: dict[str, dict] = {}
        with path.open() as f:
            reader = csv.DictReader(f)
            for row in reader:
                fname = row.pop("filename")
                out[fname] = row
        return out

    @staticmethod
    def _parse_timestamp(value: str | None) -> datetime | None:
        if not value:
            return None
        for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"):
            try:
                return datetime.strptime(value, fmt)
            except ValueError:
                continue
        return None

    @staticmethod
    def _fallback_timestamp(path: Path) -> datetime:
        # Use the file's mtime as a last resort.
        return datetime.fromtimestamp(path.stat().st_mtime)
