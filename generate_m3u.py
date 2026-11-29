import json
import os
import re
from typing import Dict, List, Set, Tuple
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup
import requests

BASE_URL = "https://xoilac365g.mobi"
FEED_URLS = [
    BASE_URL + "/sport/football/filter/hot",
    BASE_URL + "/sport/football/filter/now",
]

DEFAULT_REFERRER = "https://xlz.domainkqt.cc/"
USER_AGENT = (
    "Mozilla/5.0 (Linux; Android 6.0; Nexus 5 Build/MRA58N) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/144.0.0.0 Mobile Safari/537.36"
)
GROUP_TITLE = "Xôi Lạc Z TV"

MAX_MATCHES = 30
MAX_IFRAMES_PER_MATCH = 2
REQUEST_TIMEOUT = 7

API_HEADERS = {
    "User-Agent": USER_AGENT,
    "Referer": BASE_URL + "/",
    "Origin": BASE_URL,
    "X-Requested-With": "XMLHttpRequest",
    "Accept": "application/json, text/javascript, */*; q=0.01",
    "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
}

PAGE_HEADERS = {
    "User-Agent": USER_AGENT,
    "Referer": BASE_URL + "/",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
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
    "wp-json/oembed",
)

STREAM_URL_PATTERN = re.compile(
    r"https?://[^\s\"'<>\\)]+?\.(?:flv|m3u8)(?:\?[^\s\"'<>\\)]*)?",
    re.IGNORECASE,
)

PLAYER_IFRAME_PATTERN = re.compile(
    r"https?://[^\s\"'<>\\)]*(?:domainkqt|chanel|channel)[^\s\"'<>\\)]*",
    re.IGNORECASE,
)


def clean_url(url):
    u = (url or "").strip()
    return u.rstrip("\\\"',;)]")


def clean_text(text):
    return re.sub(r"\s+", " ", text or "").strip()


def normalize_text(raw):
    if not raw:
        return ""
    return raw.replace("\\/", "/").replace('\\"', '"').replace("&amp;", "&")


def is_blocked_url(url):
    low = url.lower()
    for dom in BLOCKED_DOMAINS:
        if dom in low:
            return True
    return False


def get_origin(url):
    parsed = urlparse(url)
    if parsed.scheme and parsed.netloc:
        return "{}://{}".format(parsed.scheme, parsed.netloc)
    return BASE_URL


def dedup_preserve_order(items):
    seen = set()
    result = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            result.append(item)
    return result


def extract_html_chunks(raw_text):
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
    return []


def get_matches(session):
    # type: (requests.Session) -> List[Dict[str, str]]
    matches = []
    seen = set()

    for feed_url in FEED_URLS:
        try:
            resp = session.get(feed_url, headers=API_HEADERS, timeout=REQUEST_TIMEOUT)
            print("[Debug] {} -> status={}".format(feed_url, resp.status_code))
            if resp.status_code != 200:
                continue

            for raw_html in extract_html_chunks(resp.text):
                soup = BeautifulSoup(raw_html, "html.parser")
                card = soup.select_one("div.main-grid-match")
                if not card:
                    continue

                fid = clean_text(card.get("data-fid", ""))
                home_el = card.select_one(".gmd-home_team p")
                away_el = card.select_one(".gmd-away_team p")
                home = clean_text(home_el.get_text()) if home_el else ""
                away = clean_text(away_el.get_text()) if away_el else ""

                logo_el = card.select_one(
                    ".gmd-comp_logo, img[src*='sportpulseapiz.com']"
                )
                logo = clean_url(logo_el.get("src", "")) if logo_el else ""

                time_el = card.select_one(".gmd-time")
                time_str = clean_text(time_el.get_text()) if time_el else ""

                for a in card.select("a.commentator[href], a[href*='/truc-tiep/']"):
                    watch_url = clean_url(urljoin(BASE_URL, a.get("href", "")))
                    if not watch_url or watch_url in seen:
                        continue
                    seen.add(watch_url)

                    blv_el = a.select_one("span")
                    blv = clean_text(blv_el.get_text(" ")) if blv_el else ""
                    pair = "{} vs {}".format(home, away).strip(" v") or "Trận trực tiếp"
                    time_part = "{} ".format(time_str) if time_str else ""
                    blv_part = " ({})".format(blv) if blv else ""
                    display_name = "{}⚽ {}{}".format(time_part, pair, blv_part).strip()

                    matches.append(
                        {
                            "fid": fid,
                            "logo": logo,
                            "display_name": display_name,
                            "watch_url": watch_url,
                        }
                    )
                    if len(matches) >= MAX_MATCHES:
                        return matches
        except Exception as exc:
            print("[Warn] Lỗi lấy {}: {}".format(feed_url, exc))

    return matches


def collect_streams_and_iframes(text, base_url):
    # type: (str, str) -> Tuple[List[str], List[str]]
    norm = normalize_text(text)

    streams = []
    for m in STREAM_URL_PATTERN.findall(norm):
        u = clean_url(m)
        if u and not is_blocked_url(u):
            streams.append(u)

    soup = BeautifulSoup(norm, "html.parser")
    iframes = []
    for iframe in soup.select("iframe"):
        raw_src = iframe.get("src") or iframe.get("data-src") or ""
        u = clean_url(urljoin(base_url, raw_src))
        if u and not is_blocked_url(u):
            iframes.append(u)

    for m in PLAYER_IFRAME_PATTERN.findall(norm):
        u = clean_url(urljoin(base_url, m))
        if (
            u
            and not is_blocked_url(u)
            and not re.search(r"\.(?:flv|m3u8)(?:\?|$)", u, re.I)
        ):
            iframes.append(u)

    return dedup_preserve_order(streams), dedup_preserve_order(iframes)


def extract_streams_for_match(session, watch_url, blocked_hosts):
    # type: (requests.Session, str, Set[str]) -> List[str]
    resp = session.get(watch_url, headers=PAGE_HEADERS, timeout=REQUEST_TIMEOUT)
    resp.raise_for_status()

    found_streams, iframes = collect_streams_and_iframes(resp.text, watch_url)

    for iframe_url in iframes[:MAX_IFRAMES_PER_MATCH]:
        host = (urlparse(iframe_url).netloc or "").lower()
        if host in blocked_hosts:
            continue

        iframe_headers = {
            "User-Agent": USER_AGENT,
            "Referer": watch_url,
            "Origin": get_origin(iframe_url),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
            "Sec-Fetch-Dest": "iframe",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "cross-site",
        }
        try:
            sub_resp = session.get(
                iframe_url, headers=iframe_headers, timeout=REQUEST_TIMEOUT
            )
            if sub_resp.status_code == 403:
                blocked_hosts.add(host)
                print("[Info] 403 tại {} -> tạm bỏ qua host này.".format(host))
                continue
            if sub_resp.status_code != 200:
                continue
            sub_streams, _ = collect_streams_and_iframes(sub_resp.text, iframe_url)
            found_streams.extend(sub_streams)
        except Exception as exc:
            print("[Warn] Lỗi iframe {}: {}".format(iframe_url, exc))

    return dedup_preserve_order(found_streams)


def build_playlist(matches, session):
    # type: (List[Dict[str, str]], requests.Session) -> Tuple[str, int]
    lines = ["#EXTM3U", ""]
    entry_count = 0
    blocked_hosts = set()  # type: Set[str]

    for m in matches:
        try:
            streams = extract_streams_for_match(
                session, m["watch_url"], blocked_hosts
            )
        except Exception as exc:
            print("[Warn] Lỗi trận '{}': {}".format(m["display_name"], exc))
            continue

        for idx, stream_url in enumerate(streams, start=1):
            label = (
                m["display_name"]
                if len(streams) == 1
                else "{} [Link {}]".format(m["display_name"], idx)
            )
            logo_attr = ' tvg-logo="{}"'.format(m["logo"]) if m["logo"] else ""
            lines.append(
                '#EXTINF:-1{} group-title="{}" , {}'.format(
                    logo_attr, GROUP_TITLE, label
                )
            )
            lines.append("#EXTVLCOPT:http-user-agent={}".format(USER_AGENT))
            lines.append("#EXTVLCOPT:http-referrer={}".format(DEFAULT_REFERRER))
            lines.append(stream_url)
            lines.append("")
            entry_count += 1

    return "\n".join(lines).strip() + "\n", entry_count


def main():
    session = requests.Session()
    matches = get_matches(session)
    print("Tổng số trận ứng viên: {}".format(len(matches)))

    content, entry_count = build_playlist(matches, session)

    if entry_count == 0 and os.path.exists("playlist.m3u"):
        with open("playlist.m3u", "r", encoding="utf-8") as f:
            old_content = f.read()
        if "#EXTINF" in old_content:
            print("Không bóc được luồng mới; giữ nguyên playlist.m3u hiện có.")
            return

    with open("playlist.m3u", "w", encoding="utf-8") as f:
        f.write(content)

    print("Hoàn tất: đã ghi {} luồng vào playlist.m3u".format(entry_count))


if __name__ == "__main__":
    main()
    _name} [Link {index}]"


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
    
