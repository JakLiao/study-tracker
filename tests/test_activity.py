"""宝石活动: 配置校验 / 保存 / 列表 / 删除."""
from __future__ import annotations

from datetime import date, timedelta


def _today() -> date:
    return date.today()


def _prizes(total: int = 100, count: int = 2) -> list[dict]:
    """count 个奖品, 概率均分到 total."""
    base = total // count
    out = []
    for i in range(count):
        out.append({
            "key": f"p{i+1}",
            "label": f"{i+1} 颗宝石",
            "gems": i + 1,
            "probability": base if i < count - 1 else total - base * (count - 1),
        })
    return out


def _prizes_with(index: int = 0, **over) -> list[dict]:
    """改第 index 个奖品的字段, 其余保持默认."""
    prizes = _prizes()
    prizes[index].update(over)
    return prizes


def _payload(**over) -> dict:
    body = {
        "title": "幸运转盘",
        "start_date": _today().isoformat(),
        "end_date": (_today() + timedelta(days=7)).isoformat(),
        "daily_limit": 3,
        "total_limit": 10,
        "prizes": _prizes(),
    }
    body.update(over)
    return body


def test_save_activity_creates_draft(app_client):
    r = app_client.post("/api/kid/activities/admin", json=_payload())
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "draft"
    assert r.json()["id"] > 0


def test_save_activity_rejects_probability_not_100(app_client):
    r = app_client.post("/api/kid/activities/admin", json=_payload(prizes=_prizes(total=90)))
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4036"
    assert "100" in r.json()["error"]["message"]


def test_save_activity_rejects_too_few_prizes(app_client):
    r = app_client.post("/api/kid/activities/admin", json=_payload(prizes=_prizes(count=1)))
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4036"


def test_save_activity_rejects_reversed_dates(app_client):
    r = app_client.post(
        "/api/kid/activities/admin",
        json=_payload(
            start_date=(_today() + timedelta(days=7)).isoformat(),
            end_date=_today().isoformat(),
        ),
    )
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4036"


def test_list_activities_returns_saved_item(app_client):
    app_client.post("/api/kid/activities/admin", json=_payload())
    r = app_client.get("/api/kid/activities/admin")
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    assert len(items) == 1
    assert items[0]["title"] == "幸运转盘"
    assert items[0]["state"] == "draft"
    assert items[0]["prizes"][0]["key"] == "p1"


def test_save_activity_rejects_daily_limit_too_high(app_client):
    r = app_client.post("/api/kid/activities/admin", json=_payload(daily_limit=101))
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4036"
    assert "1~100" in r.json()["error"]["message"]


def test_save_activity_rejects_gems_out_of_range(app_client):
    r = app_client.post(
        "/api/kid/activities/admin",
        json=_payload(prizes=_prizes_with(gems=1000)),
    )
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4036"
    assert "0~999" in r.json()["error"]["message"]


def test_save_activity_rejects_label_too_long(app_client):
    r = app_client.post(
        "/api/kid/activities/admin",
        json=_payload(prizes=_prizes_with(label="一" * 13)),
    )
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4036"
    assert "1~12" in r.json()["error"]["message"]


def test_save_activity_rejects_probability_out_of_range(app_client):
    r = app_client.post(
        "/api/kid/activities/admin",
        json=_payload(prizes=_prizes_with(probability=101)),
    )
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4036"
    assert "0~100" in r.json()["error"]["message"]


def test_save_activity_rejects_key_too_long(app_client):
    r = app_client.post(
        "/api/kid/activities/admin",
        json=_payload(prizes=_prizes_with(key="k" * 25)),
    )
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4036"


def _create(app_client, **over) -> int:
    r = app_client.post("/api/kid/activities/admin", json=_payload(**over))
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_publish_marks_activity_published(app_client):
    aid = _create(app_client)
    r = app_client.post(f"/api/kid/activities/admin/{aid}/publish")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "published"

    items = app_client.get("/api/kid/activities/admin").json()["items"]
    assert items[0]["status"] == "published"
    assert items[0]["state"] == "running"


def test_publish_archives_previous_activity(app_client):
    first = _create(app_client, title="第一个")
    app_client.post(f"/api/kid/activities/admin/{first}/publish")
    second = _create(app_client, title="第二个")
    app_client.post(f"/api/kid/activities/admin/{second}/publish")

    items = app_client.get("/api/kid/activities/admin").json()["items"]
    by_title = {i["title"]: i for i in items}
    assert by_title["第一个"]["status"] == "archived"
    assert by_title["第二个"]["status"] == "published"
    # 同时只能有一个 published
    assert sum(1 for i in items if i["status"] == "published") == 1


def test_publish_rejects_invalid_config(app_client):
    """草稿存好后被改坏了, 发布时必须再拦一次.

    绕过接口直接改库, 模拟"配置在保存之后才被弄坏"的情况。
    """
    from psycopg.types.json import Jsonb

    from app.db import get_conn

    aid = _create(app_client)
    with get_conn() as conn:
        conn.execute(
            "UPDATE gem_activities SET prizes = %s WHERE id = %s",
            (Jsonb([{"key": "p1", "label": "1 颗", "gems": 1, "probability": 50}]), aid),
        )
    r = app_client.post(f"/api/kid/activities/admin/{aid}/publish")
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4036"


def test_child_sees_running_activity(app_client):
    aid = _create(app_client)
    app_client.post(f"/api/kid/activities/admin/{aid}/publish")

    r = app_client.get("/api/kid/activities")
    assert r.status_code == 200, r.text
    act = r.json()["activity"]
    assert act is not None
    assert act["title"] == "幸运转盘"
    assert act["state"] == "running"
    assert act["remaining_today"] == 3
    assert act["remaining_total"] == 10


def test_child_sees_nothing_when_no_activity(app_client):
    r = app_client.get("/api/kid/activities")
    assert r.status_code == 200, r.text
    assert r.json()["activity"] is None


def test_expired_activity_is_not_running(app_client):
    past = (_today() - timedelta(days=10)).isoformat()
    aid = _create(app_client, start_date=past, end_date=(_today() - timedelta(days=1)).isoformat())
    app_client.post(f"/api/kid/activities/admin/{aid}/publish")

    r = app_client.get("/api/kid/activities")
    assert r.json()["activity"] is None

    items = app_client.get("/api/kid/activities/admin").json()["items"]
    assert items[0]["state"] == "ended"


def test_end_activity_archives_it(app_client):
    aid = _create(app_client)
    app_client.post(f"/api/kid/activities/admin/{aid}/publish")
    r = app_client.post(f"/api/kid/activities/admin/{aid}/end")
    assert r.status_code == 200, r.text
    assert app_client.get("/api/kid/activities").json()["activity"] is None


def _publish(app_client, **over) -> int:
    aid = _create(app_client, **over)
    r = app_client.post(f"/api/kid/activities/admin/{aid}/publish")
    assert r.status_code == 200, r.text
    return aid


def _spin(app_client, aid: int, token: str = "tok-abcdefgh") -> dict:
    r = app_client.post(f"/api/kid/activities/{aid}/spin", json={"client_token": token})
    assert r.status_code == 200, r.text
    return r.json()


def test_spin_writes_ledger_audit_and_spin_row(app_client):
    aid = _publish(app_client)
    body = _spin(app_client, aid)

    assert body["prize"]["gems"] >= 0
    assert body["replayed"] is False
    assert body["remaining_today"] == 2
    assert body["remaining_total"] == 9

    gems = app_client.get("/api/kid/gems").json()
    if body["prize"]["gems"] > 0:
        assert gems["balance"] == body["prize"]["gems"]
        assert len(gems["ledger"]) == 1
        assert gems["ledger"][0]["reason"] == "activity_lottery"
        assert len(gems["audit"]) == 1
        assert gems["audit"][0]["action"] == "activity_lottery"
        assert gems["audit"][0]["delta"] == body["prize"]["gems"]
        assert gems["audit"][0]["balance_before"] == 0
        assert gems["audit"][0]["balance_after"] == body["prize"]["gems"]
    else:
        # 多谢参与: 只写流水, 不发宝石
        assert gems["balance"] == 0
        assert gems["ledger"] == []
        assert gems["audit"] == []


def test_spin_is_idempotent_by_client_token(app_client):
    aid = _publish(app_client)
    first = _spin(app_client, aid, token="same-token-0001")
    second = _spin(app_client, aid, token="same-token-0001")

    assert second["replayed"] is True
    assert second["prize"] == first["prize"]
    assert second["balance"] == first["balance"]
    assert second["remaining_today"] == first["remaining_today"]

    gems = app_client.get("/api/kid/gems").json()
    assert len(gems["ledger"]) == (1 if first["prize"]["gems"] > 0 else 0)
    act = app_client.get("/api/kid/activities").json()["activity"]
    assert act["used_total"] == 1


def test_spin_respects_daily_limit(app_client):
    aid = _publish(app_client, daily_limit=2)
    _spin(app_client, aid, token="tok-aaaaaaaa")
    _spin(app_client, aid, token="tok-bbbbbbbb")
    r = app_client.post(f"/api/kid/activities/{aid}/spin", json={"client_token": "tok-cccccccc"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4035"


def test_spin_respects_total_limit(app_client):
    aid = _publish(app_client, total_limit=1)
    _spin(app_client, aid, token="tok-aaaaaaaa")
    r = app_client.post(f"/api/kid/activities/{aid}/spin", json={"client_token": "tok-bbbbbbbb"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4035"


def test_spin_rejected_when_activity_not_running(app_client):
    past = (_today() - timedelta(days=10)).isoformat()
    aid = _publish(app_client, start_date=past, end_date=(_today() - timedelta(days=1)).isoformat())
    r = app_client.post(f"/api/kid/activities/{aid}/spin", json={"client_token": "tok-abcdefgh"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4034"


def test_spin_rejected_for_unknown_activity(app_client):
    r = app_client.post("/api/kid/activities/999999/spin", json={"client_token": "tok-abcdefgh"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4033"


def test_spin_ignores_client_supplied_prize(app_client):
    """请求体里塞奖品/概率必须被忽略 —— 中奖只由服务端配置决定."""
    aid = _publish(app_client)
    r = app_client.post(
        f"/api/kid/activities/{aid}/spin",
        json={"client_token": "tok-abcdefgh", "gems": 999, "probability": 100,
              "prize": {"gems": 999}},
    )
    assert r.status_code == 200, r.text
    assert r.json()["prize"]["gems"] <= 2  # 配置里最大就是 2


def test_test_spin_does_not_write_anything(app_client):
    before = app_client.get("/api/kid/gems").json()
    r = app_client.post(
        "/api/kid/activities/admin/test-spin",
        json={"prizes": _prizes()},
    )
    assert r.status_code == 200, r.text
    assert "index" in r.json()
    assert "gems" in r.json()

    after = app_client.get("/api/kid/gems").json()
    assert after["balance"] == before["balance"]
    assert len(after["ledger"]) == len(before["ledger"])
    assert len(after["audit"]) == len(before["audit"])


def test_spin_zero_gem_prize_writes_no_ledger(app_client):
    """多谢参与奖: 只写抽奖流水, 不发宝石、不动余额、不报错."""
    prizes = [
        {"key": "none", "label": "多谢参与", "gems": 0, "probability": 100},
        {"key": "p1", "label": "1 颗宝石", "gems": 1, "probability": 0},
    ]
    aid = _publish(app_client, prizes=prizes)
    body = _spin(app_client, aid)

    assert body["prize"]["key"] == "none"
    assert body["prize"]["gems"] == 0
    assert body["balance"] == 0
    assert body["replayed"] is False

    gems = app_client.get("/api/kid/gems").json()
    assert gems["balance"] == 0
    assert gems["ledger"] == []
    assert gems["audit"] == []
    act = app_client.get("/api/kid/activities").json()["activity"]
    assert act["used_total"] == 1
