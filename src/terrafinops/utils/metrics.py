"""Prometheus metrics for TerraFinOps Intelligence.

Exposes key FinOps metrics via prometheus_client for scraping by
Prometheus, Grafana, or CloudWatch Agent.
"""

from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Generator

import structlog

logger = structlog.get_logger(__name__)

# ──────────────────────────────────────────────────────────────────────────── #
# Lazy-initialized metrics (avoids import errors if prometheus_client missing) #
# ──────────────────────────────────────────────────────────────────────────── #

_metrics_initialized = False
_registry = None

# These are module-level None until _init_metrics() is called
ANALYSIS_COUNT = None
MONTHLY_COST = None
RISK_SCORE = None
FINDINGS_TOTAL = None
SAVINGS_OPPORTUNITY = None
ANALYSIS_DURATION = None
ANOMALY_COUNT = None
ML_CLASSIFICATIONS = None
CARBON_KG_CO2 = None


def _init_metrics() -> bool:
    """Initialize prometheus_client metrics. Returns True if successful."""
    global _metrics_initialized, _registry
    global ANALYSIS_COUNT, MONTHLY_COST, RISK_SCORE, FINDINGS_TOTAL
    global SAVINGS_OPPORTUNITY, ANALYSIS_DURATION, ANOMALY_COUNT
    global ML_CLASSIFICATIONS, CARBON_KG_CO2

    if _metrics_initialized:
        return True

    try:
        from prometheus_client import (
            CollectorRegistry,
            Counter,
            Gauge,
            Histogram,
            REGISTRY,
        )

        # Use default registry unless running tests (avoid duplicate registration)
        try:
            ANALYSIS_COUNT = Counter(
                "tfi_analyses_total",
                "Total number of infrastructure analyses performed",
                ["provider"],
            )
            MONTHLY_COST = Gauge(
                "tfi_estimated_monthly_cost_usd",
                "Estimated monthly infrastructure cost in USD",
                ["region", "provider"],
            )
            RISK_SCORE = Gauge(
                "tfi_risk_score",
                "Infrastructure risk score (0-100, higher = riskier)",
            )
            FINDINGS_TOTAL = Gauge(
                "tfi_findings_total",
                "Total number of risk findings by severity",
                ["level"],
            )
            SAVINGS_OPPORTUNITY = Gauge(
                "tfi_savings_opportunity_usd",
                "Estimated monthly savings opportunity in USD",
            )
            ANALYSIS_DURATION = Histogram(
                "tfi_analysis_duration_seconds",
                "Time taken to complete a full infrastructure analysis",
                buckets=[0.1, 0.5, 1.0, 2.0, 5.0, 10.0, 30.0],
            )
            ANOMALY_COUNT = Gauge(
                "tfi_anomalies_detected_total",
                "Number of cost anomalies detected by ML model",
            )
            ML_CLASSIFICATIONS = Counter(
                "tfi_ml_classifications_total",
                "ML classifier predictions by label",
                ["label"],
            )
            CARBON_KG_CO2 = Gauge(
                "tfi_carbon_kg_co2_per_month",
                "Estimated monthly carbon footprint in kg CO2",
                ["region"],
            )
            _metrics_initialized = True
            logger.info("prometheus_metrics_initialized")
            return True

        except Exception:
            # Already registered (happens in tests with multiple imports)
            _metrics_initialized = True
            return True

    except ImportError:
        logger.warning(
            "prometheus_client_not_available",
            message="Install prometheus-client for metrics support",
        )
        return False


def record_analysis(
    estimate: object,
    risk_report: object,
    recommendations: object | None = None,
    region: str = "us-east-1",
    provider: str = "aws",
) -> None:
    """Record metrics after completing an infrastructure analysis."""
    if not _init_metrics() or ANALYSIS_COUNT is None:
        return

    try:
        # Increment analysis counter
        ANALYSIS_COUNT.labels(provider=provider).inc()  # type: ignore[union-attr]

        # Record cost
        total_cost = getattr(estimate, "total_monthly_usd", 0.0)
        MONTHLY_COST.labels(region=region, provider=provider).set(total_cost)  # type: ignore[union-attr]

        # Record risk score
        risk_score_val = getattr(risk_report, "total_score", 0)
        RISK_SCORE.set(risk_score_val)  # type: ignore[union-attr]

        # Record findings by level
        findings = getattr(risk_report, "findings", [])
        level_counts: dict[str, int] = {}
        for finding in findings:
            level = str(getattr(finding, "level", "unknown")).lower()
            level_counts[level] = level_counts.get(level, 0) + 1

        for level, count in level_counts.items():
            FINDINGS_TOTAL.labels(level=level).set(count)  # type: ignore[union-attr]

        # Record savings opportunity
        if recommendations is not None:
            sorted_recs = getattr(recommendations, "sorted_by_roi", lambda: [])()
            total_savings = sum(
                getattr(r, "estimated_monthly_savings_usd", 0.0)
                for r in sorted_recs
            )
            SAVINGS_OPPORTUNITY.set(total_savings)  # type: ignore[union-attr]

        logger.debug(
            "metrics_recorded",
            cost_usd=total_cost,
            risk_score=risk_score_val,
            findings=len(findings),
        )

    except Exception as e:
        logger.warning("metrics_record_error", error=str(e))


def record_ml_results(
    classifications: list[object],
    anomalies: list[object],
) -> None:
    """Record ML classifier and anomaly detection metrics."""
    if not _init_metrics() or ML_CLASSIFICATIONS is None:
        return

    try:
        label_counts: dict[str, int] = {}
        for c in classifications:
            label = str(getattr(c, "label", "unknown"))
            label_counts[label] = label_counts.get(label, 0) + 1

        for label, count in label_counts.items():
            ML_CLASSIFICATIONS.labels(label=label).inc(count)  # type: ignore[union-attr]

        anomaly_count = sum(1 for a in anomalies if getattr(a, "is_anomaly", False))
        if ANOMALY_COUNT is not None:
            ANOMALY_COUNT.set(anomaly_count)  # type: ignore[union-attr]

    except Exception as e:
        logger.warning("ml_metrics_record_error", error=str(e))


def record_carbon(carbon_report: object, region: str = "us-east-1") -> None:
    """Record carbon footprint metric."""
    if not _init_metrics() or CARBON_KG_CO2 is None:
        return

    try:
        kg_co2 = getattr(carbon_report, "total_kg_co2_per_month", 0.0)
        CARBON_KG_CO2.labels(region=region).set(kg_co2)  # type: ignore[union-attr]
    except Exception as e:
        logger.warning("carbon_metrics_record_error", error=str(e))


@contextmanager
def analysis_timer() -> Generator[None, None, None]:
    """Context manager to time an analysis and record to histogram."""
    start = time.monotonic()
    try:
        yield
    finally:
        duration = time.monotonic() - start
        if _init_metrics() and ANALYSIS_DURATION is not None:
            try:
                ANALYSIS_DURATION.observe(duration)  # type: ignore[union-attr]
            except Exception:
                pass


def get_metrics_output() -> tuple[bytes, str]:
    """Return prometheus metrics output as (content, content_type)."""
    try:
        from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
        _init_metrics()
        return generate_latest(), CONTENT_TYPE_LATEST
    except ImportError:
        return b"# prometheus_client not installed\n", "text/plain"
    except Exception as e:
        return f"# Error generating metrics: {e}\n".encode(), "text/plain"
