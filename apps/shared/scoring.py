from __future__ import annotations

from pathlib import Path
from typing import Any
import logging

import joblib
import pandas as pd

from apps.shared.spanish_tariff_model import calculate_spanish_tariff
from apps.shared.config_loader import get_config_loader

MODEL_DIR = Path("data/synth/model")
FREQ_MODEL = MODEL_DIR / "freq_model.joblib"
SEV_MODEL = MODEL_DIR / "sev_model.joblib"
MODEL_META = MODEL_DIR / "model_meta.json"

logger = logging.getLogger(__name__)

# Global model cache to avoid reloading on every request (PERFORMANCE OPTIMIZATION)
_MODEL_CACHE: dict[str, Any] = {}


def load_models() -> tuple[Any, Any]:
    """
    Load ML models with caching for performance.
    Models are loaded once and cached in memory.
    """
    cache_key = "actuarial_models"

    if cache_key in _MODEL_CACHE:
        return _MODEL_CACHE[cache_key]

    if not FREQ_MODEL.exists() or not SEV_MODEL.exists():
        logger.warning("Model artifacts missing, using Spanish tariff model only")
        # Return None to indicate models not available
        return None, None

    logger.info("Loading actuarial models from disk (first time only)")
    freq_model = joblib.load(FREQ_MODEL)
    sev_model = joblib.load(SEV_MODEL)

    _MODEL_CACHE[cache_key] = (freq_model, sev_model)
    logger.info("Actuarial models loaded and cached successfully")

    return freq_model, sev_model


def score_pure_premium(features: dict[str, Any]) -> tuple[float, dict[str, Any]]:
    """
    Score premium using both ML models (if available) and Spanish tariff model.
    Prioritizes Spanish regulatory model for compliance.
    """
    # Primary: Use Spanish tariff model (regulatory compliant)
    try:
        spanish_result = calculate_spanish_tariff(**features)
        base_premium_spanish = spanish_result["base_premium"]
        breakdown_spanish = spanish_result["breakdown"]

        # Secondary: ML model prediction (if models exist)
        freq_model, sev_model = load_models()
        if freq_model and sev_model:
            frame = pd.DataFrame([features])
            freq = float(freq_model.predict(frame)[0])
            sev = float(sev_model.predict(frame)[0])
            pure_ml = max(freq * sev, 0.0)

            # Blend ratios from database configuration
            config = get_config_loader()
            blend_config = config.get_model_config('ml_blend', 'latest')
            spanish_weight = blend_config['blend_ratio_spanish']
            ml_weight = blend_config['blend_ratio_ml']
            ml_multiplier = blend_config['ml_multiplier']

            blended_premium = (base_premium_spanish * spanish_weight) + (pure_ml * ml_multiplier * ml_weight)

            return blended_premium, {
                "spanish_tariff_premium": base_premium_spanish,
                "ml_pure_premium": pure_ml,
                "expected_frequency": freq,
                "expected_severity": sev,
                "blended_premium": blended_premium,
                "model_blend": f"{spanish_weight*100:.0f}% Spanish tariff + {ml_weight*100:.0f}% ML",
                **breakdown_spanish,
            }
        else:
            # No ML models available, use Spanish tariff only
            return base_premium_spanish, {
                "spanish_tariff_premium": base_premium_spanish,
                "model_blend": "100% Spanish tariff (ML models not available)",
                **breakdown_spanish,
            }

    except Exception as e:
        logger.error(f"Error in Spanish tariff calculation: {e}", exc_info=True)
        # Fallback to ML models only if Spanish tariff fails
        freq_model, sev_model = load_models()
        if freq_model and sev_model:
            frame = pd.DataFrame([features])
            freq = float(freq_model.predict(frame)[0])
            sev = float(sev_model.predict(frame)[0])
            pure = max(freq * sev, 0.0)
            return pure, {"expected_frequency": freq, "expected_severity": sev, "model_blend": "ML only (fallback)"}
        else:
            # Ultimate fallback: simple heuristic (database-driven)
            config = get_config_loader()
            fallback_config = config.get_model_config('fallback_heuristic', 'latest')
            base = fallback_config['base_premium']
            young_driver_multiplier = fallback_config['young_driver_multiplier']
            claims_multiplier = fallback_config['claims_multiplier']

            driver_age = features.get("driver_age", 35)
            claims = features.get("claims_count_last3y", 0)
            simple_premium = base * (young_driver_multiplier if driver_age < 25 else 1.0) * (1.0 + claims * claims_multiplier)
            return simple_premium, {"model_blend": "simple heuristic (fallback)"}
