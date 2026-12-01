"""防火绕行台 API 路由。

围绕同一轮防火巡查的绕行通行单办理视图与动作：
前缀 /api/fire-detour，独立于通用资源路由。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.services.fire_detour import fire_detour_service

router = APIRouter(prefix="/api/fire-detour", tags=["防火绕行台"])


class _Result(BaseModel):
    ok: bool
    message: str
    data: dict[str, Any] | None = None


class IssuePayload(BaseModel):
    fire_id: int
    route_id: int
    member_id: int
    issuer: str = "值班员"
    remark: str = ""


class ReassignPayload(BaseModel):
    old_permit_id: int
    route_id: int
    member_id: int
    issuer: str = "值班员"
    remark: str = ""


class ConfirmPayload(BaseModel):
    permit_id: int
    member_id: int
    fire_situation: str = "未见明火"
    remark: str = ""


class SignPayload(BaseModel):
    receipt_id: int


@router.get("/desk")
def desk_overview() -> dict[str, Any]:
    """防火绕行台视图：按本轮和候补列出巡护路线、通行单与回执。"""
    return {"ok": True, **fire_detour_service.desk_overview()}


@router.get("/fires/{fire_id}/routes")
def covering_routes(fire_id: int) -> dict[str, Any]:
    """值班员可选择的、覆盖该巡查区域的路线清单。"""
    return fire_detour_service.covering_routes(fire_id)


@router.get("/members/{member_id}/permits")
def member_permits(member_id: int) -> dict[str, Any]:
    """队员当前拿到的通行单，并标明每张是否仍可办理实地确认。"""
    return fire_detour_service.member_permits(member_id)


@router.get("/permits/{permit_id}")
def get_permit(permit_id: int) -> dict[str, Any]:
    permit = fire_detour_service.get_permit(permit_id)
    if permit is None:
        return {"ok": False, "message": f"通行单 {permit_id} 不存在"}
    return {"ok": True, "permit": permit}


@router.get("/receipts")
def list_receipts(include_revoked: bool = True) -> dict[str, Any]:
    """确认回执台账（含已废止路线的历史回执）。"""
    receipts = fire_detour_service.list_receipts(include_revoked=include_revoked)
    return {"ok": True, "total": len(receipts), "receipts": receipts}


@router.post("/permits/issue")
def issue_permit(payload: IssuePayload) -> _Result:
    """值班员签发绕行通行单。"""
    permit, message = fire_detour_service.issue_permit(
        payload.fire_id, payload.route_id, payload.member_id,
        issuer=payload.issuer, remark=payload.remark,
    )
    return _Result(ok=permit is not None, message=message,
                   data={"permit": permit} if permit else None)


@router.post("/permits/reassign")
def reassign_permit(payload: ReassignPayload) -> _Result:
    """值班员发出改派：旧单停用，新路线通行单生效。"""
    permit, message = fire_detour_service.reassign_permit(
        payload.old_permit_id, payload.route_id, payload.member_id,
        issuer=payload.issuer, remark=payload.remark,
    )
    return _Result(ok=permit is not None, message=message,
                   data={"permit": permit} if permit else None)


@router.post("/permits/confirm")
def confirm_on_site(payload: ConfirmPayload) -> _Result:
    """巡护员办理实地确认；断线重试找回同一张通行单的回执。"""
    receipt, message = fire_detour_service.confirm_on_site(
        payload.permit_id, payload.member_id,
        fire_situation=payload.fire_situation, remark=payload.remark,
    )
    return _Result(ok=receipt is not None, message=message,
                   data={"receipt": receipt} if receipt else None)


@router.post("/receipts/sign")
def sign_receipt(payload: SignPayload) -> _Result:
    """站内签收，更新本轮结果与下一班待巡查记录。"""
    receipt, message = fire_detour_service.sign_receipt(payload.receipt_id)
    return _Result(ok=receipt is not None, message=message,
                   data={"receipt": receipt} if receipt else None)
