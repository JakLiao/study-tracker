"""设置页 AI 通道切换: ai_provider 设置项的持久化 + 运行时生效.

覆盖:
- 默认 seed 写 ai_provider (跟随 env AI_PROVIDER)
- PATCH /api/settings/ai_provider 校验 + 持久化 + 同步 ai_model_version
- 切换立即影响 active_provider / active_model / health / /api/parse 的出站请求
- 重启 (重新 load_ai_provider) 后保持设置页选择
"""
from __future__ import annotations

import json

import pytest

from app import ai_client, config
from app.services import settings_service


def _ok_chat(content: str, model: str):
    class _Resp:
        status_code = 200
        text = json.dumps({"model": model}, ensure_ascii=False)

        def json(self):
            return {"model": model, "choices": [{"message": {"role": "assistant", "content": content}}]}

    return _Resp()


def _settings_dict(app_client) -> dict[str, str]:
    r = app_client.get("/api/settings")
    assert r.status_code == 200
    return {it["key"]: it["value"] for it in r.json()["items"]}


def test_seed_includes_ai_provider(app_client):
    items = _settings_dict(app_client)
    assert items["ai_provider"] == "minimax"


def test_patch_ai_provider_switches_immediately_and_persists(app_client):
    r = app_client.patch("/api/settings/ai_provider", json={"value": "lmstudio"})
    assert r.status_code == 200
    assert r.json()["value"] == "lmstudio"

    # 立即生效
    assert config.active_provider() == "lmstudio"
    assert config.active_model() == config.LMSTUDIO_MODEL

    # 持久化 + 旧展示字段同步
    items = _settings_dict(app_client)
    assert items["ai_provider"] == "lmstudio"
    assert items["ai_model_version"] == config.LMSTUDIO_MODEL

    # 健康检查跟着变
    h = app_client.get("/api/health").json()
    assert h["ai_model"] == config.LMSTUDIO_MODEL
    assert h["ai_reachable"] is True


def test_patch_ai_provider_back_to_minimax(app_client):
    app_client.patch("/api/settings/ai_provider", json={"value": "lmstudio"})
    r = app_client.patch("/api/settings/ai_provider", json={"value": "minimax"})
    assert r.status_code == 200
    assert config.active_provider() == "minimax"
    assert config.active_model() == config.MINIMAX_MODEL
    items = _settings_dict(app_client)
    assert items["ai_provider"] == "minimax"
    assert items["ai_model_version"] == config.MINIMAX_MODEL


def test_patch_ai_provider_invalid_rejected(app_client):
    before = config.active_provider()
    r = app_client.patch("/api/settings/ai_provider", json={"value": "openai"})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "4013"
    assert config.active_provider() == before
    items = _settings_dict(app_client)
    assert items["ai_provider"] == before


def test_load_ai_provider_restores_persisted_choice(app_client):
    app_client.patch("/api/settings/ai_provider", json={"value": "lmstudio"})
    # 模拟进程重启: 运行时覆盖丢失, 启动时从 DB 重新载入
    config.set_provider_override(None)
    config.AI_PROVIDER = "minimax"
    assert config.active_provider() == "minimax"

    provider = settings_service.load_ai_provider()
    assert provider == "lmstudio"
    assert config.active_provider() == "lmstudio"
    assert config.active_model() == config.LMSTUDIO_MODEL


def test_load_ai_provider_falls_back_to_env_when_setting_missing(app_client, monkeypatch):
    from app.db import get_conn
    with get_conn() as conn:
        conn.execute("DELETE FROM settings WHERE key = %s", ("ai_provider",))
        conn.commit()
    config.set_provider_override("lmstudio")
    monkeypatch.setattr(config, "AI_PROVIDER", "minimax")

    provider = settings_service.load_ai_provider()
    assert provider == "minimax"
    assert config.active_provider() == "minimax"


def test_parse_dispatches_to_selected_provider(app_client, monkeypatch):
    """设置页切到哪个通道, /api/parse 就真的发到哪个服务."""
    calls: list[dict] = []
    # 固定测试配置, 不依赖本机 .env
    monkeypatch.setattr(config, "MINIMAX_API_KEY", "test-key")
    monkeypatch.setattr(config, "MINIMAX_MODEL", "MiniMax-M3.1-Flash")
    monkeypatch.setattr(config, "MINIMAX_API_BASE", "https://api.minimax.cn/v1")

    def fake_post(url, *args, **kw):
        calls.append({"url": url, "payload": kw.get("json")})
        if "chat/completions" in url and "minimax" not in url:
            return _ok_chat('[{"subject":"数学","task_name":"订正","source_span":"订正"}]', "nanbeige4.3-3b")
        return _ok_chat('[{"subject":"语文","task_name":"阅读","source_span":"阅读"}]', "MiniMax-M3.1-Flash")

    monkeypatch.setattr(ai_client.requests, "post", fake_post)
    monkeypatch.setattr(ai_client._time, "sleep", lambda *_a, **_k: None)

    # 默认 minimax -> 云端
    r1 = app_client.post("/api/parse", json={"raw_text": "9.21 语文\n1. 阅读"})
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["ok"] is True
    assert d1["model_version"] == "MiniMax-M3.1-Flash"
    assert calls[-1]["url"] == "https://api.minimax.cn/v1/chat/completions"
    assert calls[-1]["payload"]["thinking"] == {"type": "adaptive"}

    # 设置页切到本地 -> LM Studio
    r = app_client.patch("/api/settings/ai_provider", json={"value": "lmstudio"})
    assert r.status_code == 200
    r2 = app_client.post("/api/parse", json={"raw_text": "9.21 数学\n1. 订正"})
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["ok"] is True
    assert d2["model_version"] == "nanbeige4.3-3b"
    assert "127.0.0.1:1234" in calls[-1]["url"] or "host.docker.internal" in calls[-1]["url"] or calls[-1]["url"].endswith("/v1/chat/completions")
    assert calls[-1]["payload"]["model"] == config.LMSTUDIO_MODEL
    assert calls[-1]["payload"]["reasoning_effort"] == "none"
    assert "thinking" not in calls[-1]["payload"]


@pytest.mark.parametrize("value", ["", "  ", "MINIMAX", "local"])
def test_ai_provider_value_must_be_exact_lowercase(app_client, value):
    """只接受 minimax / lmstudio 两个精确值 (避免大小写/拼写歧义)."""
    r = app_client.patch("/api/settings/ai_provider", json={"value": value})
    assert r.status_code == 400


def test_load_ai_provider_aligns_stale_model_version(app_client):
    """老库升级: ai_model_version 还停在 MiniMax-M3 时, 启动载入应对齐当前通道."""
    from app.db import get_conn
    with get_conn() as conn:
        conn.execute(
            "UPDATE settings SET value = %s WHERE key = %s",
            ("MiniMax-M3", "ai_model_version"),
        )
        conn.commit()
    config.set_provider_override(None)
    settings_service.load_ai_provider()
    assert _settings_dict(app_client)["ai_model_version"] == config.model_for_provider(
        config.active_provider()
    )
