import re
from bs4 import BeautifulSoup
import requests

LIST_URL = "https://xoilac365g.mobi/sport/football/filter/now"
BASE_URL = "https://xoilac365g.mobi"
USER_AGENT = (
    "Mozilla/5.0 (Linux; Android 13; Mobile) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36"
)
HEADERS = {
    "User-Agent": USER_AGENT,
    "Referer": f"{BASE_URL}/",
    "X-Requested-With": "XMLHttpRequest",
    "Accept": "*/*",
}

M3U8_PATTERN = re.compile(r"https?://[^\s\"'<>\\]+\.m3u8(?:\?[^\s\"'<>\\]*)?", re.IGNORECASE)


def get_matches():
    resp = requests.get(LIST_URL, headers=HEADERS, timeout=20)
    resp.raise_for_status()
    html_items = resp.json().get("data", {}).get("htmls", [])

    matches = []
    for raw_html in html_items:
        soup = BeautifulSoup(raw_html, "html.parser")
        card = soup.select_one("div.main-grid-match")
        if not card:
            continue

        fid = card.get("data-fid", "")
        league = (card.get("data-league") or "Bóng đá").strip()
        home = (card.select_one(".gmd-home_team p").get_text(strip=True)
                if card.select_one(".gmd-home_team p") else "Home")
        away = (card.select_one(".gmd-away_team p").get_text(strip=True)
                if card.select_one(".gmd-away_team p") else "Away")
        logo = (card.select_one(".gmd-comp_logo").get("src", "")
                if card.select_one(".gmd-comp_logo") else "")

        link_el = card.select_one("a.commentator[href]")
        if not link_el:
            continue

        href = link_el.get("href", "").strip()
        watch_url = href if href.startswith("http") else f"{BASE_URL}{href}"
        blv_el = link_el.select_one("span")
        blv = re.sub(r"\s+", " ", blv_el.get_text(" ", strip=True)) if blv_el else ""
        title = f"{home} vs {away}" + (f" [{blv}]" if blv else "")

        matches.append({
            "fid": fid,
            "league": league,
            "title": title,
            "logo": logo,
            "watch_url": watch_url,
        })
    return matches


def extract_m3u8_from_watch_page(session: requests.Session, watch_url: str) -> list[str]:
    resp = session.get(
        watch_url,
        headers={
            "User-Agent": USER_AGENT,
            "Referer": f"{BASE_URL}/",
        },
        timeout=20,
    )
    resp.raise_for_status()
    # Unescape \/ nếu URL nằm trong JSON/script nhúng
    text = resp.text.replace("\\/", "/")
    found = M3U8_PATTERN.findall(text)
    # Loại trùng giữ nguyên thứ tự
    return list(dict.fromkeys(found))


def main():
    matches = get_matches()
    print(f"Tìm thấy {len(matches)} trận có link phát.")

    session = requests.Session()
    lines = ["#EXTM3U"]
    stream_count = 0

    for m in matches:
        try:
            urls = extract_m3u8_from_watch_page(session, m["watch_url"])
        except Exception as exc:
            print(f"[Lỗi] {m['title']}: {exc}")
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

    with open("playlist.m3u", "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + ("\n" if stream_count else ""))

    print(f"Hoàn tất: xuất {stream_count} luồng .m3u8 ra playlist.m3u")


if __name__ == "__main__":
    main()

