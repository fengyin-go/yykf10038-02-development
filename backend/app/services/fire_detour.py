"""防火绕行台领域服务。

围绕同一轮防火巡查（对应一条 fire_prevention 监测记录）编排绕行通行单：

- 值班员从「覆盖该巡查区域且仍处于已启用」的路线中签发绕行通行单；
- 同一轮巡查同时只能有一张可用于确认巡查的通行单（生效单），改派后旧单失效；
- 巡护员凭通行单办理实地确认：核验持单队伍、路线覆盖区域与路线状态；
- 实地确认先产生「待签收」回执，断线重试按同一张通行单找回同一张回执（幂等）；
- 站内签收回执后，防火监测凭同一次巡查回执更新本轮结果和下一班待巡查记录；
- 已废止路线的历史回执继续可查。

状态机：
    通行单：生效 -> 已改派（旧单）/ 已确认（持单完成实地确认）
    回执：  待签收 -> 已签收
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.store import store

PERMIT_TABLE = "fire_detour_permit"
RECEIPT_TABLE = "fire_detour_receipt"

PERMIT_ACTIVE = "生效"
PERMIT_REASSIGNED = "已改派"
PERMIT_CONFIRMED = "已确认"

RECEIPT_PENDING = "待签收"
RECEIPT_SIGNED = "已签收"

ROUTE_ENABLED = "已启用"
ROUTE_REVOKED = "已废止"


def _now() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


def _route_covers_area(route: dict[str, Any], area: str) -> bool:
    """判断路线覆盖区域是否包含巡查区域（双向包含，兼容名称长短写法）。"""
    covered = str(route.get("覆盖区域", ""))
    if not covered:
        return False
    return covered == area or area in covered or covered in area


class FireDetourService:
    """防火绕行台：通行单签发、改派、实地确认与站内签收。"""

    # ---- 只读视图 -------------------------------------------------------

    def desk_overview(self) -> dict[str, Any]:
        """防火绕行台视图：按巡查轮次汇总本轮/候补路线、通行单和回执。"""
        fire_rows = store.rows("fire_prevention")
        rounds: list[dict[str, Any]] = []
        for fire in fire_rows:
            area = str(fire.get("监测区域", ""))
            covering = [
                {
                    "路线id": route.get("id"),
                    "路线名称": route.get("路线名称"),
                    "覆盖区域": route.get("覆盖区域"),
                    "路线状态": route.get("status"),
                    "是否启用": route.get("status") == ROUTE_ENABLED,
                    "路线长度": route.get("路线长度"),
                    "负责人": route.get("负责人"),
                }
                for route in store.rows("patrol_route")
                if _route_covers_area(route, area)
            ]
            current = [item for item in covering if item["是否启用"]]
            backup = [item for item in covering if not item["是否启用"]]
            permits = [
                dict(permit)
                for permit in store.rows(PERMIT_TABLE)
                if permit.get("防火记录id") == fire.get("id")
            ]
            receipts = [
                dict(receipt)
                for receipt in store.rows(RECEIPT_TABLE)
                if receipt.get("防火记录id") == fire.get("id")
            ]
            active = next(
                (permit for permit in permits if permit.get("status") == PERMIT_ACTIVE),
                None,
            )
            rounds.append({
                "防火记录id": fire.get("id"),
                "巡查轮次": fire.get("巡查轮次") or f"记录{fire.get('id')}",
                "巡查区域": area,
                "防火状态": fire.get("status"),
                "火险等级": fire.get("火险等级"),
                "本轮路线": current,
                "候补路线": backup,
                "生效通行单": active,
                "通行单列表": permits,
                "回执列表": receipts,
            })
        members = [dict(member) for member in store.rows("patrol_member")]
        return {
            "rounds": rounds,
            "members": members,
            "active_permit_count": sum(
                1 for row in store.rows(PERMIT_TABLE) if row.get("status") == PERMIT_ACTIVE
            ),
            "pending_receipt_count": sum(
                1 for row in store.rows(RECEIPT_TABLE) if row.get("status") == RECEIPT_PENDING
            ),
        }

    def member_permits(self, member_id: int) -> dict[str, Any]:
        """队员视角：展示当前拿到的通行单，并标明每张是否还能办理确认。"""
        member = store.find("patrol_member", member_id)
        if member is None:
            return {"ok": False, "message": f"队员 {member_id} 不存在", "permits": []}
        permits: list[dict[str, Any]] = []
        for permit in store.rows(PERMIT_TABLE):
            if permit.get("持单队员id") != member_id:
                continue
            item = dict(permit)
            item["可办理确认"] = self._permit_confirmable(permit)[0]
            item["不可办理原因"] = self._permit_confirmable(permit)[1]
            receipt = self._find_receipt(permit["id"])
            item["确认回执"] = dict(receipt) if receipt else None
            permits.append(item)
        return {
            "ok": True,
            "message": f"队员「{member.get('队员姓名')}」（{member.get('所属队伍')}）当前持有 {len(permits)} 张通行单",
            "member": dict(member),
            "permits": permits,
        }

    def covering_routes(self, fire_id: int) -> dict[str, Any]:
        """值班员视角：列出覆盖该巡查区域的路线，并标注是否可用于签发。"""
        fire = store.find("fire_prevention", fire_id)
        if fire is None:
            return {"ok": False, "message": f"防火监测记录 {fire_id} 不存在", "routes": []}
        area = str(fire.get("监测区域", ""))
        routes = []
        for route in store.rows("patrol_route"):
            if not _route_covers_area(route, area):
                continue
            enabled = route.get("status") == ROUTE_ENABLED
            routes.append({
                "路线id": route.get("id"),
                "路线名称": route.get("路线名称"),
                "覆盖区域": route.get("覆盖区域"),
                "路线状态": route.get("status"),
                "可签发": enabled,
                "不可签发原因": "" if enabled else f"路线状态为「{route.get('status')}」，未处于已启用",
            })
        return {
            "ok": True,
            "message": f"巡查区域「{area}」共有 {len(routes)} 条覆盖路线",
            "fire_id": fire_id,
            "area": area,
            "routes": routes,
        }

    def get_permit(self, permit_id: int) -> dict[str, Any] | None:
        permit = store.find(PERMIT_TABLE, permit_id)
        return dict(permit) if permit else None

    def list_receipts(self, *, include_revoked: bool = True) -> list[dict[str, Any]]:
        """回执台账；已废止路线的历史回执默认一并返回。"""
        receipts = [dict(row) for row in store.rows(RECEIPT_TABLE)]
        if include_revoked:
            return receipts
        return [
            row for row in receipts
            if (route := store.find("patrol_route", int(row.get("路线id", 0)))) is not None
            and route.get("status") != ROUTE_REVOKED
        ]

    # ---- 值班员写操作 ---------------------------------------------------

    def issue_permit(
        self,
        fire_id: int,
        route_id: int,
        member_id: int,
        *,
        issuer: str = "值班员",
        remark: str = "",
    ) -> tuple[dict[str, Any] | None, str]:
        """值班员从覆盖该巡查区域的已启用路线中选择，签发绕行通行单。"""
        fire = store.find("fire_prevention", fire_id)
        if fire is None:
            return None, f"防火监测记录 {fire_id} 不存在，无法签发通行单"
        member = store.find("patrol_member", member_id)
        if member is None:
            return None, f"队员 {member_id} 不存在，无法作为持单巡护员"
        route = store.find("patrol_route", route_id)
        if route is None:
            return None, f"巡护路线 {route_id} 不存在"
        area = str(fire.get("监测区域", ""))
        if not _route_covers_area(route, area):
            return None, (
                f"路线「{route.get('路线名称')}」覆盖区域为「{route.get('覆盖区域')}」，"
                f"不覆盖巡查区域「{area}」，不能据此签发绕行通行单"
            )
        if route.get("status") != ROUTE_ENABLED:
            return None, (
                f"路线「{route.get('路线名称')}」当前状态为「{route.get('status')}」，"
                "未处于已启用，不能签发绕行通行单"
            )
        if self._active_permit(fire_id) is not None:
            return None, (
                f"本轮巡查（{fire.get('巡查轮次') or fire_id}）已存在生效通行单，"
                "同一轮巡查同时只能有一张可用于确认的通行单，请先办理改派"
            )
        permit = store.insert(PERMIT_TABLE, {
            "status": PERMIT_ACTIVE,
            "pending": True,
            "abnormal": False,
            "通行单编号": self._next_permit_code(),
            "防火记录id": fire_id,
            "巡查轮次": fire.get("巡查轮次"),
            "巡查区域": area,
            "路线id": route_id,
            "路线名称": route.get("路线名称"),
            "持单队伍": member.get("所属队伍"),
            "持单队员id": member_id,
            "持单队员": member.get("队员姓名"),
            "签发值班员": issuer,
            "签发时间": _now(),
            "单别": "本轮",
            "改派自通行单id": None,
            "备注说明": remark,
        })
        return permit, f"绕行通行单「{permit['通行单编号']}」已签发，持单巡护员：{member.get('队员姓名')}"

    def reassign_permit(
        self,
        old_permit_id: int,
        route_id: int,
        member_id: int,
        *,
        issuer: str = "值班员",
        remark: str = "",
    ) -> tuple[dict[str, Any] | None, str]:
        """改派：旧单标记为已改派，按新路线/新巡护员签发本轮新生效单。"""
        old = store.find(PERMIT_TABLE, old_permit_id)
        if old is None:
            return None, f"通行单 {old_permit_id} 不存在，无法改派"
        if old.get("status") != PERMIT_ACTIVE:
            return None, f"通行单「{old.get('通行单编号')}」状态为「{old.get('status')}」，不是生效单，不能改派"
        fire_id = int(old["防火记录id"])
        # 复用签发校验（覆盖区域 + 已启用 + 同轮唯一），先把旧单临时让位以通过唯一校验
        old["status"] = PERMIT_REASSIGNED
        old["pending"] = False
        new_permit, message = self.issue_permit(
            fire_id, route_id, member_id, issuer=issuer,
            remark=remark or f"由通行单「{old.get('通行单编号')}」改派",
        )
        if new_permit is None:
            # 校验失败时回滚旧单状态
            old["status"] = PERMIT_ACTIVE
            old["pending"] = True
            return None, message
        new_permit["改派自通行单id"] = old_permit_id
        new_permit["单别"] = "候补改派"
        return new_permit, (
            f"改派完成：原通行单「{old.get('通行单编号')}」已停用，"
            f"新生效通行单「{new_permit['通行单编号']}」交由 {new_permit['持单队员']}"
        )

    # ---- 巡护员写操作 ---------------------------------------------------

    def confirm_on_site(
        self,
        permit_id: int,
        member_id: int,
        *,
        fire_situation: str = "未见明火",
        remark: str = "",
    ) -> tuple[dict[str, Any] | None, str]:
        """巡护员办理实地确认；断线重试时找回同一张通行单的确认回执。"""
        permit = store.find(PERMIT_TABLE, permit_id)
        if permit is None:
            return None, f"通行单 {permit_id} 不存在"
        # 幂等：同一张通行单已有回执时直接找回，不重复生成
        existing = self._find_receipt(permit_id)
        if existing is not None:
            return existing, (
                f"已找回通行单「{permit.get('通行单编号')}」的确认回执"
                f"「{existing.get('回执编号')}」（{existing.get('回执状态')}），请勿重复确认"
            )
        ok, reason = self._permit_confirmable(permit, member_id=member_id)
        if not ok:
            return None, reason
        route = store.find("patrol_route", int(permit["路线id"]))
        receipt = store.insert(RECEIPT_TABLE, {
            "status": RECEIPT_PENDING,
            "pending": True,
            "abnormal": False,
            "回执编号": self._next_receipt_code(),
            "通行单id": permit_id,
            "防火记录id": permit.get("防火记录id"),
            "巡查轮次": permit.get("巡查轮次"),
            "巡查区域": permit.get("巡查区域"),
            "路线id": permit.get("路线id"),
            "路线名称": permit.get("路线名称"),
            "确认队员": permit.get("持单队员"),
            "确认队伍": permit.get("持单队伍"),
            "实地确认时间": _now(),
            "站内签收时间": None,
            "火点情况": fire_situation,
            "回执状态": RECEIPT_PENDING,
            "备注说明": remark,
        })
        permit["status"] = PERMIT_CONFIRMED
        permit["pending"] = False
        # 路线状态快照到回执后不再随路线变化，保证废止后历史回执仍可查
        receipt["确认时路线状态"] = route.get("status") if route else None
        return receipt, (
            f"实地确认已受理，回执「{receipt['回执编号']}」待站内签收；"
            "断线重连时可凭原通行单找回该回执"
        )

    def sign_receipt(self, receipt_id: int) -> tuple[dict[str, Any] | None, str]:
        """站内签收：凭同一次巡查回执更新本轮防火结果和下一班待巡查记录。"""
        receipt = store.find(RECEIPT_TABLE, receipt_id)
        if receipt is None:
            return None, f"回执 {receipt_id} 不存在"
        if receipt.get("status") == RECEIPT_SIGNED:
            return receipt, f"回执「{receipt.get('回执编号')}」已签收，无需重复签收"
        fire = store.find("fire_prevention", int(receipt["防火记录id"]))
        if fire is None:
            return None, f"回执关联的防火监测记录 {receipt.get('防火记录id')} 不存在，无法签收"
        receipt["status"] = RECEIPT_SIGNED
        receipt["回执状态"] = RECEIPT_SIGNED
        receipt["pending"] = False
        receipt["站内签收时间"] = _now()
        # 更新本轮防火监测结果
        fire["status"] = "已巡查"
        fire["pending"] = False
        fire["监测状态"] = "本轮已巡查"
        fire["异常处置"] = receipt.get("火点情况") or "无异常"
        fire["确认回执id"] = receipt_id
        # 同一次巡查回执更新下一班待巡查记录
        next_id = fire.get("下一班记录id")
        next_fire = store.find("fire_prevention", int(next_id)) if next_id else None
        if next_fire is not None:
            next_fire["监测状态"] = "接班待巡查"
            next_fire["上一轮回执id"] = receipt_id
            next_fire["备注说明"] = (
                f"已凭回执「{receipt.get('回执编号')}」衔接上一轮"
                f"（{receipt.get('巡查轮次')}）结果，本班继续值守"
            )
        return receipt, (
            f"回执「{receipt['回执编号']}」已签收：本轮防火监测更新为已巡查，"
            "下一班待巡查记录已同步"
        )

    # ---- 内部规则 -------------------------------------------------------

    def _active_permit(self, fire_id: int) -> dict[str, Any] | None:
        return next(
            (
                row for row in store.rows(PERMIT_TABLE)
                if row.get("防火记录id") == fire_id and row.get("status") == PERMIT_ACTIVE
            ),
            None,
        )

    def _find_receipt(self, permit_id: int) -> dict[str, Any] | None:
        return next(
            (
                row for row in store.rows(RECEIPT_TABLE)
                if row.get("通行单id") == permit_id
            ),
            None,
        )

    def _permit_confirmable(
        self, permit: dict[str, Any], *, member_id: int | None = None
    ) -> tuple[bool, str]:
        """核验通行单当前能否用于确认巡查。"""
        if permit.get("status") != PERMIT_ACTIVE:
            label = {
                PERMIT_REASSIGNED: "已改派，未取得本轮任务的巡护员只能回看原单",
                PERMIT_CONFIRMED: "已确认，实地确认回执已生成",
            }.get(str(permit.get("status")), f"状态为「{permit.get('status')}」")
            return False, f"通行单「{permit.get('通行单编号')}」{label}，不能用于确认巡查"
        if member_id is not None and permit.get("持单队员id") != member_id:
            return False, (
                f"通行单「{permit.get('通行单编号')}」持单巡护员为"
                f"「{permit.get('持单队员')}」，当前队员未取得本轮任务，只能回看原单"
            )
        route = store.find("patrol_route", int(permit.get("路线id", 0)))
        if route is None:
            return False, "通行单关联路线已不存在，不能确认巡查"
        if route.get("status") != ROUTE_ENABLED:
            return False, (
                f"路线「{route.get('路线名称')}」已{route.get('status')}，"
                "不再处于已启用，该通行单不能用于确认巡查（历史回执仍可查）"
            )
        area = str(permit.get("巡查区域", ""))
        if not _route_covers_area(route, area):
            return False, (
                f"路线「{route.get('路线名称')}」不覆盖巡查区域「{area}」，核验未通过"
            )
        return True, ""

    def _next_permit_code(self) -> str:
        return f"FDP-{datetime.now().strftime('%Y%m%d')}-{len(store.rows(PERMIT_TABLE)) + 1:03d}"

    def _next_receipt_code(self) -> str:
        return f"RCP-{datetime.now().strftime('%Y%m%d')}-{len(store.rows(RECEIPT_TABLE)) + 1:03d}"


fire_detour_service = FireDetourService()
