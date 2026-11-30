"""Live PM2.5 surface over Delhi-NCR from the current station values."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Request

router = APIRouter(tags=["interpolation"])


@router.get("/interp")
def interp(request: Request, method: Literal["kriging", "idw"] = "kriging"):
    try:
        return request.app.state.service.interp(method)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
