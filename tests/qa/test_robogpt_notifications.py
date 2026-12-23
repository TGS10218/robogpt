"""T-ROBOGPT-QA-FINAL — 1/2티어 알림·TTS. 구현을 고치지 않는다.

새 HTTP 필드(``tier1_messages``, ``spoken_notification``)를 요구하지 않는다.
1티어는 ``assistant_text`` + CSS ``data-notice=tier1`` + ``speechSynthesis``.
"""

from __future__ import annotations

from robogpt_contract import (
    CHAT_VIEW_FRONTEND,
    CONTROL_CSS,
    DIALOG_NOTICE,
    INVENTED_DTO_KEYS,
    SHARED_OPENAPI,
    SHARED_TYPES,
    TTS_HOOK,
    WORKSPACE_FRONTEND,
)


def test_dialog_contract_has_assistant_text_not_invented_tier_fields() -> None:
    types = SHARED_TYPES.read_text(encoding="utf-8")
    openapi = SHARED_OPENAPI.read_text(encoding="utf-8")
    assert "assistant_text" in types
    for key in INVENTED_DTO_KEYS:
        assert key not in types, key
        assert key not in openapi, key


def test_frontend_tts_hook_uses_web_speech_korean() -> None:
    text = TTS_HOOK.read_text(encoding="utf-8")
    assert "speechSynthesis" in text
    assert "ko-KR" in text
    assert "ttsPlainText" in text or "dialogNotice" in text


def test_dialog_notice_speaks_tier1_from_assistant_text() -> None:
    text = DIALOG_NOTICE.read_text(encoding="utf-8")
    assert "spokenDialogText" in text
    assert "dialogNoticeTier" in text
    assert "assistant_text" in text
    assert "ttsPlainText" in text
    assert "replace(/\\*\\*/g" in text


def test_chat_view_marks_tier_with_data_notice() -> None:
    text = CHAT_VIEW_FRONTEND.read_text(encoding="utf-8")
    assert "data-notice" in text
    assert "tier1" in text
    assert "tier2" in text
    assert "emerald" not in text
    assert "font-bold" not in text
    assert "spoken_notification" not in text


def test_control_css_paints_tier1_green_bold() -> None:
    css = CONTROL_CSS.read_text(encoding="utf-8")
    assert '[data-notice="tier1"]' in css
    assert '[data-notice="tier2"]' in css
    block = css.split('[data-notice="tier1"]', 1)[1].split("}", 1)[0]
    assert "font-weight: 700" in block or "font-weight:700" in block
    assert "#16a766" in block


def test_workspace_splits_stream_chat_and_keeps_estop() -> None:
    text = WORKSPACE_FRONTEND.read_text(encoding="utf-8")
    assert "gpt-cockpit" in text
    assert "StreamView" in text
    assert "ChatView" in text
    assert "EmergencyStopButton" in text
    assert "부르지 않는다" in text
    assert "httpDialogTurns" in text or "dialogTurn" in text
