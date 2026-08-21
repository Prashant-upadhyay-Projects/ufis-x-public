"""
Live data feeds (P8) — make UFIS-the-whole-system run on real data.
===================================================================

  live_structured() : real FRED releases + yields → Macro-Surprise engine
                      (actual vs 12m trailing-mean consensus proxy).
  live_corpus()     : real narrative via FREE RSS (no keys):
                        media         = Google News (Japan-macro query)
                        institutional = Google News (wire/central-bank skew)
                        retail        = Reddit search RSS
                      → Narrative Drift / Cohesion / Contradiction / Exec-Confidence.

Both degrade gracefully: a failed feed is skipped; empty inputs simply disable
that engine (the orchestrator already no-ops on missing inputs). Honest caveat:
free RSS gives real but *lighter* narrative than curated earnings-call transcripts,
and the camp split (institutional/media/retail) is approximate with free sources.
"""
from __future__ import annotations

from src.utils.helpers import utc_now

import os
import re
from datetime import datetime, timedelta

from src.information_friction import (
    DocumentMetadata,
    DriftWindow,
    MacroRelease,
    YieldObservation,
)
from src.ingestion.unstructured import UnstructuredCorpus
from src.utils.logging_setup import get_logger

logger = get_logger(__name__)

# ---------------------------------------------------------------------------
# Structured pipe — real FRED releases (actual vs trailing-mean consensus)
# ---------------------------------------------------------------------------
# series_id -> (label, is_yield, is_policy)
_FRED_SERIES = {
    "CPIAUCSL":        ("US CPI YoY (%)",        False, False),
    "JPNCPIALLMINMEI": ("Japan CPI YoY (%)",     False, False),
    "DGS10":           ("US 10Y Yield (%)",      True,  False),
    "IRLTLT01JPM156N": ("Japan 10Y Yield (%)",   True,  False),
    "DFEDTARU":        ("Fed Funds Upper (%)",   False, True),
    "IRSTCI01JPM156N": ("BoJ Short Rate (%)",    False, True),
    "PAYEMS":          ("US Non-Farm Payrolls",  False, False),
}


def live_structured() -> tuple[list[MacroRelease], list[YieldObservation]]:
    """Real FRED releases/yields with actual-vs-12m-trailing-mean consensus."""
    key = os.environ.get("FRED_API_KEY")
    if not key:
        logger.warning("live_structured: FRED_API_KEY not set — returning empty.")
        return [], []
    try:
        from fredapi import Fred
    except ImportError:
        logger.warning("live_structured: fredapi not installed — returning empty.")
        return [], []

    fred = Fred(api_key=key)
    end = utc_now()
    start = end - timedelta(days=420)
    releases: list[MacroRelease] = []
    yields: list[YieldObservation] = []

    for sid, (label, is_yield, is_policy) in _FRED_SERIES.items():
        try:
            s = fred.get_series(sid, observation_start=start, observation_end=end).dropna()
            if s.empty:
                continue
            if sid in ("CPIAUCSL", "JPNCPIALLMINMEI"):
                s = s.pct_change(12).dropna() * 100.0   # YoY %
            elif sid == "PAYEMS":
                s = s.diff().dropna()                   # MoM change
            if s.empty:
                continue
            actual, prior = float(s.iloc[-1]), s.iloc[:-1].tail(12)

            consensus = float(prior.mean()) if len(prior) >= 3 else actual
            std = float(prior.std()) if len(prior) >= 3 else 0.0
            releases.append(MacroRelease(
                name=label, actual=actual, consensus=consensus,
                rolling_std=std or max(abs(consensus) * 0.05, 1e-9),
                is_policy=is_policy, revision=0.0,
            ))
            if is_yield:
                recent = s.tail(31)
                if len(recent) >= 5:
                    yields.append(YieldObservation(
                        tenor=label, observed=actual,
                        expected=float(recent.iloc[:-1].mean()),
                        rolling_std=float(recent.iloc[:-1].std()) or actual * 0.05,
                    ))
        except Exception as e:  # noqa: BLE001 — graceful per-series degradation
            logger.warning("live_structured: %s failed: %s", sid, e)

    logger.info("live_structured: %d releases, %d yields", len(releases), len(yields))
    return releases, yields


# ---------------------------------------------------------------------------
# Unstructured pipe — real narrative via FREE RSS
# ---------------------------------------------------------------------------
_HTML = re.compile(r"<[^>]+>")
_QUERY = "Japan yen JGB Bank of Japan carry trade"


def _clean(text: str) -> str:
    return _HTML.sub("", text or "").replace("&nbsp;", " ").strip()


def _gnews(q: str) -> str:
    return f"https://news.google.com/rss/search?q={q.replace(' ', '+')}&hl=en-US&gl=US&ceid=US:en"


_FEEDS = {
    "media":         [_gnews(_QUERY)],
    "institutional": [_gnews(_QUERY + " reuters OR nikkei OR ministry OR central bank")],
    "retail":        [f"https://www.reddit.com/search.rss?q={_QUERY.replace(' ', '%20')}&sort=new"],
}


def live_corpus(max_items: int = 10) -> UnstructuredCorpus:
    """Real narrative corpus from free RSS, shaped for the IFL engines."""
    try:
        import feedparser
    except ImportError:
        logger.warning("live_corpus: feedparser not installed — empty corpus.")
        return UnstructuredCorpus()

    records: list[dict] = []
    for camp, urls in _FEEDS.items():
        for url in urls:
            try:
                parsed = feedparser.parse(url)
                for e in parsed.entries[:max_items]:
                    text = f"{_clean(e.get('title', ''))}. {_clean(e.get('summary', ''))}".strip()
                    if len(text) < 20:
                        continue
                    pp = e.get("published_parsed")
                    ts = datetime(*pp[:6]) if pp else utc_now()
                    records.append({
                        "text": text, "timestamp": ts, "camp": camp,
                        "source": camp, "filename": f"{camp}_{len(records)}",
                    })
            except Exception as ex:  # noqa: BLE001 — graceful per-feed degradation
                logger.warning("live_corpus: feed failed (%s): %s", url, ex)

    if not records:
        logger.warning("live_corpus: no items fetched — empty corpus.")
        return UnstructuredCorpus()

    inst = sorted((r for r in records if r["camp"] == "institutional"), key=lambda r: r["timestamp"])
    drift = [DriftWindow(timestamp=r["timestamp"], text=r["text"], label=r["filename"]) for r in inst]

    camp_documents: dict[str, list[str]] = {}
    for r in records:
        camp_documents.setdefault(r["camp"], []).append(r["text"])

    newest = max(r["timestamp"] for r in records)
    same_window = [r["text"] for r in records if (newest - r["timestamp"]).days <= 14]
    retrievable = [
        DocumentMetadata(
            doc_id=r["filename"], timestamp=r["timestamp"], semantic_similarity=1.0,
            regime_when_written=None, source=r["source"], historical_relevance=1.0,
        )
        for r in records
    ]
    primary = inst[-1]["text"] if inst else records[-1]["text"]

    logger.info("live_corpus: %d docs %s",
                len(records), {k: len(v) for k, v in camp_documents.items()})
    return UnstructuredCorpus(
        drift_windows=drift, camp_documents=camp_documents,
        same_window_documents=same_window, retrievable_documents=retrievable,
        primary_document=primary,
    )


if __name__ == "__main__":
    rel, yld = live_structured()
    print(f"\nSTRUCTURED — {len(rel)} releases, {len(yld)} yields")
    for r in rel:
        print(f"  {r.name:<22} actual={r.actual:>10.3f}  consensus={r.consensus:>10.3f}")
    c = live_corpus()
    print(f"\nNARRATIVE — camps={ {k: len(v) for k, v in c.camp_documents.items()} }  "
          f"drift={len(c.drift_windows)}  primary={'yes' if c.primary_document else 'no'}")
    for camp in ("media", "institutional", "retail"):
        docs = c.camp_documents.get(camp, [])
        if docs:
            print(f"  [{camp}] {docs[0][:150]}")
