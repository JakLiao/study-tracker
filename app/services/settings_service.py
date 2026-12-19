"""设置项读写."""
from __future__ import annotations

import json
from datetime import datetime, timezone

from .. import config
from ..db import get_conn
from ..errors import BadSettingKeyError, BadSettingValueError


# 允许的设置 key
ALLOWED_KEYS = frozenset({
    "grade",
    "subject_baseline_minutes",
    "task_type_baseline_minutes",
    "school_dismiss_time",
    "dinner_time",
    "daily_load_limit",
    "ai_model_version",
    "ai_provider",
})


def list_settings() -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute("SELECT key, value, updated_at FROM settings ORDER BY key").fetchall()
    return [{"key": r["key"], "value": r["value"], "updated_at": r["updated_at"]} for r in rows]


def get_setting(key: str) -> str | None:
    with get_conn() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = %s", (key,)).fetchone()
    return row["value"] if row else None


def update_setting(key: str, raw_value: str) -> dict:
    if key not in ALLOWED_KEYS:
        raise BadSettingKeyError(f"未注册的 key: {key}")
    # 校验 value 格式 (按 key 区分)
    value = raw_value.strip()
    if not value:
        raise BadSettingValueError("value 不能为空")
    if key.endswith("_minutes"):
        try:
            data = json.loads(value)
            if not isinstance(data, dict):
                raise BadSettingValueError(f"{key} 必须是 JSON 对象")
        except json.JSONDecodeError as e:
            raise BadSettingValueError(f"{key} JSON 解析失败: {e.msg}") from None
        # 每项必须是 1~180 的整数 —— 这份配置直接决定解析出的 est_minutes,
        # 放进 {"订正": "abc"} 或 {"订正": 999} 会在入库时被 DB CHECK 挡下, 家长只看到一句报错.
        # 在这里就拒掉, 错误信息能指到具体是哪个键.
        for k, v in data.items():
            if not str(k).strip():
                raise BadSettingValueError(f"{key} 含空键")
            try:
                iv = int(v)
            except (TypeError, ValueError):
                raise BadSettingValueError(f"{key} 的 {k!r} 必须是整数分钟, 当前是 {v!r}") from None
            if not 1 <= iv <= 180:
                raise BadSettingValueError(f"{key} 的 {k!r} 必须在 1~180 分钟, 当前是 {iv}")
    if key in ("school_dismiss_time", "dinner_time"):
        # 形如 HH:MM
        try:
            datetime.strptime(value, "%H:%M")
        except ValueError as e:
            raise BadSettingValueError(f"{key} 必须为 HH:MM 格式") from None
    if key == "daily_load_limit":
        # 周计划按它判断"超载", 存成非整数会让 _load_limit 静默回退默认值,
        # 家长以为改了其实没生效 —— 在这里就拒掉。
        try:
            limit = int(value)
        except ValueError:
            raise BadSettingValueError("daily_load_limit 必须是整数分钟") from None
        if not 1 <= limit <= 1440:
            raise BadSettingValueError(f"daily_load_limit 必须在 1~1440 分钟, 当前是 {limit}")
    if key == "ai_provider":
        # 只允许已实现的通道; 写错了会让解析直接不可用, 必须在入口挡下.
        if value not in config.AI_PROVIDERS:
            raise BadSettingValueError(
                f"ai_provider 只能是 {' / '.join(config.AI_PROVIDERS)}, 当前是 {value!r}"
            )
    now = datetime.now(timezone.utc)
    with get_conn() as conn:
        conn.execute("BEGIN")
        try:
            conn.execute(
                "INSERT INTO settings (key, value, updated_at) VALUES (%s, %s, %s) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
                (key, value, now),
            )
            if key == "ai_provider":
                # 同步旧展示字段, 让设置表/导出里的模型版本与当前通道一致
                model_value = config.model_for_provider(value)
                conn.execute(
                    "INSERT INTO settings (key, value, updated_at) VALUES (%s, %s, %s) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
                    ("ai_model_version", model_value, now),
                )
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
    if key == "ai_provider":
        # 提交成功后立刻生效 (当前进程内所有后续请求走新通道, 不需要重启)
        config.set_provider_override(value)
    return {"key": key, "value": value, "updated_at": now}


def load_ai_provider() -> str:
    """启动时把 settings.ai_provider 载入运行时覆盖; 缺失/非法则跟随环境变量."""
    raw = get_setting("ai_provider")
    provider = (raw or "").strip().lower()
    if provider in config.AI_PROVIDERS:
        config.set_provider_override(provider)
    else:
        config.set_provider_override(None)
        provider = config.active_provider()
    # 老库升级: ai_model_version 可能还停在旧默认值 (如 MiniMax-M3), 启动时对齐当前通道
    expected = config.model_for_provider(provider)
    if get_setting("ai_model_version") != expected:
        update_setting("ai_model_version", expected)
    return provider


def get_subject_baseline() -> dict[str, int]:
    raw = get_setting("subject_baseline_minutes")
    if not raw:
        return dict(config.DEFAULT_SUBJECT_BASELINE)
    try:
        data = json.loads(raw)
        return {k: int(v) for k, v in data.items()}
    except (json.JSONDecodeError, ValueError, TypeError):
        return dict(config.DEFAULT_SUBJECT_BASELINE)


def get_task_type_baseline() -> dict[str, int]:
    raw = get_setting("task_type_baseline_minutes")
    if not raw:
        return dict(config.DEFAULT_TASK_TYPE_BASELINE)
    try:
        data = json.loads(raw)
        return {k: int(v) for k, v in data.items()}
    except (json.JSONDecodeError, ValueError, TypeError):
        return dict(config.DEFAULT_TASK_TYPE_BASELINE)