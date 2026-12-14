"""
네이버 블로그 리뷰 수집기 (데이터크롤링 팀 프로젝트 - 네이버블로그 담당)

흐름
  1) 네이버 검색 API(블로그)로 키워드별 글 목록(제목, 링크, 작성자, 날짜)을 가져온다
  2) 각 글의 모바일 페이지(m.blog.naver.com)에 접속해 본문을 가져온다
  3) source, category, keyword, title, text, author, date, url 칼럼으로 CSV에 저장한다

준비
  pip install requests beautifulsoup4 pandas
  네이버 클라우드 플랫폼 콘솔 → NAVER API HUB → Application 등록 → '블로그' 검색 API 선택
  → [인증 정보]에서 Client ID / Client Secret 확인 → 아래에 넣거나 환경변수로 설정
  (기존 developers.naver.com 키는 여기서 쓸 수 없음)
"""

import os
import re
import time
import random

import requests
import pandas as pd
from bs4 import BeautifulSoup

# ───────────────── 설정 ─────────────────
CLIENT_ID = os.getenv("NAVER_CLIENT_ID", "028qk6sr6v")
CLIENT_SECRET = os.getenv("NAVER_CLIENT_SECRET", "0ogRxbJUTmSwWklxWlTVgJkplWQaqqYBLDbsfif5")

# 카테고리별 검색 키워드 (팀원과 똑같이 맞추기!)
KEYWORDS = {
    "다이어트보조제": ["다이어트 보조제 후기", "다이어트약 효과 후기", "체지방 감소 보조제 내돈내산"],
    "탈모완화": ["탈모 샴푸 후기", "탈모 영양제 효과", "탈모 앰플 후기"],
    "여드름크림": ["여드름 크림 후기", "트러블 진정 크림 효과", "여드름 흉터 크림 후기"],
    "유산균": ["유산균 후기", "유산균 효과 변비", "프로바이오틱스 내돈내산"],
}

PER_KEYWORD = 100          # 키워드당 수집할 글 수 (API는 최대 1000개까지 조회 가능)
OUTPUT_CSV = "naver_blog_reviews.csv"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                         "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"}


# ───────────────── 1. 검색 API ─────────────────
def search_blog(query, start=1, display=100):
    # 2026년부터 검색 API가 NAVER API HUB(네이버 클라우드 플랫폼)로 옮겨짐
    url = "https://naverapihub.apigw.ntruss.com/search/v1/blog"
    headers = {"X-NCP-APIGW-API-KEY-ID": CLIENT_ID, "X-NCP-APIGW-API-KEY": CLIENT_SECRET}
    params = {"query": query, "display": display, "start": start, "sort": "sim"}
    res = requests.get(url, headers=headers, params=params, timeout=10)
    res.raise_for_status()
    return res.json().get("items", [])


def clean_html(s):
    """API 결과의 <b> 태그, &quot; 같은 문자 제거"""
    s = re.sub(r"<.*?>", "", s)
    return BeautifulSoup(s, "html.parser").get_text().strip()


# ───────────────── 2. 본문 가져오기 ─────────────────
def to_mobile_url(link):
    """blog.naver.com/아이디/글번호 → m.blog.naver.com/아이디/글번호
    (PC 페이지는 본문이 iframe 안에 있어서 모바일 페이지가 훨씬 쉽다)"""
    m = re.search(r"blog\.naver\.com/([^/?]+)/(\d+)", link)
    if m:
        return f"https://m.blog.naver.com/{m.group(1)}/{m.group(2)}"
    m = re.search(r"blogId=([^&]+).*?logNo=(\d+)", link)
    if m:
        return f"https://m.blog.naver.com/{m.group(1)}/{m.group(2)}"
    return None


def fetch_body(link):
    murl = to_mobile_url(link)
    if not murl:
        return ""
    try:
        res = requests.get(murl, headers=HEADERS, timeout=10)
        res.raise_for_status()
    except requests.RequestException as e:
        print(f"   본문 실패: {e}")
        return ""
    soup = BeautifulSoup(res.text, "html.parser")
    # 스마트에디터 버전마다 본문 위치가 달라서 순서대로 시도
    for selector in ["div.se-main-container", "div#viewTypeSelector", "div.post_ct", "div#postViewArea"]:
        box = soup.select_one(selector)
        if box:
            text = box.get_text(" ", strip=True)
            return re.sub(r"\s+", " ", text)
    return ""


# ───────────────── 3. 메인 ─────────────────
def main():
    rows, seen = [], set()

    for category, keywords in KEYWORDS.items():
        for kw in keywords:
            print(f"[{category}] '{kw}' 검색 중...")
            collected = 0
            for start in range(1, PER_KEYWORD + 1, 100):
                items = search_blog(kw, start=start, display=min(100, PER_KEYWORD - collected))
                if not items:
                    break
                for it in items:
                    link = it["link"]
                    if "blog.naver.com" not in link or link in seen:
                        continue          # 네이버 블로그만, 중복 제거
                    seen.add(link)

                    text = fetch_body(link)
                    d = it.get("postdate", "")
                    rows.append({
                        "source": "naver_blog",
                        "category": category,
                        "keyword": kw,
                        "title": clean_html(it["title"]),
                        "text": text,
                        "author": it.get("bloggername", ""),
                        "date": f"{d[:4]}-{d[4:6]}-{d[6:]}" if len(d) == 8 else d,
                        "url": link,
                    })
                    collected += 1
                    time.sleep(random.uniform(0.5, 1.2))   # 서버에 부담 주지 않게 천천히
            print(f"   → {collected}개 수집")

    df = pd.DataFrame(rows, columns=["source", "category", "keyword", "title",
                                     "text", "author", "date", "url"])
    df = df[df["text"].str.len() > 50]          # 본문을 못 가져온 글 제외
    df.to_csv(OUTPUT_CSV, index=False, encoding="utf-8-sig")   # 엑셀에서 한글 안 깨지게
    print(f"\n완료: {len(df)}개 → {OUTPUT_CSV}")


if __name__ == "__main__":
    main()