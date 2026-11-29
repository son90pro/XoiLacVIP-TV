import json
import os
import re
from urllib.parse import urljoin
from bs4 import BeautifulSoup
import requests

FEED_URLS = [
    "https://xoilac365g.mobi/sport/football/filter/hot",
    "https://xoilac365g.mobi/sport/football/filter/now",
]
BASE_URL = "https://xoilac365g.mobi"
USER_AGENT = (
    "Mozilla/5.0 (Linux; Android 13; Mobile) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36"
)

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
    "Upgrade-Insecure-Requests": "1",
}

M3U8_PATTERN = re.compile(
    r"https?://[^\s\"'<>\\]+\.m3u8(?:\?[^\s\"'<>\\]*)?",
    re.IGNORECASE,
)

IFRAME_HINT_PATTERN = re.compile(
    r"https?://[^\s\"'<>\\]+(?:domainkqt|chanel|channel|player|embed|stream|live)[^\s\"'<>\\]*",
    re.IGNORECASE,
)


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


def extract_html_items(payload_text: str) -> list[str]:
    try:
        data = json.loads(payload_text)
        if isinstance(data, dict):
            htmls = data.get("data", {}).get("htmls", [])
            if isinstance(htmls, list):
                return [x for x in htmls if isinstance(x, str) and x.strip()]
    except Exception:
        pass
    return []


def get_matches(session: requests.Session) -> list[dict]:
    matches = []
    seen_keys = set()

    for feed_url in FEED_URLS:
        try:
            resp = session.get(feed_url, headers=API_HEADERS, timeout=20)
            print(f"[Debug] {feed_url} -> status={resp.status_code}, len={len(resp.text)}")
            if resp.status_code != 200:
                print(f"[Warn] Body preview: {resp.text[:200]!r}")
                continue

            html_items = extract_html_items(resp.text)
            for raw_html in html_items:
                soup = BeautifulSoup(raw_html, "html.parser")
                card = soup.select_one("div.main-grid-match") or soup
                if not card:
                    continue

                fid = clean_text(card.get("data-fid", "")) if hasattr(card, "get") else ""
                league = (
                    clean_text(card.get("data-league", ""))
                    if hasattr(card, "get")
                    else ""
                ) or "Bóng đá"

                home_el = card.select_one(".gmd-home_team p")
                away_el = card.select_one(".gmd-away_team p")
                home = clean_text(home_el.get_text()) if home_el else ""
                away = clean_text(away_el.get_text()) if away_el else ""

                logo_el = card.select_one(".gmd-comp_logo")
                logo = clean_text(logo_el.get("src", "")) if logo_el else ""

                candidate_links = []
                for a in card.select("a[href]"):
                    href = clean_text(a.get("href", ""))
                    if not href:
                        continue
                    if "/truc-tiep/" in href or "commentator" in (a.get("class") or []):
                        blv_el = a.select_one("span")
                        blv = clean_text(blv_el.get_text(" ")) if blv_el else ""
                        candidate_links.append((urljoin(BASE_URL, href), blv))

                if not candidate_links:
                    continue

                for watch_url, blv in candidate_links:
                    dedup_key = f"{fid}|{watch_url}"
                    if dedup_key in seen_keys:
                        continue
                    seen_keys.add(dedup_key)

                    base_title = f"{home} vs {away}".strip(" v") or "Trận trực tiếp"
                    title = f"{base_title} [{blv}]" if blv else base_title

                    matches.append(
                        {
                            "fid": fid,
                            "league": league,
                            "title": title,
                            "logo": logo,
                            "watch_url": watch_url,
                        }
                    )
        except Exception as exc:
            print(f"[Warn] Lỗi lấy danh sách từ {feed_url}: {exc}")

    return matches


def collect_m3u8_and_iframes(text: str, base_url: str) -> tuple[list[str], list[str]]:
    normalized = normalize_escaped_text(text)
    m3u8_list = [clean_text(u) for u in M3U8_PATTERN.findall(normalized)]

    soup = BeautifulSoup(normalized, "html.parser")
    iframe_urls = []

    for iframe in soup.select("iframe"):
        src = clean_text(iframe.get("src") or iframe.get("data-src") or "")
        if src and "facebook.com/plugins" not in src:
            iframe_urls.append(urljoin(base_url, src))

    for hinted in IFRAME_HINT_PATTERN.findall(normalized):
        cleaned = clean_text(hinted)
        if (
            cleaned
            and "facebook.com/plugins" not in cleaned
            and not cleaned.lower().endswith(".m3u8")
        ):
            iframe_urls.append(urljoin(base_url, cleaned))

    return list(dict.fromkeys(m3u8_list)), list(dict.fromkeys(iframe_urls))


def extract_m3u8_from_watch_page(session: requests.Session, watch_url: str) -> list[str]:
    headers_for_page = dict(PAGE_HEADERS)
    headers_for_page["Referer"] = f"{BASE_URL}/"

    resp = session.get(watch_url, headers=headers_for_page, timeout=20)
    resp.raise_for_status()

    found_m3u8, iframes = collect_m3u8_and_iframes(resp.text, watch_url)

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
            "Sec-Fetch-Dest": "iframe",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "cross-site",
        }

        try:
            sub_resp = session.get(iframe_url, headers=iframe_headers, timeout=20)
            if sub_resp.status_code == 403:
                print(f"[Info] 403 Forbidden tại iframe: {iframe_url}")
                continue
            sub_resp.raise_for_status()

            sub_m3u8, nested_iframes = collect_m3u8_and_iframes(
                sub_resp.text, iframe_url
            )
            found_m3u8.extend(sub_m3u8)

            for nxt in nested_iframes[:3]:
                if nxt not in visited:
                    queue.append(nxt)
        except Exception as exc:
            print(f"[Warn] Lỗi đọc iframe {iframe_url}: {exc}")

    return list(dict.fromkeys(u for u in found_m3u8 if u))


def build_playlist(matches: list[dict], session: requests.Session) -> tuple[str, int]:
    lines = ["#EXTM3U"]
    stream_count = 0

    for m in matches:
        try:
            urls = extract_m3u8_from_watch_page(session, m["watch_url"])
        except Exception as exc:
            print(f"[Warn] Không lấy được luồng cho '{m['title']}': {exc}")
            continue

        if not urls:
            continue

        for idx, stream_url in enumerate(urls, start=1):
            label = m["title"] if len(urls) == 1 else f"{m['title']} (Link {idx})"
            lines.append(
                f'#EXTINF:-1 tvg-id="{m["fid"]}" tvg-name="{label}" '
                f'tvg-logo="{m["logo"]}" group-title="{m["league"]}",{label}'
            )
            lines.append(f"#EXTVLCOPT:http-referrer={BASE_URL}/")
            lines.append(f"#EXTVLCOPT:http-user-agent={USER_AGENT}")
            lines.append(stream_url)
            stream_count += 1

    content = "\n".join(lines) + "\n"
    return content, stream_count


def main() -> None:
    session = requests.Session()
    try:
        matches = get_matches(session)
    except Exception as exc:
        print(f"[Error] Lỗi gọi danh sách trận: {exc}")
        raise SystemExit(1)

    print(f"Tổng số trận ứng viên: {len(matches)}")
    content, stream_count = build_playlist(matches, session)

    if stream_count == 0 and os.path.exists("playlist.m3u"):
        with open("playlist.m3u", "r", encoding="utf-8") as existing_file:
            existing_content = existing_file.read()
        if "#EXTINF" in existing_content:
            print(
                "Không tìm thấy luồng mới ở lần chạy này; giữ nguyên playlist.m3u hiện có."
            )
            return

    with open("playlist.m3u", "w", encoding="utf-8") as f:
        f.write(content)

    print(f"Hoàn tất: đã ghi {stream_count} luồng vào playlist.m3u")


if __name__ == "__main__":
    main()
    
