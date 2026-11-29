import json
import os
import re
from urllib.parse import urljoin
from bs4 import BeautifulSoup
import requests

BASE_URL = "https://xoilac365g.mobi"
FEED_URLS = [
    f"{BASE_URL}/sport/football/filter/hot",
    f"{BASE_URL}/sport/football/filter/now",
    f"{BASE_URL}/",
]

DEFAULT_REFERRER = "https://xlz.domainkqt.cc/"
USER_AGENT = (
    "Mozilla/5.0 (Linux; Android 6.0; Nexus 5 Build/MRA58N) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/144.0.0.0 Mobile Safari/537.36"
)
GROUP_TITLE = "Xôi Lạc Z TV"

# Đặt VERIFY_STREAMS = True nếu muốn thử probe nhanh link trước khi ghi
VERIFY_STREAMS = False

API_HEADERS = {
    "User-Agent": USER_AGENT,
    "Referer": f"{BASE_URL}/",
    "Origin": BASE_URL,
    "X-Requested-With": "XMLHttpRequest",
    "Accept": "application/json, text/javascript, */*; q=0.01",
    "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
}

PAGE_HEADERS = {
    "User-Agent": USER_AGENT,
    "Referer": f"{BASE_URL}/",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
}

BLOCKED_DOMAINS = (
    "sportflowlivez.com",
    "sportliveapiz.com",
    "facebook.com",
    "googletagmanager.com",
    "google-analytics.com",
    "chatboxn.com",
    "animation.api-score.com",
)

STREAM_URL_PATTERN = re.compile(
    r"https?://[^\s\"'<>\\]+?\.(?:flv|m3u8)(?:\?[^\s\"'<>\\]*)?",
    re.IGNORECASE,
)

IFRAME_HINT_PATTERN = re.compile(
    r"https?://[^\s\"'<>\\]*(?:domainkqt|chanel|channel|player|embed)[^\s\"'<>\\]*",
    re.IGNORECASE,
)

SPORT_EMOJI_MAP = {
    "football": "⚽",
    "basketball": "🏀",
    "tennis": "🥎",
    "volleyball": "🏐",
    "badminton": "🏸",
    "lol": "🎮",
    "dota2": "🎮",
    "csgo": "🎮",
    "esports": "🎮",
}


def clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def normalize_escaped_text(raw: str) -> str:
    if not raw:
        return ""
    return (
        raw.replace("\\/", "/")
        .replace("\\u002F", "/")
        .replace("\\u003A", ":")
        .replace("\\u003F", "?")
        .replace("\\u003D", "=")
        .replace("\\u0026", "&")
        .replace("&amp;", "&")
    )


def is_blocked_url(url: str) -> bool:
    low = url.lower()
    return any(dom in low for dom in BLOCKED_DOMAINS)


def detect_sport_emoji(text_or_logo: str) -> str:
    low = (text_or_logo or "").lower()
    for key, emoji in SPORT_EMOJI_MAP.items():
        if f"/{key}/" in low or key in low:
            return emoji
    return "⚽"


def extract_html_chunks(raw_text: str) -> list[str]:
    stripped = raw_text.strip()
    if stripped.startswith("{"):
        try:
            data = json.loads(stripped)
            if isinstance(data, dict):
                htmls = data.get("data", {}).get("htmls", [])
                if isinstance(htmls, list):
                    return [x for x in htmls if isinstance(x, str) and x.strip()]
        except Exception:
            pass
    return [raw_text] if raw_text else []


def parse_match_cards(raw_html: str, seen_keys: set[str]) -> list[dict]:
    soup = BeautifulSoup(raw_html, "html.parser")
    results = []

    cards = soup.select("div.main-grid-match")
    if not cards:
        cards = [soup]

    for card in cards:
        fid = clean_text(card.get("data-fid", "")) if hasattr(card, "get") else ""
        sport = (
            clean_text(card.get("data-sport", "")) if hasattr(card, "get") else ""
        )

        home_el = card.select_one(".gmd-home_team p, .h-team-name")
        away_el = card.select_one(".gmd-away_team p")
        if not away_el:
            away_names = card.select(".h-team-name")
            away_el = away_names[1] if len(away_names) > 1 else None

        home = clean_text(home_el.get_text()) if home_el else ""
        away = clean_text(away_el.get_text()) if away_el else ""

        logo_el = card.select_one(
            ".gmd-home_team img, .team-logo-group img, .gmd-comp_logo, img[src*='sportpulseapiz.com']"
        )
        logo = ""
        if logo_el:
            logo = clean_text(
                logo_el.get("data-src") or logo_el.get("src") or ""
            )

        time_el = card.select_one(".gmd-time, .h-time, .match-time")
        time_str = clean_text(time_el.get_text()) if time_el else ""

        is_live = False
        card_classes = " ".join(card.get("class") or []) if hasattr(card, "get") else ""
        if any(
            kw in (card_classes + " " + time_str).lower()
            for kw in ("live", "playing", "đang đá", "hiệp", "set", "🟢")
        ):
            is_live = True

        link_els = []
        for a in card.select("a[href]"):
            href = clean_text(a.get("href", ""))
            if "/truc-tiep/" in href or "commentator" in (a.get("class") or []):
                link_els.append(a)

        if not link_els and hasattr(card, "name") and card.name == "a":
            href = clean_text(card.get("href", ""))
            if "/truc-tiep/" in href:
                link_els.append(card)

        for a in link_els:
            watch_url = urljoin(BASE_URL, clean_text(a.get("href", "")))
            blv_el = a.select_one("span")
            blv = clean_text(blv_el.get_text(" ")) if blv_el else ""

            dedup_key = f"{fid}|{watch_url}|{blv}"
            if dedup_key in seen_keys:
                continue
            seen_keys.add(dedup_key)

            emoji = detect_sport_emoji(f"{sport} {logo}")
            match_pair = f"{home} vs {away}".strip(" v") or clean_text(
                a.get("title", "")
            ) or "Trận trực tiếp"

            prefix = "🟢 " if is_live else ""
            time_part = f"{time_str} " if time_str else ""
            blv_part = f" ({blv})" if blv else ""
            display_name = f"{prefix}{time_part}{emoji} {match_pair}{blv_part}".strip()

            results.append(
                {
                    "fid": fid,
                    "logo": logo,
                    "display_name": display_name,
                    "watch_url": watch_url,
                }
            )

    return results


def get_matches(session: requests.Session) -> list[dict]:
    matches = []
    seen_keys = set()

    for url in FEED_URLS:
        headers = API_HEADERS if "/filter/" in url else PAGE_HEADERS
        try:
            resp = session.get(url, headers=headers, timeout=20)
            print(f"[Debug] {url} -> status={resp.status_code}")
            if resp.status_code != 200:
                continue
            for chunk in extract_html_chunks(resp.text):
                matches.extend(parse_match_cards(chunk, seen_keys))
        except Exception as exc:
            print(f"[Warn] Lỗi lấy {url}: {exc}")

    return matches


def collect_streams_and_iframes(text: str, base_url: str) -> tuple[list[str], list[str]]:
    normalized = normalize_escaped_text(text)

    streams = [
        clean_text(u)
        for u in STREAM_URL_PATTERN.findall(normalized)
        if not is_blocked_url(u)
    ]

    soup = BeautifulSoup(normalized, "html.parser")
    iframes = []

    for iframe in soup.select("iframe"):
        src = clean_text(iframe.get("src") or iframe.get("data-src") or "")
        if src:
            full_src = urljoin(base_url, src)
            if not is_blocked_url(full_src):
                iframes.append(full_src)

    for hinted in IFRAME_HINT_PATTERN.findall(normalized):
        cleaned = clean_text(hinted)
        if cleaned and not re.search(r"\.(?:flv|m3u8)(?:\?|$)", cleaned, re.I):
            full_hint = urljoin(base_url, cleaned)
            if not is_blocked_url(full_hint):
                iframes.append(full_hint)

    return list(dict.fromkeys(streams)), list(dict.fromkeys(iframes))


def extract_streams_for_match(session: requests.Session, watch_url: str) -> list[str]:
    resp = session.get(watch_url, headers=PAGE_HEADERS, timeout=20)
    resp.raise_for_status()

    found_streams, iframes = collect_streams_and_iframes(resp.text, watch_url)

    visited = set()
    queue = list(iframes[:8])

    while queue and len(visited) < 8:
        iframe_url = queue.pop(0)
        if iframe_url in visited:
            continue
        visited.add(iframe_url)

        iframe_headers = {
            "User-Agent": USER_AGENT,
            "Referer": watch_url,
            "Origin": BASE_URL,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
        }

        try:
            sub_resp = session.get(iframe_url, headers=iframe_headers, timeout=20)
            if sub_resp.status_code == 403:
                print(f"[Info] 403 Forbidden tại iframe: {iframe_url}")
                continue
            sub_resp.raise_for_status()

            sub_streams, nested_iframes = collect_streams_and_iframes(
                sub_resp.text, iframe_url
            )
            found_streams.extend(sub_streams)

            for nxt in nested_iframes[:3]:
                if nxt not in visited:
                    queue.append(nxt)
        except Exception as exc:
            print(f"[Warn] Lỗi đọc iframe {iframe_url}: {exc}")

    return list(dict.fromkeys(u for u in found_streams if u))


def is_stream_reachable(session: requests.Session, stream_url: str) -> bool:
    if not VERIFY_STREAMS:
        return True
    headers = {
        "User-Agent": USER_AGENT,
        "Referer": DEFAULT_REFERRER,
        "Range": "bytes=0-1024",
    }
    try:
        r = session.get(stream_url, headers=headers, stream=True, timeout=10)
        ok = r.status_code in (200, 206)
        r.close()
        return ok
    except Exception:
        return False


def format_channel_label(base_name: str, stream_url: str, index: int, total: int) -> str:
    low = stream_url.lower()
    if total == 1:
        return base_name
    if "streamhaulcdn" in low or "channel-" in low:
        return f"{base_name} [HD {index}]"
    return f"{base_name} [Link {index}]"


def build_playlist(matches: list[dict], session: requests.Session) -> tuple[str, int]:
    lines = ["#EXTM3U", ""]
    entry_count = 0

    for m in matches:
        try:
            streams = extract_streams_for_match(session, m["watch_url"])
        except Exception as exc:
            print(f"[Warn] Không lấy được luồng cho '{m['display_name']}': {exc}")
            continue

        valid_streams = [u for u in streams if is_stream_reachable(session, u)]
        if not valid_streams:
            continue

        for idx, stream_url in enumerate(valid_streams, start=1):
            label = format_channel_label(
                m["display_name"], stream_url, idx, len(valid_streams)
            )
            logo_attr = f' tvg-logo="{m["logo"]}"' if m["logo"] else ""
            lines.append(
                f'#EXTINF:-1{logo_attr} group-title="{GROUP_TITLE}" , {label}'
            )
            lines.append(f"#EXTVLCOPT:http-user-agent={USER_AGENT}")
            lines.append(f"#EXTVLCOPT:http-referrer={DEFAULT_REFERRER}")
            lines.append(stream_url)
            lines.append("")
            entry_count += 1

    content = "\n".join(lines).strip() + "\n"
    return content, entry_count


def main() -> None:
    session = requests.Session()
    matches = get_matches(session)
    print(f"Tổng số trận ứng viên: {len(matches)}")

    content, entry_count = build_playlist(matches, session)

    if entry_count == 0 and os.path.exists("playlist.m3u"):
        with open("playlist.m3u", "r", encoding="utf-8") as f:
            old_content = f.read()
        if "#EXTINF" in old_content:
            print(
                "Không bóc được luồng mới ở lần chạy này; giữ nguyên playlist.m3u hiện có."
            )
            return

    with open("playlist.m3u", "w", encoding="utf-8") as f:
        f.write(content)

    print(f"Hoàn tất: đã ghi {entry_count} luồng vào playlist.m3u")


if __name__ == "__main__":
    main()
    
