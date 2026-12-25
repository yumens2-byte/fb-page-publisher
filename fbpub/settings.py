"""
fbpub/settings.py
=================
환경변수 → 상수. 모든 설정값은 이 파일에서만 읽는다.

접두어: FBDET_. 다른 프로젝트의 키와 공유하지 않는다.
예외: 페이지 자격증명은 FACE_PAGE76_* (사건파일76 전용)을 최우선으로 읽는다 (v1.4.0).
"""
from __future__ import annotations

import os
from typing import Mapping

VERSION = "1.5.0"


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def _env_bool(name: str, default: str) -> bool:
    return _env(name, default).lower() == "true"


# ── 운영 모드 ─────────────────────────────────────────────
# "true"/빈 값 → DRY_RUN, "false" → 실게시, 그 외 값(오타·"1" 등) → 설정 오류로 실행 중단 (v1.1.0, 검토 M1)


def parse_dry_run(raw: str) -> bool | None:
    value = (raw or "").strip().lower()
    if value in ("", "true"):
        return True
    if value == "false":
        return False
    return None


_DRY_RUN_PARSED = parse_dry_run(os.getenv("DRY_RUN", ""))
DRY_RUN_INVALID = _DRY_RUN_PARSED is None
DRY_RUN = True if _DRY_RUN_PARSED is None else _DRY_RUN_PARSED
LOG_LEVEL = _env("LOG_LEVEL", "INFO")

# ── Facebook Graph API ───────────────────────────────────
# v25.0: 만료 2028-07-29 (developers.facebook.com/docs/graph-api/changelog/versions)
GRAPH_VERSION = _env("FBDET_GRAPH_VERSION", "v25.0")
GRAPH_BASE = f"https://graph.facebook.com/{GRAPH_VERSION}"
# ── 페이지 자격증명 출처 (v1.4.0) ─────────────────────────
# FACE_PAGE76_ID · FACE_PAGE76_TOKEN 중 하나라도 값이 있으면 FACE_PAGE76_* 세트만 사용한다.
#   (사건파일76 전용 페이지 — 다른 프로젝트의 FBDET_* 페이지/토큰과 섞이지 않게 한다)
# 한쪽만 설정된 경우에도 다른 세트로 메우지 않는다 → 빈 값 그대로 두어 preflight·LIVE 에서 중단.
# 둘 다 비어 있을 때만 기존 FBDET_PAGE_ID · FBDET_PAGE_TOKEN 으로 폴백한다.
PAGE_ENV_SETS: dict[str, tuple[str, str]] = {
    "FACE_PAGE76": ("FACE_PAGE76_ID", "FACE_PAGE76_TOKEN"),
    "FBDET": ("FBDET_PAGE_ID", "FBDET_PAGE_TOKEN"),
}


def resolve_page_credentials(env: Mapping[str, str]) -> tuple[str, str, str]:
    """(PAGE_ID, PAGE_TOKEN, 출처) 반환. 출처는 "FACE_PAGE76" 또는 "FBDET".

    FACE_PAGE76_ID·FACE_PAGE76_TOKEN 중 하나라도 비어 있지 않으면 FACE_PAGE76_* 세트만 쓰고,
    둘 다 비어 있을 때만 FBDET_PAGE_ID·FBDET_PAGE_TOKEN 으로 폴백한다.
    """
    face_id = (env.get("FACE_PAGE76_ID") or "").strip()
    face_token = (env.get("FACE_PAGE76_TOKEN") or "").strip()
    if face_id or face_token:
        return face_id, face_token, "FACE_PAGE76"
    return (env.get("FBDET_PAGE_ID") or "").strip(), (env.get("FBDET_PAGE_TOKEN") or "").strip(), "FBDET"


PAGE_ID, PAGE_TOKEN, PAGE_ENV_SOURCE = resolve_page_credentials(os.environ)


def page_env_label() -> str:
    """로그용 출처 라벨 — 키 접두어만 (값은 담지 않는다)."""
    return "FACE_PAGE76_*" if PAGE_ENV_SOURCE == "FACE_PAGE76" else "FBDET_PAGE_*"


def page_missing_env_keys() -> list[str]:
    """선택된 세트에서 비어 있는 키 이름 목록 (값은 담지 않는다)."""
    id_key, token_key = PAGE_ENV_SETS.get(PAGE_ENV_SOURCE, PAGE_ENV_SETS["FBDET"])
    missing = []
    if not PAGE_ID:
        missing.append(id_key)
    if not PAGE_TOKEN:
        missing.append(token_key)
    return missing


# Preflight debug_token 용 (선택). 앱 액세스 토큰 = "{app_id}|{app_secret}"
APP_ID = _env("FBDET_APP_ID")
APP_SECRET = _env("FBDET_APP_SECRET")

# Page Photos 레퍼런스: "Files can not exceed 10MB"
PHOTO_MAX_BYTES = 10 * 1024 * 1024
PHOTO_ALLOWED_FORMATS = ("JPEG", "PNG")
PHOTO_ASPECT = (4, 5)            # 운영 규칙: 피드 4:5
PHOTO_ASPECT_TOLERANCE = 0.02

# Reels 게시 가이드: 9x16, 최소 540x960, 24~60fps, 3~90초
REEL_ASPECT = (9, 16)
REEL_ASPECT_TOLERANCE = 0.02
REEL_MIN_WIDTH = 540
REEL_MIN_HEIGHT = 960
REEL_MIN_SEC = 3.0
REEL_MAX_SEC = 90.0
REEL_MIN_FPS = 24.0
REEL_MAX_FPS = 60.0
# 운영 상한 (Meta 한도 "30 API-published posts within a 24-hour moving period" 보다 보수적)
REELS_DAILY_CAP = int(_env("FBDET_REELS_DAILY_CAP", "1"))
# 예약 실행이 하루 여러 번 돌아도 KST 하루 1건만 게시 (v1.5.0). publish.yml 이 schedule 일 때만 true 로 넘긴다.
ONE_PER_DAY = _env_bool("FBDET_ONE_PER_DAY", "false")
# video_reels 의 is_ai_generated (self-claim). 문서에 단계 미기재 → finish 에 포함, 플래그로 끌 수 있음
REEL_AI_FLAG = _env_bool("FBDET_REEL_AI_FLAG", "true")

HTTP_TIMEOUT_SEC = 60
UPLOAD_TIMEOUT_SEC = 300
REEL_POLL_INTERVAL_SEC = int(_env("FBDET_REEL_POLL_INTERVAL_SEC", "30"))
REEL_POLL_MAX_SEC = int(_env("FBDET_REEL_POLL_MAX_SEC", "600"))

# 피드 캡션 AI 표시 문구 (D-P08 미결정 → 기본 미사용, 값이 있으면 캡션 끝에 덧붙임)
PHOTO_AI_NOTICE = _env("FBDET_PHOTO_AI_NOTICE")

# ── Notion ───────────────────────────────────────────────
NOTION_TOKEN = _env("FBDET_NOTION_TOKEN")
NOTION_DB_ID = _env("FBDET_NOTION_DB_ID")
# 2022-06-28: DB 데이터 소스가 1개일 때만 동작 (2025-09-03 업그레이드 가이드). DB-05 에 소스 추가 금지.
NOTION_VERSION = _env("FBDET_NOTION_VERSION", "2022-06-28")
NOTION_BASE = "https://api.notion.com/v1"

# DB-05 속성명 — 노션 DB 와 1:1 일치해야 한다 (preflight 가 검사)
P_TITLE = "회차키"
P_NO = "일지번호"
P_STATE = "게시상태"
P_REVIEWED = "검수완료"
P_FEED_TEXT = "피드본문"
P_REEL_TEXT = "릴스캡션"
P_FEED_IMAGE = "피드이미지"
P_REEL_VIDEO = "릴스영상"
P_SCHEDULE = "예약일시"
P_FEED_ID = "FB피드ID"
P_REEL_ID = "FB릴스ID"
P_PUBLISHED_AT = "발행일시"
P_RESULT = "결과코드"
P_REEL_SKIP = "릴스생략"  # v1.3.0: 체크 시 피드(이미지)만 게시

REQUIRED_PROPERTIES = {
    P_TITLE: "title",
    P_NO: "number",
    P_STATE: "select",
    P_REVIEWED: "checkbox",
    P_FEED_TEXT: "rich_text",
    P_REEL_TEXT: "rich_text",
    P_FEED_IMAGE: "files",
    P_REEL_VIDEO: "files",
    P_SCHEDULE: "date",
    P_FEED_ID: "rich_text",
    P_REEL_ID: "rich_text",
    P_PUBLISHED_AT: "date",
    P_RESULT: "rich_text",
    P_REEL_SKIP: "checkbox",
}

# 게시상태 값
S_DRAFT = "초안"
S_REVIEW = "검수중"
S_APPROVED = "승인"
S_RUNNING = "발행중"
S_DONE = "발행완료"
S_PARTIAL = "부분완료"
S_FAILED = "실패"
S_CHECK = "확인필요"
STATE_OPTIONS = (S_DRAFT, S_REVIEW, S_APPROVED, S_RUNNING, S_DONE, S_PARTIAL, S_FAILED, S_CHECK)

# ── 알림 (선택) ───────────────────────────────────────────
# 전용 대상만. 다른 용도의 채널 ID 재사용 금지.
TELEGRAM_BOT_TOKEN = _env("FBDET_TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = _env("FBDET_TELEGRAM_CHAT_ID")
