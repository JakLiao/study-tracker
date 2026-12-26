"""迁移定义 (PostgreSQL, 按 version 有序).

约定:
- 每个步骤都幂等 (IF NOT EXISTS / 先查存在再建), schema_meta 丢失重跑也不会毁数据。
- 不要在这里自己 BEGIN/COMMIT: 迁移器按 version 包事务, 失败整版回滚。
- PostgreSQL 的 DDL 是事务性的, 因此不需要像 SQLite 那样做"备份 + 文件回滚"。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import psycopg

Step = str | Callable[[psycopg.Connection], None]


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    steps: tuple[Step, ...]


# ====== v1a: 家庭 / 孩子多租户基座 (M0) ======
#
# 三条业务约束落到 schema 上:
#   family_id / child_id 必填 -> 任何任务都能追溯到唯一归属, 天然隔离租户
#   subject 可空             -> 培训/习惯任务没有学科
#   task_kind               -> 学科作业 / 训练打卡 / 习惯, 统一任务池的区分依据
V1_BASE_STEPS: tuple[Step, ...] = (
    """
    CREATE TABLE IF NOT EXISTS families (
        id          BIGSERIAL PRIMARY KEY,
        name        TEXT NOT NULL,
        created_at  TIMESTAMPTZ NOT NULL,
        updated_at  TIMESTAMPTZ NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS children (
        id          BIGSERIAL PRIMARY KEY,
        family_id   BIGINT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
        name        TEXT NOT NULL,
        grade       TEXT,
        created_at  TIMESTAMPTZ NOT NULL,
        updated_at  TIMESTAMPTZ NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_children_family ON children(family_id)",
)

# ====== v1b: 项目 / 统一任务表 (M1) ======
#
# 与 v1a 同属 version=1, 只是把同一版的步骤拆成两段, 好按阶段标记归属代码;
# 已建过库的实例不会重跑这一版, 拆分不影响任何现有数据。
V1_TASK_STEPS: tuple[Step, ...] = (
    """
    CREATE TABLE IF NOT EXISTS projects (
        id              BIGSERIAL PRIMARY KEY,
        family_id       BIGINT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
        child_id        BIGINT REFERENCES children(id) ON DELETE SET NULL,
        name            TEXT NOT NULL,
        project_type    TEXT NOT NULL DEFAULT 'custom',
        coach_name      TEXT,
        schedule_note   TEXT,
        status          TEXT NOT NULL DEFAULT 'active'
                        CHECK (status IN ('active','paused','archived')),
        created_at      TIMESTAMPTZ NOT NULL,
        updated_at      TIMESTAMPTZ NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_projects_family ON projects(family_id)",
    "CREATE INDEX IF NOT EXISTS idx_projects_child ON projects(child_id)",
    """
    CREATE TABLE IF NOT EXISTS parsed_batches (
        id                  BIGSERIAL PRIMARY KEY,
        raw_text            TEXT NOT NULL,
        raw_text_hash       TEXT NOT NULL UNIQUE,
        parsed_at           TIMESTAMPTZ NOT NULL,
        ai_model_version    TEXT NOT NULL,
        result_count        INTEGER NOT NULL,
        status              TEXT NOT NULL DEFAULT 'pending'
                            CHECK (status IN ('pending','confirmed','discarded')),
        note                TEXT
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_batches_hash ON parsed_batches(raw_text_hash)",
    """
    CREATE TABLE IF NOT EXISTS assignments (
        id              BIGSERIAL PRIMARY KEY,
        family_id       BIGINT NOT NULL REFERENCES families(id),
        child_id        BIGINT NOT NULL REFERENCES children(id),
        project_id      BIGINT REFERENCES projects(id) ON DELETE SET NULL,
        subject         TEXT,
        task_name       TEXT NOT NULL,
        due_date        DATE NOT NULL,
        deadline_time   TIMESTAMP,
        is_optional     BOOLEAN NOT NULL DEFAULT FALSE,
        est_minutes     INTEGER NOT NULL CHECK (est_minutes BETWEEN 1 AND 180),
        actual_minutes  INTEGER CHECK (actual_minutes IS NULL OR actual_minutes BETWEEN 0 AND 240),
        status          TEXT NOT NULL DEFAULT 'todo'
                        CHECK (status IN ('todo','doing','done','skipped')),
        task_type       TEXT,
        task_kind       TEXT NOT NULL DEFAULT 'subject'
                        CHECK (task_kind IN ('subject','training','habit')),
        source_span     TEXT NOT NULL,
        confidence      TEXT NOT NULL CHECK (confidence IN ('high','medium','low')),
        batch_id        BIGINT REFERENCES parsed_batches(id) ON DELETE SET NULL,
        created_at      TIMESTAMPTZ NOT NULL,
        updated_at      TIMESTAMPTZ NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_assignments_due_date ON assignments(due_date)",
    "CREATE INDEX IF NOT EXISTS idx_assignments_subject_due ON assignments(subject, due_date)",
    "CREATE INDEX IF NOT EXISTS idx_assignments_status ON assignments(status)",
    "CREATE INDEX IF NOT EXISTS idx_assignments_family_due ON assignments(family_id, due_date)",
    "CREATE INDEX IF NOT EXISTS idx_assignments_child_due ON assignments(child_id, due_date)",
    """
    CREATE TABLE IF NOT EXISTS completion_logs (
        id              BIGSERIAL PRIMARY KEY,
        assignment_id   BIGINT NOT NULL REFERENCES assignments(id) ON DELETE CASCADE,
        action          TEXT NOT NULL
                        CHECK (action IN ('created','status_changed','actual_logged','edited','deleted')),
        from_value      TEXT,
        to_value        TEXT,
        at              TIMESTAMPTZ NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_logs_assignment_at ON completion_logs(assignment_id, at)",
    """
    CREATE TABLE IF NOT EXISTS settings (
        key         TEXT PRIMARY KEY,
        value       TEXT NOT NULL,
        updated_at  TIMESTAMPTZ NOT NULL
    )
    """,
)

# v1 的完整步骤 = 多租户基座 + 统一任务池, 顺序与拆分前完全一致。
V1_STEPS: tuple[Step, ...] = V1_BASE_STEPS + V1_TASK_STEPS


# ====== v2: 每日三问 (M3 日结) ======
#
# F8 晚间三问: 难度 / 专注 / 情绪各一个固定档位, 30 秒记完。
# 为什么单独建表而不是塞进 settings:
#   - settings 是"家庭配置"的单值键, 一天一行的状态塞进去会变成
#     "reflect_2026-10-30" 这种键名, 周报要按日期区间扫键名, 既慢又脏;
#   - 这是孩子的纵向数据(将来要按周/学期聚合), 必须能按日期建索引。
#
# focus 可空: 1–2 年级用两问表情版(难度+情绪), 专注一题留空 —— 低龄孩子
# 对"专注"的自我报告不可靠, 不如不问。mood 必填, 因为它是当天最直接的信号。
# UNIQUE(family_id, child_id, reflect_date): 一天一条, 重复提交按覆盖处理
# (家长晚上记错了要改), 用 ON CONFLICT 实现幂等 upsert。
V2_STEPS: tuple[Step, ...] = (
    """
    CREATE TABLE IF NOT EXISTS daily_reflections (
        id              BIGSERIAL PRIMARY KEY,
        family_id       BIGINT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
        child_id        BIGINT NOT NULL REFERENCES children(id) ON DELETE CASCADE,
        reflect_date    DATE NOT NULL,
        difficulty      TEXT NOT NULL CHECK (difficulty IN ('easy','ok','hard')),
        focus           TEXT CHECK (focus IN ('good','ok','bad')),
        mood            TEXT NOT NULL CHECK (mood IN ('good','ok','bad')),
        note            TEXT,
        created_at      TIMESTAMPTZ NOT NULL,
        updated_at      TIMESTAMPTZ NOT NULL,
        UNIQUE (family_id, child_id, reflect_date)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_reflections_family_date "
    "ON daily_reflections(family_id, reflect_date)",
)


# ====== v3: 训练打卡 (M4) ======
#
# F18: 练琴/体育的"30 秒打卡" —— 时长 + 组数/次数 + 曲目段落。
#
# 为什么绑定 assignment 而不是只绑 project:
#   打卡记录的是"今天这条训练任务做了没有、做了多少", 而"今天有哪些
#   训练任务"本来就是 assignments 的一行。绑项目只能知道"钢琴练过",
#   却对不上看板上那条"曲目练习"的完成状态, 两边要各自维护一套进度。
#
# UNIQUE(assignment_id): 一条任务对应一次打卡。同一天重复练 (比如上午
# 音阶、晚上曲目) 在任务池里本来就是两条 assignment, 一任务一记录才
# 不会把两次练习压成一条。重复提交按覆盖处理 (家长填错了要能改)。
#
# duration_minutes 允许 0: 有些训练是"今天上课, 回家不用练", 家长仍想
# 记一笔"完成"; 0 分钟与"没打卡"是两件事, 不能混为一谈。
# sets / reps 可空: 钢琴记段落不记组数, 篮球记组数不记段落, 一个表
# 同时容纳两类, 不必为每种项目单独建表。
V3_STEPS: tuple[Step, ...] = (
    """
    CREATE TABLE IF NOT EXISTS training_logs (
        id                BIGSERIAL PRIMARY KEY,
        family_id         BIGINT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
        child_id          BIGINT NOT NULL REFERENCES children(id) ON DELETE CASCADE,
        assignment_id     BIGINT NOT NULL REFERENCES assignments(id) ON DELETE CASCADE,
        project_id        BIGINT REFERENCES projects(id) ON DELETE SET NULL,
        log_date          DATE NOT NULL,
        duration_minutes  INTEGER NOT NULL CHECK (duration_minutes BETWEEN 0 AND 240),
        sets              INTEGER CHECK (sets BETWEEN 0 AND 100),
        reps              INTEGER CHECK (reps BETWEEN 0 AND 1000),
        segment           TEXT,
        note              TEXT,
        created_at        TIMESTAMPTZ NOT NULL,
        updated_at        TIMESTAMPTZ NOT NULL,
        UNIQUE (assignment_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_training_family_date "
    "ON training_logs(family_id, log_date)",
    "CREATE INDEX IF NOT EXISTS idx_training_project_date "
    "ON training_logs(project_id, log_date)",
)


# ====== v4: 周课表 + 周计划项 (M5) ======
#
# F19 周课表: "钢琴周三 16:30-18:00"这类固定上课时段, 用来算每天的总负荷
# 和发现排期冲突。它是"计划", 不是"任务" —— 课表本身不落 assignments,
# 只有家长点「生成本周任务」时才把周计划项物化成任务。
#
# weekday 0=周一 ... 6=周日, 与 Python date.weekday() 对齐, 避免前后端
# 各有一套"周日是 0 还是 7"的换算。
# UNIQUE(family_id, project_id, weekday, start_time): 同一个项目同一时刻
# 只能有一节课; 重复点保存不会长出两条一样的课表。
# CHECK (end_time > start_time): 跨午夜的课 (如 23:30-00:30) 不支持,
# 小学生培训不会排到这个点, 允许反而会让"时长"算成负数。
#
# plan_items 是"每周重复做什么"的模板: 星期几 + 任务名 + 预计时长。
# weekdays 用逗号分隔的 0-6 ("0,2,4" = 一三五), 而不是 7 个布尔列:
# 一张表最多 7 天, 布尔列会让每加一个字段就多 7 列; 逗号串在服务层
# 解析成数组, 校验和展示都简单。为什么不用 PG 数组: 导出 JSON 时
# 数组是原生类型, 但本项目所有时间/日期字段都以文本导出保持一致,
# 这里也保持文本, 避免导出格式出现两种数组表达。
#
# plan_items 不存"哪一周": 它就是每周默认节奏, 生成时按当前周展开。
# 计划文档里的"默认继承上周 / 只改一天"在 MVP 用"改这一天的任务"
# 实现 (生成后直接在看板改), 不引入按周快照的复杂度。
V4_STEPS: tuple[Step, ...] = (
    """
    CREATE TABLE IF NOT EXISTS schedule_slots (
        id          BIGSERIAL PRIMARY KEY,
        family_id   BIGINT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
        child_id    BIGINT NOT NULL REFERENCES children(id) ON DELETE CASCADE,
        project_id  BIGINT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
        weekday     SMALLINT NOT NULL CHECK (weekday BETWEEN 0 AND 6),
        start_time  TIME NOT NULL,
        end_time    TIME NOT NULL,
        note        TEXT,
        created_at  TIMESTAMPTZ NOT NULL,
        updated_at  TIMESTAMPTZ NOT NULL,
        UNIQUE (family_id, project_id, weekday, start_time),
        CHECK (end_time > start_time)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_slots_family_weekday "
    "ON schedule_slots(family_id, weekday, start_time)",
    """
    CREATE TABLE IF NOT EXISTS plan_items (
        id          BIGSERIAL PRIMARY KEY,
        family_id   BIGINT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
        child_id    BIGINT NOT NULL REFERENCES children(id) ON DELETE CASCADE,
        task_kind   TEXT NOT NULL DEFAULT 'subject'
                    CHECK (task_kind IN ('subject','training','habit')),
        subject     TEXT,
        project_id  BIGINT REFERENCES projects(id) ON DELETE SET NULL,
        task_name   TEXT NOT NULL,
        est_minutes INTEGER NOT NULL CHECK (est_minutes BETWEEN 1 AND 180),
        weekdays    TEXT NOT NULL,
        active      BOOLEAN NOT NULL DEFAULT TRUE,
        created_at  TIMESTAMPTZ NOT NULL,
        updated_at  TIMESTAMPTZ NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_plan_items_family "
    "ON plan_items(family_id, active)",
)


# ====== v5: 孩子端星星 / 勋章 / 家长 PIN (双角色改造) ======
#
# 四张表 + 一列, 全部按规范 §5.1 落:
#
# kid_star_ledger  星星账本。正数=获得, 负数=消耗。同一条作业只能发一次星,
#                  靠 idx_star_ledger_assignment_once (partial unique index)
#                  兜住重复 PATCH —— 这是"幂等"落在 schema 上而不是应用层的
#                  理由: 并发两个请求同时发星时, 唯一索引才是真正的裁判。
# kid_medals       勋章。同一种勋章只记一次 (UNIQUE 约束)。
# kid_streaks      连续天数, 一天一行 (UNIQUE)。
# parent_access    家长 PIN。只存 PBKDF2 哈希, 不存明文; 一个家庭一条。
#
# 幂等要求: 每条 DDL 都带 IF NOT EXISTS, 重跑不会毁数据。
V5_STEPS: tuple[Step, ...] = (
    """
    CREATE TABLE IF NOT EXISTS kid_star_ledger (
        id            BIGSERIAL PRIMARY KEY,
        family_id     BIGINT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
        child_id      BIGINT NOT NULL REFERENCES children(id) ON DELETE CASCADE,
        star_date     DATE NOT NULL,
        stars         INTEGER NOT NULL,
        reason        TEXT NOT NULL,
        assignment_id BIGINT REFERENCES assignments(id) ON DELETE SET NULL,
        created_at    TIMESTAMPTZ NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_star_ledger_family_date "
    "ON kid_star_ledger(family_id, star_date)",
    # 同一条作业只能发一次星, 防止重复 PATCH 叠发。
    # partial: assignment_id 可空 (手动奖励 / 全完成奖励没有对应作业),
    # 所以索引条件必须写 WHERE assignment_id IS NOT NULL, 否则 NULL 行互相冲突。
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_star_ledger_assignment_once "
    "ON kid_star_ledger(assignment_id) WHERE assignment_id IS NOT NULL",
    """
    CREATE TABLE IF NOT EXISTS kid_medals (
        id          BIGSERIAL PRIMARY KEY,
        family_id   BIGINT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
        child_id    BIGINT NOT NULL REFERENCES children(id) ON DELETE CASCADE,
        medal_key   TEXT NOT NULL,
        earned_date DATE NOT NULL,
        meta        TEXT,
        created_at  TIMESTAMPTZ NOT NULL,
        UNIQUE (family_id, child_id, medal_key)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS kid_streaks (
        id             BIGSERIAL PRIMARY KEY,
        family_id      BIGINT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
        child_id       BIGINT NOT NULL REFERENCES children(id) ON DELETE CASCADE,
        streak_date    DATE NOT NULL,
        current_streak INTEGER NOT NULL DEFAULT 0,
        best_streak    INTEGER NOT NULL DEFAULT 0,
        stars_earned    INTEGER NOT NULL DEFAULT 0,
        tasks_done     INTEGER NOT NULL DEFAULT 0,
        updated_at     TIMESTAMPTZ NOT NULL,
        UNIQUE (family_id, child_id, streak_date)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS parent_access (
        id         BIGSERIAL PRIMARY KEY,
        family_id  BIGINT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
        pin_hash   TEXT NOT NULL,
        created_at TIMESTAMPTZ NOT NULL,
        updated_at TIMESTAMPTZ NOT NULL,
        UNIQUE (family_id)
    )
    """,
    # 晚间小结加标签列 (多标签, 逗号分隔的 code)。
    "ALTER TABLE daily_reflections ADD COLUMN IF NOT EXISTS tags TEXT",
)


# ====== v6: 星星账本补 note 列 (2026-11-01) ======
#
# 为什么单独一版而不是并进 v5: v5 已经在生产库跑过了 (schema_meta 记着
# version=5), 并进去也不会重跑, 老库拿不到新列。
#
# 补的是什么: 账本的 reason 存的是机器码 (earn_task / bonus_manual /
# bonus_all_done / spend), 前端按 code 映射成中文。但家长手动奖励时会写
# 一句说明 ("今天主动复习"), 那是给人看的, 不是给程序判断的 ——
# 之前这行字无处安放, 接口收下了参数又丢掉, 家长填了看不见。
# note 列专门放它, code 与人话分开存。
V6_STEPS: tuple[Step, ...] = (
    "ALTER TABLE kid_star_ledger ADD COLUMN IF NOT EXISTS note TEXT",
)


# ====== v7: 学习宝石 / 神秘商人 / 九尾狐灵宠 (2026-11-21) ======
#
# 为什么宝石不并进 kid_star_ledger: 星星衡量"有没有做", 宝石衡量"做得好不好",
# 两者来源、消费、撤销规则都不同。混在一张表里会让星星罐的余额被宝石污染。
#
# kid_pet 只存"当前这一只"; 九尾圆满重开时把这一行写进 kid_pet_history 再删,
# 所以 UNIQUE(family_id, child_id) 天然保证"同时只有一只"。
V7_STEPS: tuple[Step, ...] = (
    """
    CREATE TABLE IF NOT EXISTS kid_gem_ledger (
        id            BIGSERIAL PRIMARY KEY,
        family_id     BIGINT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
        child_id      BIGINT NOT NULL REFERENCES children(id) ON DELETE CASCADE,
        gem_date      DATE NOT NULL,
        gems          INTEGER NOT NULL CHECK (gems <> 0),
        reason        TEXT NOT NULL,
        assignment_id BIGINT REFERENCES assignments(id) ON DELETE SET NULL,
        client_token  TEXT,
        note          TEXT,
        created_at    TIMESTAMPTZ NOT NULL
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_gem_ledger_family_child_date
        ON kid_gem_ledger(family_id, child_id, gem_date)
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS idx_gem_ledger_assignment_once
        ON kid_gem_ledger(assignment_id) WHERE assignment_id IS NOT NULL
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS idx_gem_ledger_client_token
        ON kid_gem_ledger(client_token) WHERE client_token IS NOT NULL
    """,
    """
    CREATE TABLE IF NOT EXISTS kid_item_inventory (
        id         BIGSERIAL PRIMARY KEY,
        family_id  BIGINT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
        child_id   BIGINT NOT NULL REFERENCES children(id) ON DELETE CASCADE,
        item_key   TEXT NOT NULL,
        quantity   INTEGER NOT NULL DEFAULT 0 CHECK (quantity >= 0),
        updated_at TIMESTAMPTZ NOT NULL,
        UNIQUE (family_id, child_id, item_key)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS kid_pet (
        id         BIGSERIAL PRIMARY KEY,
        family_id  BIGINT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
        child_id   BIGINT NOT NULL REFERENCES children(id) ON DELETE CASCADE,
        pet_key    TEXT NOT NULL DEFAULT 'nine_tail_fox',
        fed_total  INTEGER NOT NULL DEFAULT 0 CHECK (fed_total BETWEEN 0 AND 80),
        claimed_at TIMESTAMPTZ NOT NULL,
        hatched_at TIMESTAMPTZ,
        updated_at TIMESTAMPTZ NOT NULL,
        UNIQUE (family_id, child_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS kid_pet_history (
        id           BIGSERIAL PRIMARY KEY,
        family_id    BIGINT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
        child_id     BIGINT NOT NULL REFERENCES children(id) ON DELETE CASCADE,
        pet_key      TEXT NOT NULL,
        fed_total    INTEGER NOT NULL,
        completed_at TIMESTAMPTZ NOT NULL
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_pet_history_family_child
        ON kid_pet_history(family_id, child_id, completed_at)
    """,
    """
    CREATE TABLE IF NOT EXISTS kid_certificate (
        id        BIGSERIAL PRIMARY KEY,
        family_id BIGINT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
        child_id  BIGINT NOT NULL REFERENCES children(id) ON DELETE CASCADE,
        cert_key  TEXT NOT NULL,
        earned_at TIMESTAMPTZ NOT NULL,
        UNIQUE (family_id, child_id, cert_key)
    )
    """,
)


V8_STEPS = (
    """
    CREATE TABLE IF NOT EXISTS kid_gem_audit (
        id             BIGSERIAL PRIMARY KEY,
        family_id      BIGINT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
        child_id       BIGINT NOT NULL REFERENCES children(id) ON DELETE CASCADE,
        action         TEXT NOT NULL,
        delta          INTEGER NOT NULL,
        balance_before INTEGER NOT NULL,
        balance_after  INTEGER NOT NULL,
        ref_type       TEXT,
        ref_id         BIGINT,
        note           TEXT,
        created_at     TIMESTAMPTZ NOT NULL
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_gem_audit_family_child
        ON kid_gem_audit(family_id, child_id, id DESC)
    """,
)


# ====== v9: 清理无效的计时记录 (2026-11-21) ======
#
# 孩子端计时器早期最小记 1 分钟, 误触「开始→立刻停止」就会写下 1 分钟的
# 实耗。这些假数据会把总用时 / 平均实耗 / 估时偏差都拉低, 所以按用户
# 要求清掉: 历史遗留下来的 <=1 分钟一律置空, 统计自然回落到预估用时
# (各处统计都是 COALESCE(actual_minutes, est_minutes))。
# 新的计时逻辑已改为不足 3 分钟不写入, 不会再有同类脏数据。
V9_STEPS = (
    """
    UPDATE assignments
       SET actual_minutes = NULL
     WHERE actual_minutes IS NOT NULL
       AND actual_minutes <= 1
    """,
)


# ====== v10: 宝石活动 · 幸运转盘 (2026-12-25) ======
#
# 两张表, 职责分开:
# - gem_activities      活动配置 (奖品存 JSONB)。一个孩子同时只允许一个
#   published 活动 —— 靠 partial unique index 兜住并发发布。
# - gem_activity_spins  抽奖流水 (每次抽奖一行)。抽奖次数统计是纯 COUNT,
#   幂等靠 client_token 唯一索引。
#
# 金额**不**存在这里: 中奖后照常写 kid_gem_ledger + kid_gem_audit,
# 流水只存"抽到了哪一档"。存储分开, 展示时合并。
V10_STEPS: tuple[Step, ...] = (
    """
    CREATE TABLE IF NOT EXISTS gem_activities (
        id            BIGSERIAL PRIMARY KEY,
        family_id     BIGINT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
        child_id      BIGINT NOT NULL REFERENCES children(id) ON DELETE CASCADE,
        title         TEXT NOT NULL,
        status        TEXT NOT NULL DEFAULT 'draft',
        start_date    DATE NOT NULL,
        end_date      DATE NOT NULL,
        daily_limit   INTEGER NOT NULL CHECK (daily_limit > 0),
        total_limit   INTEGER NOT NULL CHECK (total_limit > 0),
        prizes        JSONB NOT NULL,
        published_at  TIMESTAMPTZ,
        created_at    TIMESTAMPTZ NOT NULL,
        updated_at    TIMESTAMPTZ NOT NULL,
        CHECK (end_date >= start_date)
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_gem_activities_family_child
        ON gem_activities(family_id, child_id, created_at DESC)
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS idx_gem_activities_one_published
        ON gem_activities(family_id, child_id) WHERE status = 'published'
    """,
    """
    CREATE TABLE IF NOT EXISTS gem_activity_spins (
        id           BIGSERIAL PRIMARY KEY,
        family_id    BIGINT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
        child_id     BIGINT NOT NULL REFERENCES children(id) ON DELETE CASCADE,
        activity_id  BIGINT NOT NULL REFERENCES gem_activities(id) ON DELETE CASCADE,
        spin_date    DATE NOT NULL,
        prize_index  INTEGER NOT NULL,
        prize_key    TEXT NOT NULL,
        prize_label  TEXT NOT NULL,
        gems         INTEGER NOT NULL CHECK (gems >= 0),
        probability  INTEGER NOT NULL,
        client_token TEXT,
        created_at   TIMESTAMPTZ NOT NULL
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_activity_spins_count
        ON gem_activity_spins(activity_id, child_id, spin_date)
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS idx_activity_spins_token
        ON gem_activity_spins(client_token) WHERE client_token IS NOT NULL
    """,
)


# ====== v11: 活动皮肤 (2026-12-26) ======
#
# 家长做活动时可以选皮肤: 圣诞 (历史默认) / 元旦新年。已有活动一律按
# 默认值 'christmas' 回填, 老数据行为不变。
V11_STEPS: tuple[Step, ...] = (
    """
    ALTER TABLE gem_activities
        ADD COLUMN IF NOT EXISTS theme TEXT NOT NULL DEFAULT 'christmas'
    """,
)


# ====== v12: 贴纸册领奖记录 (2026-12-26) ======
#
# 贴纸本身不落库: 状态 / 累计 / 页码 / 金边全部从 assignments 实时推导。
# 这张表只记"哪一页已经拆过礼物" —— 唯一约束兜底幂等, 领奖时同一事务
# 里给 kid_item_inventory 加 1 颗能量石。
# reward_item 是物品键 (对齐 shop_service.SHOP_ITEMS), 有意保持开放、
# 表上不加 CHECK: 合法值由服务层 sticker_service.REWARD_ITEM 单一来源约束。
V12_STEPS: tuple[Step, ...] = (
    """
    CREATE TABLE IF NOT EXISTS kid_sticker_awards (
        id          BIGSERIAL PRIMARY KEY,
        family_id   BIGINT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
        child_id    BIGINT NOT NULL REFERENCES children(id) ON DELETE CASCADE,
        page_no     INTEGER NOT NULL CHECK (page_no >= 1),
        reward_item TEXT NOT NULL DEFAULT 'energy_stone',
        quantity    INTEGER NOT NULL DEFAULT 1 CHECK (quantity >= 1),
        created_at  TIMESTAMPTZ NOT NULL,
        UNIQUE (family_id, child_id, page_no)
    )
    """,
)


MIGRATIONS: tuple[Migration, ...] = (
    Migration(version=1, name="baseline", steps=V1_STEPS),
    Migration(version=2, name="daily_reflections", steps=V2_STEPS),
    Migration(version=3, name="training_logs", steps=V3_STEPS),
    Migration(version=4, name="week_plan", steps=V4_STEPS),
    Migration(version=5, name="kid_rewards", steps=V5_STEPS),
    Migration(version=6, name="kid_reward_note", steps=V6_STEPS),
    Migration(version=7, name="gems_pet_shop", steps=V7_STEPS),
    Migration(version=8, name="gem_audit", steps=V8_STEPS),
    Migration(version=9, name="clean_short_timer_minutes", steps=V9_STEPS),
    Migration(version=10, name="gem_activity_lottery", steps=V10_STEPS),
    Migration(version=11, name="activity_theme", steps=V11_STEPS),
    Migration(version=12, name="kid_sticker_awards", steps=V12_STEPS),
)
