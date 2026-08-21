"""
Model card generation.

Every model in UFIS-X produces a model card on training. The card captures:
  - Purpose, training data, performance
  - Known limitations & misuse warnings
  - Fairness considerations
  - Macro regime calibration

Cards are markdown for portability and Quarto-rendering.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from src.utils.config import resolve_path
from src.utils.logging_setup import get_logger
from src.utils.schemas import ModelCard

logger = get_logger(__name__)


_MODEL_CARD_TEMPLATE = """# Model Card — {name} (v{version})

**Generated**: {generated_at}

---

## Purpose

{purpose}

## Intended Use

{intended_use}

## Training Data

{training_data}

## Performance Metrics

{metrics_table}

## Known Limitations

{limitations}

## Macro Regime Calibration

This model operates inside UFIS-X with the Adaptive Context Layer.
Decision thresholds are dynamically adjusted by regime:

| Regime | Threshold Tightening | Recommendation |
|---|---|---|
| carry_on | 0% | Standard posture |
| carry_stress | 5% | Tighten approvals; defensive tilt |
| carry_unwind | 10% | Escalate borderline cases |
| fiscal_crisis | 15% | Reject borderline; reduce exposure |

## Fairness & Misuse

- This model is for institutional decision *support*, not autonomous action.
- All decisions must be reviewable by a human risk officer.
- Demographic disparate-impact monitoring is the responsibility of the operating institution.
- Not suitable for jurisdictions where automated credit decisions are disallowed.

## Versioning

- Last trained: {generated_at}
- Source: UFIS-X v4 platform, `src/banking/credit_model.py`
- Persistence: `artifacts/models/{name}/`

---

*This card was auto-generated. Update via the trainer's `_persist()` flow.*
"""


def _format_metrics(metrics: dict[str, float]) -> str:
    if not metrics:
        return "_No metrics recorded._"
    rows = ["| Metric | Value |", "|---|---|"]
    for k, v in metrics.items():
        rows.append(f"| {k} | {v:.4f} |" if isinstance(v, (int, float)) else f"| {k} | {v} |")
    return "\n".join(rows)


def _format_limitations(limitations: list[str]) -> str:
    if not limitations:
        return "_None documented._"
    return "\n".join(f"- {l}" for l in limitations)


def generate_model_card(card: ModelCard) -> str:
    return _MODEL_CARD_TEMPLATE.format(
        name=card.name,
        version=card.version,
        generated_at=card.last_updated.strftime("%Y-%m-%d %H:%M:%S"),
        purpose=card.purpose,
        intended_use=card.intended_use,
        training_data=card.training_data,
        metrics_table=_format_metrics(card.metrics),
        limitations=_format_limitations(card.limitations),
    )


def write_model_card(card: ModelCard, output_dir: str | Path | None = None) -> Path:
    if output_dir is None:
        output_dir = resolve_path("reports/model_cards")
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{card.name}_v{card.version}.md"
    content = generate_model_card(card)
    out_path.write_text(content)
    logger.info("Model card written to %s", out_path)
    return out_path


# ---------------------------------------------------------------------------
def standard_credit_model_card(metrics: dict[str, float], version: str = "4.0.0") -> ModelCard:
    """The canonical card for the UFIS-X credit risk model."""
    return ModelCard(
        name="credit_risk_lgbm",
        version=version,
        purpose=(
            "Predicts the probability of default for individual borrowers, "
            "augmented with Japan macro regime indicators. The macro features "
            "(macro_regime_idx, carry_stress_score) enable the model to "
            "learn regime-conditional risk patterns that pure borrower-feature "
            "models miss during systemic stress."
        ),
        training_data=(
            "Borrower-level credit application data. In MVP demo, synthetic "
            "data with a known data-generating process where default rates are "
            "explicitly conditional on macro regime. Production deployments "
            "should use Home Credit Default Risk or institutional credit history."
        ),
        metrics=metrics,
        limitations=[
            "Calibration relies on synthetic data in MVP; recalibrate before production use",
            "Macro features are derived from a 4-state classifier — labels are categorical, not continuous",
            "Does not include behavioural features (account history, utilisation trends over time)",
            "Trained on a single point-in-time snapshot; vintage analysis not yet implemented",
            "No demographic fairness audit performed — operating institution must conduct one",
        ],
        intended_use=(
            "Institutional credit underwriting decision support. Outputs must be "
            "reviewed by a qualified underwriter and combined with the ACL's "
            "regime-adjusted thresholds. Not for autonomous decisioning."
        ),
        last_updated=datetime.now(),
    )
