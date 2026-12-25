"""
ライブコレクター共通ユーティリティ（HTTP リトライ・HTML 整形・PII 除去・関連リンク抽出・日付ウィンドウ計算）
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta
from html import unescape
import re
import time
from typing import Optional
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

from ..facilities import Facility
from ..models import RawEventRecord

USER_AGENT = "MaebashiKosodateCalendarBot/1.0 (+https://github.com/keikuchen/maebashi-kodomo-event-calendar)"

# 休館日など「イベントではないお知らせ」を除外するキーワード
NON_EVENT_TITLES: tuple[str, ...] = (
    "休館日",
    "休園日",
    "年末年始休業",
    "定休日",
)


@dataclass
class LiveCollectionResult:
    records: list[RawEventRecord] = field(default_factory=list)
    source_counts: dict[str, int] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)


_TRANSIENT_HTTP_STATUS_CODES: frozenset[int] = frozenset({429, 500, 502, 503, 504})


def _http_get_raw(
    url: str,
    accept: str,
    timeout: float = 20.0,
    max_attempts: int = 3,
    backoff_seconds: float = 1.5,
) -> bytes:
    """一時的なネットワーク障害・5xx/429 に限り指数バックオフでリトライし、403/404 等は即座に送出する"""
    last_exc: Optional[BaseException] = None
    for attempt in range(1, max_attempts + 1):
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": accept,
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            last_exc = exc
            if exc.code not in _TRANSIENT_HTTP_STATUS_CODES or attempt >= max_attempts:
                raise
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_exc = exc
            if attempt >= max_attempts:
                raise
        time.sleep(backoff_seconds * (2 ** (attempt - 1)))
    assert last_exc is not None
    raise last_exc


def _http_get_text(url: str, timeout: float = 20.0) -> str:
    raw = _http_get_raw(
        url,
        accept="application/json, application/xml, text/xml, text/html, */*",
        timeout=timeout,
    )
    return raw.decode("utf-8", errors="replace")


def _http_get_bytes(url: str, timeout: float = 25.0) -> bytes:
    return _http_get_raw(
        url,
        accept="application/pdf, */*",
        timeout=timeout,
    )


def _strip_html(html_text: str) -> str:
    if not html_text:
        return ""
    cleaned = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html_text, flags=re.S | re.I)
    cleaned = re.sub(r"<br\s*/?>|</p>|</div>|</li>", "\n", cleaned, flags=re.I)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = unescape(cleaned)
    lines = [" ".join(line.split()) for line in cleaned.splitlines()]
    return "\n".join(line for line in lines if line).strip()


def _parse_iso_date(date_str: str) -> Optional[date]:
    m = re.match(r"(\d{4})-(\d{1,2})-(\d{1,2})", date_str.strip())
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def _parse_jp_date(text: str) -> Optional[date]:
    m = re.search(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日", text)
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def _extract_iso_time(dt_str: str) -> Optional[str]:
    m = re.search(r"T(\d{2}:\d{2})", dt_str)
    if not m:
        return None
    hhmm = m.group(1)
    if hhmm == "00:00":
        return None
    return hhmm


def _expand_date_span(start_d: date, end_d: date, window_start: date, window_end: date, max_days: int = 14) -> list[date]:
    """開催期間が長い展示等を過剰展開しないよう、期間が長すぎる場合は開始日のみ等へ制御する"""
    if end_d < start_d:
        end_d = start_d
    span = (end_d - start_d).days + 1
    if span > max_days:
        # 長期展示・キャンペーン等はウィンドウ内に収まる開始日（または期間中なら1日だけ）に代表化
        if window_start <= start_d <= window_end:
            return [start_d]
        return []
    days: list[date] = []
    cur = start_d
    while cur <= end_d:
        if window_start <= cur <= window_end:
            days.append(cur)
        cur += timedelta(days=1)
    return days


# サイト共通ナビゲーション・汎用Instagramパスの除外セット（主催者アカウントのみを抽出するため）
_INSTAGRAM_EXCLUDED_FIRST_SEGMENTS: frozenset[str] = frozenset(
    {
        "explore",
        "accounts",
        "about",
        "legal",
        "developer",
        "developers",
        "share",
        "sharer",
        "stories",
        "direct",
        "igoo_maebashi",
    }
)


def _normalize_instagram_url(raw_url: str) -> Optional[str]:
    """Instagram URL を正規化し、主催者アカウントまたは投稿URLのみを返す（汎用パス・ポータル公式は除外）"""
    if not raw_url:
        return None
    cleaned = unescape(raw_url).strip().rstrip(".,;:)）]」』")
    m = re.match(
        r"^https?://(?:www\.)?instagram\.com/([^/?#]+)(?:/([^/?#]+))?",
        cleaned,
        re.I,
    )
    if not m:
        return None
    seg1 = m.group(1).strip()
    seg2 = (m.group(2) or "").strip()
    seg1_lower = seg1.lower()
    if seg1_lower in _INSTAGRAM_EXCLUDED_FIRST_SEGMENTS:
        return None
    if seg1_lower in ("p", "reel", "reels"):
        if seg2 and re.fullmatch(r"[A-Za-z0-9_\-]{4,40}", seg2):
            return f"https://www.instagram.com/{seg1_lower}/{seg2}/"
        return None
    if re.fullmatch(r"[A-Za-z0-9._]{2,40}", seg1):
        return f"https://www.instagram.com/{seg1}/"
    return None


def extract_instagram_urls_from_html(html_fragment: str) -> list[str]:
    """イベント詳細本文 HTML 断片から主催者の Instagram URL 一覧を重複なく抽出する"""
    if not html_fragment:
        return []
    found: list[str] = []
    seen_lower: set[str] = set()
    for match in re.finditer(r"https?://(?:www\.)?instagram\.com/[^\s\"'<>()（）「」]+", html_fragment, re.I):
        norm = _normalize_instagram_url(match.group(0))
        if norm and norm.lower() not in seen_lower:
            seen_lower.add(norm.lower())
            found.append(norm)
    return found


def _build_related_links(
    primary_url: str,
    extracted_instagram_urls: Optional[list[str]] = None,
    facility: Optional[Facility] = None,
    extra_related_urls: Optional[list[str]] = None,
) -> list[str]:
    """HTML抽出の主催者Instagramリンク＋個別確認済み関連URL＋施設マスターの公式Instagramを統合して返す"""
    links: list[str] = []
    seen_lower: set[str] = {primary_url.lower()} if primary_url else set()

    for u in extracted_instagram_urls or []:
        norm = _normalize_instagram_url(u)
        if norm and norm.lower() not in seen_lower:
            seen_lower.add(norm.lower())
            links.append(norm)

    for u in extra_related_urls or []:
        cleaned = (u or "").strip()
        if not cleaned.startswith(("http://", "https://")):
            continue
        if "instagram.com" in cleaned.lower():
            cleaned = _normalize_instagram_url(cleaned) or ""
        if cleaned and cleaned.lower() not in seen_lower:
            seen_lower.add(cleaned.lower())
            links.append(cleaned)

    has_instagram = any("instagram.com" in u.lower() for u in links)
    if not has_instagram and facility and facility.instagram_username:
        fac_url = _normalize_instagram_url(f"https://www.instagram.com/{facility.instagram_username}/")
        if fac_url and fac_url.lower() not in seen_lower:
            seen_lower.add(fac_url.lower())
            links.append(fac_url)

    return links


def _scrub_pii(text: str) -> str:
    """公開データに個人のメールアドレスや電話番号が混入しないよう除去・整形する"""
    if not text:
        return ""
    # メールアドレスを除去（直前の「Eメール:」等のラベルだけ残る場合も整理）
    cleaned = re.sub(
        r"(?:[・\-]\s*)?(?:Eメール|メール|Mail|Email)\s*[：:]\s*[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
        "",
        text,
        flags=re.I,
    )
    cleaned = re.sub(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "", cleaned)
    # 電話番号を除去（「電話(027-xxx-xxxx)」の空括弧残骸も合わせて除去）
    cleaned = re.sub(
        r"(?:[・\-]\s*)?(?:TEL|電話|☎)\s*[：:]?\s*[（(]?\s*0\d{1,4}[-−－(]\d{1,4}[-−－)]\d{3,4}\s*[）)]?",
        "",
        cleaned,
        flags=re.I,
    )
    cleaned = re.sub(r"[（(]\s*0\d{1,4}[-−－]\d{1,4}[-−－]\d{3,4}\s*[）)]", "", cleaned)
    cleaned = re.sub(r"\b0\d{1,4}[-−－]\d{1,4}[-−－]\d{3,4}\b", "", cleaned)
    lines = []
    for line in cleaned.splitlines():
        s = " ".join(line.split()).strip()
        if not s or s in ("・", "-"):
            continue
        lines.append(s)
    return "\n".join(lines).strip()


def _truncate_text(text: str, max_chars: int = 320) -> str:
    """概要文を指定文字数で打ち切る（全文と誤認されないよう区切り探索せず max_chars で切り、末尾に '…' を付与する）"""
    if len(text) <= max_chars:
        return text
    return text[:max_chars].rstrip().rstrip("…") + "…"


def _infer_igoo_reservation(registration_text: str) -> Optional[bool]:
    """igoo 詳細ページの「申込・受付方法」テキストから予約要否を判定する"""
    if not registration_text:
        return None
    norm = unicodedata.normalize("NFKC", registration_text)
    has_required = any(
        k in norm
        for k in (
            "要予約",
            "要申込",
            "要申込み",
            "事前予約",
            "事前申込",
            "事前申込み",
            "予約制",
            "申込フォーム",
            "申込みフォーム",
            "応募フォーム",
            "お申し込みください",
            "お申込みください",
            "申込期限",
            "申込み期限",
            "先着",
            "抽選",
            "電話予約",
            "メールで申込",
            "メールにて申込",
        )
    )
    has_not_required = any(
        k in norm
        for k in ("なし", "不要", "予約不要", "申込不要", "申込み不要", "自由参加", "出入り自由", "当日直接", "会場へお越しください", "直接会場")
    )
    if has_required and not has_not_required:
        return True
    if has_not_required and not has_required:
        return False
    return None


def _iter_year_months(window_start: date, window_end: date) -> list[tuple[int, int]]:
    months: list[tuple[int, int]] = []
    y, m = window_start.year, window_start.month
    while (y, m) <= (window_end.year, window_end.month):
        months.append((y, m))
        if m == 12:
            y += 1
            m = 1
        else:
            m += 1
    return months


def _shift_year_month(year: int, month: int, delta_months: int) -> tuple[int, int]:
    total_months = year * 12 + (month - 1) + delta_months
    shifted_year, zero_based_month = divmod(total_months, 12)
    return shifted_year, zero_based_month + 1


def compute_month_window(
    reference_date: date,
    past_months: int = 0,
    future_months: int = 2,
) -> tuple[date, date]:
    """
    基準日を含む「開始月の1日 〜 終了月の月末」の取得ウィンドウを返す。
    既定（past_months=0, future_months=2）は「当月1日 〜 2ヶ月先の月末（計3ヶ月）」。
    """
    start_year, start_month = _shift_year_month(reference_date.year, reference_date.month, -past_months)
    end_year, end_month = _shift_year_month(reference_date.year, reference_date.month, future_months)
    window_start = date(start_year, start_month, 1)
    last_day = calendar.monthrange(end_year, end_month)[1]
    window_end = date(end_year, end_month, last_day)
    return window_start, window_end
