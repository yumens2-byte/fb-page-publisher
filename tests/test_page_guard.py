"""페이지 신원 가드 (v1.4.0) — preflight.check_page / run_publish LIVE 진입 검사.

- Graph GET /{page-id}?fields=id,name 응답의 id 끝 4자리·name 을 로그에 남긴다 (토큰·전체 ID 없음)
- FBDET_EXPECTED_PAGE_ID 설정 시 FBDET_PAGE_ID 와 응답 id 가 모두 일치해야 통과
- 불일치면 게시 0건·노션 쓰기 0건으로 즉시 중단
- DRY_RUN=true 는 기존 동작 유지 (Graph 호출·노션 쓰기 없음)
"""
import logging
from datetime import datetime, timezone

import pytest
import requests
from conftest import FEED_OK, PAGE, REEL_OK
from fake_backend import FakeBackend, _resp, make_row

from fbpub import preflight, run_publish, settings

NOW = datetime(2026, 10, 9, 11, 30, tzinfo=timezone.utc)  # KST 20:30
FEED_URL = "https://files.invalid/feed"
REEL_URL = "https://files.invalid/reel"
TIGER_PAGE = "1390026310854211"
PAGE76 = "1375537378980583"
PAGE_TAIL = PAGE[-4:]  # 0123


@pytest.fixture
def files(media_dir):
    return {FEED_URL: (media_dir / "ok.png").read_bytes(), REEL_URL: (media_dir / "ok.mp4").read_bytes()}


def _row():
    return make_row(page_id="page-1", number=3, state=settings.S_APPROVED, feed_text=FEED_OK, reel_text=REEL_OK)


def _setup(monkeypatch, rows, files):
    be = FakeBackend(rows, files)
    monkeypatch.setattr(requests, "request", be.notion)
    monkeypatch.setattr(requests, "post", be.post)
    monkeypatch.setattr(requests, "get", be.get)
    return be


def _run(be):
    clock = {"t": 0.0}
    return run_publish.run(now=lambda: NOW, sleep=lambda s: clock.__setitem__("t", clock["t"] + s),
                           clock=lambda: clock["t"])


def _summary(page):
    props = page["properties"]

    def text(name):
        return "".join(x["plain_text"] for x in props[name]["rich_text"])

    return {
        "게시상태": props[settings.P_STATE]["select"]["name"],
        "FB피드ID": text(settings.P_FEED_ID),
        "FB릴스ID": text(settings.P_REEL_ID),
        "결과코드": text(settings.P_RESULT),
    }


def _writes(be):
    """Graph 쓰기(POST)·Notion 쓰기(PATCH) 흔적. Notion 조회(POST /databases/.../query)는 제외."""
    return [t for t in be.trace
            if t["method"] == "PATCH" or (t["method"] == "POST" and not t["url"].startswith("/databases/"))]


def _graph_gets(be):
    return [t for t in be.trace if t["method"] == "GET" and t["url"].startswith("/") and t["url"][1:].isdigit()]


# ── preflight ────────────────────────────────────────────
def test_preflight_identity_logs_id_tail_and_name(live, monkeypatch, caplog):
    monkeypatch.setattr(settings, "EXPECTED_PAGE_ID", PAGE)
    monkeypatch.setattr(requests, "get", lambda url, params=None, timeout=None: _resp(200, {"id": PAGE, "name": "사건파일76"}))
    with caplog.at_level(logging.INFO):
        assert preflight.check_page() == []
    assert f"id=...{PAGE_TAIL}" in caplog.text
    assert "name='사건파일76'" in caplog.text
    assert PAGE not in caplog.text and "EAAtest" not in caplog.text  # 전체 ID·토큰 미출력


def test_preflight_response_id_mismatch_blocks(live, monkeypatch):
    monkeypatch.setattr(settings, "EXPECTED_PAGE_ID", PAGE)
    monkeypatch.setattr(requests, "get",
                        lambda url, params=None, timeout=None: _resp(200, {"id": TIGER_PAGE, "name": "Tiger"}))
    errs = preflight.check_page()
    assert errs == [f"P1:page_id_mismatch:response:...{TIGER_PAGE[-4:]}!=...{PAGE_TAIL}"]
    assert PAGE not in " ".join(errs) and TIGER_PAGE not in " ".join(errs)


def test_preflight_config_mismatch_blocks_before_graph_call(live, monkeypatch, caplog):
    monkeypatch.setattr(settings, "PAGE_ID", TIGER_PAGE)
    monkeypatch.setattr(settings, "EXPECTED_PAGE_ID", PAGE76)
    called = []
    monkeypatch.setattr(requests, "get",
                        lambda *a, **k: called.append(1) or _resp(200, {"id": TIGER_PAGE, "name": "Tiger"}))
    with caplog.at_level(logging.INFO):
        errs = preflight.check_page()
    assert errs == [f"P1:page_id_mismatch:config:...{TIGER_PAGE[-4:]}!=...{PAGE76[-4:]}"]
    assert called == []
    assert TIGER_PAGE not in caplog.text and PAGE76 not in caplog.text


def test_preflight_run_returns_2_on_mismatch(live, monkeypatch):
    monkeypatch.setattr(settings, "PAGE_ID", TIGER_PAGE)
    monkeypatch.setattr(settings, "EXPECTED_PAGE_ID", PAGE76)
    be = FakeBackend([], {})
    monkeypatch.setattr(requests, "request", be.notion)
    monkeypatch.setattr(requests, "get", lambda *a, **k: _resp(200, {"id": TIGER_PAGE, "name": "Tiger"}))
    assert preflight.run() == 2


def test_preflight_legacy_without_expected_still_checks_page_id(live, monkeypatch):
    monkeypatch.setattr(requests, "get",
                        lambda url, params=None, timeout=None: _resp(200, {"id": TIGER_PAGE, "name": "Tiger"}))
    errs = preflight.check_page()
    assert errs == [f"P1:page_id_mismatch:response:...{TIGER_PAGE[-4:]}!=...{PAGE_TAIL}"]


# ── run_publish ──────────────────────────────────────────
def test_live_config_mismatch_blocks_all_writes(live, monkeypatch, files):
    monkeypatch.setattr(settings, "PAGE_ID", TIGER_PAGE)
    monkeypatch.setattr(settings, "EXPECTED_PAGE_ID", PAGE76)
    be = _setup(monkeypatch, [_row()], files)
    assert _run(be) == run_publish.EXIT_CONFIG
    assert _writes(be) == [] and _graph_gets(be) == []
    assert _summary(be.pages["page-1"])["게시상태"] == settings.S_APPROVED


def test_live_response_mismatch_blocks_all_writes(live, monkeypatch, files, caplog):
    monkeypatch.setattr(settings, "EXPECTED_PAGE_ID", PAGE)
    be = _setup(monkeypatch, [_row()], files)
    be.page_identity = {"id": TIGER_PAGE, "name": "Tiger"}
    with caplog.at_level(logging.INFO):
        assert _run(be) == run_publish.EXIT_CONFIG
    assert _writes(be) == []
    assert _summary(be.pages["page-1"])["게시상태"] == settings.S_APPROVED
    assert "id=...4211" in caplog.text and "name='Tiger'" in caplog.text
    assert TIGER_PAGE not in caplog.text


def test_live_identity_logged_and_publish_proceeds(live, monkeypatch, files, caplog):
    monkeypatch.setattr(settings, "EXPECTED_PAGE_ID", PAGE)
    be = _setup(monkeypatch, [_row()], files)
    be.page_identity = {"id": PAGE, "name": "사건파일76"}
    with caplog.at_level(logging.INFO):
        assert _run(be) == run_publish.EXIT_OK
    assert f"id=...{PAGE_TAIL}" in caplog.text and "name='사건파일76'" in caplog.text
    assert PAGE not in caplog.text and "EAAtest" not in caplog.text
    assert _summary(be.pages["page-1"])["게시상태"] == settings.S_DONE
    assert _graph_gets(be)[0]["url"] == f"/{PAGE}"


def test_live_identity_logged_without_expected(live, monkeypatch, files, caplog):
    be = _setup(monkeypatch, [_row()], files)
    be.page_identity = {"id": PAGE, "name": "테스트 페이지"}
    with caplog.at_level(logging.INFO):
        assert _run(be) == run_publish.EXIT_OK
    assert "name='테스트 페이지'" in caplog.text and f"id=...{PAGE_TAIL}" in caplog.text


def test_dry_run_skips_page_guard_and_keeps_behavior(dry, monkeypatch, files):
    monkeypatch.setattr(settings, "EXPECTED_PAGE_ID", PAGE)
    be = _setup(monkeypatch, [_row()], files)
    assert _run(be) == run_publish.EXIT_OK
    assert _writes(be) == [] and _graph_gets(be) == []
    assert _summary(be.pages["page-1"])["게시상태"] == settings.S_APPROVED
