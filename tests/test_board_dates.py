"""看板多日期支持测试 (2026-09-28).

覆盖:
  - /board/dates 只返回"有作业"的日期 (长假期间不返回空白日期)
  - 标签按与今天的关系显示 (今天/昨天/N天前/M月D日)
  - /board?date= 能取指定日期, 且结构与 /board/today 一致
  - 历史日期不返回 upcoming_deadlines (对已过去的日期提醒无意义)
"""
from __future__ import annotations

from datetime import date, timedelta

from app.services import assignment_service


def _add(client, day: str, name: str = "作业", **over):
    item = {
        "subject": "语文",
        "task_name": name,
        "due_date": day,
        "est_minutes": 15,
        "source_span": "(测试)",
        "confidence": "high",
    }
    item.update(over)
    r = client.post("/api/assignments/batch", json={"batch_id": None, "items": [item]})
    assert r.status_code == 200, r.text
    return r


def test_dates_returns_only_days_with_data(app_client):
    """空白日期不返回 —— 长假期间不该占掉 3 个位置."""
    today = date.today()
    _add(app_client, today.isoformat(), "今天作业")
    # 制造一个 6 天空洞, 模拟长假
    old = (today - timedelta(days=6)).isoformat()
    _add(app_client, old, "长假前作业")

    r = app_client.get("/api/board/dates", params={"limit": 3})
    assert r.status_code == 200
    days = [d["date"] for d in r.json()["dates"]]
    assert days[0] == today.isoformat()
    assert old in days
    # 中间 5 天没有作业, 一个都不该出现
    for i in range(1, 6):
        assert (today - timedelta(days=i)).isoformat() not in days


def test_dates_limit_and_order(app_client):
    today = date.today()
    for i in range(5):
        _add(app_client, (today - timedelta(days=i)).isoformat(), f"作业{i}")
    r = app_client.get("/api/board/dates", params={"limit": 3})
    days = [d["date"] for d in r.json()["dates"]]
    assert len(days) == 3
    assert days == sorted(days, reverse=True), "必须最新在前"


def test_dates_carries_counts_for_tab_badges(app_client):
    today = date.today()
    _add(app_client, today.isoformat(), "甲")
    _add(app_client, today.isoformat(), "乙")
    aid = _add(app_client, today.isoformat(), "丙").json()["created_ids"][0]
    app_client.patch(f"/api/assignments/{aid}/status", json={"status": "done"})

    r = app_client.get("/api/board/dates", params={"limit": 1})
    d = r.json()["dates"][0]
    assert d["total"] == 3
    assert d["done"] == 1
    assert d["is_today"] is True


def test_dates_empty_when_no_data(app_client):
    """库里一条作业都没有时, 仍然返回今天的空卡。

    不再返回 []: "今天永远在第一位" 是接口契约的一部分, 调用方不该
    依赖"恰好有历史数据"才拿得到今天。前端有 dates.length < 2 的
    判断, 单卡时整行不渲染, 所以这里的 [] 与 [今天] 视觉上等价。
    """
    r = app_client.get("/api/board/dates", params={"limit": 3})
    assert r.status_code == 200
    days = r.json()["dates"]
    assert len(days) == 1
    assert days[0]["date"] == date.today().isoformat()
    assert days[0]["label"] == "今天"
    assert days[0]["total"] == 0
    assert days[0]["has_data"] is False


def test_dates_keeps_today_even_without_homework(app_client):
    """今天没作业时, 第一张卡也必须是"今天" (2026-09-29 用户反馈)。

    回归点: SQL 的 GROUP BY due_date 会把零作业的日子抹掉, 于是第一张
    卡变成"昨天", 前端又默认高亮第一张 —— 深色底 + "昨天" 会被读成
    "今天是空白的一天", 家长以为今天的作业被漏掉了。
    """
    today = date.today()
    yesterday = (today - timedelta(days=1)).isoformat()
    _add(app_client, yesterday, "昨天的作业")

    r = app_client.get("/api/board/dates", params={"limit": 3})
    days = r.json()["dates"]
    assert days[0]["date"] == today.isoformat(), "今天必须占住第一位"
    assert days[0]["label"] == "今天"
    assert days[0]["is_today"] is True
    assert days[0]["has_data"] is False
    assert days[0]["total"] == 0
    # 昨天的记录仍然保留, 家长还能切回去
    assert any(d["date"] == yesterday for d in days)


def test_dates_injected_today_respects_limit(app_client):
    """补出来的今天卡也占 limit 的名额, 不能渲染成 limit+1 张。"""
    today = date.today()
    for i in range(1, 6):          # 只造历史, 今天留空
        _add(app_client, (today - timedelta(days=i)).isoformat(), f"历史{i}")
    r = app_client.get("/api/board/dates", params={"limit": 3})
    days = r.json()["dates"]
    assert len(days) == 3
    assert days[0]["date"] == today.isoformat()
    # 被挤掉的是最旧的那天
    assert (today - timedelta(days=5)).isoformat() not in [d["date"] for d in days]


# ====== 选做过期: 下一个上学日 + 新的一天录入 (2026-12-04) ======
#
# 规则: 普通工作日次日过期; 跨过周末/长假 (到下一个上学日 >=2 天) 时,
# 等家里真正录入下一个上学日 (或更晚) 的作业才结算。这样周五的阅读
# 可以周末做, 国庆前布置的选做可以整个假期做, 不会在假期第一天就
# 变成欠账。

def test_normal_weekday_optional_expires_next_day(app_client):
    """普通工作日: 次日就过期, 不等家长录入 —— 阅读当天要收尾。"""
    d = date(2026, 12, 1)          # 周二
    _add(app_client, d.isoformat(), "阅读课外书", is_optional=True)

    assert assignment_service.build_board_for(
        d, d)["optional_items"][0].is_expired is False
    assert assignment_service.build_board_for(
        d, date(2026, 12, 2))["optional_items"][0].is_expired is True


def test_next_school_day_skips_weekend_and_holidays():
    """过期边界按校历算: 周末/长假不算上学日, 调休周末要算。"""
    # 周五 -> 下周一
    assert assignment_service._next_school_day(date(2026, 12, 4)) == date(2026, 12, 7)
    # 国庆前最后一天 -> 节后第一个上学日
    assert assignment_service._next_school_day(date(2026, 9, 30)) == date(2026, 10, 8)
    # 调休周六要上学, 不能被当成周末跳过
    assert assignment_service._next_school_day(date(2026, 10, 9)) == date(2026, 10, 10)


def test_weekend_optional_waits_for_monday(app_client):
    """周五选做跨过周末: 周六/周日都有效, 周一录入后才过期。"""
    fri = date(2026, 12, 4)
    _add(app_client, fri.isoformat(), "周末阅读", is_optional=True)
    # 周六录了兴趣班作业, 也不该在周末结算周五的选做
    _add(app_client, "2026-12-05", "周六兴趣班")

    for day in ("2026-12-05", "2026-12-06", "2026-12-07"):
        board = assignment_service.build_board_for(fri, date.fromisoformat(day))
        assert board["optional_items"][0].is_expired is False, \
            f"{day} 还没录入新的上学日, 不该过期"

    # 周一 (12/7) 录入了新作业 -> 周五选做过期
    _add(app_client, "2026-12-07", "周一语文")
    board = assignment_service.build_board_for(fri, date(2026, 12, 7))
    assert board["optional_items"][0].is_expired is True


def test_preentered_next_day_does_not_expire_weekend_early(app_client):
    """提前录了周一的作业, 也不能让周五选做在周日就过期。"""
    fri = date(2026, 12, 4)
    _add(app_client, fri.isoformat(), "周末阅读", is_optional=True)
    _add(app_client, "2026-12-07", "周一语文")   # 周日晚提前录入

    assert assignment_service.build_board_for(
        fri, date(2026, 12, 6))["optional_items"][0].is_expired is False
    assert assignment_service.build_board_for(
        fri, date(2026, 12, 7))["optional_items"][0].is_expired is True


def test_national_holiday_optional_waits_for_next_school_day(app_client):
    """国庆前选做跨过整个假期, 10/8 录入节后作业后才过期。"""
    d = date(2026, 9, 30)
    _add(app_client, d.isoformat(), "国庆阅读", is_optional=True)
    # 假期中录了 10/2 的手抄报, 也不能提前结算
    _add(app_client, "2026-10-02", "假期手抄报")

    assert assignment_service.build_board_for(
        d, date(2026, 10, 2))["optional_items"][0].is_expired is False
    # 10/8 是节后第一个上学日, 但家里还没录入 -> 仍不过期
    assert assignment_service.build_board_for(
        d, date(2026, 10, 8))["optional_items"][0].is_expired is False

    _add(app_client, "2026-10-08", "节后语文")
    assert assignment_service.build_board_for(
        d, date(2026, 10, 8))["optional_items"][0].is_expired is True


def test_today_optional_todo_not_expired(app_client):
    """当天还没做完的选做仍在"有空再做"里, 不算过期。"""
    today = date.today().isoformat()
    _add(app_client, today, "阅读课外书", is_optional=True)

    board = app_client.get("/api/board/today").json()
    assert board["optional_items"][0]["is_expired"] is False


def test_expiry_only_applies_to_unsettled_optional(app_client):
    """完成 / 跳过 / 必做 都不该被标过期。

    done 是事实完成; skipped 是家长主动放弃; 必做跨天没做叫漏做,
    继续由截止提醒覆盖 —— 只有"选做 + 没动过"才属于过期。
    """
    d = date(2026, 12, 1)
    ds = d.isoformat()

    done_id = _add(app_client, ds, "昨天选做已完成", is_optional=True).json()["created_ids"][0]
    app_client.patch(f"/api/assignments/{done_id}/status", json={"status": "done"})
    skip_id = _add(app_client, ds, "昨天选做已跳过", is_optional=True).json()["created_ids"][0]
    app_client.patch(f"/api/assignments/{skip_id}/status", json={"status": "skipped"})
    _add(app_client, ds, "昨天必做没做", is_optional=False)
    _add(app_client, ds, "昨天选做没做", is_optional=True)
    _add(app_client, "2026-12-02", "新的一天")

    board = assignment_service.build_board_for(d, date(2026, 12, 2))
    by_name = {i.task_name: i for i in board["optional_items"] + [
        x for group in board["by_subject"].values() for x in group
    ]}
    assert by_name["昨天选做没做"].is_expired is True
    assert by_name["昨天选做已完成"].is_expired is False
    assert by_name["昨天选做已跳过"].is_expired is False
    assert by_name["昨天必做没做"].is_expired is False


def test_expired_optional_not_counted_as_overdue(app_client):
    """选做过期不叫逾期: 既不进往期提醒, 行内也不标"已逾期"。"""
    d = date(2026, 12, 1)
    _add(
        app_client,
        d.isoformat(),
        "过期选做",
        is_optional=True,
        deadline_time="2026-12-01T08:00:00",
    )
    _add(app_client, "2026-12-02", "新的一天")

    board = assignment_service.build_board_for(d, date(2026, 12, 2))
    item = board["optional_items"][0]
    assert item.is_expired is True
    assert item.is_overdue is False

    today_board = app_client.get("/api/board/today").json()
    assert today_board["overdue_items"] == []


def test_board_expiry_respects_injected_today(app_client):
    """build_board_for 的 today 可注入, 过期判定必须用同一个 today。"""
    d = date(2026, 12, 1)
    _add(app_client, d.isoformat(), "选做", is_optional=True)
    _add(app_client, "2026-12-02", "新的一天")

    assert assignment_service.build_board_for(
        d, date(2026, 12, 2))["optional_items"][0].is_expired is True
    assert assignment_service.build_board_for(
        d, d)["optional_items"][0].is_expired is False


def test_dates_ignores_future_dates(app_client):
    """未来日期不能挤掉今天 —— 否则深色底又落到非今天的那张卡上。"""
    today = date.today()
    _add(app_client, today.isoformat(), "今天的作业")
    _add(app_client, (today + timedelta(days=2)).isoformat(), "两天后的作业")

    r = app_client.get("/api/board/dates", params={"limit": 3})
    days = r.json()["dates"]
    assert days[0]["date"] == today.isoformat()
    assert all(d["date"] <= today.isoformat() for d in days), "不应返回未来日期"


def test_dates_marks_days_with_data(app_client):
    """has_data 让前端能区分"空卡"和"真有作业但没做完"。"""
    today = date.today()
    _add(app_client, today.isoformat(), "甲")
    _add(app_client, (today - timedelta(days=1)).isoformat(), "乙")
    days = app_client.get("/api/board/dates", params={"limit": 3}).json()["dates"]
    by_date = {d["date"]: d for d in days}
    assert by_date[today.isoformat()]["has_data"] is True
    assert by_date[(today - timedelta(days=1)).isoformat()]["has_data"] is True


def test_board_by_date_matches_today_shape(app_client):
    """指定今天时, /board 与 /board/today 应完全一致."""
    _add(app_client, date.today().isoformat(), "甲")
    a = app_client.get("/api/board/today").json()
    b = app_client.get("/api/board", params={"date": date.today().isoformat()}).json()
    for k in ("date", "progress", "has_data", "label", "is_today"):
        assert a[k] == b[k], f"{k} 不一致"


def test_board_by_date_returns_history(app_client):
    """历史日期可取, 且带 label 便于进度条区分."""
    old = (date.today() - timedelta(days=3)).isoformat()
    _add(app_client, old, "历史作业")
    r = app_client.get("/api/board", params={"date": old})
    assert r.status_code == 200
    b = r.json()
    assert b["date"] == old
    assert b["has_data"] is True
    assert b["is_today"] is False
    assert b["label"] != "今天"
    assert len(b["by_subject"]["语文"]) == 1


def test_history_board_has_no_upcoming_deadlines(app_client):
    """看历史日期时不提醒"未来 7 天到期" —— 对已过去的日子无意义."""
    old = (date.today() - timedelta(days=2)).isoformat()
    _add(app_client, old, "历史作业")
    _add(app_client, date.today().isoformat(), "今天作业")
    b = app_client.get("/api/board", params={"date": old}).json()
    assert b["upcoming_deadlines"] == []


def test_label_relative_to_today():
    today = date(2026, 9, 28)
    assert assignment_service._date_label(today, today) == "今天"
    assert assignment_service._date_label(today - timedelta(days=1), today) == "昨天"
    assert assignment_service._date_label(today - timedelta(days=2), today) == "前天"
    assert assignment_service._date_label(today - timedelta(days=4), today) == "4 天前"
    # 超过一周用具体日期
    assert assignment_service._date_label(date(2026, 9, 1), today) == "9月1日"


def test_list_recent_dates_respects_limit():
    assert assignment_service.list_recent_dates(0) == []
    assert assignment_service.list_recent_dates(-1) == []
