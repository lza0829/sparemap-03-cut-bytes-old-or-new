from __future__ import annotations
from pydantic import BaseModel
from fastapi import APIRouter
from app.db import db
from app.services.remap import (
    FIXTURE_LBA,
    FIXTURE_NAME,
    audit_run,
    list_audit,
    list_fixtures,
)

router = APIRouter()


class AuditIn(BaseModel):
    name: str = FIXTURE_NAME


@router.get("/夹具")
def fixtures():
    with db() as conn:
        return {
            "name": FIXTURE_NAME,
            "lba": FIXTURE_LBA,
            "runs": list_fixtures(conn),
        }


@router.post("/夹具/对拍")
def run_audit(body: AuditIn):
    with db() as conn:
        return audit_run(conn, body.name)


@router.get("/夹具/对拍")
def audit_rows(batch: str | None = None):
    with db() as conn:
        return list_audit(conn, batch)
