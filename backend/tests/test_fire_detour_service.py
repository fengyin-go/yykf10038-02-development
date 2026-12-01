"""防火绕行台领域服务测试。

完整还原业务叙事：
甲队先接到北坡巡查（通行单1，A段路线1）；值班员在回执未返回时改派乙队走
同样覆盖北坡的备用乙线（路线5）；同一轮两张通行单在接班视图中都可送达；
随后分别验证同轮唯一生效单、覆盖区域与启用状态核验、断线幂等找回回执、
已废止路线历史回执可查，以及签收后本轮结果和下一班记录的联动更新。
"""
from __future__ import annotations

import pytest

from app.services.fire_detour import (
    PERMIT_ACTIVE,
    PERMIT_CONFIRMED,
    PERMIT_REASSIGNED,
    RECEIPT_PENDING,
    RECEIPT_SIGNED,
    FireDetourService,
)
from app.store import store

NORTH_AREA = "云顶山北坡核心区"
FIRE_ID = 1          # 本轮北坡防火记录（待巡查）
NEXT_FIRE_ID = 4     # 下一班待巡查记录
ROUTE_A = 1          # 云顶山脊巡护线A段（甲，已启用，覆盖北坡）
ROUTE_B = 5          # 北坡备用巡护线乙线（乙，已启用，覆盖北坡）
ROUTE_REVOKED = 6    # 北坡旧伐木便道（已废止，覆盖北坡）
ROUTE_OTHER = 2      # 河谷湿地B段（已启用，但不覆盖北坡）
MEMBER_JIA = 1       # 陈志强（甲队）
MEMBER_YI = 3        # 王永康（乙队）
SEEDED_PERMIT = 1    # 种子数据里甲队的本轮生效单


@pytest.fixture(autouse=True)
def reset_store():
    """每个用例前恢复种子数据，保证改派/确认等写操作互不污染。"""
    store.reset()
    yield
    store.reset()


@pytest.fixture
def svc() -> FireDetourService:
    return FireDetourService()


def _active_permit(fire_id: int) -> dict | None:
    return next(
        (p for p in store.rows("fire_detour_permit")
         if p["防火记录id"] == fire_id and p["status"] == PERMIT_ACTIVE),
        None,
    )


class TestDeskView:
    def test_desk_lists_current_and_backup_routes(self, svc):
        """绕行台按本轮（已启用）和候补（未启用）分别列出覆盖北坡的路线。"""
        overview = svc.desk_overview()
        round_one = next(r for r in overview["rounds"] if r["防火记录id"] == FIRE_ID)
        current_ids = {r["路线id"] for r in round_one["本轮路线"]}
        backup_ids = {r["路线id"] for r in round_one["候补路线"]}
        assert ROUTE_A in current_ids and ROUTE_B in current_ids
        assert ROUTE_REVOKED in backup_ids
        # 不覆盖北坡的路线不应出现
        assert ROUTE_OTHER not in current_ids | backup_ids

    def test_desk_round_carries_seeded_active_permit(self, svc):
        overview = svc.desk_overview()
        round_one = next(r for r in overview["rounds"] if r["防火记录id"] == FIRE_ID)
        assert round_one["生效通行单"]["通行单编号"] == "FDP-20261201-001"
        assert round_one["生效通行单"]["持单队伍"] == "甲队"

    def test_covering_routes_marks_revoked_unselectable(self, svc):
        result = svc.covering_routes(FIRE_ID)
        assert result["ok"] is True
        by_id = {r["路线id"]: r for r in result["routes"]}
        assert by_id[ROUTE_B]["可签发"] is True
        assert by_id[ROUTE_REVOKED]["可签发"] is False
        assert "已废止" in by_id[ROUTE_REVOKED]["不可签发原因"]


class TestIssueGuards:
    def test_cannot_issue_second_active_permit_same_round(self, svc):
        """同一轮巡查同时只能有一张可用于确认巡查的通行单。"""
        permit, message = svc.issue_permit(FIRE_ID, ROUTE_B, MEMBER_YI)
        assert permit is None
        assert "同一轮巡查" in message
        # 原甲队单仍是唯一生效单
        assert _active_permit(FIRE_ID)["id"] == SEEDED_PERMIT

    def test_cannot_issue_on_route_not_covering_area(self, svc):
        # 先在一个没有生效单的防火记录上试（记录2 东岭），用不相关路线
        permit, message = svc.issue_permit(2, ROUTE_OTHER, MEMBER_YI)
        assert permit is None
        assert "不覆盖" in message

    def test_cannot_issue_on_revoked_route(self, svc):
        # 记录4 夜班北坡（无生效单），废止路线6虽覆盖北坡但不可签发
        permit, message = svc.issue_permit(NEXT_FIRE_ID, ROUTE_REVOKED, MEMBER_YI)
        assert permit is None
        assert "已启用" in message

    def test_issue_on_fresh_round_succeeds(self, svc):
        # 记录4 夜班北坡尚无生效单，乙线5已启用且覆盖北坡，可正常签发
        permit, message = svc.issue_permit(NEXT_FIRE_ID, ROUTE_B, MEMBER_YI)
        assert permit is not None and permit["status"] == PERMIT_ACTIVE
        assert "FDP" in permit["通行单编号"]
        assert permit["巡查轮次"] == "2026-12-01-夜班"


class TestReassign:
    def test_reassign_keeps_single_active_permit(self, svc):
        """甲队回执未返回，值班员改派乙队走同样覆盖北坡的备用路线。"""
        new_permit, message = svc.reassign_permit(SEEDED_PERMIT, ROUTE_B, MEMBER_YI)
        assert new_permit is not None
        assert "改派" in message
        old = store.find("fire_detour_permit", SEEDED_PERMIT)
        assert old["status"] == PERMIT_REASSIGNED
        assert new_permit["status"] == PERMIT_ACTIVE
        assert new_permit["持单队伍"] == "乙队"
        assert new_permit["路线id"] == ROUTE_B
        assert new_permit["改派自通行单id"] == SEEDED_PERMIT
        # 不变量：本轮仍只有一张生效单
        actives = [
            p for p in store.rows("fire_detour_permit")
            if p["防火记录id"] == FIRE_ID and p["status"] == PERMIT_ACTIVE
        ]
        assert len(actives) == 1 and actives[0]["id"] == new_permit["id"]

    def test_both_permits_visible_in_desk_after_reassign(self, svc):
        """同一轮的两张通行单都可能在接班时送达（视图都能看到，但只有一张生效）。"""
        svc.reassign_permit(SEEDED_PERMIT, ROUTE_B, MEMBER_YI)
        overview = svc.desk_overview()
        round_one = next(r for r in overview["rounds"] if r["防火记录id"] == FIRE_ID)
        permit_ids = {p["id"] for p in round_one["通行单列表"]}
        assert SEEDED_PERMIT in permit_ids
        assert round_one["生效通行单"]["持单队伍"] == "乙队"

    def test_reassign_rolls_back_when_new_route_invalid(self, svc):
        """改派到不覆盖/已废止路线时，旧单必须保持生效（回滚）。"""
        new_permit, _ = svc.reassign_permit(SEEDED_PERMIT, ROUTE_REVOKED, MEMBER_YI)
        assert new_permit is None
        old = store.find("fire_detour_permit", SEEDED_PERMIT)
        assert old["status"] == PERMIT_ACTIVE

    def test_cannot_reassign_non_active_permit(self, svc):
        svc.reassign_permit(SEEDED_PERMIT, ROUTE_B, MEMBER_YI)
        again, message = svc.reassign_permit(SEEDED_PERMIT, ROUTE_B, MEMBER_YI)
        assert again is None
        assert "不是生效单" in message


class TestMemberView:
    def test_member_permits_show_who_can_confirm(self, svc):
        """核对每位队员实际可办的通行单：甲持单但改派后只能回看，乙可办。"""
        svc.reassign_permit(SEEDED_PERMIT, ROUTE_B, MEMBER_YI)
        jia = svc.member_permits(MEMBER_JIA)
        yi = svc.member_permits(MEMBER_YI)
        jia_permit = next(p for p in jia["permits"] if p["id"] == SEEDED_PERMIT)
        assert jia_permit["可办理确认"] is False
        assert "回看原单" in jia_permit["不可办理原因"]
        yi_permit = next(p for p in yi["permits"] if p["改派自通行单id"] == SEEDED_PERMIT)
        assert yi_permit["可办理确认"] is True

    def test_other_member_cannot_confirm_active_permit(self, svc):
        # 乙队队员（王永康 id=3）未持有甲队单，不能拿它确认
        receipt, message = svc.confirm_on_site(SEEDED_PERMIT, MEMBER_YI)
        assert receipt is None
        assert "未取得本轮任务" in message


class TestConfirmGuards:
    def test_confirm_revoked_route_permit_rejected_but_history_kept(self, svc):
        """已废止路线不能再用于确认；但其历史回执继续可查。"""
        # 历史通行单2（已改派，路线6已废止）+ 历史回执1
        history_receipts = svc.list_receipts()
        assert any(r["路线id"] == ROUTE_REVOKED for r in history_receipts)
        # 让一张生效单指向废止路线来触发核验：直接改种子单路线
        seeded = store.find("fire_detour_permit", SEEDED_PERMIT)
        seeded["路线id"] = ROUTE_REVOKED
        receipt, message = svc.confirm_on_site(SEEDED_PERMIT, MEMBER_JIA)
        assert receipt is None
        assert "已废止" in message
        # 历史回执仍在台账中
        assert any(r["回执编号"] == "RCP-20261130-009" for r in svc.list_receipts())

    def test_confirm_checks_route_coverage(self, svc):
        seeded = store.find("fire_detour_permit", SEEDED_PERMIT)
        seeded["路线id"] = ROUTE_OTHER  # 启用但不覆盖北坡
        receipt, message = svc.confirm_on_site(SEEDED_PERMIT, MEMBER_JIA)
        assert receipt is None
        assert "不覆盖" in message


class TestConfirmAndRetry:
    def test_full_round_confirm_sign_flow(self, svc):
        """两条路线都启用并覆盖北坡；乙队凭改派单确认，甲队原单只能回看。"""
        new_permit, _ = svc.reassign_permit(SEEDED_PERMIT, ROUTE_B, MEMBER_YI)
        # 甲队再拿原单确认，应被拒绝
        jia_receipt, jia_msg = svc.confirm_on_site(SEEDED_PERMIT, MEMBER_JIA)
        assert jia_receipt is None and "回看原单" in jia_msg
        # 乙队实地确认
        receipt, msg = svc.confirm_on_site(new_permit["id"], MEMBER_YI, fire_situation="北坡无烟点")
        assert receipt is not None and receipt["回执状态"] == RECEIPT_PENDING
        assert "待站内签收" in msg
        assert store.find("fire_detour_permit", new_permit["id"])["status"] == PERMIT_CONFIRMED

        # 断线重试：用同一张通行单再次确认，找回同一张回执（幂等，不新增）
        before = len(store.rows("fire_detour_receipt"))
        retry, retry_msg = svc.confirm_on_site(new_permit["id"], MEMBER_YI)
        assert retry["id"] == receipt["id"]
        assert len(store.rows("fire_detour_receipt")) == before
        assert "找回" in retry_msg

        # 站内签收 -> 更新本轮结果与下一班待巡查
        signed, sign_msg = svc.sign_receipt(receipt["id"])
        assert signed["回执状态"] == RECEIPT_SIGNED
        assert "已巡查" in sign_msg
        fire = store.find("fire_prevention", FIRE_ID)
        assert fire["status"] == "已巡查"
        assert fire["确认回执id"] == receipt["id"]
        next_fire = store.find("fire_prevention", NEXT_FIRE_ID)
        assert next_fire["上一轮回执id"] == receipt["id"]
        assert "接班待巡查" in next_fire["监测状态"]

    def test_jia_can_confirm_original_when_no_reassign(self, svc):
        """不改派时，甲队凭原单正常确认同一轮巡查。"""
        receipt, _ = svc.confirm_on_site(SEEDED_PERMIT, MEMBER_JIA)
        assert receipt is not None
        assert receipt["确认队伍"] == "甲队"
        assert receipt["巡查轮次"] == "2026-12-01-白班"

    def test_sign_is_idempotent(self, svc):
        receipt, _ = svc.confirm_on_site(SEEDED_PERMIT, MEMBER_JIA)
        svc.sign_receipt(receipt["id"])
        again, msg = svc.sign_receipt(receipt["id"])
        assert again["id"] == receipt["id"]
        assert "无需重复签收" in msg

    def test_only_one_receipt_per_round_after_duplicate_attempts(self, svc):
        """各种重试/换人尝试后，同一轮巡查只落地一张有效回执。"""
        new_permit, _ = svc.reassign_permit(SEEDED_PERMIT, ROUTE_B, MEMBER_YI)
        svc.confirm_on_site(SEEDED_PERMIT, MEMBER_JIA)          # 被拒：原单已改派
        good, _ = svc.confirm_on_site(new_permit["id"], MEMBER_YI)
        svc.confirm_on_site(new_permit["id"], MEMBER_YI)        # 幂等找回
        round_receipts = [
            r for r in store.rows("fire_detour_receipt") if r["防火记录id"] == FIRE_ID
        ]
        assert len(round_receipts) == 1 and round_receipts[0]["id"] == good["id"]


class TestConcurrentSubmitOrdering:
    """甲队确认与北坡改派「同时提交」：两种落地顺序都不能破坏同轮唯一不变量。"""

    def test_confirm_first_then_reassign_is_rejected(self, svc):
        """甲的确认先落地：原单变为已确认，随后改派必须被拒绝。"""
        receipt, _ = svc.confirm_on_site(SEEDED_PERMIT, MEMBER_JIA)
        assert receipt is not None
        again, message = svc.reassign_permit(SEEDED_PERMIT, ROUTE_B, MEMBER_YI)
        assert again is None
        assert "不是生效单" in message
        # 本轮仍只有甲的一张回执、一张已确认单
        round_receipts = [
            r for r in store.rows("fire_detour_receipt") if r["防火记录id"] == FIRE_ID
        ]
        assert len(round_receipts) == 1
        assert _active_permit(FIRE_ID) is None  # 已确认后无生效单

    def test_reassign_first_then_confirm_is_rejected(self, svc):
        """改派先落地：甲再确认原单被拒，只有乙的改派单可确认。"""
        new_permit, _ = svc.reassign_permit(SEEDED_PERMIT, ROUTE_B, MEMBER_YI)
        jia_receipt, _ = svc.confirm_on_site(SEEDED_PERMIT, MEMBER_JIA)
        assert jia_receipt is None
        yi_receipt, _ = svc.confirm_on_site(new_permit["id"], MEMBER_YI)
        assert yi_receipt is not None
        round_receipts = [
            r for r in store.rows("fire_detour_receipt") if r["防火记录id"] == FIRE_ID
        ]
        assert len(round_receipts) == 1 and round_receipts[0]["id"] == yi_receipt["id"]
