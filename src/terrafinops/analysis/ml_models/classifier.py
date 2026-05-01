"""ML-based resource cost classifier and anomaly detector.

Uses scikit-learn with synthetic training data (no external dataset needed):
- RandomForestClassifier → classify resources as overprovisioned/well-sized/etc.
- IsolationForest → detect anomalous cost outliers

Gracefully degrades if scikit-learn is not available.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any

import structlog

from terrafinops.analysis.ml_models.feature_extractor import ResourceFeatures

logger = structlog.get_logger(__name__)

LABELS = ["overprovisioned", "well-sized", "underprovisioned", "cost-risk"]

# Label → human-readable explanation
LABEL_EXPLANATIONS = {
    "overprovisioned": (
        "Resource appears oversized relative to its configuration profile. "
        "Consider rightsizing to a smaller instance type."
    ),
    "well-sized": (
        "Resource configuration appears appropriately sized based on "
        "monitoring, tagging, and instance type selection patterns."
    ),
    "underprovisioned": (
        "Resource shows signs of being undersized — may cause performance "
        "issues or indicate missing auto-scaling configuration."
    ),
    "cost-risk": (
        "Resource has configuration patterns associated with cost explosion: "
        "publicly accessible DB, disabled backups, unlimited Lambda concurrency, "
        "or very wide ASG scaling range."
    ),
}


@dataclass
class ClassificationResult:
    """ML classification output for a single resource."""

    resource_id: str
    label: str  # overprovisioned | well-sized | underprovisioned | cost-risk
    confidence: float  # 0.0-1.0
    explanation: str
    feature_importances: dict[str, float] = field(default_factory=dict)


@dataclass
class AnomalyResult:
    """Anomaly detection result for a resource."""

    resource_id: str
    is_anomaly: bool
    anomaly_score: float  # Higher = more anomalous (0.0-1.0)
    estimated_waste_usd: float = 0.0  # Estimated monthly waste if anomaly


def _make_synthetic_training_data(
    n_samples: int = 500,
) -> tuple[list[list[float]], list[str]]:
    """Generate synthetic training data using rule-based heuristics.

    No external dataset needed — we generate representative examples
    for each label class based on domain knowledge.
    """
    rng = random.Random(42)
    X: list[list[float]] = []
    y: list[str] = []

    for _ in range(n_samples // 4):
        # overprovisioned: large instance, missing tags, no monitoring
        X.append(
            [
                rng.uniform(0.65, 1.0),  # large instance
                rng.uniform(0.3, 0.8),  # mid-high cost family
                0.0,  # missing required tags
                rng.uniform(0.0, 0.5),  # partial tags
                rng.choice([0.0, 1.0]),  # any env
                0.0,  # monitoring off
                rng.choice([0.0, 1.0]),  # encrypted or not
                0.0,  # not public
                rng.choice([0.0, 1.0]),  # deletion protection varied
                1.0,  # backup on
                0.0,  # no lifecycle
                rng.choice([0.0, 1.0]),  # multi-az
                rng.uniform(1.0, 3.0),  # moderate ASG ratio
                rng.uniform(0.0, 0.3),  # small scale
                0.0,  # no Lambda memory
                0.0,
                0.0,
                0.0,  # no Lambda features
            ]
        )
        y.append("overprovisioned")

    for _ in range(n_samples // 4):
        # well-sized: appropriate instance, all tags, monitoring on
        X.append(
            [
                rng.uniform(0.1, 0.45),  # small-medium instance
                rng.uniform(0.1, 0.5),  # budget-friendly family
                1.0,  # all required tags
                1.0,  # complete tagging
                rng.choice([0.0, 1.0]),  # any env
                1.0,  # monitoring on
                1.0,  # encrypted
                0.0,  # not public
                1.0,  # deletion protection
                1.0,  # backup on
                1.0,  # lifecycle policy
                rng.choice([0.0, 1.0]),  # multi-az
                rng.uniform(1.5, 4.0),  # reasonable ASG ratio
                rng.uniform(0.0, 0.15),  # controlled scale
                0.0,
                0.0,
                0.0,
                0.0,
            ]
        )
        y.append("well-sized")

    for _ in range(n_samples // 4):
        # underprovisioned: tiny instances, min_size 0, no autoscaling buffer
        X.append(
            [
                rng.uniform(0.0, 0.15),  # nano/micro instance
                rng.uniform(0.0, 0.2),  # cheapest families
                rng.choice([0.0, 1.0]),  # tags varied
                rng.uniform(0.0, 1.0),  # tags varied
                1.0,  # likely production
                rng.choice([0.0, 1.0]),  # monitoring varied
                rng.choice([0.0, 1.0]),
                0.0,
                0.0,  # no deletion protection
                rng.choice([0.0, 1.0]),
                0.0,
                0.0,  # single-AZ
                rng.uniform(0.0, 1.5),  # ASG ratio ≤ 1 or no ASG
                rng.uniform(0.0, 0.05),  # very small max scale
                0.0,
                0.0,
                0.0,
                0.0,
            ]
        )
        y.append("underprovisioned")

    for _ in range(n_samples // 4):
        # cost-risk: public RDS, no backup, huge Lambda, wide ASG range
        X.append(
            [
                rng.uniform(0.3, 0.9),  # varied size
                rng.uniform(0.3, 1.0),  # varied family
                rng.choice([0.0, 1.0]),
                rng.uniform(0.0, 0.8),
                1.0,  # production
                0.0,  # monitoring off
                0.0,  # not encrypted
                1.0,  # publicly accessible!
                0.0,  # no deletion protection
                0.0,  # backup disabled!
                0.0,
                0.0,  # single-AZ
                rng.uniform(10.0, 50.0),  # very wide ASG
                rng.uniform(0.3, 1.0),  # large max scale
                rng.uniform(0.5, 2.0),  # high Lambda memory
                rng.uniform(0.1, 0.25),  # long timeout
                rng.uniform(0.05, 0.5),  # high memory*timeout
                0.0,  # no concurrency limit
            ]
        )
        y.append("cost-risk")

    # Shuffle
    combined = list(zip(X, y))
    rng.shuffle(combined)
    X_shuffled, y_shuffled = zip(*combined)
    return list(X_shuffled), list(y_shuffled)


class ResourceClassifier:
    """RandomForest-based resource cost pattern classifier."""

    def __init__(self) -> None:
        self.logger = structlog.get_logger(__name__)
        self._model: Any = None
        self._is_trained = False
        self._train_on_init()

    def _train_on_init(self) -> None:
        """Train the model with synthetic data at initialization."""
        try:
            import numpy as np
            from sklearn.ensemble import RandomForestClassifier
            from sklearn.preprocessing import StandardScaler

            X_raw, y = _make_synthetic_training_data(n_samples=600)
            X = np.array(X_raw)

            self._scaler = StandardScaler()
            X_scaled = self._scaler.fit_transform(X)

            self._model = RandomForestClassifier(
                n_estimators=100,
                max_depth=8,
                random_state=42,
                class_weight="balanced",
            )
            self._model.fit(X_scaled, y)
            self._is_trained = True
            self.logger.info(
                "ml_classifier_trained",
                n_samples=len(X),
                n_features=X.shape[1],
                classes=list(self._model.classes_),
            )
        except ImportError:
            self.logger.warning(
                "scikit_learn_not_available",
                message="Install scikit-learn for ML classification",
            )
        except Exception as e:
            self.logger.error("ml_training_error", error=str(e))

    def predict(self, features: list[ResourceFeatures]) -> list[ClassificationResult]:
        """Classify resources — falls back to rule-based if sklearn unavailable."""
        if not features:
            return []

        if not self._is_trained:
            return [self._rule_based_fallback(f) for f in features]

        try:
            import numpy as np

            X = np.array([f.to_vector() for f in features])
            X_scaled = self._scaler.transform(X)

            predictions = self._model.predict(X_scaled)
            probabilities = self._model.predict_proba(X_scaled)
            feature_importances = dict(
                zip(ResourceFeatures.feature_names(), self._model.feature_importances_)
            )

            results = []
            for feat, pred, probs in zip(features, predictions, probabilities):
                confidence = float(max(probs))
                results.append(
                    ClassificationResult(
                        resource_id=feat.resource_id,
                        label=str(pred),
                        confidence=confidence,
                        explanation=LABEL_EXPLANATIONS.get(str(pred), ""),
                        feature_importances={
                            k: round(v, 4) for k, v in feature_importances.items()
                        },
                    )
                )
            return results

        except Exception as e:
            self.logger.error("ml_prediction_error", error=str(e))
            return [self._rule_based_fallback(f) for f in features]

    def _rule_based_fallback(self, f: ResourceFeatures) -> ClassificationResult:
        """Rule-based classification when sklearn is unavailable."""
        if f.rule_based_risk_score >= 0.5:
            label = "cost-risk"
        elif f.normalized_instance_size >= 0.75 and not f.has_all_required_tags:
            label = "overprovisioned"
        elif f.normalized_instance_size <= 0.15 and f.is_production:
            label = "underprovisioned"
        else:
            label = "well-sized"

        return ClassificationResult(
            resource_id=f.resource_id,
            label=label,
            confidence=0.70,
            explanation=LABEL_EXPLANATIONS.get(label, ""),
        )


class CostAnomalyDetector:
    """IsolationForest-based anomaly detection for cost outliers."""

    def __init__(self, contamination: float = 0.1) -> None:
        self.contamination = contamination
        self.logger = structlog.get_logger(__name__)
        self._model: Any = None

    def fit_predict(
        self,
        features: list[ResourceFeatures],
        monthly_costs: dict[str, float] | None = None,
    ) -> list[AnomalyResult]:
        """Detect anomalous resources using IsolationForest.

        Args:
            features: Feature vectors for each resource
            monthly_costs: Optional mapping resource_id → monthly_cost_usd
        """
        if not features:
            return []

        if len(features) < 3:
            # Not enough samples for meaningful anomaly detection
            return [
                AnomalyResult(
                    resource_id=f.resource_id, is_anomaly=False, anomaly_score=0.0
                )
                for f in features
            ]

        try:
            import numpy as np
            from sklearn.ensemble import IsolationForest
            from sklearn.preprocessing import StandardScaler

            X = np.array([f.to_vector() for f in features])
            scaler = StandardScaler()
            X_scaled = scaler.fit_transform(X)

            model = IsolationForest(
                n_estimators=100,
                contamination=self.contamination,
                random_state=42,
            )
            predictions = model.fit_predict(X_scaled)  # -1 = anomaly, 1 = normal
            scores = model.score_samples(X_scaled)  # More negative = more anomalous

            # Normalize scores to 0.0-1.0 (higher = more anomalous)
            min_score, max_score = scores.min(), scores.max()
            score_range = max_score - min_score if max_score != min_score else 1.0
            normalized = [(max_score - s) / score_range for s in scores]

            results = []
            for feat, pred, norm_score in zip(features, predictions, normalized):
                is_anomaly = pred == -1
                cost = (monthly_costs or {}).get(feat.resource_id, 0.0)
                waste = cost * norm_score * 0.3 if is_anomaly else 0.0
                results.append(
                    AnomalyResult(
                        resource_id=feat.resource_id,
                        is_anomaly=is_anomaly,
                        anomaly_score=round(float(norm_score), 4),
                        estimated_waste_usd=round(waste, 2),
                    )
                )

            anomaly_count = sum(1 for r in results if r.is_anomaly)
            self.logger.info(
                "anomaly_detection_complete",
                total=len(results),
                anomalies=anomaly_count,
            )
            return results

        except ImportError:
            self.logger.warning("sklearn_not_available_for_anomaly")
            return self._rule_based_anomalies(features, monthly_costs)
        except Exception as e:
            self.logger.error("anomaly_detection_error", error=str(e))
            return [
                AnomalyResult(
                    resource_id=f.resource_id, is_anomaly=False, anomaly_score=0.0
                )
                for f in features
            ]

    def _rule_based_anomalies(
        self,
        features: list[ResourceFeatures],
        monthly_costs: dict[str, float] | None,
    ) -> list[AnomalyResult]:
        """Simple rule-based fallback for anomaly detection."""
        results = []
        for feat in features:
            is_anomaly = feat.rule_based_risk_score >= 0.6
            cost = (monthly_costs or {}).get(feat.resource_id, 0.0)
            waste = cost * 0.3 if is_anomaly else 0.0
            results.append(
                AnomalyResult(
                    resource_id=feat.resource_id,
                    is_anomaly=is_anomaly,
                    anomaly_score=feat.rule_based_risk_score,
                    estimated_waste_usd=round(waste, 2),
                )
            )
        return results
