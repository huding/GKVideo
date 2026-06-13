"""Admin routes: mint and manage third-party API keys. Guarded by ADMIN_TOKEN."""
from __future__ import annotations

from fastapi import APIRouter, Header, HTTPException
from sqlalchemy import select

from ..config import settings
from ..db import SessionLocal, ApiKey, gen_api_key
from ..schemas import ApiKeyCreate, ApiKeyOut

router = APIRouter(prefix="/admin", tags=["admin"])


def _check(token: str | None):
    if not token or token != settings.ADMIN_TOKEN:
        raise HTTPException(status_code=403, detail="Bad admin token")


@router.post("/api-keys", response_model=ApiKeyOut)
def create_key(body: ApiKeyCreate, x_admin_token: str | None = Header(default=None)):
    _check(x_admin_token)
    key = gen_api_key()
    with SessionLocal() as s:
        rec = ApiKey(key=key, name=body.name, active=1)
        s.add(rec)
        s.commit()
        s.refresh(rec)
        return ApiKeyOut(id=rec.id, key=rec.key, name=rec.name)


@router.get("/api-keys", response_model=list[ApiKeyOut])
def list_keys(x_admin_token: str | None = Header(default=None)):
    _check(x_admin_token)
    with SessionLocal() as s:
        rows = s.scalars(select(ApiKey)).all()
        return [ApiKeyOut(id=r.id, key=r.key, name=r.name) for r in rows]


@router.delete("/api-keys/{key_id}")
def revoke_key(key_id: int, x_admin_token: str | None = Header(default=None)):
    _check(x_admin_token)
    with SessionLocal() as s:
        rec = s.get(ApiKey, key_id)
        if not rec:
            raise HTTPException(status_code=404, detail="Not found")
        rec.active = 0
        s.commit()
    return {"ok": True, "revoked": key_id}
