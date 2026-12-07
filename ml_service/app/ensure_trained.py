"""One-time model bootstrap used by Docker Compose before the API starts.

The output directory is a persistent Docker volume. A versioned completion
marker prevents training the Prophet/LSTM candidates on every container restart.
Set FRESHTRACK_FORCE_RETRAIN=1 for an intentional retraining run.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ARTIFACT_DIR = Path(os.getenv("ML_ARTIFACT_DIR", Path(__file__).resolve().parents[1] / "artifacts"))
MARKER = ARTIFACT_DIR / ".training-bootstrap.json"
BUNDLE_VERSION = os.getenv("FRESHTRACK_MODEL_BUNDLE_VERSION", "freshtrack-m2-full-models-v3")


def _marker_is_current() -> bool:
    try:
        record = json.loads(MARKER.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    expected_files = [ARTIFACT_DIR / "demand_model.joblib", ARTIFACT_DIR / "model_metrics.json"]
    if not all(path.is_file() for path in expected_files):
        return False
    if record.get("bundle_version") != BUNDLE_VERSION:
        return False
    statuses = record.get("optional_model_status", {})
    if statuses.get("lstm") == "trained" and not (ARTIFACT_DIR / "lstm_global.keras").is_file():
        return False
    if statuses.get("prophet") == "trained":
        prophet_dir = ARTIFACT_DIR / "prophet_models"
        if not prophet_dir.is_dir() or not any(prophet_dir.glob("*.json")):
            return False
    return True


def main() -> int:
    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    force = os.getenv("FRESHTRACK_FORCE_RETRAIN", "0").lower() in {"1", "true", "yes"}
    if _marker_is_current() and not force:
        print(f"FreshTrack model bundle {BUNDLE_VERSION} already exists; skipping training. Set FRESHTRACK_FORCE_RETRAIN=1 to retrain.", flush=True)
        return 0

    command = [
        sys.executable, "-m", "app.train",
        "--output-dir", str(ARTIFACT_DIR),
        "--include-prophet", "--include-lstm",
    ]
    print("Training FreshTrack's global/category Gradient Boosting models, Prophet candidates, and LSTM candidate.", flush=True)
    completed = subprocess.run(command, check=False)
    if completed.returncode != 0:
        print("Model bootstrap training failed. Check the ML trainer logs before retrying.", file=sys.stderr, flush=True)
        return completed.returncode

    metrics_path = ARTIFACT_DIR / "model_metrics.json"
    try:
        metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"Training did not produce readable model metrics: {exc}", file=sys.stderr, flush=True)
        return 2

    optional = metrics.get("optional_training", {})
    statuses = {name: values.get("status", "unknown") for name, values in optional.items() if isinstance(values, dict)}
    # Record the outcome even if an optional candidate is skipped, so Docker does
    # not repeat expensive training on every normal restart. The UI/health endpoint
    # exposes the skipped status. Operators can force a retry after correcting it.
    MARKER.write_text(json.dumps({
        "bundle_version": BUNDLE_VERSION,
        "status": "trained" if all(statuses.get(key) == "trained" for key in ("prophet", "lstm")) else "partial",
        "optional_model_status": statuses,
    }, indent=2), encoding="utf-8")
    print(f"Model bootstrap complete. Optional model status: {statuses}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
