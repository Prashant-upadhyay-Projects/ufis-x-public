# Data directory: provenance and disclosure

This directory holds two categories of data with very different status.
Confusing them is the single most dangerous class of error in this system,
so they are separated by convention, by code, and by test.

---

## 1. Synthetic fixtures: everything under `sample_*` and `trial_snapshot/`

**Every file in these folders is generated test data. None of it is real.**

| Folder | Contents | Status |
|---|---|---|
| `sample_news/` | Wire-style market copy | Synthetic |
| `sample_social/` | Retail-forum-style posts | Synthetic |
| `sample_calls/` | Earnings-call transcript excerpts | Synthetic |
| `sample_filings/` | 10-Q risk-factor excerpts | Synthetic |
| `sample_macro/` | Macro releases, yields, regime states | Synthetic |
| `sample_book.csv` | An illustrative portfolio book | Synthetic |
| `trial_snapshot/` | A fixed offline scenario (Aug-2024 carry unwind) | Synthetic |

These exist so the pipeline can be exercised deterministically with no
network access and no API key. They are written to imitate the *genre* of
each document type (the register, structure and vocabulary a friction
engine has to cope with), because that is what the engines are scored on.

### The disclosure banner

Every fixture `.txt` file begins with a single line:

```
[SYNTHETIC-FIXTURE] Generated test data authored for this repository. ...
```

This means no fixture can be mistaken for a genuine publication even if it
is read on its own or copied out of the repository.

**The banner is stripped at ingest** by
`UnstructuredIngestor._strip_fixture_banner`. This is deliberate. Several
friction engines normalise by document length, so an ingested banner would
perturb every score and silently move the snapshot regression baseline.
Stripping keeps the disclosure visible to human readers and invisible to
the pipeline: the corpus the engines see is byte-identical to the
un-bannered original.

Both halves of that invariant are enforced by
`tests/unit/test_fixture_provenance.py`.

### Note on organisation names inside fixture text

Some fixture bodies carry a masthead line such as `REUTERS — Late October
2024 — Markets`. This is genre imitation in clearly-labelled test data. It
is **not** a claim of authorship, affiliation, endorsement, or sourcing,
and no text in these files was taken from the named organisation. The
banner on line 1 of every such file states this explicitly.

### Note on source labels

The fixture folders are mapped to **generic tier labels**
(`wire_service`, `social_forum`) rather than real outlet names, so nothing
in the corpus is *labelled* as published by an organisation that did not
publish it.

Real outlet names do remain in
`InformationDecayEngine.DEFAULT_SOURCE_QUALITY`. That table is a
publisher-reputation prior applied to **live** documents whose publisher is
genuinely known (the RSS corpus in live mode). The generic tiers carry
identical weights (`wire_service` = 0.85, matching `reuters`/`ft`;
`social_forum` = 0.35, matching `reddit`), so the relabelling changed no
score. That equality is asserted in the test suite.

---

## 2. Real fetched data: everything under `raw/`, `processed/`, `features/`, `embeddings/`

**These folders are gitignored and never committed.** They hold data
fetched from FRED, Yahoo Finance and OECD at runtime, cached as parquet.

Real and synthetic data must never become indistinguishable on disk. An
earlier version of the ingestion layer had exactly that defect: both
fetchers fell back to synthetic data on failure and wrote it to the *same*
parquet path, unmarked, making it real forever after. The fix is
`src/ingestion/provenance.py`: sidecar provenance markers, sanity ranges,
a `DataProvenanceError`, and `strict=True` on both fetchers.

Audit the cache at any time:

```bash
python tools/audit_data_provenance.py
```

**If you add or change a FRED key, clear `data/raw/fred` and
`data/raw/market` first.** The cache key is series plus date-range, so a
stale synthetic entry will otherwise be reused silently.

---

## Rule of thumb

If a number is going into a claim, it came from `raw/` or `processed/` with
`strict=True` and `walk_forward=True`. If it came from `sample_*`, it is a
demonstration, not a measurement.
