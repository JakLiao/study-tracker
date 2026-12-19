"""本地模型通道: LM Studio (OpenAI 兼容 API) 调用契约.

背景:
- 登记解析新增"本地模型"能力: AI_PROVIDER=lmstudio 时走本机 LM Studio, 默认仍是云端 minimax.
- LM Studio 与 MiniMax 的协议差异必须钉成契约, 而不是靠注释:
  - 端点是 /v1/chat/completions, 不发 MiniMax 专属的 thinking 字段
  - 默认不需要鉴权, 只有配了 LMSTUDIO_API_KEY 才带 Authorization
  - 思考模型 (如 nanbeige) 的推理过程在 reasoning_content 里, 只读 content

这里全部 mock requests.post, 不真打 LM Studio.
"""
from __future__ import annotations

import json

import pytest
import requests

from app import ai_client, config


# ====== 测试替身 ======

class _FakeResp:
    def __init__(self, payload: dict, status_code: int = 200):
        self.status_code = status_code
        self._payload = payload
        self.text = json.dumps(payload, ensure_ascii=False)

    def json(self) -> dict:
        return self._payload


def _ok_resp(content: str, *, model: str | None = None, reasoning: str | None = None) -> _FakeResp:
    """构造一个 OpenAI 兼容的成功响应.

    reasoning 非 None 时附带 reasoning_content, 用来确认我们不会去读它.
    """
    message: dict = {"role": "assistant", "content": content}
    if reasoning is not None:
        message["reasoning_content"] = reasoning
    payload: dict = {"choices": [{"index": 0, "message": message, "finish_reason": "stop"}]}
    if model is not None:
        payload["model"] = model
    return _FakeResp(payload)


_ONE_ITEM = '[{"subject":"语文","task_name":"完成知能 P14","source_span":"完成知能P14"}]'


@pytest.fixture
def local_ai(monkeypatch):
    """把当前通道切到 lmstudio (直接改 config 属性, 不 reload 模块, 避免污染其他用例)."""
    monkeypatch.setattr(config, "AI_PROVIDER", "lmstudio")
    monkeypatch.setattr(config, "PROVIDER_OVERRIDE", None)
    monkeypatch.setattr(config, "LMSTUDIO_API_BASE", "http://127.0.0.1:1234/v1")
    monkeypatch.setattr(config, "LMSTUDIO_MODEL", "nanbeige")
    monkeypatch.setattr(config, "LMSTUDIO_API_KEY", "")
    monkeypatch.setattr(config, "LMSTUDIO_TIMEOUT", 180)


@pytest.fixture
def captured_post(monkeypatch):
    """拦截 requests.post, 返回记录了调用参数的对象."""
    calls: list[dict] = []

    def fake_post(url, *args, **kw):
        calls.append({
            "url": url,
            "headers": kw.get("headers"),
            "payload": kw.get("json"),
            "timeout": kw.get("timeout"),
        })
        return _ok_resp(_ONE_ITEM, model="nanbeige4.3-3b")

    monkeypatch.setattr(ai_client.requests, "post", fake_post)
    monkeypatch.setattr(ai_client._time, "sleep", lambda *_a, **_k: None)
    return calls


# ====== 通道选择 ======

def test_default_provider_is_minimax(monkeypatch):
    """默认必须仍是云端 minimax: 没显式配置时不该悄悄改走本地."""
    monkeypatch.setattr(config, "AI_PROVIDER", "minimax")
    monkeypatch.setattr(config, "PROVIDER_OVERRIDE", None)
    monkeypatch.setattr(config, "MINIMAX_API_KEY", "sk-fake-key-for-test-only")
    assert config.active_provider() == "minimax"
    assert config.active_model() == config.MINIMAX_MODEL
    assert config.ai_configured() is True


def test_unknown_provider_falls_back_to_minimax(monkeypatch):
    """写错通道名不能让解析直接消失: 按 minimax 处理, 并由启动日志提示."""
    monkeypatch.setattr(config, "AI_PROVIDER", "lm-studio")
    monkeypatch.setattr(config, "PROVIDER_OVERRIDE", None)
    monkeypatch.setattr(config, "MINIMAX_API_KEY", "")
    assert config.active_provider() == "minimax"
    assert config.ai_configured() is False


def test_local_provider_needs_no_api_key(local_ai):
    """本地通道没有 Key 也算配置完整 (LM Studio 默认不校验鉴权)."""
    assert config.active_provider() == "lmstudio"
    assert config.ai_configured() is True
    assert config.active_model() == "nanbeige"
    assert config.active_api_base() == "http://127.0.0.1:1234/v1"
    assert config.active_timeout() == 180


def test_local_provider_unconfigured_when_base_missing(local_ai, monkeypatch):
    monkeypatch.setattr(config, "LMSTUDIO_API_BASE", "")
    assert config.ai_configured() is False


# ====== 出站请求契约 ======

def test_call_ai_dispatches_to_lmstudio(local_ai, captured_post):
    result = ai_client.call_ai("完成知能 P14")
    assert len(captured_post) == 1
    call = captured_post[0]
    assert call["url"] == "http://127.0.0.1:1234/v1/chat/completions"
    assert call["timeout"] == 180
    # 响应里回的是 LM Studio 的完整模型 id, 原样带回 (批次记录要能看出用了哪个模型)
    assert result == {"content": _ONE_ITEM, "model": "nanbeige4.3-3b"}


def test_payload_uses_configured_model_and_messages(local_ai, captured_post):
    ai_client.call_ai("完成知能 P14")
    payload = captured_post[0]["payload"]
    assert payload["model"] == "nanbeige"
    assert [m["role"] for m in payload["messages"]] == ["system", "user"]
    assert "完成知能 P14" in payload["messages"][1]["content"]
    assert payload["temperature"] <= 0.5


def test_payload_has_no_minimax_only_fields(local_ai, captured_post):
    """thinking 是 MiniMax 专属字段, LM Studio / llama.cpp 不认, 不能带过去."""
    ai_client.call_ai("完成知能 P14")
    payload = captured_post[0]["payload"]
    assert "thinking" not in payload
    assert "response_format" not in payload


def test_payload_disables_thinking_via_reasoning_effort(local_ai, captured_post):
    """LM Studio 下用 reasoning_effort='none' 关掉思考模型.

    实测 nanbeige4.3-3b: 不传时 9.21 样本 >180s 超时, 传 none 后
    reasoning_tokens=0、约 10s 返回. MiniMax 通道仍不能发这个字段
    (M3 不认, 见 test_ai_thinking.py 与 test_minimax_channel_unchanged).
    """
    ai_client.call_ai("完成知能 P14")
    assert captured_post[0]["payload"]["reasoning_effort"] == "none"


def test_no_authorization_header_without_key(local_ai, captured_post):
    ai_client.call_ai("完成知能 P14")
    headers = captured_post[0]["headers"]
    assert "Authorization" not in headers
    assert headers["Content-Type"] == "application/json"


def test_authorization_header_when_key_configured(local_ai, captured_post, monkeypatch):
    monkeypatch.setattr(config, "LMSTUDIO_API_KEY", "local-token-for-test-only")
    ai_client.call_ai("完成知能 P14")
    assert captured_post[0]["headers"]["Authorization"] == "Bearer local-token-for-test-only"


@pytest.mark.parametrize(
    "base,expected",
    [
        ("http://127.0.0.1:1234", "http://127.0.0.1:1234/v1/chat/completions"),
        ("http://127.0.0.1:1234/", "http://127.0.0.1:1234/v1/chat/completions"),
        ("http://127.0.0.1:1234/v1", "http://127.0.0.1:1234/v1/chat/completions"),
        ("http://127.0.0.1:1234/v1/", "http://127.0.0.1:1234/v1/chat/completions"),
        (
            "http://127.0.0.1:1234/v1/chat/completions",
            "http://127.0.0.1:1234/v1/chat/completions",
        ),
    ],
)
def test_base_url_is_normalized(local_ai, captured_post, monkeypatch, base, expected):
    """base 写不写 /v1 都行, 但最终必须是 /v1/chat/completions."""
    monkeypatch.setattr(config, "LMSTUDIO_API_BASE", base)
    ai_client.call_ai("完成知能 P14")
    assert captured_post[0]["url"] == expected


# ====== 响应读取 ======

def test_model_falls_back_to_configured_name(local_ai, monkeypatch):
    """响应没带 model 字段时用配置里的模型名, 不能变成空."""
    monkeypatch.setattr(
        ai_client.requests, "post",
        lambda *a, **k: _ok_resp(_ONE_ITEM),
    )
    result = ai_client.call_ai("完成知能 P14")
    assert result["model"] == "nanbeige"


def test_ignores_reasoning_content(local_ai, monkeypatch):
    """nanbeige 的思考过程在 reasoning_content 里, 绝不能混进正文."""
    monkeypatch.setattr(
        ai_client.requests, "post",
        lambda *a, **k: _ok_resp(_ONE_ITEM, reasoning="先找科目, 再抽日期... [{\"subject\":\"乱写\"}]"),
    )
    result = ai_client.call_ai("完成知能 P14")
    assert "先找科目" not in result["content"]
    items = ai_client.parse_ai_response(result["content"])
    assert len(items) == 1
    assert items[0]["task_name"] == "完成知能 P14"


def test_strips_think_tags_leaked_into_content(local_ai, monkeypatch):
    """思考标签混进正文 (含花括号) 也必须能解析."""
    leaky = '<think>先看{"subject":"推理里的假数据"}</think>\n' + _ONE_ITEM
    monkeypatch.setattr(
        ai_client.requests, "post",
        lambda *a, **k: _ok_resp(leaky),
    )
    result = ai_client.call_ai("完成知能 P14")
    items = ai_client.parse_ai_response(result["content"])
    assert len(items) == 1
    assert items[0]["subject"] == "语文"


def test_still_handles_json_fence(local_ai, monkeypatch):
    fenced = "```json\n" + _ONE_ITEM + "\n```"
    monkeypatch.setattr(
        ai_client.requests, "post",
        lambda *a, **k: _ok_resp(fenced),
    )
    result = ai_client.call_ai("完成知能 P14")
    assert len(ai_client.parse_ai_response(result["content"])) == 1


def test_content_parts_list_is_joined(local_ai, monkeypatch):
    """OpenAI 多模态风格的分段 content 拼回文本后再解析."""
    parts = [{"type": "text", "text": '[{"subject":"数学",'}, {"type": "text", "text": '"task_name":"订正","source_span":"订正"}]'}]
    monkeypatch.setattr(
        ai_client.requests, "post",
        lambda *a, **k: _FakeResp({"choices": [{"message": {"content": parts}}]}),
    )
    result = ai_client.call_ai("订正")
    items = ai_client.parse_ai_response(result["content"])
    assert len(items) == 1
    assert items[0]["subject"] == "数学"


# ====== 失败路径 ======

def test_unconfigured_makes_no_request(local_ai, monkeypatch):
    monkeypatch.setattr(config, "LMSTUDIO_MODEL", "")

    def boom(*a, **k):
        raise AssertionError("未配置时不应发起请求")

    monkeypatch.setattr(ai_client.requests, "post", boom)
    result = ai_client.call_ai("任意文本")
    assert result["ok"] is False
    assert result["error"]["code"] == "AI_KEY_MISSING"


def test_connection_error_retries_once_then_structured(local_ai, monkeypatch):
    """LM Studio 没起来: 1 次重试后返结构化错误, 并给出排查方向."""
    attempts = {"n": 0}

    def always_refused(*a, **k):
        attempts["n"] += 1
        raise requests.exceptions.ConnectionError()

    monkeypatch.setattr(ai_client.requests, "post", always_refused)
    monkeypatch.setattr(ai_client._time, "sleep", lambda *_a, **_k: None)

    result = ai_client.call_ai("任意文本")
    assert attempts["n"] == 2
    assert result["ok"] is False
    assert result["error"]["code"] == "AI_NETWORK"
    assert "LM Studio" in result["error"]["message"]
    assert "http://127.0.0.1:1234/v1/chat/completions" in result["error"]["message"]


def test_timeout_retries_once_then_structured(local_ai, monkeypatch):
    attempts = {"n": 0}

    def always_timeout(*a, **k):
        attempts["n"] += 1
        raise requests.exceptions.Timeout()

    monkeypatch.setattr(ai_client.requests, "post", always_timeout)
    monkeypatch.setattr(ai_client._time, "sleep", lambda *_a, **_k: None)

    result = ai_client.call_ai("任意文本")
    assert attempts["n"] == 2
    assert result["ok"] is False
    assert result["error"]["code"] == "AI_TIMEOUT"


def test_http_error_is_structured_and_redacted(local_ai, monkeypatch):
    resp = _FakeResp({"error": "model not found"}, status_code=404)
    resp.text = '{"error":"model not found","key":"abcdefghijklmnopqrstuvwxyz012345"}'
    monkeypatch.setattr(ai_client.requests, "post", lambda *a, **k: resp)

    result = ai_client.call_ai("任意文本")
    assert result["ok"] is False
    assert result["error"]["code"] == "AI_FORMAT"
    assert "404" in result["error"]["message"]
    assert "abcdefghijklmnopqrstuvwxyz012345" not in result["error"]["message"]


def test_empty_content_is_structured_error(local_ai, monkeypatch):
    monkeypatch.setattr(ai_client.requests, "post", lambda *a, **k: _ok_resp("  "))
    result = ai_client.call_ai("任意文本")
    assert result["ok"] is False
    assert result["error"]["code"] == "AI_FORMAT"


# ====== 云端通道不受影响 ======

def test_minimax_legacy_m3_channel_unchanged(monkeypatch, captured_post):
    monkeypatch.setattr(config, "AI_PROVIDER", "minimax")
    monkeypatch.setattr(config, "PROVIDER_OVERRIDE", None)
    monkeypatch.setattr(config, "MINIMAX_API_KEY", "sk-fake-key-for-test-only")
    monkeypatch.setattr(config, "MINIMAX_MODEL", "MiniMax-M3")
    monkeypatch.setattr(config, "MINIMAX_API_BASE", "https://api.minimaxi.com")
    ai_client.call_ai("完成知能 P14")
    call = captured_post[0]
    assert call["url"] == "https://api.minimaxi.com/v1/text/chatcompletion_v2"
    assert call["payload"]["model"] == "MiniMax-M3"
    assert call["payload"]["thinking"] == {"type": "disabled"}
    assert call["headers"]["Authorization"] == "Bearer sk-fake-key-for-test-only"


def test_minimax_flash_uses_openai_endpoint(monkeypatch, captured_post):
    """新配置 base 写到 /v1: 走官方 OpenAI 兼容 /chat/completions."""
    monkeypatch.setattr(config, "AI_PROVIDER", "minimax")
    monkeypatch.setattr(config, "PROVIDER_OVERRIDE", None)
    monkeypatch.setattr(config, "MINIMAX_API_KEY", "sk-fake-key-for-test-only")
    monkeypatch.setattr(config, "MINIMAX_MODEL", "MiniMax-M3.1-Flash")
    monkeypatch.setattr(config, "MINIMAX_API_BASE", "https://api.minimax.cn/v1")
    ai_client.call_ai("完成知能 P14")
    call = captured_post[0]
    assert call["url"] == "https://api.minimax.cn/v1/chat/completions"
    assert call["payload"]["model"] == "MiniMax-M3.1-Flash"
    assert call["payload"]["thinking"] == {"type": "adaptive"}
    assert call["payload"]["reasoning_effort"] == "low"
    assert "temperature" not in call["payload"]


def test_minimax_missing_key_still_short_circuits(monkeypatch):
    monkeypatch.setattr(config, "AI_PROVIDER", "minimax")
    monkeypatch.setattr(config, "PROVIDER_OVERRIDE", None)
    monkeypatch.setattr(config, "MINIMAX_API_KEY", "")

    def boom(*a, **k):
        raise AssertionError("Key 缺失时不应发起请求")

    monkeypatch.setattr(ai_client.requests, "post", boom)
    result = ai_client.call_ai("任意文本")
    assert result["ok"] is False
    assert result["error"]["code"] == "AI_KEY_MISSING"


# ====== 端到端: 路由层 ======

def test_health_reports_local_model(app_client, local_ai):
    r = app_client.get("/api/health")
    assert r.status_code == 200
    data = r.json()
    assert data["ai_reachable"] is True
    assert data["ai_model"] == "nanbeige"


def test_parse_endpoint_with_local_model(app_client, local_ai, captured_post):
    r = app_client.post("/api/parse", json={"raw_text": "9.21 语文\n1. 完成知能 P14"})
    assert r.status_code == 200
    data = r.json()
    assert data["ok"] is True
    assert data["ai_reachable"] is True
    assert data["model_version"] == "nanbeige4.3-3b"
    assert len(data["items"]) == 1
    assert data["items"][0]["task_name"] == "完成知能 P14"


def test_parse_failure_reports_active_model(app_client, local_ai, monkeypatch):
    """本地服务连不上时, 失败响应里的 model_version 仍是当前通道的模型."""
    def always_refused(*a, **k):
        raise requests.exceptions.ConnectionError()

    monkeypatch.setattr(ai_client.requests, "post", always_refused)
    monkeypatch.setattr(ai_client._time, "sleep", lambda *_a, **_k: None)

    r = app_client.post("/api/parse", json={"raw_text": "9.21 语文\n1. 完成知能 P14"})
    assert r.status_code == 200
    data = r.json()
    assert data["ok"] is False
    assert data["error"]["code"] == "AI_NETWORK"
    assert data["model_version"] == "nanbeige"
    assert data["items"] == []
