from __future__ import annotations
from pydantic import BaseModel, Field
from fastapi import APIRouter
from app.db import db
from app.services.remap import (
    complete_lba,
    read_lba,
    rollback_lba,
    verify_readback,
    write_lba,
)

router = APIRouter()


class WriteIn(BaseModel):
    lba: int = Field(ge=0)
    payload: str = ""
    soft: bool = False


class CutIn(BaseModel):
    lba: int = Field(ge=0)
    payload: str = ""
    stance: str = "旧块"
    watermark: str = ""
    fixture: str = ""


class CompleteIn(BaseModel):
    lba: int = Field(ge=0)
    payload: str


@router.post("/读写/写入")
def host_write(body: WriteIn):
    with db() as conn:
        return write_lba(conn, body.lba, body.payload, cut=False)


@router.post("/读写/半截")
def host_cut(body: CutIn):
    with db() as conn:
        return write_lba(
            conn,
            body.lba,
            body.payload,
            cut=True,
            stance=body.stance,
            watermark=body.watermark,
            fixture=body.fixture,
        )


@router.post("/读写/补齐")
def host_complete(body: CompleteIn):
    with db() as conn:
        return complete_lba(conn, body.lba, body.payload)


@router.post("/读写/回退")
def host_rollback(body: WriteIn):
    with db() as conn:
        return rollback_lba(conn, body.lba)


@router.post("/读写/读出")
def host_read(body: WriteIn):
    with db() as conn:
        return read_lba(conn, body.lba, soft=body.soft)


@router.post("/读写/软读")
def host_soft_read(body: WriteIn):
    with db() as conn:
        return read_lba(conn, body.lba, soft=True)


@router.post("/读写/读回")
def host_verify(body: WriteIn):
    with db() as conn:
        return verify_readback(conn, body.lba)
