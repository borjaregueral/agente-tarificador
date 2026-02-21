from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import GammaRegressor, PoissonRegressor
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
import joblib


MODEL_DIR = Path("data/synth/model")
MODEL_DIR.mkdir(parents=True, exist_ok=True)


def synth_data(n: int = 5000, seed: int = 42) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    df = pd.DataFrame(
        {
            "driver_age": rng.integers(18, 75, size=n),
            "years_license": rng.integers(0, 50, size=n),
            "postal_zone": rng.choice(["A", "B", "C", "D"], size=n),
            "annual_mileage": rng.integers(5000, 40000, size=n),
            "vehicle_age": rng.integers(0, 20, size=n),
            "vehicle_segment": rng.choice(["A", "B", "C", "SUV"], size=n),
            "fuel_type": rng.choice(["gasoline", "diesel", "hybrid", "ev"], size=n),
            "emissions_band": rng.choice(["A", "B", "C", "D"], size=n),
            "claims_count_last3y": rng.integers(0, 6, size=n),
            "loyalty_tier": rng.choice(["standard", "silver", "gold"], size=n),
            "garage_profile": rng.choice(["street", "private"], size=n),
            "usage_type": rng.choice(["personal", "commute"], size=n),
            "payment_frequency": rng.choice(["annual", "semiannual", "monthly"], size=n),
        }
    )
    base_rate = (
        0.05
        + df["claims_count_last3y"] * 0.04
        + (df["vehicle_age"] / 100)
        + (df["annual_mileage"] / 200000)
    )
    freq = rng.poisson(lam=base_rate)
    sev_base = 800 + (df["vehicle_segment"].map({"A": 200, "B": 300, "C": 400, "SUV": 600}))
    sev = rng.lognormal(mean=np.log(sev_base), sigma=0.4)
    df["claim_frequency"] = freq
    df["claim_severity"] = sev
    return df


def train_models(df: pd.DataFrame) -> None:
    features = df.drop(columns=["claim_frequency", "claim_severity"])
    freq_target = df["claim_frequency"]
    sev_target = df["claim_severity"]

    cat_cols = [
        "postal_zone",
        "vehicle_segment",
        "fuel_type",
        "emissions_band",
        "loyalty_tier",
        "garage_profile",
        "usage_type",
        "payment_frequency",
    ]
    num_cols = [c for c in features.columns if c not in cat_cols]

    pre = ColumnTransformer(
        [
            ("num", StandardScaler(), num_cols),
            ("cat", OneHotEncoder(handle_unknown="ignore"), cat_cols),
        ]
    )

    freq_model = Pipeline(
        [
            ("pre", pre),
            ("model", PoissonRegressor(alpha=0.001, max_iter=300)),
        ]
    )
    sev_model = Pipeline(
        [
            ("pre", pre),
            ("model", GammaRegressor(alpha=0.001, max_iter=300)),
        ]
    )

    freq_model.fit(features, freq_target)
    sev_model.fit(features, sev_target)

    joblib.dump(freq_model, MODEL_DIR / "freq_model.joblib")
    joblib.dump(sev_model, MODEL_DIR / "sev_model.joblib")
    (MODEL_DIR / "model_meta.json").write_text(
        json.dumps({"model_version": "v1", "rows": len(df)}, indent=2)
    )


def main() -> None:
    df = synth_data()
    train_models(df)
    print("Model artifacts saved to data/synth/model")


if __name__ == "__main__":
    main()
