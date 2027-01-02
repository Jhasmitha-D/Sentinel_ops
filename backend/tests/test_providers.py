import json

import httpx
import pytest

from app.core.config import Settings
from app.core.providers.azure_ocr import AzureOcrProvider
from app.core.providers.base import ProviderError, ProviderQuotaError
from app.core.providers.catalog import build_provider
from app.core.providers.fake import FakeProvider
from app.core.providers.gemini import GeminiProvider
from app.core.providers.lm_studio import LMStudioProvider
from app.core.providers.openai import OpenAIProvider

TOOLS = [
    {
        "type": "function",
        "function": {"name": "search_policy_docs", "description": "d", "parameters": {"type": "object"}},
    }
]


def transport(*answers, seen=None):
    queue = list(answers)

    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        answer = queue.pop(0)
        if isinstance(answer, Exception):
            raise answer
        status, body = answer
        return httpx.Response(status, json=body)

    return httpx.MockTransport(handler)


def openai(*answers, seen=None):
    provider = OpenAIProvider("key", transport=transport(*answers, seen=seen))
    provider.retry_delay = 0
    return provider


OUTPUT = [
    {"type": "reasoning", "id": "rs_1", "summary": [], "encrypted_content": "abc"},
    {
        "type": "function_call",
        "id": "fc_1",
        "call_id": "c1",
        "name": "search_policy_docs",
        "arguments": '{"query":"x"}',
    },
]


async def test_openai_chat_round_trip():
    seen = []
    final = {"output": [{"type": "message", "content": [{"type": "output_text", "text": "Hi"}]}], "usage": {}}
    provider = openai(
        (200, {"output": OUTPUT, "usage": {"input_tokens": 10, "output_tokens": 5}}), (200, final), seen=seen
    )
    messages = [{"role": "system", "content": "S"}, {"role": "user", "content": "Q"}]
    first = await provider.chat("m", messages, TOOLS, "required", 500)
    assert first.tool_calls == [{"id": "c1", "name": "search_policy_docs", "arguments": '{"query":"x"}'}]
    assert (first.input_tokens, first.output_tokens) == (10, 5)
    call = {
        "id": "c1",
        "type": "function",
        "function": {"name": "search_policy_docs", "arguments": '{"query":"x"}'},
    }
    messages += [
        {"role": "assistant", "content": None, "tool_calls": [call], "provider_state": first.provider_state},
        {"role": "tool", "tool_call_id": "c1", "content": "R"},
    ]
    assert (await provider.chat("m", messages, TOOLS, "auto", 500)).content == "Hi"
    sent = json.loads(seen[0].content)
    assert sent["store"] is False
    assert sent["max_output_tokens"] == 500
    assert sent["tools"][0]["name"] == "search_policy_docs"
    items = json.loads(seen[1].content)["input"]
    assert items[1:3] == OUTPUT
    assert items[3] == {"type": "function_call_output", "call_id": "c1", "output": "R"}


async def test_retries_are_limited_and_errors_are_clear():
    ok = {"data": [{"index": 0, "embedding": [1, 0]}], "usage": {"total_tokens": 3}}
    provider = openai((503, {}), (429, {}), (200, ok))
    assert (await provider.embed("m", ["a"], "query", 2)).input_tokens == 3
    seen = []
    with pytest.raises(ProviderQuotaError):
        await openai(*[(429, {})] * 4, seen=seen).embed("m", ["a"], "query", 2)
    assert len(seen) == 4
    with pytest.raises(ProviderQuotaError):
        await openai((429, {"error": {"code": "insufficient_quota"}})).embed("m", ["a"], "query", 2)
    with pytest.raises(ProviderError) as refused:
        await openai((400, {"error": {"message": "private text"}})).embed("m", ["a"], "query", 2)
    assert "private text" not in str(refused.value)
    with pytest.raises(ProviderError) as slow:
        await openai(httpx.ReadTimeout("slow")).embed("m", ["a"], "query", 2)
    assert slow.value.maybe_billed
    with pytest.raises(ProviderError):
        await openai((200, ok)).embed("m", ["a"], "query", 3)


async def test_openai_reads_a_page_image():
    seen = []
    body = {"output": [{"type": "message", "content": [{"type": "output_text", "text": "page"}]}]}
    assert (await openai((200, body), seen=seen).read_page("m", b"png", 100)).content == "page"
    assert json.loads(seen[0].content)["input"][0]["content"][1]["image_url"].startswith(
        "data:image/png;base64,"
    )


async def test_gemini_keeps_call_signatures():
    seen = []
    call = {
        "functionCall": {"id": "g1", "name": "search_policy_docs", "args": {"query": "x"}},
        "thoughtSignature": "s",
    }
    first_body = {
        "candidates": [{"content": {"parts": [call]}}],
        "usageMetadata": {"promptTokenCount": 9, "candidatesTokenCount": 2, "thoughtsTokenCount": 3},
    }
    final = {"candidates": [{"content": {"parts": [{"text": "think", "thought": True}, {"text": "Hi"}]}}]}
    provider = GeminiProvider("key", transport=transport((200, first_body), (200, final), seen=seen))
    messages = [{"role": "system", "content": "S"}, {"role": "user", "content": "Q"}]
    first = await provider.chat("m", messages, TOOLS, "required", 500)
    assert (first.input_tokens, first.output_tokens) == (9, 5)
    made = first.tool_calls[0]
    function = {"name": made["name"], "arguments": made["arguments"]}
    messages += [
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [{"id": made["id"], "type": "function", "function": function}],
            "provider_state": first.provider_state,
        },
        {"role": "tool", "tool_call_id": made["id"], "content": "R"},
    ]
    assert (await provider.chat("m", messages, TOOLS, "none", 500)).content == "Hi"
    sent = json.loads(seen[1].content)
    assert sent["contents"][1]["parts"][0] == call
    assert sent["contents"][2]["parts"][0]["functionResponse"]["id"] == "g1"
    assert sent["toolConfig"]["functionCallingConfig"]["mode"] == "NONE"


async def test_gemini_embeddings_mark_queries_and_documents():
    seen = []
    body = {"embeddings": [{"values": [0.0] * 768}]}
    provider = GeminiProvider("key", transport=transport((200, body), (200, body), seen=seen))
    await provider.embed("m", ["x"], "query", 768)
    await provider.embed("m", ["x"], "document", 768)
    texts = [json.loads(r.content)["requests"][0]["content"]["parts"][0]["text"] for r in seen]
    assert texts == ["task: search result | query: x", "title: none | text: x"]


async def test_lm_studio_names_the_task_for_nomic_models_only():
    seen = []
    body = {"data": [{"index": 0, "embedding": [1.0] + [0.0] * 767}]}
    provider = LMStudioProvider(
        "http://localhost:1234/v1", "development", transport=transport(*[(200, body)] * 3, seen=seen)
    )
    await provider.embed("text-embedding-nomic-embed-text-v1.5", ["x"], "query", 768)
    await provider.embed("text-embedding-nomic-embed-text-v1.5", ["x"], "document", 768)
    await provider.embed("other", ["x"], "query", 768)
    assert [json.loads(r.content)["input"] for r in seen] == [
        ["search_query: x"],
        ["search_document: x"],
        ["x"],
    ]


async def test_lm_studio_works_in_development_only():
    body = {"choices": [{"message": {"content": "Hi"}}]}
    provider = LMStudioProvider("http://localhost:1234/v1", "development", transport=transport((200, body)))
    assert (await provider.chat("m", [{"role": "user", "content": "Q"}], None, "auto", 50)).content == "Hi"
    for env in ("production", "test"):
        with pytest.raises(RuntimeError):
            LMStudioProvider("http://localhost:1234/v1", env)


PRODUCTION = {
    "app_env": "production",
    "file_storage": "blob",
    "blob_account_url": "https://files.example",
    "openai_api_key": "k",
    "smtp_host": "h",
    "smtp_from": "a@b.c",
    "app_domain": "app.example",
    "cookie_domain": "example",
    "blob_connection_string": "",
}


def test_production_refuses_development_providers():
    assert Settings(_env_file=None, **PRODUCTION).is_production
    for values in (
        {"ai_provider_fake": True},
        {"lm_studio_base_url": "http://localhost:1234/v1"},
        {"blob_connection_string": "UseDevelopmentStorage=true"},
        {"file_storage": "both"},
    ):
        with pytest.raises(ValueError):
            Settings(_env_file=None, **(PRODUCTION | values))
    with pytest.raises(RuntimeError):
        FakeProvider("production")


def test_every_openai_model_needs_a_price():
    with pytest.raises(ValueError, match="MODEL_PRICES"):
        Settings(_env_file=None, openai_chat_model_low="new-model")


def test_a_missing_key_never_falls_back_to_another_provider():
    settings = Settings(_env_file=None, openai_api_key="k", gemini_api_key="", ai_provider_fake=False)
    with pytest.raises(ProviderError):
        build_provider("gemini", settings)


async def test_azure_ocr_polls_and_checks_the_address():
    location = {"Operation-Location": "https://ocr.example/op/1"}
    answers = [
        httpx.Response(202, headers=location),
        httpx.Response(200, json={"status": "running"}),
        httpx.Response(200, json={"status": "succeeded", "analyzeResult": {"content": "page"}}),
    ]
    provider = AzureOcrProvider(
        "https://ocr.example", "key", httpx.MockTransport(lambda _: answers.pop(0)), poll_seconds=0
    )
    assert await provider.read_page(b"png") == "page"
    moved = httpx.Response(202, headers={"Operation-Location": "https://evil.example/op"})
    with pytest.raises(ProviderError):
        await AzureOcrProvider(
            "https://ocr.example", "key", httpx.MockTransport(lambda _: moved), 0
        ).read_page(b"p")
