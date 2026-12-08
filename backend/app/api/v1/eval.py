"""Expose the latest offline evaluation report (written by eval/run_eval.py)."""

import json
from pathlib import Path

from fastapi import APIRouter, Depends

from app.core.errors import AppError
from app.core.security import Principal, get_principal

router = APIRouter(prefix="/eval", tags=["eval"])
REPORT = Path(__file__).resolve().parents[3] / "eval" / "results" / "latest.json"


@router.get("/latest")
async def latest(_: Principal = Depends(get_principal)) -> dict:
    if not REPORT.exists():
        raise AppError(404, "EVAL_NOT_RUN", "No evaluation report yet. Run eval/run_eval.py.")
    return json.loads(REPORT.read_text())
