"""v1.4.0 — 예약 슬롯 다회 실행 시 KST 하루 1건 제한."""
from datetime import datetime, timezone
from pathlib import Path

import pytest
import requests
from conftest import FEED_OK, REEL_OK
from fake_backend import FakeBackend, make_row

from fbpub import run_publish, settings

FEED_URL = "https://files.invalid/feed"
REEL_URL = "https://files.invalid/reel"
WORKFLOW = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "publish.yml"


def _utc(day, hour, minute=0):
    return datetime(2026, 10, day, hour, minute, tzinfo=timezone.utc)


def _row(page_id, number, schedule, **kw):
    return make_row(page_id, number, settings.S_APPROVED, feed_text=FEED_OK, reel_text=REEL_OK, schedule=schedule, **kw)


@pytest.fixture
def backend(live, monkeypatch, media_dir):
    files = {FEED_URL: (media_dir / "ok.png").read_bytes(), REEL_URL: (media_dir / "ok.mp4").read_bytes()}

    def build(*rows):
        be = FakeBackend(list(rows), files)
        monkeypatch.setattr(requests, "request", be.notion)
        monkeypatch.setattr(requests, "post", be.post)
        monkeypatch.setattr(requests, "get", be.get)
        return be

    monkeypatch.setattr(settings, "ONE_PER_DAY", True)
    return build


def _run(at):
    clock = {"t": 0.0}
    return run_publish.run(now=lambda: at, sleep=lambda s: clock.__setitem__("t", clock["t"] + s),
                           clock=lambda: clock["t"])


def _state(be, page_id):
    return be.pages[page_id]["properties"][settings.P_STATE]["select"]["name"]


def _photos(be):
    return [t for t in be.trace if t["url"].endswith("/photos")]


def test_hourly_slots_post_once_after_schedule(backend):
    be = backend(_row("p1", 1, "2026-10-09T20:00:00+09:00"))
    assert _run(_utc(9, 10, 59)) == 0  # KST 19:59 — 예약 전
    assert _photos(be) == [] and _state(be, "p1") == settings.S_APPROVED
    assert _run(_utc(9, 11, 5)) == 0  # KST 20:05
    assert _state(be, "p1") == settings.S_DONE
    for hour in (12, 13, 14):
        assert _run(_utc(9, hour, 20)) == 0
    assert len(_photos(be)) == 1


def test_second_due_episode_waits_until_next_kst_day(backend):
    be = backend(_row("p1", 1, "2026-10-07T20:00:00+09:00"), _row("p2", 2, "2026-10-09T20:00:00+09:00"))
    _run(_utc(9, 11, 5))
    assert _run(_utc(9, 12, 5)) == 0
    assert _state(be, "p1") == settings.S_DONE
    assert _state(be, "p2") == settings.S_APPROVED and len(_photos(be)) == 1
    _run(_utc(9, 15, 5))  # KST 10-10 00:05
    assert _state(be, "p2") == settings.S_DONE and len(_photos(be)) == 2


def test_early_morning_post_does_not_block_next_day(backend):
    """전날 밤 회차가 새벽에 게시돼도 다음 날 회차는 막지 않는다."""
    done = make_row("p0", 0, settings.S_DONE, feed_id="f", reel_id="v", published_at="2026-10-08T03:07:00+09:00")
    be = backend(done, _row("p1", 1, "2026-10-09T20:00:00+09:00"))
    assert _run(_utc(9, 11, 5)) == 0
    assert _state(be, "p1") == settings.S_DONE


def test_manual_run_is_not_limited(backend, monkeypatch):
    monkeypatch.setattr(settings, "ONE_PER_DAY", False)
    be = backend(_row("p1", 1, "2026-10-07T20:00:00+09:00"), _row("p2", 2, "2026-10-09T20:00:00+09:00"))
    _run(_utc(9, 11, 5))
    _run(_utc(9, 11, 30))
    assert len(_photos(be)) == 2


def test_workflow_limits_schedule_runs_only():
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "FBDET_ONE_PER_DAY: ${{ github.event_name == 'schedule' && 'true' || 'false' }}" in text
