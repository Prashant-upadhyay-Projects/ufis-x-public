"""Tests for synthetic-fixture provenance in the sample corpus.

The sample_* corpora under data/ are generated fixtures, not real
publications. Two invariants protect that:

1. Every fixture file on disk carries a visible disclosure banner, so no
   file can be mistaken for genuine published material if read in
   isolation (or lifted out of the repository).
2. The banner is stripped before ingestion, so the disclosure costs
   nothing in scoring. Several friction engines normalise by document
   length; an ingested banner would perturb every score and silently
   move the snapshot regression baseline.

Together these mean the disclosure is free: visible to humans, invisible
to the pipeline.
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.ingestion.unstructured import UnstructuredIngestor

DATA_DIR = ROOT / "data"
FIXTURE_FOLDERS = ["sample_news", "sample_social", "sample_calls", "sample_filings"]

# Names that must never appear as a source label on synthetic fixtures.
REAL_OUTLET_LABELS = {"reuters", "ft", "bloomberg", "wsj", "reddit", "twitter", "x"}


def _fixture_files() -> list[Path]:
    files: list[Path] = []
    for folder in FIXTURE_FOLDERS:
        files.extend(sorted((DATA_DIR / folder).glob("*.txt")))
    return files


def test_fixture_corpus_is_present() -> None:
    """Guard against the test silently passing on an empty corpus."""
    assert len(_fixture_files()) >= 10


def test_every_fixture_file_carries_the_disclosure_banner() -> None:
    missing = [
        p.relative_to(DATA_DIR).as_posix()
        for p in _fixture_files()
        if not p.read_text(encoding="utf-8").startswith(
            UnstructuredIngestor.FIXTURE_BANNER_PREFIX
        )
    ]
    assert not missing, f"fixture files missing the synthetic banner: {missing}"


def test_banner_is_stripped_before_ingestion() -> None:
    """No ingested document may still contain the banner text."""
    corpus = UnstructuredIngestor(DATA_DIR).load_corpus()
    texts = [t for docs in corpus.camp_documents.values() for t in docs]
    assert texts, "corpus loaded no documents"
    assert all(
        UnstructuredIngestor.FIXTURE_BANNER_PREFIX not in t for t in texts
    ), "the synthetic banner leaked into ingested text"


def test_stripping_preserves_the_original_body_exactly() -> None:
    """The stripped text must equal the file minus banner and one blank line.

    This is the invariant that keeps the snapshot regression gate stable.
    """
    for path in _fixture_files():
        raw = path.read_text(encoding="utf-8")
        body = raw.split("\n", 1)[1]
        expected = body[1:] if body.startswith("\n") else body
        assert UnstructuredIngestor._strip_fixture_banner(raw) == expected

    # A document with no banner must pass through completely untouched.
    plain = "REUTERS — Late October 2024\n\nBody text.\n"
    assert UnstructuredIngestor._strip_fixture_banner(plain) == plain


def test_synthetic_fixtures_are_not_labelled_with_real_outlet_names() -> None:
    """Folder- and manifest-level source labels must use generic tiers.

    The quality priors for real outlets remain in the scoring table for
    live documents with a verified publisher; they must not be attached
    to generated fixtures.
    """
    for folder in FIXTURE_FOLDERS:
        label = UnstructuredIngestor.FOLDER_TO_SOURCE[folder]
        assert label not in REAL_OUTLET_LABELS, (
            f"{folder} is mapped to real outlet label {label!r}"
        )

        manifest = DATA_DIR / folder / "manifest.csv"
        if not manifest.exists():
            continue
        with manifest.open(encoding="utf-8") as f:
            for row in csv.DictReader(f):
                source = (row.get("source") or "").strip().lower()
                assert source not in REAL_OUTLET_LABELS, (
                    f"{folder}/manifest.csv labels {row.get('filename')!r} "
                    f"with real outlet {source!r}"
                )


def test_generic_tiers_carry_the_same_weight_as_the_outlets_they_replace() -> None:
    """Renaming the source label must not change any score."""
    from src.information_friction import InformationDecayEngine

    quality = InformationDecayEngine.DEFAULT_SOURCE_QUALITY
    assert quality["wire_service"] == quality["reuters"] == quality["ft"]
    assert quality["social_forum"] == quality["reddit"]
