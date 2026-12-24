"""The gateway against a fake provider: what is captured is exactly what would leave."""
import asyncio
import json

import httpx2 as httpx
import pytest

from offline_anonymizer import Dictionary, Prefilter
from offline_anonymizer.gateway import create_app

DNI = "12345678Z"
ANTHROPIC = "/v1/messages"
ROUTES = {ANTHROPIC: "https://api.anthropic.com/v1/messages",
          "/openai/v1/chat/completions": "https://api.openai.com/v1/chat/completions",
          "/openrouter/v1/chat/completions": "https://openrouter.ai/api/v1/chat/completions",
          "/local/v1/chat/completions": "http://127.0.0.1:11434/v1/chat/completions"}


@pytest.fixture(scope="module")
def prefilter():
    return Prefilter(Dictionary())


class Provider:
    def __init__(self, answer=None, status=200):
        self.answer, self.status, self.requests = answer or {}, status, []

    def __call__(self, request):
        self.requests.append(request)
        return httpx.Response(self.status, json=self.answer, headers={"retry-after": "7"})


def call(prefilter, provider, path, body, method="POST", **headers):
    app = create_app(prefilter, local_url="http://127.0.0.1:11434/v1",
                     client=httpx.AsyncClient(transport=httpx.MockTransport(provider)))

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://gw") as c:
            return await c.request(method, path, json=body, headers=headers)
    return asyncio.run(run())


@pytest.mark.parametrize("path", ROUTES)
def test_no_personal_data_leaves_and_only_to_approved_places(prefilter, path):
    said = {"role": "assistant", "content": "Escribo a [EMAIL_1]"}
    provider = Provider({"content": [{"type": "text", "text": said["content"]}],
                         "choices": [{"message": said}]})
    text = f"Escribe a ana@example.com, DNI {DNI}, Laura Martínez"
    body = {"model": "m", "user": "ana@example.com", "messages": [{"role": "user", "content": text}]}
    r = call(prefilter, provider, path, body, **{"x-api-key": "k1", "authorization": "Bearer k2",
                                                "cookie": "session=1", "x-user": "ana@example.com"})
    [sent] = provider.requests
    raw = sent.content.decode() + str(sent.headers)
    assert str(sent.url) == ROUTES[path]
    for value in ("ana@example.com", DNI, "Laura", "Martínez", "session=1"):
        assert value not in raw
    assert sent.headers["x-api-key"] == "k1" and sent.headers["authorization"] == "Bearer k2"
    assert r.status_code == 200 and "Escribo a ana@example.com" in r.text


def test_if_hiding_fails_nothing_is_sent_and_the_log_has_no_content(prefilter, monkeypatch, caplog):
    provider = Provider()

    def broken(*_a, **_k):
        raise RuntimeError(f"failed on {DNI}")
    monkeypatch.setattr(prefilter, "hide_request", broken)
    r = call(prefilter, provider, ANTHROPIC, {"messages": [{"role": "user", "content": DNI}]})
    assert r.status_code == 500 and provider.requests == []
    assert DNI not in r.text and DNI not in caplog.text and "RuntimeError" in caplog.text


@pytest.mark.parametrize("body", [
    {"stream": True, "messages": []}, {"messages": "hola"}, [1],
    {"messages": [{"role": "user", "content": [{"type": "image", "source": {}}]}]}])
def test_what_cannot_be_checked_is_not_sent(prefilter, body):
    provider = Provider()
    r = call(prefilter, provider, ANTHROPIC, body)
    assert r.status_code >= 400 and provider.requests == [] and r.headers["x-should-retry"] == "false"


def test_errors_of_the_provider_arrive_as_they_are(prefilter):
    r = call(prefilter, Provider({"error": "busy"}, 429), ANTHROPIC, {"messages": []})
    assert (r.status_code, r.json(), r.headers["retry-after"]) == (429, {"error": "busy"}, "7")


def test_hide_and_restore_do_not_call_anybody(prefilter):
    provider = Provider()
    hidden = call(prefilter, provider, "/hide", {"data": {"q": "ana@example.com"}}).json()
    assert hidden == {"data": {"q": "[EMAIL_1]"}, "mapping": {"[EMAIL_1]": "ana@example.com"},
                      "count": {"EMAIL": 1}}
    back = call(prefilter, provider, "/restore", {"data": "a [EMAIL_1]", "mapping": hidden["mapping"]})
    assert back.json() == {"data": "a ana@example.com"} and provider.requests == []
    assert json.loads(call(prefilter, provider, "/hide", {}).text)["type"] == "error"


def test_a_web_page_cannot_use_it(prefilter):
    provider = Provider()
    r = call(prefilter, provider, ANTHROPIC, {"messages": []}, origin="https://example.com")
    assert r.status_code == 403 and provider.requests == []


def test_unknown_provider_and_health(prefilter):
    assert call(prefilter, Provider(), "/other/v1/chat/completions", {}).status_code == 404
    assert call(prefilter, Provider(), "/health", None, "GET").json()["ok"]


@pytest.mark.parametrize("url", ["https://api.example.com/v1", "http://8.8.8.8/v1"])
def test_the_local_model_has_to_be_local(prefilter, url):
    with pytest.raises(ValueError):
        create_app(prefilter, local_url=url)
