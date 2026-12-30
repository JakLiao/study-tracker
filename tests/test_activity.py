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
    aid = _publish_expired(app_client)

    r = app_client.get("/api/kid/activities")
    assert r.json()["activity"] is None

    items = app_client.get("/api/kid/activities/admin").json()["items"]
    assert items[0]["state"] == "ended"


def test_future_activity_is_upcoming_not_ended(app_client):
    """还没到开始日期的活动是「未开始」, 不是「已结束」.

    以前这两种情况都返回 ended —— 家长看到自己刚发布的活动标着「已结束」,
    以为活动被莫名结束了, 于是反复点「发布」(其实它已经是 published 状态,
    再点是原地重发, 页面当然没变化)。
    """
    tomorrow = _today() + timedelta(days=1)
    aid = _create(app_client, start_date=tomorrow.isoformat(), end_date=tomorrow.isoformat())
    app_client.post(f"/api/kid/activities/admin/{aid}/publish")

    items = app_client.get("/api/kid/activities/admin").json()["items"]
    assert items[0]["status"] == "published"
    assert items[0]["state"] == "upcoming"
    assert items[0]["days_to_start"] == 1
    # 孩子端能看到它作为活动预告, 但状态是未开始 (不能参与抽奖)
    kid = app_client.get("/api/kid/activities").json()["activity"]
    assert kid is not None
    assert kid["id"] == aid
    assert kid["state"] == "upcoming"
    assert kid["days_to_start"] == 1


def test_spin_rejected_before_activity_starts(app_client):
    """未开始的活动孩子端只显示预告, 抽奖请求仍被服务端拒绝."""
    tomorrow = _today() + timedelta(days=1)
    aid = _create(app_client, start_date=tomorrow.isoformat(), end_date=tomorrow.isoformat())
    app_client.post(f"/api/kid/activities/admin/{aid}/publish")

    r = app_client.post(f"/api/kid/activities/{aid}/spin", json={"client_token": "tok-abcdefgh"})
    assert r.status_code == 400, r.text
    assert r.json()["error"]["code"] == "4034"


def test_today_activity_is_running(app_client):
    today = _today()
    aid = _create(app_client, start_date=today.isoformat(), end_date=today.isoformat())
    app_client.post(f"/api/kid/activities/admin/{aid}/publish")

    items = app_client.get("/api/kid/activities/admin").json()["items"]
    assert items[0]["state"] == "running"
    assert items[0]["days_to_start"] == 0


def test_save_draft_cannot_overwrite_published_activity(app_client):
    """「保存草稿」不许改正在进行的活动 —— 家长点一下, 线上活动就没了.

    表单历史上永远绑着当前那条 published, 保存请求带的就是它的 id。
    服务端就地改掉之后, 起止日期/奖品全被换掉, 孩子端当场看不到横幅。
    这条规则现在钉在服务端: 不带 live_edit 一律拒绝。
    """
    aid = _create(app_client, title="正在进行的")
    app_client.post(f"/api/kid/activities/admin/{aid}/publish")

    tomorrow = (_today() + timedelta(days=1)).isoformat()
    r = app_client.post(
        "/api/kid/activities/admin",
        json=_payload(id=aid, title="被改掉的", start_date=tomorrow,
                      end_date=tomorrow),
    )
    assert r.status_code == 400, r.text
    assert r.json()["error"]["code"] == "4036"

    # 线上活动必须原封不动
    items = app_client.get("/api/kid/activities/admin").json()["items"]
    live = [i for i in items if i["status"] == "published"][0]
    assert live["id"] == aid
    assert live["title"] == "正在进行的"
    assert live["start_date"] == _today().isoformat()


def test_save_with_live_edit_updates_published_activity(app_client):
    """显式声明 live_edit 才允许就地改正在进行的活动 (家长点「修改配置」)。"""
    aid = _create(app_client, title="正在进行的")
    app_client.post(f"/api/kid/activities/admin/{aid}/publish")

    r = app_client.post(
        "/api/kid/activities/admin",
        json=_payload(id=aid, live_edit=True, title="改过奖品名"),
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "published"

    items = app_client.get("/api/kid/activities/admin").json()["items"]
    assert items[0]["title"] == "改过奖品名"
    assert items[0]["status"] == "published"


def test_save_cannot_modify_archived_activity(app_client):
    aid = _create(app_client)
    app_client.post(f"/api/kid/activities/admin/{aid}/publish")
    app_client.post(f"/api/kid/activities/admin/{aid}/end")

    r = app_client.post(
        "/api/kid/activities/admin",
        json=_payload(id=aid, title="改花掉的", live_edit=True),
    )
    assert r.status_code == 400, r.text
    assert r.json()["error"]["code"] == "4036"


def test_publish_rejects_activity_whose_dates_have_passed(app_client):
    """整段日期都在过去 —— 发布了孩子端也看不见, 却会把线上活动顶掉。"""
    past = (_today() - timedelta(days=10)).isoformat()
    aid = _create(app_client, start_date=past, end_date=(_today() - timedelta(days=1)).isoformat())
    r = app_client.post(f"/api/kid/activities/admin/{aid}/publish")
    assert r.status_code == 400, r.text
    assert r.json()["error"]["code"] == "4036"
    assert "过去" in r.json()["error"]["message"]


def test_publish_keeps_current_activity_until_new_one_is_published(app_client):
    """存草稿不动线上活动; 发布新活动才替换它。"""
    live = _create(app_client, title="线上")
    app_client.post(f"/api/kid/activities/admin/{live}/publish")

    draft = _create(app_client, title="新活动")
    items = {i["title"]: i for i in app_client.get("/api/kid/activities/admin").json()["items"]}
    assert items["线上"]["status"] == "published"
    assert items["新活动"]["status"] == "draft"

    app_client.post(f"/api/kid/activities/admin/{draft}/publish")
    items = {i["title"]: i for i in app_client.get("/api/kid/activities/admin").json()["items"]}
    assert items["线上"]["status"] == "archived"
    assert items["新活动"]["status"] == "published"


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


def _publish_expired(app_client) -> int:
    """造一个「已经过期、但状态还是 published」的活动.

    绕开发布接口直接改库 —— 发布接口现在会拒绝整段日期都在过去的活动
    (发了也看不见孩子端, 却会把线上活动顶掉)。这里要的是"过期"这个
    判定场景, 不是"发布一个过期活动"这个动作。
    """
    from app.db import get_conn

    aid = _publish(app_client)
    with get_conn() as conn:
        conn.execute(
            "UPDATE gem_activities SET start_date = %s, end_date = %s WHERE id = %s",
            (_today() - timedelta(days=10), _today() - timedelta(days=1), aid),
        )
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
    aid = _publish_expired(app_client)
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


def test_save_activity_persists_theme_and_exposes_it_to_kid(app_client):
    """皮肤随活动保存, 家长端与孩子端读到同一个 theme."""
    aid = _create(app_client, title="元旦转盘", theme="newyear")
    admin_items = app_client.get("/api/kid/activities/admin").json()["items"]
    assert admin_items[0]["theme"] == "newyear"

    r = app_client.post(f"/api/kid/activities/admin/{aid}/publish")
    assert r.status_code == 200, r.text
    kid = app_client.get("/api/kid/activities").json()["activity"]
    assert kid["theme"] == "newyear"


def test_save_activity_defaults_theme_to_christmas(app_client):
    """老客户端/老活动不带 theme 时按圣诞默认, 行为不变."""
    _create(app_client)
    item = app_client.get("/api/kid/activities/admin").json()["items"][0]
    assert item["theme"] == "christmas"


def test_save_activity_rejects_unknown_theme(app_client):
    r = app_client.post("/api/kid/activities/admin", json=_payload(theme="halloween"))
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4036"
    assert "皮肤" in r.json()["error"]["message"]


def test_live_edit_without_theme_keeps_existing_theme(app_client):
    """就地修改不带 theme 时保留原皮肤; 显式传 theme 才切换."""
    aid = _create(app_client, theme="newyear")
    app_client.post(f"/api/kid/activities/admin/{aid}/publish")

    r = app_client.post(
        "/api/kid/activities/admin",
        json=_payload(id=aid, live_edit=True, title="改个标题"),
    )
    assert r.status_code == 200, r.text
    item = app_client.get("/api/kid/activities/admin").json()["items"][0]
    assert item["title"] == "改个标题"
    assert item["theme"] == "newyear"

    r = app_client.post(
        "/api/kid/activities/admin",
        json=_payload(id=aid, live_edit=True, title="改回圣诞", theme="christmas"),
    )
    assert r.status_code == 200, r.text
    item = app_client.get("/api/kid/activities/admin").json()["items"][0]
    assert item["theme"] == "christmas"


def test_publish_rejects_corrupted_theme(app_client):
    """发布前再校验皮肤: 库里被改成未知值也拦得住."""
    from app.db import get_conn

    aid = _create(app_client)
    with get_conn() as conn:
        conn.execute("UPDATE gem_activities SET theme = 'halloween' WHERE id = %s", (aid,))
    r = app_client.post(f"/api/kid/activities/admin/{aid}/publish")
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4036"
