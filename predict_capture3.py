"""Classify an existing flow CSV with trusted local scikit-learn artifacts."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from joblib import load


def selected_features(frame, scaler, selector=None):
    """Match the training schema, including the order of the scaler inputs."""
    names = getattr(scaler, "feature_names_in_", None)
    if names is None:
        if selector is None:
            raise ValueError(
                "A selector is required for a scaler without feature names."
            )
        positions = selector.get_support(indices=True)
        training_names = getattr(selector, "feature_names_in_", None)
        if training_names is None:
            numeric = frame.select_dtypes(include=[np.number])
            expected = selector.n_features_in_
            if numeric.shape[1] != expected:
                raise ValueError(
                    f"Expected {expected} numeric columns in training order."
                )
            selected = numeric.iloc[:, positions]
            return selected.replace([np.inf, -np.inf], np.nan).fillna(0).to_numpy()
        names = np.asarray(training_names)[positions]

    # Flow exporters sometimes put spaces around CSV headers.
    lookup = {}
    for column in frame.columns:
        key = column.strip()
        if key in lookup:
            raise ValueError(f"Ambiguous input column: {key}")
        lookup[key] = column
    missing = [name for name in names if name.strip() not in lookup]
    if missing:
        raise ValueError("Missing required features: " + ", ".join(missing))
    features = frame.loc[:, [lookup[name.strip()] for name in names]].copy()
    features.columns = names
    features = features.apply(pd.to_numeric, errors="raise")
    features = features.replace([np.inf, -np.inf], np.nan).fillna(0)
    if not hasattr(scaler, "feature_names_in_"):
        return features.to_numpy()
    return features


def predict(source, destination, model_dir):
    if source.resolve() == destination.resolve() or (
        destination.exists() and source.samefile(destination)
    ):
        raise ValueError("Input and output CSV paths must be different.")
    frame = pd.read_csv(source)
    if frame.empty:
        raise ValueError("The input CSV has no flow rows.")
    scaler = load(model_dir / "ddos_full_scaler_20.joblib")
    selector = None
    if not hasattr(scaler, "feature_names_in_"):
        selector = load(model_dir / "ddos_full_selector_20.joblib")
    features = selected_features(frame, scaler, selector)
    model = load(model_dir / "ddos_full_gb_20.joblib")
    frame["Prediction"] = model.predict(scaler.transform(features))
    destination.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(destination, index=False)
    return frame["Prediction"].value_counts()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "input", type=Path, nargs="?", default=Path("capture3_flows.csv")
    )
    parser.add_argument(
        "output", type=Path, nargs="?", default=Path("capture3_flows_with_pred.csv")
    )
    parser.add_argument(
        "--model-dir",
        type=Path,
        default=Path(__file__).resolve().parent / "outputs",
        help="Directory holding the trusted ddos_full model artifacts",
    )
    args = parser.parse_args()
    try:
        counts = predict(args.input, args.output, args.model_dir)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(f"Saved predictions to {args.output}")
    print(counts)


if __name__ == "__main__":
    main()
