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
    "X-Requested-With": "XMLHttpRequest",
    "Accept": "*/*",
}
PAGE_HEADERS = {
    "User-Agent": USER_AGENT,
    "Referer": f"{BASE_URL}/",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

M3U8_PATTERN = re.compile(
    r"https?://[^\s\"'<>\\]+\.m3u8(?:\?[^\s\"'<>\\]*)?",
    re.IGNORECASE,
)
PLAYER_URL_PATTERN = re.compile(
    r"https?://[^\s\"'<>\\]+(?:domainkqt|chanel|channel|player|embed|stream)[^\s\"'<>\\]*",
    re.IGNORECASE,
)


def clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def get_matches(session: requests.Session) -> list[dict]:
    matches = []
    seen_urls = set()

    for feed_url in FEED_URLS:
        try:
            resp = session.get(feed_url, headers=API_HEADERS, timeout=20)
            print(f"[Debug] {feed_url} -> status={resp.status_code}")
            resp.raise_for_status()
            payload = resp.json()
        except Exception as exc:
            print(f"[Warn] Không gọi được {feed_url}: {exc}")
            continue

        html_items = payload.get("data", {}).get("htmls", [])
        for raw_html in html_items:
            soup = BeautifulSoup(raw_html, "html.parser")
            card = soup.select_one("div.main-grid-match")
            if not card:
                continue

            fid = clean_text(card.get("data-fid", ""))
            league = clean_text(card.get("data-league", "")) or "Bóng đá"

            home_el = card.select_one(".gmd-home_team p")
            away_el = card.select_one(".gmd-away_team p")
            home = clean_text(home_el.get_text()) if home_el else "Home"
            away = clean_text(away_el.get_text()) if away_el else "Away"

            logo_el = card.select_one(".gmd-comp_logo")
            logo = clean_text(logo_el.get("src", "")) if logo_el else ""

            link_el = card.select_one("a.commentator[href]") or card.select_one(
                "a[href*='/truc-tiep/']"
            )
            if not link_el:
                continue

            href = clean_text(link_el.get("href", ""))
            if not href:
                continue

            watch_url = urljoin(BASE_URL, href)
            if watch_url in seen_urls:
                continue
            seen_urls.add(watch_url)

            blv_el = link_el.select_one("span")
            blv = clean_text(blv_el.get_text(" ")) if blv_el else ""
            title = f"{home} vs {away}" + (f" [{blv}]" if blv else "")

            matches.append(
                {
                    "fid": fid,
                    "league": league,
                    "title": title,
                    "logo": logo,
                    "watch_url": watch_url,
                }
            )

    return matches


def extract_m3u8_from_watch_page(session: requests.Session, watch_url: str) -> list[str]:
    resp = session.get(watch_url, headers=PAGE_HEADERS, timeout=20)
    resp.raise_for_status()
    html_text = resp.text.replace("\\/", "/")

    found = [clean_text(u) for u in M3U8_PATTERN.findall(html_text)]

    soup = BeautifulSoup(html_text, "html.parser")
    candidate_iframes = []
    for iframe in soup.select("iframe"):
        src = clean_text(iframe.get("src") or iframe.get("data-src") or "")
        if src and "facebook.com/plugins" not in src:
            candidate_iframes.append(urljoin(watch_url, src))

    for extra_url in PLAYER_URL_PATTERN.findall(html_text):
        cleaned = clean_text(extra_url)
        if cleaned and "facebook.com/plugins" not in cleaned:
            candidate_iframes.append(cleaned)

    for iframe_url in list(dict.fromkeys(candidate_iframes))[:5]:
        try:
            iframe_headers = {
                "User-Agent": USER_AGENT,
                "Referer": watch_url,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            }
            sub_resp = session.get(iframe_url, headers=iframe_headers, timeout=20)
            sub_resp.raise_for_status()
            sub_text = sub_resp.text.replace("\\/", "/")
            found.extend(clean_text(u) for u in M3U8_PATTERN.findall(sub_text))
        except Exception as exc:
            print(f"[Warn] Lỗi đọc iframe {iframe_url}: {exc}")

    return list(dict.fromkeys(u for u in found if u))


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

    content = "\n".join(lines) + "\n" if stream_count > 0 else "#EXTM3U\n"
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

    with open("playlist.m3u", "w", encoding="utf-8") as f:
        f.write(content)

    print(f"Hoàn tất: đã ghi {stream_count} luồng vào playlist.m3u")


if __name__ == "__main__":
    main()
    
