"""防火绕行台 API 集成测试：值班员签发/改派、巡护员确认、站内签收全链路。"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.store import store

FIRE_ID = 1
ROUTE_A = 1
ROUTE_B = 5
ROUTE_REVOKED = 6
ROUTE_OTHER = 2
MEMBER_JIA = 1
MEMBER_YI = 3
SEEDED_PERMIT = 1


@pytest.fixture(autouse=True)
def reset_store():
    store.reset()
    yield
    store.reset()


class TestDeskAPI:
    def test_desk_overview_structure(self, client: TestClient):
        resp = client.get("/api/fire-detour/desk")
        assert resp.status_code == 200
        body = resp.json()
        assert body["ok"] is True
        assert {"rounds", "members", "active_permit_count", "pending_receipt_count"} <= body.keys()
        round_one = next(r for r in body["rounds"] if r["防火记录id"] == FIRE_ID)
        assert round_one["生效通行单"]["持单队伍"] == "甲队"
        # 本轮路线含 A 段与乙线
        current_ids = {r["路线id"] for r in round_one["本轮路线"]}
        assert {ROUTE_A, ROUTE_B} <= current_ids

    def test_covering_routes(self, client: TestClient):
        resp = client.get(f"/api/fire-detour/fires/{FIRE_ID}/routes")
        body = resp.json()
        assert body["ok"] is True
        by_id = {r["路线id"]: r for r in body["routes"]}
        assert by_id[ROUTE_B]["可签发"] is True
        assert by_id[ROUTE_REVOKED]["可签发"] is False

    def test_member_permits(self, client: TestClient):
        resp = client.get(f"/api/fire-detour/members/{MEMBER_JIA}/permits")
        body = resp.json()
        assert body["ok"] is True
        assert body["member"]["所属队伍"] == "甲队"
        assert any(p["id"] == SEEDED_PERMIT for p in body["permits"])


class TestIssueAndReassignAPI:
    def test_issue_second_permit_same_round_rejected(self, client: TestClient):
        resp = client.post("/api/fire-detour/permits/issue", json={
            "fire_id": FIRE_ID, "route_id": ROUTE_B, "member_id": MEMBER_YI,
        })
        body = resp.json()
        assert body["ok"] is False
        assert "同一轮巡查" in body["message"]

    def test_issue_revoked_route_rejected(self, client: TestClient):
        resp = client.post("/api/fire-detour/permits/issue", json={
            "fire_id": 2, "route_id": ROUTE_REVOKED, "member_id": MEMBER_YI,
        })
        assert resp.json()["ok"] is False

    def test_issue_uncovering_route_rejected(self, client: TestClient):
        resp = client.post("/api/fire-detour/permits/issue", json={
            "fire_id": FIRE_ID, "route_id": ROUTE_OTHER, "member_id": MEMBER_YI,
        })
        assert "不覆盖" in resp.json()["message"]

    def test_reassign_flow(self, client: TestClient):
        resp = client.post("/api/fire-detour/permits/reassign", json={
            "old_permit_id": SEEDED_PERMIT, "route_id": ROUTE_B, "member_id": MEMBER_YI,
        })
        body = resp.json()
        assert body["ok"] is True
        new_permit = body["data"]["permit"]
        assert new_permit["持单队伍"] == "乙队"
        assert new_permit["改派自通行单id"] == SEEDED_PERMIT
        # 本轮唯一生效单
        desk = client.get("/api/fire-detour/desk").json()
        round_one = next(r for r in desk["rounds"] if r["防火记录id"] == FIRE_ID)
        actives = [p for p in round_one["通行单列表"] if p["status"] == "生效"]
        assert len(actives) == 1 and actives[0]["id"] == new_permit["id"]


class TestConfirmAndSignAPI:
    def test_full_confirm_retry_sign(self, client: TestClient):
        # 改派乙队
        reassigned = client.post("/api/fire-detour/permits/reassign", json={
            "old_permit_id": SEEDED_PERMIT, "route_id": ROUTE_B, "member_id": MEMBER_YI,
        }).json()["data"]["permit"]
        # 甲队原单确认被拒
        jia = client.post("/api/fire-detour/permits/confirm", json={
            "permit_id": SEEDED_PERMIT, "member_id": MEMBER_JIA,
        }).json()
        assert jia["ok"] is False and "回看原单" in jia["message"]
        # 乙队确认
        ok = client.post("/api/fire-detour/permits/confirm", json={
            "permit_id": reassigned["id"], "member_id": MEMBER_YI,
            "fire_situation": "北坡无烟点",
        }).json()
        assert ok["ok"] is True
        receipt_id = ok["data"]["receipt"]["id"]
        assert ok["data"]["receipt"]["回执状态"] == "待签收"
        # 断线重送：同一张通行单找回同一张回执
        retry = client.post("/api/fire-detour/permits/confirm", json={
            "permit_id": reassigned["id"], "member_id": MEMBER_YI,
        }).json()
        assert retry["ok"] is True
        assert retry["data"]["receipt"]["id"] == receipt_id
        assert "找回" in retry["message"]
        # 站内签收
        signed = client.post("/api/fire-detour/receipts/sign", json={
            "receipt_id": receipt_id,
        }).json()
        assert signed["ok"] is True
        # 防火监测本轮结果与下一班记录联动
        fire = client.get("/api/fire_prevention/1").json()
        assert fire["status"] == "已巡查"
        assert fire["确认回执id"] == receipt_id
        next_fire = client.get("/api/fire_prevention/4").json()
        assert next_fire["上一轮回执id"] == receipt_id

    def test_revoked_route_blocks_confirm_but_history_visible(self, client: TestClient):
        # 历史回执（废止路线6）仍可在台账查询
        receipts = client.get("/api/fire-detour/receipts").json()
        assert any(r["路线id"] == ROUTE_REVOKED for r in receipts["receipts"])
        # 把种子单指向废止路线，确认应被拦截
        store.find("fire_detour_permit", SEEDED_PERMIT)["路线id"] = ROUTE_REVOKED
        resp = client.post("/api/fire-detour/permits/confirm", json={
            "permit_id": SEEDED_PERMIT, "member_id": MEMBER_JIA,
        }).json()
        assert resp["ok"] is False and "已废止" in resp["message"]

    def test_unknown_permit_confirm(self, client: TestClient):
        resp = client.post("/api/fire-detour/permits/confirm", json={
            "permit_id": 999, "member_id": MEMBER_JIA,
        }).json()
        assert resp["ok"] is False
