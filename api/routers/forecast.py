"""24 h and 48 h PM2.5 forecast at Delhi (station 8118)."""

from __future__ import annotations

from fastapi import APIRouter, Request

router = APIRouter(tags=["forecast"])


@router.get("/forecast")
def forecast(request: Request):
    """XGBoost met+fire and met-only forecasts with persistence and CAMS for the same windows."""
    return request.app.state.service.forecast()
