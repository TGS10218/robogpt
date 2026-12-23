"""RoboGPT QA 공통 가드. 제품 코드가 아니다. live OpenAI 금지."""

from __future__ import annotations

import urllib.request

import pytest


@pytest.fixture(autouse=True)
def _block_live_openai(monkeypatch: pytest.MonkeyPatch) -> None:
    real_urlopen = urllib.request.urlopen

    def guarded(*args, **kwargs):  # noqa: ANN001
        url = args[0] if args else kwargs.get("url")
        target = url if isinstance(url, str) else getattr(url, "full_url", url)
        lowered = str(target).lower()
        if "openai.com" in lowered or "api.openai.com" in lowered:
            raise AssertionError(f"QA must not call live OpenAI: {target}")
        return real_urlopen(*args, **kwargs)

    monkeypatch.setattr(urllib.request, "urlopen", guarded)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
