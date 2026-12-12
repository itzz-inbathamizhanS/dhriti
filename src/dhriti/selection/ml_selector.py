"""ML-based repair operator selector for DHṚTI.

Supports multiple classical ML model families (Random Forest, Extra Trees,
Histogram Gradient Boosting, Multi-Layer Perceptron, Logistic Regression)
trained on 32-dimensional circuit-structural and SBFL fault vectors.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import numpy as np
from sklearn.ensemble import (
    ExtraTreesClassifier,
    HistGradientBoostingClassifier,
    RandomForestClassifier,
)
from sklearn.linear_model import LogisticRegression
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import LabelEncoder, StandardScaler

from dhriti.core.fault import FaultFeatureVector, RepairOperator
from dhriti.selection.selector import RepairSelector


def _build_classifier(
    model_type: str,
    n_estimators: int,
    max_depth: Optional[int],
    random_state: int,
):
    """Instantiate a scikit-learn classifier by model family name."""
    if model_type == "random_forest":
        return RandomForestClassifier(
            n_estimators=n_estimators,
            max_depth=max_depth,
            class_weight="balanced_subsample",
            random_state=random_state,
            n_jobs=-1,
        )
    if model_type == "extra_trees":
        return ExtraTreesClassifier(
            n_estimators=n_estimators,
            max_depth=max_depth,
            class_weight="balanced_subsample",
            random_state=random_state,
            n_jobs=-1,
        )
    if model_type == "hist_gb":
        return HistGradientBoostingClassifier(
            max_iter=max(100, n_estimators),
            max_depth=max_depth,
            class_weight="balanced",
            random_state=random_state,
        )
    if model_type == "mlp":
        return Pipeline([
            ("scaler", StandardScaler()),
            ("clf", MLPClassifier(
                hidden_layer_sizes=(128, 64),
                max_iter=400,
                early_stopping=True,
                random_state=random_state,
            )),
        ])
    if model_type == "logistic":
        return Pipeline([
            ("scaler", StandardScaler()),
            ("clf", LogisticRegression(
                max_iter=1000,
                class_weight="balanced",
                random_state=random_state,
            )),
        ])
    raise ValueError(f"Unsupported model_type: {model_type}")


class MLRepairSelector(RepairSelector):
    """Supervised ML-based repair operator selector."""

    SUPPORTED_MODELS = (
        "random_forest",
        "extra_trees",
        "hist_gb",
        "mlp",
        "logistic",
    )

    def __init__(
        self,
        model_type: str = "random_forest",
        n_estimators: int = 200,
        max_depth: Optional[int] = None,
        random_state: int = 42,
    ):
        self.model_type = model_type
        self.n_estimators = n_estimators
        self.max_depth = max_depth
        self.random_state = random_state

        self._model = _build_classifier(
            model_type=model_type,
            n_estimators=n_estimators,
            max_depth=max_depth,
            random_state=random_state,
        )
        self._label_encoder = LabelEncoder()
        self._is_trained = False

    def train(
        self,
        features: list[FaultFeatureVector],
        labels: list[RepairOperator],
    ) -> dict[str, float]:
        """Train the classifier on labeled fault feature vectors."""
        X = np.array([f.to_array() for f in features], dtype=float)
        y_str = [op.value for op in labels]
        y = self._label_encoder.fit_transform(y_str)

        self._model.fit(X, y)
        self._is_trained = True

        train_acc = float(self._model.score(X, y))
        return {
            "model_type": self.model_type,
            "train_accuracy": train_acc,
            "n_samples": len(features),
            "n_features": int(X.shape[1]),
            "n_classes": int(len(self._label_encoder.classes_)),
        }

    def select(
        self, features: FaultFeatureVector
    ) -> list[tuple[RepairOperator, float]]:
        """Predict repair operators ranked by descending probability."""
        if not self._is_trained:
            raise RuntimeError("MLRepairSelector has not been trained. Call train() first.")

        X = np.array([features.to_array()], dtype=float)
        probabilities = self._model.predict_proba(X)[0]

        seen_ops: set[RepairOperator] = set()
        results: list[tuple[RepairOperator, float]] = []
        for idx, prob in enumerate(probabilities):
            label_str = self._label_encoder.inverse_transform([idx])[0]
            op = RepairOperator(label_str)
            seen_ops.add(op)
            results.append((op, float(prob)))

        for op in RepairOperator:
            if op not in seen_ops:
                results.append((op, 0.0))

        results.sort(key=lambda x: x[1], reverse=True)
        return results

    def feature_importances(self) -> dict[str, float]:
        """Return feature importances when supported by the underlying model."""
        if not self._is_trained:
            raise RuntimeError("Model not trained.")

        names = FaultFeatureVector.feature_names()
        if hasattr(self._model, "feature_importances_"):
            importances = self._model.feature_importances_
            return dict(zip(names, [float(v) for v in importances]))
        return {name: 0.0 for name in names}

    def name(self) -> str:
        return f"ml_{self.model_type}"

    def save(self, path: Path) -> None:
        """Save trained model and label encoder to disk."""
        import joblib

        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(
            {
                "model": self._model,
                "encoder": self._label_encoder,
                "model_type": self.model_type,
            },
            path,
        )

    def load(self, path: Path) -> None:
        """Load trained model and label encoder from disk."""
        import joblib

        data = joblib.load(path)
        self._model = data["model"]
        self._label_encoder = data["encoder"]
        self.model_type = data.get("model_type", "random_forest")
        self._is_trained = True
