"""Pydantic DTO (v2 风格).

DTO 与 DB 行解耦, 用 row_to_dto / dto_to_dict 转换.
"""
from __future__ import annotations

import re
from datetime import date, datetime, time
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from . import config


Subject = Literal["语文", "数学", "英语"]
Status = Literal["todo", "doing", "done", "skipped"]
Confidence = Literal["high", "medium", "low"]
TaskKind = Literal["subject", "training", "habit"]
ProjectStatus = Literal["active", "paused", "archived"]


# ====== Parse 接口 ======
class ParseRequest(BaseModel):
    raw_text: Annotated[str, Field(min_length=1, max_length=10000)]


class ParsedItem(BaseModel):
    """AI 解析出的单条任务. 入库前家长可编辑."""

    model_config = ConfigDict(extra="ignore")

    subject: Subject
    task_name: Annotated[str, Field(min_length=1, max_length=200)]
    due_date: date | None = None
    deadline_time: datetime | None = None
    is_optional: bool = False
    est_minutes: int | None = Field(default=None, ge=1, le=180)
    task_type: str | None = Field(default=None, max_length=50)
    source_span: Annotated[str, Field(min_length=1, max_length=500)]
    confidence: Confidence = "medium"

    @field_validator("source_span")
    @classmethod
    def _strip_source_span(cls, v: str) -> str:
        v2 = v.strip()
        if not v2:
            raise ValueError("source_span 不能为空")
        return v2


class ParseResponse(BaseModel):
    batch_id: int
    items: list[ParsedItem]
    model_version: str


# ====== Batch 入库 ======
class AssignmentCreate(BaseModel):
    """入库时由家长确认/编辑后的单条. id 可选.

    M1 统一任务池: task_kind=subject 时 subject 必填; 培训/习惯用 project_id 归类,
    subject 必须为空 —— 否则 DTO/看板会出现"钢琴任务挂在语文下"的假分类.
    """

    model_config = ConfigDict(extra="ignore")

    id: int | None = None
    subject: Subject | None = None
    task_kind: TaskKind = "subject"
    project_id: int | None = None
    task_name: Annotated[str, Field(min_length=1, max_length=200)]
    due_date: date
    deadline_time: datetime | None = None
    is_optional: bool = False
    est_minutes: Annotated[int, Field(ge=1, le=180)]
    task_type: str | None = Field(default=None, max_length=50)
    source_span: Annotated[str, Field(min_length=1, max_length=500)] = ""
    confidence: Confidence = "medium"

    @model_validator(mode="after")
    def _check_kind_subject(self) -> "AssignmentCreate":
        if self.task_kind == "subject" and self.subject is None:
            raise ValueError("学科作业必须选择科目")
        if self.task_kind != "subject" and self.subject is not None:
            raise ValueError("培训/习惯任务不能挂科目")
        return self


class BatchCreateRequest(BaseModel):
    batch_id: int | None = None  # 解析批次 ID (可有可无, 手动添加可为空)
    items: list[AssignmentCreate] = Field(min_length=1)


class SkippedAssignment(BaseModel):
    """被去重跳过的作业摘要, 用于告知家长跳过了什么."""
    task_name: str
    subject: Subject | None = None
    task_kind: TaskKind = "subject"
    due_date: date
    reason: str


class BatchCreateResponse(BaseModel):
    created_ids: list[int]
    skipped: list[SkippedAssignment] = Field(default_factory=list)


# ====== Assignment DTO (看板 / 列表) ======
class AssignmentDTO(BaseModel):
    id: int
    subject: Subject | None
    task_kind: TaskKind
    project_id: int | None
    project_name: str | None
    task_name: str
    due_date: date
    deadline_time: datetime | None
    is_optional: bool
    est_minutes: int
    actual_minutes: int | None
    status: Status
    task_type: str | None
    source_span: str
    confidence: Confidence
    batch_id: int | None
    created_at: datetime
    updated_at: datetime
    # 计算字段, 不落库: 由看板/列表查询的 EXISTS 子查询带出。
    a_plus: bool = False
    # 已过截止时间且仍未收尾 (M2 执行台). 计算字段, 不落库: 判定依赖
    # "现在", 存进 DTO 才能让看板与列表用同一口径显示逾期标记。
    is_overdue: bool = False
    # 选做跨过周末/长假后, 直到家里录入下一个上学日才过期 (2026-12-04).
    # 计算字段, 不落库: 由 assignment_service 按校历 + 录入记录判定。
    is_expired: bool = False


# ====== 看板 ======
class TodayBoard(BaseModel):
    date: date
    is_late_night: bool  # 凌晨 0-5 点
    progress: dict[str, int]  # {"done": N, "total": M}
    by_subject: dict[str, list[AssignmentDTO]]
    by_kind: dict[str, list[AssignmentDTO]]  # 培训 / 习惯
    optional_items: list[AssignmentDTO]
    upcoming_deadlines: list[AssignmentDTO]  # 本周内非今日到期的
    has_data: bool


# ====== 状态切换 ======
class StatusPatch(BaseModel):
    status: Status


class CompletionPatch(BaseModel):
    actual_minutes: Annotated[int, Field(ge=0, le=240)]


class OptionalPatch(BaseModel):
    is_optional: bool


class AssignmentEdit(BaseModel):
    """局部更新一条已入库的作业.

    所有字段默认 None, 且必须区分"没传"与"传了 null"两种情况:
      没传               -> 保持原值 (PATCH 语义)
      deadline_time=null -> 清空截止时间
      task_type=null     -> 清空类型
    靠 model_fields_set 判定字段是否出现在请求里, 见 assignment_service.edit_assignment。
    """

    model_config = ConfigDict(extra="ignore")

    task_name: Annotated[str | None, Field(default=None, min_length=1, max_length=200)] = None
    est_minutes: Annotated[int | None, Field(default=None, ge=1, le=180)] = None
    task_type: str | None = Field(default=None, max_length=50)
    due_date: date | None = None
    deadline_time: datetime | None = None
    subject: Subject | None = None
    # M1: 任务归属可从"学科作业"改成"培训/习惯", 也可以换项目。
    task_kind: TaskKind | None = None
    project_id: int | None = None
    # 2026-10-02: 编辑弹窗补上「是否选做」, 与手动添加对齐。
    # 类型必须是 bool | None 而不是 bool: 这个模型靠 model_fields_set
    # 区分"没传"与"传了", 而 is_optional 是 False 才是合法值 —— 写成
    # bool 会让 False 与"没传"都落进同一个默认值, 取消选做就永远发不出去。
    # 之前只能走行内按钮的 /optional 专用接口, 这里补齐后两个弹窗字段一致。
    is_optional: bool | None = None

    @field_validator("task_name")
    @classmethod
    def _strip_task_name(cls, v: str | None) -> str | None:
        # 去首尾空白后再判非空: 否则 "   " 能过 min_length=1 入库,
        # 看板只显示一个空标签, 家长完全看不出这条作业叫什么。
        if v is None:
            return None
        v2 = v.strip()
        if not v2:
            raise ValueError("task_name 不能为空")
        return v2


# ====== Settings ======
class SettingItem(BaseModel):
    key: str
    value: str


class SettingsResponse(BaseModel):
    items: list[SettingItem]


class SettingPatch(BaseModel):
    value: str


# ====== 项目 / 统一任务池 (M1) ======
class ProjectCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: Annotated[str, Field(min_length=1, max_length=60)]
    project_type: Annotated[str, Field(default="custom", max_length=30)] = "custom"
    coach_name: Annotated[str | None, Field(default=None, max_length=60)] = None
    schedule_note: Annotated[str | None, Field(default=None, max_length=200)] = None

    @field_validator("name")
    @classmethod
    def _strip_name(cls, v: str) -> str:
        v2 = v.strip()
        if not v2:
            raise ValueError("项目名不能为空")
        return v2


class ProjectPatch(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: Annotated[str | None, Field(default=None, min_length=1, max_length=60)] = None
    project_type: Annotated[str | None, Field(default=None, max_length=30)] = None
    coach_name: Annotated[str | None, Field(default=None, max_length=60)] = None
    schedule_note: Annotated[str | None, Field(default=None, max_length=200)] = None
    status: ProjectStatus | None = None


class ProjectDTO(BaseModel):
    id: int
    name: str
    project_type: str
    coach_name: str | None
    schedule_note: str | None
    status: ProjectStatus
    created_at: datetime
    updated_at: datetime


class ProjectTemplateTask(BaseModel):
    task_name: str
    est_minutes: int
    task_type: str | None = None


class ProjectTemplate(BaseModel):
    key: str
    label: str
    task_kind: TaskKind
    project_type: str
    default_name: str
    tasks: list[ProjectTemplateTask]


class ProjectTemplatesResponse(BaseModel):
    items: list[ProjectTemplate]


class QuickAddRequest(BaseModel):
    """一键添加: 模板任务 / 常做任务点一下直接入库.

    due_date 默认由前端传今天; est_minutes 缺省时取模板值或 15。
    """

    model_config = ConfigDict(extra="ignore")

    task_name: Annotated[str, Field(min_length=1, max_length=200)]
    due_date: date
    task_kind: TaskKind = "subject"
    subject: Subject | None = None
    project_id: int | None = None
    est_minutes: Annotated[int, Field(default=15, ge=1, le=180)] = 15
    task_type: str | None = Field(default=None, max_length=50)
    is_optional: bool = False

    @model_validator(mode="after")
    def _check_kind_subject(self) -> "QuickAddRequest":
        if self.task_kind == "subject" and self.subject is None:
            raise ValueError("学科作业必须选择科目")
        if self.task_kind != "subject" and self.subject is not None:
            raise ValueError("培训/习惯任务不能挂科目")
        return self


# ====== 训练打卡 (M4) ======
class TrainingLogSave(BaseModel):
    """训练打卡: 时长 + 组数/次数 + 曲目段落.

    三个量化字段里只有时长必填 —— 打卡的核心问题是"练没练、练了多久",
    组数和段落是加分项。强制全部填满会让家长在晚上嫌麻烦而直接放弃,
    30 秒打卡的设计初衷就是不能有第二个必填项。
    """

    model_config = ConfigDict(extra="ignore")

    assignment_id: int
    duration_minutes: Annotated[int, Field(ge=0, le=240)]
    # 0 组/0 次没有意义, 但留 0 作为合法值可以让"今天只做了热身"这类
    # 记录成立; 真正的空值走 None (没填就不传)。
    sets: Annotated[int | None, Field(default=None, ge=0, le=100)] = None
    reps: Annotated[int | None, Field(default=None, ge=0, le=1000)] = None
    segment: Annotated[str | None, Field(default=None, max_length=60)] = None
    note: Annotated[str | None, Field(default=None, max_length=200)] = None

    @field_validator("segment", "note")
    @classmethod
    def _strip_text(cls, v: str | None) -> str | None:
        # 空串/纯空白一律落成 None: 前端口径是"没填就不传", 但输入框
        # 清空后可能送来 "", 直接入库会留下"有段落但内容是空"的脏数据。
        if v is None:
            return None
        v2 = v.strip()
        return v2 or None


# ====== 周课表 + 周计划 (M5) ======
def _norm_hhmm(value: str) -> str:
    """把 "16:30" / "16:30:00" 统一成 "16:30", 并校验是合法时刻."""
    try:
        parsed = time.fromisoformat(str(value).strip())
    except (ValueError, TypeError) as e:
        raise ValueError("时间格式应为 HH:MM") from e
    return parsed.strftime("%H:%M")


def _norm_weekdays(value: list[int]) -> list[int]:
    """星期取值去重排序并限定 0-6 (0=周一). 空列表视为非法."""
    try:
        nums = sorted({int(v) for v in value})
    except (ValueError, TypeError) as e:
        raise ValueError("星期必须是 0-6 的整数") from e
    if not nums:
        raise ValueError("至少选择一天")
    if nums[0] < 0 or nums[-1] > 6:
        raise ValueError("星期必须是 0-6 的整数")
    return nums


class ScheduleSlotCreate(BaseModel):
    """一条固定上课时段. 时间用 "HH:MM" 文本, 与前端 time 输入框一致."""

    model_config = ConfigDict(extra="ignore")

    project_id: int
    weekday: Annotated[int, Field(ge=0, le=6)]
    start_time: str
    end_time: str
    note: Annotated[str | None, Field(default=None, max_length=60)] = None

    @field_validator("start_time", "end_time")
    @classmethod
    def _check_time(cls, v: str) -> str:
        return _norm_hhmm(v)

    @field_validator("note")
    @classmethod
    def _strip_note(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v2 = v.strip()
        return v2 or None

    @model_validator(mode="after")
    def _check_order(self) -> "ScheduleSlotCreate":
        if _norm_hhmm(self.end_time) <= _norm_hhmm(self.start_time):
            raise ValueError("结束时间必须晚于开始时间")
        return self


class ScheduleSlotPatch(BaseModel):
    """课表时段局部更新. 只看 model_fields_set, 区分"没传"与"清空备注"."""

    model_config = ConfigDict(extra="ignore")

    project_id: int | None = None
    weekday: Annotated[int | None, Field(default=None, ge=0, le=6)] = None
    start_time: str | None = None
    end_time: str | None = None
    note: Annotated[str | None, Field(default=None, max_length=60)] = None

    @field_validator("start_time", "end_time")
    @classmethod
    def _check_time(cls, v: str | None) -> str | None:
        return None if v is None else _norm_hhmm(v)

    @field_validator("note")
    @classmethod
    def _strip_note(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v2 = v.strip()
        return v2 or None


class PlanItemCreate(BaseModel):
    """周计划项: 每周固定要做的任务模板 (星期几 + 任务名 + 预计时长)."""

    model_config = ConfigDict(extra="ignore")

    task_kind: TaskKind = "subject"
    subject: Subject | None = None
    project_id: int | None = None
    task_name: Annotated[str, Field(min_length=1, max_length=200)]
    est_minutes: Annotated[int, Field(ge=1, le=180)] = 15
    weekdays: list[int]

    @field_validator("task_name")
    @classmethod
    def _strip_name(cls, v: str) -> str:
        v2 = v.strip()
        if not v2:
            raise ValueError("任务名不能为空")
        return v2

    @field_validator("weekdays")
    @classmethod
    def _check_weekdays(cls, v: list[int]) -> list[int]:
        return _norm_weekdays(v)

    @model_validator(mode="after")
    def _check_kind_subject(self) -> "PlanItemCreate":
        if self.task_kind == "subject":
            if self.subject is None:
                raise ValueError("学科任务必须选择科目")
            if self.project_id is not None:
                raise ValueError("学科任务不能挂项目")
        else:
            if self.subject is not None:
                raise ValueError("培训/习惯任务不能挂科目")
        return self


class PlanItemPatch(BaseModel):
    """周计划项局部更新. 用 model_fields_set 处理 null 清空."""

    model_config = ConfigDict(extra="ignore")

    task_kind: TaskKind | None = None
    subject: Subject | None = None
    project_id: int | None = None
    task_name: Annotated[str | None, Field(default=None, min_length=1, max_length=200)] = None
    est_minutes: Annotated[int | None, Field(default=None, ge=1, le=180)] = None
    weekdays: list[int] | None = None
    active: bool | None = None

    @field_validator("task_name")
    @classmethod
    def _strip_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v2 = v.strip()
        if not v2:
            raise ValueError("任务名不能为空")
        return v2

    @field_validator("weekdays")
    @classmethod
    def _check_weekdays(cls, v: list[int] | None) -> list[int] | None:
        return None if v is None else _norm_weekdays(v)


# ====== 每日三问 (M3 日结) ======
ReflectionDifficulty = Literal["easy", "ok", "hard"]
ReflectionFocus = Literal["good", "ok", "bad"]
ReflectionMood = Literal["good", "ok", "bad"]

# 晚间小结的标签 (双角色改造 §5.6)。落库时逗号分隔存 code, 读出来是数组。
# 只允许这 6 个 code: 前端点选给的是固定几个, 服务端再兜一道 ——
# 标签会进周报聚合, 混进自由文本会让"本周错题多出现几次"这类统计失去意义。
STAR_TAGS: tuple[str, ...] = (
    "slow_writing",
    "reread",
    "many_errors",
    "unfamiliar",
    "good_pace",
    "focused",
)


class DailyReflectionSave(BaseModel):
    """晚间三问提交.

    档位是固定枚举而不是 1-5 分滑杆: 家长在晚上已经累了, 三个表情点一下
    就完事, 滑杆还要对准刻度。枚举的另一层好处是周报能直接按档位聚合,
    不用先做"分数分桶"。
    """

    model_config = ConfigDict(extra="ignore")

    date: date
    difficulty: ReflectionDifficulty
    # 低年级两问版不填专注; 普通模式也允许留空(孩子说"不知道"时不强迫)。
    focus: ReflectionFocus | None = None
    mood: ReflectionMood
    note: Annotated[str | None, Field(default=None, max_length=200)] = None
    # 标签快选 (多选)。不传 = 不改标签; 传空数组 = 清空标签。
    tags: list[str] | None = None

    @field_validator("note")
    @classmethod
    def _strip_note(cls, v: str | None) -> str | None:
        # 空串落库会变成"有备注但内容为空", 前端口径是"没写就不传"。
        if v is None:
            return None
        v2 = v.strip()
        return v2 or None

    @field_validator("tags")
    @classmethod
    def _check_tags(cls, v: list[str] | None) -> list[str] | None:
        # 非法 code 直接抛 ValueError -> FastAPI 校验失败 -> 4003。
        # 去重但保序: 前端按点击顺序给, 回显顺序跟着走, 家长才认得出
        # 自己点过哪几个。
        if v is None:
            return None
        out: list[str] = []
        for item in v:
            code = str(item).strip()
            if code not in STAR_TAGS:
                raise ValueError(f"tags 只允许 {'/'.join(STAR_TAGS)}")
            if code not in out:
                out.append(code)
        return out


class DailyReflection(BaseModel):
    """晚间三问的读取态 (双角色改造: 增加 tags)."""

    date: date
    difficulty: ReflectionDifficulty
    focus: ReflectionFocus | None = None
    mood: ReflectionMood
    note: str | None = None
    tags: list[str] = []
    updated_at: datetime | None = None


# ====== 孩子端: 星星罐 / 勋章 / 家长 PIN (双角色改造) ======
#
# 契约见 docs/07 §5.2。字段名一字不改, 前端直接按名字取值。
class StarLedgerItem(BaseModel):
    """星星账本的一行. 正数=获得, 负数=消耗."""

    id: int
    date: date
    stars: int
    reason: str
    # 家长手动奖励时写的一句话 (给人和孩子看); 机器发星时为空。
    note: str | None = None
    assignment_id: int | None = None
    created_at: datetime


class JarInfo(BaseModel):
    """星星罐. cap 是罐子容量 (20 颗封顶)."""

    date: date
    stars: int = 0
    cap: int = 20


class StreakInfo(BaseModel):
    """连续天数. last_date = 最后一条 streak 记录的日期."""

    current: int = 0
    best: int = 0
    last_date: date | None = None


class WeekInfo(BaseModel):
    """本周 (周一起算) 概览."""

    stars: int = 0
    days_active: int = 0
    tasks_done: int = 0


class KidStarsResponse(BaseModel):
    """GET /api/kid/stars 的完整结构."""

    balance: int = 0
    today_earned: int = 0
    jar: JarInfo
    streak: StreakInfo
    ledger: list[StarLedgerItem] = []
    week: WeekInfo


class StarGrantRequest(BaseModel):
    """家长手动奖励. stars 1..20."""

    model_config = ConfigDict(extra="ignore")

    stars: Annotated[int, Field(ge=1, le=20)]
    reason: Annotated[str, Field(max_length=60)] = ""


class StarRedeemRequest(BaseModel):
    """家长手动扣除 (换奖励). stars 1..999."""

    model_config = ConfigDict(extra="ignore")

    stars: Annotated[int, Field(ge=1, le=999)]
    reason: Annotated[str, Field(max_length=60)] = ""


class StarGrantResponse(BaseModel):
    balance: int
    today_earned: int


class StarRedeemResponse(BaseModel):
    balance: int


class MedalItem(BaseModel):
    """一枚勋章. icon 是内联 SVG path 的名字 (不是 emoji)."""

    medal_key: str
    name: str
    desc: str
    icon: str
    earned_date: date | None = None
    meta: dict[str, Any] | None = None


class KidMedalsResponse(BaseModel):
    items: list[MedalItem] = []
    locked: list[MedalItem] = []


class PinSetRequest(BaseModel):
    """设置家长 PIN: 4 位数字."""

    model_config = ConfigDict(extra="ignore")

    pin: Annotated[str, Field(max_length=16)]

    @field_validator("pin")
    @classmethod
    def _check_pin(cls, v: str) -> str:
        v2 = str(v).strip()
        if not re.fullmatch(r"\d{4}", v2):
            raise ValueError("PIN 必须是 4 位数字")
        return v2


class PinVerifyRequest(BaseModel):
    """校验家长 PIN."""

    model_config = ConfigDict(extra="ignore")

    pin: Annotated[str, Field(max_length=16)]

    @field_validator("pin")
    @classmethod
    def _check_pin(cls, v: str) -> str:
        v2 = str(v).strip()
        if not re.fullmatch(r"\d{4}", v2):
            raise ValueError("PIN 必须是 4 位数字")
        return v2


class PinStatusResponse(BaseModel):
    enabled: bool


class PinVerifyResponse(BaseModel):
    ok: bool


# ====== Analytics ======
class ReviewAnalytics(BaseModel):
    period: Literal["current", "last", "month"]
    period_start: date
    period_end: date
    sample_size: int
    note: str | None = None
    by_type: list[dict] = []
    top_overestimate: list[dict] = []
    top_underestimate: list[dict] = []


# ====== Health ======
class HealthResponse(BaseModel):
    status: Literal["ok"]
    ai_reachable: bool
    ai_model: str
    db_ok: bool


# ====== Helpers ======
def _as_date(value) -> date | None:
    """兼容 PG 原生 date 与旧文本日期."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def _as_datetime(value) -> datetime | None:
    """兼容 PG 原生 datetime 与旧 ISO 文本."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value))


def row_to_assignment_dto(row) -> AssignmentDTO:
    """DB 行 (psycopg dict_row) -> AssignmentDTO. 字段对齐."""
    return AssignmentDTO(
        id=row["id"],
        subject=row["subject"],
        task_kind=row["task_kind"],
        project_id=row["project_id"],
        # JOIN 出来的项目名; 单独查 assignments 时没有这一列, 兜成 None。
        project_name=row.get("project_name"),
        task_name=row["task_name"],
        due_date=_as_date(row["due_date"]),
        deadline_time=_as_datetime(row["deadline_time"]),
        is_optional=bool(row["is_optional"]),
        est_minutes=row["est_minutes"],
        actual_minutes=row["actual_minutes"],
        status=row["status"],
        task_type=row["task_type"],
        source_span=row["source_span"] or "",
        confidence=row["confidence"],
        batch_id=row["batch_id"],
        created_at=_as_datetime(row["created_at"]),
        updated_at=_as_datetime(row["updated_at"]),
        # 选做不参与"逾期": 它本来就不是必须交的, 用红字标逾期等于
        # 把"有空再做"重新说成欠账。选做跨天没做另有 is_expired。
        is_overdue=_is_overdue(row["deadline_time"], row["status"])
        and not bool(row["is_optional"]),
        a_plus=bool(row.get("a_plus", False)),
    )


def _is_overdue(deadline_time, status) -> bool:
    """截止时间已过且任务尚未收尾.

    口径:
      - done (做完了) 与 skipped (今天不做) 都不算逾期 —— 后者是家长
        主动决定不做, 再报红只会重复指责。
      - deadline_time 是本地墙钟时间 (TIMESTAMP 无时区), 因此用本地
        now 比较, 与看板"今天"的算法一致。
    """
    dl = _as_datetime(deadline_time)
    if dl is None or status not in ("todo", "doing"):
        return False
    return dl < datetime.now()


def validate_subject(value: str) -> Subject:
    if value not in config.SUBJECTS:
        raise ValueError(f"subject must be one of {config.SUBJECTS}")
    return value  # type: ignore[return-value]


def validate_status(value: str) -> Status:
    if value not in config.STATUSES:
        raise ValueError(f"status must be one of {config.STATUSES}")
    return value  # type: ignore[return-value]


# ====== 学习宝石 / 神秘商人 / 九尾狐灵宠 ======
class GemLedgerAssignment(BaseModel):
    id: int
    subject: str | None = None
    task_name: str
    task_kind: str = "subject"
    project_id: int | None = None
    project_name: str | None = None
    due_date: date | None = None


class GemLedgerItem(BaseModel):
    id: int
    date: date
    gems: int
    reason: str
    note: str | None = None
    assignment_id: int | None = None
    task_name: str | None = None
    subject: str | None = None
    assignment: GemLedgerAssignment | None = None
    created_at: datetime


class GemAuditItem(BaseModel):
    id: int
    action: str
    delta: int
    balance_before: int
    balance_after: int
    ref_type: str | None = None
    ref_id: int | None = None
    note: str | None = None
    created_at: datetime


class GemRewardCategory(BaseModel):
    value: str
    label: str


class KidGemsResponse(BaseModel):
    balance: int
    today_earned: int
    week_earned: int = 0
    ledger: list[GemLedgerItem] = []
    audit: list[GemAuditItem] = []
    categories: list[GemRewardCategory] = []


class GemGrantStatItem(BaseModel):
    label: str
    count: int
    gems: int


class GemGrantDateStat(BaseModel):
    date: date
    count: int
    gems: int


class GemGrantAuditResponse(BaseModel):
    items: list[GemLedgerItem] = []
    total_count: int = 0
    total_gems: int = 0
    # 统计按「发放日期」(gem_date) 归集, 不受补发操作时间影响
    by_date: list[GemGrantDateStat] = []
    by_subject: list[GemGrantStatItem] = []
    by_reason: list[GemGrantStatItem] = []


class GemAwardRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    assignment_id: int


class GemAwardResponse(BaseModel):
    assignment_id: int
    granted: bool
    balance: int


class GemGrantRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    gems: Annotated[int, Field(ge=1, le=20)]
    # 事由选项由设置页配置 (settings.gem_reward_categories), 这里不再写死枚举;
    # 未匹配到的值在 gem_service 里兜底成「其他」。
    category: Annotated[str, Field(max_length=40)] = "classwork"
    note: Annotated[str, Field(max_length=30)] = ""
    # 指定发放日期 (补发用), 空 = 今天; 不能晚于今天
    gem_date: Annotated[str, Field(max_length=10)] = ""
    client_token: Annotated[str, Field(min_length=8, max_length=64)]


class GemGrantResponse(BaseModel):
    granted: bool
    balance: int
    ledger_id: int | None = None


class GemRevokeResponse(BaseModel):
    revoked: bool
    balance: int


class CertificateItem(BaseModel):
    key: str
    name: str
    earned_at: datetime


class KidPetResponse(BaseModel):
    claimed: bool
    status: Literal["unclaimed", "egg", "fox"]
    fed_total: int = 0
    tails: int = 0
    next_tail_at: int | None = None
    can_hatch: bool = False
    has_thunder: bool = False
    maxed: bool = False
    completed_count: int = 0
    certificates: list[CertificateItem] = []
    energy_stones: int = 0
    gem_balance: int = 0


class PetFeedResponse(KidPetResponse):
    earned_certificate: CertificateItem | None = None


class ShopItem(BaseModel):
    key: str
    name: str
    desc: str
    price_gems: int
    owned: int
    max_owned: int | None = None
    locked: bool = False


class KidShopResponse(BaseModel):
    gem_balance: int
    items: list[ShopItem] = []


class ShopBuyRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    item_key: str
    quantity: int = 1


class ShopBuyResponse(BaseModel):
    gem_balance: int
    items: list[ShopItem] = []
    pet: KidPetResponse | None = None


class ActivityPrize(BaseModel):
    model_config = ConfigDict(extra="ignore")

    key: str = ""
    label: str = ""
    gems: int = 0
    probability: int = 0


class ActivityInfo(BaseModel):
    id: int
    title: str
    status: Literal["draft", "published", "archived"]
    # upcoming = 已发布但还没到开始日期。跟 ended 分开: 家长看到自己刚
    # 发布的活动标「已结束」, 会以为活动被莫名结束了 (然后反复点发布)。
    state: Literal["draft", "upcoming", "running", "ended", "archived"]
    start_date: date
    end_date: date
    daily_limit: int
    total_limit: int
    prizes: list[ActivityPrize] = []
    theme: str = "christmas"
    days_left: int = 0
    days_to_start: int = 0
    used_today: int = 0
    used_total: int = 0
    remaining_today: int = 0
    remaining_total: int = 0
    spin_count: int = 0
    won_gems: int = 0
    published_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class ActivitySaveRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: int | None = None
    # live_edit = 家长明确在「修改配置」里改一个**正在进行的**活动。
    # 不带这个标志就不许改 published —— 「保存草稿」不能顺手把线上活动改了。
    live_edit: bool = False
    title: str = ""
    start_date: date | None = None
    end_date: date | None = None
    daily_limit: int = 0
    total_limit: int = 0
    prizes: list[ActivityPrize] = []
    # 不传 (None) 时: 新建按 christmas, 就地修改保留原皮肤。
    theme: str | None = None


class ActivitySaveResponse(BaseModel):
    id: int
    status: str


class ActivityListResponse(BaseModel):
    items: list[ActivityInfo] = []


class ActivityPublishResponse(BaseModel):
    id: int
    status: str


class KidActivityResponse(BaseModel):
    activity: ActivityInfo | None = None


class ActivitySpinResult(BaseModel):
    index: int
    key: str
    label: str
    gems: int
    probability: int


class ActivitySpinRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    client_token: Annotated[str, Field(min_length=8, max_length=64)]


class ActivitySpinResponse(BaseModel):
    prize: ActivitySpinResult
    balance: int
    remaining_today: int
    remaining_total: int
    replayed: bool = False


class ActivityTestSpinRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    prizes: list[ActivityPrize]


class ActivityTestSpinResponse(BaseModel):
    index: int
    key: str
    label: str
    gems: int
    probability: int


# ====== 孩子端贴纸册 (2026-12-26) ======
class StickerMonthInfo(BaseModel):
    year: int
    month: int
    gold_dates: list[str] = []


class KidStickerSummaryResponse(BaseModel):
    page_size: int = 10
    total_full: int = 0
    awarded_pages: int = 0
    page_no: int = 1
    page_progress: int = 0
    claimable_count: int = 0
    best_streak: int = 0
    month: StickerMonthInfo | None = None


class StickerClaimed(BaseModel):
    page_no: int
    item_key: str
    item_name: str
    quantity: int
    owned: int


class StickerClaimResponse(BaseModel):
    claimed: StickerClaimed | None = None
    summary: KidStickerSummaryResponse
