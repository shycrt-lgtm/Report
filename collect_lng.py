#!/usr/bin/env python3
"""민간LNG산업협회 LNG통계 게시판(statistics)에서 2026-10-01 이후 새 글의 제목·링크를 reports.json에 등록한다.
요약 없이 제목과 링크만 게시하며, 첨부파일 자체는 내려받지 않는다.

2026-12 수정: 협회 사이트가 https://lngkorea.or.kr(www 없음)로 옮기고 Cloudflare를 거치게 되면서
옛 주소(http://www.lngkorea.or.kr) 요청이 실패함 → 새 주소를 먼저 쓰고, 실패하면 옛 주소·RSS 순으로 시도.
모두 실패하면 HTTP 상태와 응답 앞부분을 GitHub 주석(::error::)으로 남겨 알림 메일에서 원인이 보이게 함."""
import json, re, html, sys, datetime, urllib.request, urllib.error

START = "2026-10-01"
BASE = "https://lngkorea.or.kr"
LIST_URLS = [
    BASE + "/bbs/board.php?bo_table=statistics",
    "https://www.lngkorea.or.kr/bbs/board.php?bo_table=statistics",
    "http://www.lngkorea.or.kr/bbs/board.php?bo_table=statistics",
]
RSS_URL = BASE + "/bbs/rss.php?bo_table=statistics"
KST = datetime.timezone(datetime.timedelta(hours=9))
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/131.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.8",
    "Referer": BASE + "/",
}


def fetch(url):
    req = urllib.request.Request(url, headers=HEADERS)
    try:
        return urllib.request.urlopen(req, timeout=60).read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "ignore")
        hint = " (Cloudflare 차단 화면)" if re.search(r"cloudflare|Just a moment|cf-", body, re.I) else ""
        snippet = re.sub(r"\s+", " ", body)[:120]
        raise RuntimeError(f"HTTP {e.code}{hint}: {snippet}") from None


def parse(page):
    out = []
    for r in re.findall(r"<tr\b.*?</tr>", page, re.S | re.I):
        m = re.search(r'<a\b[^>]*?href="([^"]*wr_id=(\d+)[^"]*)"[^>]*>\s*(.*?)\s*</a>', r, re.S | re.I)
        n = re.search(r'td_num2?"?[^>]*>\s*(\d+)', r)
        d = re.search(r"(\d{4}-\d{2}-\d{2})", r)
        if not (m and d):
            continue
        inner = re.sub(r'<(span|i|img)\b[^>]*class="[^"]*(icon|new|sound_only|hot|file)[^"]*"[^>]*>(.*?</\1>)?', "", m.group(3), flags=re.S | re.I)
        out.append(dict(url=html.unescape(m.group(1)), wr_id=m.group(2),
                        title=re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", inner))).strip(),
                        no=n.group(1) if n else "", date=d.group(1)))
    return out


def parse_rss(xml):
    """그누보드 RSS(rss.php): <item><title>…<link>…wr_id=N…<pubDate> 또는 <dc:date>."""
    out = []
    for it in re.findall(r"<item\b.*?</item>", xml, re.S | re.I):
        t = re.search(r"<title>\s*(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?\s*</title>", it, re.S)
        l = re.search(r"<link>\s*(.*?wr_id=(\d+)[^<]*)</link>", it, re.S)
        d = re.search(r"(\d{4}-\d{2}-\d{2})", it)
        if not d:
            pd = re.search(r"<pubDate>(.*?)</pubDate>", it, re.S)
            if pd:
                try:
                    d = datetime.datetime.strptime(pd.group(1).strip()[:16], "%a, %d %b %Y").strftime("%Y-%m-%d")
                except ValueError:
                    d = None
        else:
            d = d.group(1)
        if t and l and d:
            out.append(dict(url=html.unescape(l.group(1).strip()), wr_id=l.group(2),
                            title=re.sub(r"\s+", " ", html.unescape(t.group(1))).strip(), no="", date=d))
    return out


def get_posts():
    errors = []
    for url in LIST_URLS:
        try:
            posts = parse(fetch(url))
            if posts:
                print("목록 읽음:", url)
                return posts
            errors.append(f"{url} → 목록 파싱 결과 없음(화면 구조 변경 가능)")
        except Exception as e:
            errors.append(f"{url} → {type(e).__name__}: {str(e)[:150]}")
    try:
        posts = parse_rss(fetch(RSS_URL))
        if posts:
            print("RSS로 읽음:", RSS_URL)
            return posts
        errors.append(f"{RSS_URL} → RSS 항목 없음")
    except Exception as e:
        errors.append(f"{RSS_URL} → {type(e).__name__}: {str(e)[:150]}")
    for msg in errors:
        print(msg)
        print(f"::error title=LNG통계 수집 실패::{msg}")
    sys.exit(1)


def attach_url(detail_url):
    try:
        page = fetch(detail_url)
    except Exception:
        return None
    m = re.search(r'href="([^"]*download\.php[^"]*)"', page)
    if not m:
        return None
    u = html.unescape(m.group(1))
    return u if u.startswith("http") else BASE + u


def main():
    posts = get_posts()
    data = json.load(open("reports.json", encoding="utf-8"))
    items = data["items"]
    have = {i["id"] for i in items}
    today = datetime.datetime.now(KST).strftime("%Y-%m-%d")
    added = 0
    for p in sorted(posts, key=lambda x: x["date"]):
        iid = "lng-stat-" + p["wr_id"]
        if p["date"] < START or iid in have:
            continue
        url = p["url"] if p["url"].startswith("http") else BASE + "/bbs/" + p["url"].lstrip("./")
        dl = attach_url(url)
        items.append({
            "id": iid, "source": "민간LNG산업협회", "category": "가스산업",
            "series": "LNG통계", "title": p["title"], "date": p["date"], "summary": [],
            "url": dl or url, "detail_url": url if dl else "",
            "link_label": "첨부파일 열기" if dl else "게시글 보기", "added": today})
        added += 1
    if added:
        items.sort(key=lambda i: (i.get("added", ""), i.get("date", "")), reverse=True)
        data["updated"] = today
        json.dump(data, open("reports.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        open("reports.json", "a").write("\n")
    print("added", added, "of", len(posts), "posts")


main()
