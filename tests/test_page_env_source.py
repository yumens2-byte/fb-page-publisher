"""v1.4.0 — 페이지 시크릿 출처: FACE_PAGE76_* 우선 읽기, FBDET_PAGE_* 폴백, 혼합 금지.

- FACE_PAGE76_ID·FACE_PAGE76_TOKEN 둘 다 있으면 FACE_PAGE76_* 를 쓰고 FBDET_* 는 무시한다
- 둘 다 비어 있을 때만 FBDET_PAGE_ID·FBDET_PAGE_TOKEN 으로 폴백한다
- 한쪽만 FACE_PAGE76_* 이면 FBDET_* 로 메우지 않고(혼합 금지) page_not_configured 로 중단한다
- preflight P1 로그에 id 끝 4자리·name 과 시크릿 출처(키 이름만)를 남긴다 (값·전체 ID·토큰 없음)
"""
import importlib
import logging
import os
from contextlib import contextmanager
from unittest.mock import MagicMock

import requests
from conftest import PAGE, TOKEN

from fbpub import preflight, run_publish, settings

PAGE76 = "1375537378980583"
TOKEN76 = "EAAtesttoken76abcdef1234567890"
TIGER_PAGE = "1390026310854211"
TIGER_TOKEN = "EAAtesttigertoken1234567890abcd"
PAGE_KEYS = ("FACE_PAGE76_ID", "FACE_PAGE76_TOKEN", "FBDET_PAGE_ID", "FBDET_PAGE_TOKEN")


def _resp(status, body):
    r = MagicMock()
    r.status_code = status
    r.json.return_value = body
    return r


@contextmanager
def _env_settings(**values):
    """env 를 갈아끼우고 settings 를 reload 한 뒤, 빠져나올 때 원래 env 로 되돌린다."""
    saved = {k: os.environ.get(k) for k in PAGE_KEYS}
    try:
        for k in PAGE_KEYS:
            os.environ.pop(k, None)
        os.environ.update(values)
        yield importlib.reload(settings)
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        importlib.reload(settings)


# ── resolve_page_credentials (순수 함수) ────────────────────
def test_face_page76_wins_when_both_sets_present():
    env = {
        "FACE_PAGE76_ID": PAGE76,
        "FACE_PAGE76_TOKEN": TOKEN76,
        "FBDET_PAGE_ID": TIGER_PAGE,
        "FBDET_PAGE_TOKEN": TIGER_TOKEN,
    }
    assert settings.resolve_page_credentials(env) == (PAGE76, TOKEN76, "FACE_PAGE76")


def test_fbdet_fallback_when_face_page76_both_empty():
    env = {
        "FACE_PAGE76_ID": "",
        "FACE_PAGE76_TOKEN": "   ",
        "FBDET_PAGE_ID": TIGER_PAGE,
        "FBDET_PAGE_TOKEN": TIGER_TOKEN,
    }
    assert settings.resolve_page_credentials(env) == (TIGER_PAGE, TIGER_TOKEN, "FBDET")


def test_face_page76_id_only_does_not_mix_with_fbdet_token():
    env = {
        "FACE_PAGE76_ID": PAGE76,
        "FBDET_PAGE_ID": TIGER_PAGE,
        "FBDET_PAGE_TOKEN": TIGER_TOKEN,
    }
    assert settings.resolve_page_credentials(env) == (PAGE76, "", "FACE_PAGE76")


def test_face_page76_token_only_does_not_mix_with_fbdet_id():
    env = {
        "FACE_PAGE76_TOKEN": TOKEN76,
        "FBDET_PAGE_ID": TIGER_PAGE,
        "FBDET_PAGE_TOKEN": TIGER_TOKEN,
    }
    assert settings.resolve_page_credentials(env) == ("", TOKEN76, "FACE_PAGE76")


# ── settings 모듈 로딩 ──────────────────────────────────────
def test_module_loads_face_page76_first():
    with _env_settings(
        FACE_PAGE76_ID=PAGE76,
        FACE_PAGE76_TOKEN=TOKEN76,
        FBDET_PAGE_ID=TIGER_PAGE,
        FBDET_PAGE_TOKEN=TIGER_TOKEN,
    ) as s:
        assert s.PAGE_ID == PAGE76
        assert s.PAGE_TOKEN == TOKEN76
        assert s.PAGE_ENV_SOURCE == "FACE_PAGE76"
        assert s.page_env_label() == "FACE_PAGE76_*"
        assert s.page_missing_env_keys() == []


def test_module_falls_back_to_fbdet():
    with _env_settings(
        FACE_PAGE76_ID="",
        FACE_PAGE76_TOKEN="",
        FBDET_PAGE_ID=TIGER_PAGE,
        FBDET_PAGE_TOKEN=TIGER_TOKEN,
    ) as s:
        assert s.PAGE_ID == TIGER_PAGE
        assert s.PAGE_TOKEN == TIGER_TOKEN
        assert s.PAGE_ENV_SOURCE == "FBDET"
        assert s.page_env_label() == "FBDET_PAGE_*"
        assert s.page_missing_env_keys() == []


def test_module_partial_face_page76_leaves_empty_and_reports_missing_key():
    with _env_settings(
        FACE_PAGE76_ID=PAGE76,
        FACE_PAGE76_TOKEN="",
        FBDET_PAGE_ID=TIGER_PAGE,
        FBDET_PAGE_TOKEN=TIGER_TOKEN,
    ) as s:
        assert s.PAGE_ID == PAGE76
        assert s.PAGE_TOKEN == ""  # FBDET_PAGE_TOKEN 으로 메우지 않는다
        assert s.PAGE_ENV_SOURCE == "FACE_PAGE76"
        assert s.page_missing_env_keys() == ["FACE_PAGE76_TOKEN"]


# ── preflight P1 로깅 ─────────────────────────────────────
def test_preflight_p1_logs_source_and_name(live, monkeypatch, caplog):
    monkeypatch.setattr(settings, "PAGE_ENV_SOURCE", "FACE_PAGE76")
    monkeypatch.setattr(
        requests, "get", lambda url, params=None, timeout=None: _resp(200, {"id": PAGE, "name": "사건파일76"})
    )
    with caplog.at_level(logging.INFO):
        assert preflight.check_page() == []
    assert "[preflight] 페이지 시크릿 출처: FACE_PAGE76_*" in caplog.text
    assert f"[preflight] P1 페이지 확인: id=...{PAGE[-4:]} name='사건파일76'" in caplog.text
    assert PAGE not in caplog.text  # 전체 ID 미출력
    assert TOKEN not in caplog.text  # 토큰 미출력


def test_preflight_p1_logs_fbdet_source_with_name(live, monkeypatch, caplog):
    monkeypatch.setattr(settings, "PAGE_ENV_SOURCE", "FBDET")
    monkeypatch.setattr(
        requests, "get", lambda url, params=None, timeout=None: _resp(200, {"id": PAGE, "name": "Tiger18272"})
    )
    with caplog.at_level(logging.INFO):
        assert preflight.check_page() == []
    assert "[preflight] 페이지 시크릿 출처: FBDET_PAGE_*" in caplog.text
    assert "name='Tiger18272'" in caplog.text and f"id=...{PAGE[-4:]}" in caplog.text


def test_preflight_p1_logs_identity_on_failure(live, monkeypatch, caplog):
    monkeypatch.setattr(settings, "PAGE_ENV_SOURCE", "FACE_PAGE76")
    monkeypatch.setattr(
        requests, "get", lambda url, params=None, timeout=None: _resp(200, {"id": TIGER_PAGE, "name": "Tiger18272"})
    )
    with caplog.at_level(logging.INFO):
        errs = preflight.check_page()
    assert errs == ["P1:page_access_failed:http_200:code=None"]
    assert f"id=...{TIGER_PAGE[-4:]} name='Tiger18272'" in caplog.text
    assert TIGER_PAGE not in caplog.text and TOKEN not in caplog.text


def test_preflight_partial_face_page76_blocks_without_graph_call_or_fbdet_fallback(live, monkeypatch, caplog):
    monkeypatch.setattr(settings, "PAGE_ENV_SOURCE", "FACE_PAGE76")
    monkeypatch.setattr(settings, "PAGE_ID", PAGE76)
    monkeypatch.setattr(settings, "PAGE_TOKEN", "")
    called = []
    monkeypatch.setattr(
        requests, "get", lambda *a, **k: called.append(1) or _resp(200, {"id": PAGE76, "name": "사건파일76"})
    )
    with caplog.at_level(logging.INFO):
        errs = preflight.check_page()
    assert errs == ["P1:page_not_configured:missing=FACE_PAGE76_TOKEN"]
    assert called == []  # Graph 호출 없음 = FBDET 토큰으로 시도하지 않음
    assert "[preflight] 페이지 시크릿 출처: FACE_PAGE76_*" in caplog.text
    assert "FACE_PAGE76_TOKEN" in caplog.text
    assert PAGE76 not in caplog.text and TIGER_TOKEN not in caplog.text and TOKEN not in caplog.text


def test_run_publish_live_blocks_when_face_page76_token_missing(live, monkeypatch):
    monkeypatch.setattr(settings, "PAGE_ENV_SOURCE", "FACE_PAGE76")
    monkeypatch.setattr(settings, "PAGE_ID", PAGE76)
    monkeypatch.setattr(settings, "PAGE_TOKEN", "")
    assert "page_not_configured" in run_publish._config_errors()
