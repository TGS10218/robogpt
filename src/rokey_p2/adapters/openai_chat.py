"""OpenAI Chat Completions over HTTPS. Intent extraction is a separate adapter.

urllib rather than the openai SDK so domain/application never grow a provider
import, and tests can point ``url`` at a loopback daemon.
"""

from __future__ import annotations

import asyncio
import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

SYSTEM_PROMPT = (
    "당신은 두산 협동로봇 M0609 실습셀의 대화형 어시스턴트 RoboGPT입니다. "
    "이미 판정된 관측 상태만 한국어 평문으로 알리십시오. "
    "팔을 지시하거나 좌표·JSON·새 명령을 출력하지 마십시오. "
    "관측에 파지·홈·정지가 수락되었으면 운영자가 들을 한 문장으로 시작하십시오 "
    "(예: 홈 위치로 이동 작업을 시작하겠습니다). "
    "관측에 없는 진행 숫자를 만들지 마십시오."
)

DEFAULT_URL = "https://api.openai.com/v1/chat/completions"
DEFAULT_MODEL = "gpt-4o"


class OpenAIChatError(Exception):
    """The chat HTTP call did not return usable JSON."""


def post_chat_completions(
    *,
    url: str,
    api_key: str,
    payload: dict[str, Any],
    timeout_seconds: float,
) -> dict[str, Any]:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
            raw = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as error:
        raise OpenAIChatError(f"openai http {error.code}") from None
    except (OSError, urllib.error.URLError) as error:
        raise OpenAIChatError(type(error).__name__) from None
    try:
        body = json.loads(raw)
    except ValueError as error:
        raise OpenAIChatError("openai body is not json") from error
    if not isinstance(body, dict):
        raise OpenAIChatError("openai body is not an object")
    return body


@dataclass(frozen=True, slots=True)
class OpenAIChatResponder:
    api_key: str
    model: str = DEFAULT_MODEL
    url: str = DEFAULT_URL
    timeout_seconds: float = 20.0

    @classmethod
    def from_env(cls) -> OpenAIChatResponder | None:
        key = (os.getenv("OPENAI_API_KEY") or "").strip()
        if key == "":
            return None
        model = (os.getenv("OPENAI_CHAT_MODEL") or DEFAULT_MODEL).strip() or DEFAULT_MODEL
        return cls(api_key=key, model=model)

    async def reply(self, text: str, *, context: str = "") -> str:
        return await asyncio.to_thread(self._post, text, context)

    def _post(self, text: str, context: str = "") -> str:
        system = SYSTEM_PROMPT
        stripped = context.strip()
        if stripped:
            system = SYSTEM_PROMPT + "\n\nObserved cell state (not a command):\n" + stripped[:4000]
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": text},
            ],
            "temperature": 0.3,
        }
        body = post_chat_completions(
            url=self.url,
            api_key=self.api_key,
            payload=payload,
            timeout_seconds=self.timeout_seconds,
        )
        content = choice_text(body)
        if content == "":
            raise OpenAIChatError("openai returned empty content")
        return content[:8000]


def choice_text(body: object) -> str:
    message = first_message(body)
    if message is None:
        return ""
    content = message.get("content")
    if not isinstance(content, str):
        return ""
    return content.strip()


def first_message(body: object) -> dict[str, Any] | None:
    if not isinstance(body, dict):
        return None
    choices = body.get("choices")
    if not isinstance(choices, list) or not choices:
        return None
    first = choices[0]
    if not isinstance(first, dict):
        return None
    message = first.get("message")
    if not isinstance(message, dict):
        return None
    return message
