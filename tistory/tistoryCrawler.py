# -*- coding: utf-8 -*-
"""
tistoryCrawler.py
티스토리 블로그 후기 동적 크롤러

목적: 건강기능식품·화장품 후기 중
      과장 표현("15kg 빠졌어요")과 의약품 오인 표현("탈모 나았어요")을 찾기 위한 데이터 수집

실행: 터미널에서   python tistoryCrawler.py

수업 6장 CoffeeBeanCrawler.py 구조
  webdriver.Chrome() -> get -> time.sleep -> page_source -> BeautifulSoup select
  -> 리스트 -> DataFrame -> to_csv

  [CODE 0] main()             : 전체 실행 + CSV 저장
  [CODE 1] collect_post_urls(): 검색 결과 페이지 번호를 '클릭'하며 글 주소 모으기 (동적)
  [CODE 2] crawl_post()       : 글 하나에 들어가 제목/본문/작성자/날짜 수집
  [CODE 3] is_review()        : 실제 사용후기인지 판별 (순위·정보·비교 글 제외)
"""

# ─────────────────────────────────────────────────────────────
# 테스트 모드: True  -> 첫 번째 검색어로 후기 5개만 수집 -> tistory_test.csv
#              False -> 전체 검색어, 검색어당 후기 최대 50개 -> tistory_카테고리.csv
# ─────────────────────────────────────────────────────────────
TEST = False

from bs4 import BeautifulSoup
import pandas as pd
import urllib.parse
import random
import time
import sys
import os
import re

from selenium import webdriver
from selenium.webdriver.common.by import By

# 윈도우 터미널(cp949)은 이모지를 print 하면 오류가 나므로 출력 인코딩을 utf-8로 변경
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# 카테고리: 검색어
KEYWORDS = {
    "diet": "다이어트 보조제 후기",
    "hairloss": "탈모샴푸 후기",
    "acne": "여드름 화장품 후기",
    "probiotics": "유산균 후기",
}

MAX_POSTS = 5 if TEST else 50       # 검색어당 수집할 '사용후기' 최대 개수
MAX_CANDIDATES = MAX_POSTS * 3      # 후기 아닌 글이 걸러지므로 글 주소는 넉넉히 모음
MAX_PAGES = 10                      # 검색 결과 최대 페이지 (1페이지 = 글 30개)

# 검색 결과 주소 (주소창에서 확인한 형식)
# https://www.tistory.com/search?keyword=탈모샴푸+후기&type=post&sort=ACCURACY&page=1
SEARCH_URL = "https://www.tistory.com/search?keyword=%s&type=post&sort=ACCURACY&page=1"

# 저장 폴더: 프로젝트폴더/data
SAVE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")
COLUMNS = ["source", "category", "keyword", "title", "text", "author", "date", "url"]


def wait():
    """요청 사이 1~2초 대기 (서버 부담 줄이기 + 차단 방지)"""
    time.sleep(random.uniform(1, 2))


# ─────────────────────────────────────────────────────────────
# [CODE 1] 검색 결과에서 글 주소 모으기  ← 동적 크롤링 핵심
# ─────────────────────────────────────────────────────────────
def collect_post_urls(wd, keyword, max_urls):
    """
    티스토리 검색 결과는 아래쪽 1 2 3 4 5 ... 페이지 번호로 넘어간다.
    그런데 페이지 번호 <a class="link_paging">2</a> 에는 href(주소)가 없다.
    -> 주소로 바로 이동할 수 없고, 자바스크립트가 클릭 이벤트를 받아
       검색 결과 목록만 새로 그려 주는 '동적 웹페이지' 구조다.
    -> 그래서 Selenium으로 페이지 번호 버튼을 직접 클릭해서 다음 페이지를 불러온다.
    """
    url = SEARCH_URL % urllib.parse.quote_plus(keyword)
    wd.get(url)              # 1) 검색 결과 1페이지 열기
    time.sleep(3)            # 2) 자바스크립트가 검색 결과를 그릴 때까지 대기

    post_list = []           # [글 주소, 검색결과에 보이는 날짜] 리스트
    seen = set()             # 중복 주소 확인용

    for page in range(1, MAX_PAGES + 1):
        # 3) 지금 화면(자바스크립트 실행 후)의 HTML을 가져와 BeautifulSoup으로 파싱
        html = wd.page_source
        soupTS = BeautifulSoup(html, "html.parser")

        # 4) 검색 결과 글 하나 = <div class="item_group"> 안의 <a class="link_cont" href="글주소">
        items = soupTS.select("div.item_group")
        new_count = 0
        for item in items:
            a = item.select_one("a.link_cont")
            if a is None or not a.get("href"):
                continue
            href = a["href"]
            if href in seen:
                continue
            seen.add(href)
            # 검색 결과에 보이는 날짜(2026.11.01) -> 글 페이지에 날짜가 없을 때 대신 사용
            date_txt = ""
            for span in item.select("div.wrap_info span.txt_g"):
                if re.fullmatch(r"\d{4}\.\d{2}\.\d{2}", span.get_text(strip=True)):
                    date_txt = span.get_text(strip=True).replace(".", "-")
            post_list.append([href, date_txt])
            new_count += 1
            if len(post_list) >= max_urls:
                break

        print("   [%s] %d페이지: 글 주소 %d개 추가 (누적 %d개)" % (keyword, page, new_count, len(post_list)))

        if len(post_list) >= max_urls or new_count == 0:
            break

        # 5) ★ 다음 페이지로 이동: 페이지 번호 버튼 클릭 ★
        #    페이지 영역 <div class="paging_tistory"> 안에서 글자가 '다음 번호'인 <a>를 찾는다.
        #    예) 지금 1페이지 -> 글자가 '2'인 <a class="link_paging"> 클릭
        #    (현재 페이지 번호는 <a>가 아니라 <em>으로 표시되어 클릭 대상이 아님)
        next_no = page + 1
        first_before = items[0].select_one("a.link_cont")["href"] if items else ""
        buttons = wd.find_elements(
            By.XPATH,
            "//div[contains(@class,'paging_tistory')]//a[contains(@class,'link_paging') and normalize-space()='%d']" % next_no,
        )
        if buttons:
            btn = buttons[0]
        else:
            # 번호 버튼이 없으면(10페이지 다음 등) '다음페이지 보기' 버튼 클릭
            nexts = wd.find_elements(By.CSS_SELECTOR, "div.paging_tistory button.btn_next")
            if not nexts or nexts[0].get_attribute("disabled") is not None:
                print("   마지막 페이지입니다.")
                break
            btn = nexts[0]

        # 버튼이 화면 밖에 있으면 일반 click()이 실패할 수 있으므로
        # 자바스크립트로 스크롤 이동 후 클릭 (수업의 execute_script 활용)
        wd.execute_script("arguments[0].scrollIntoView({block: 'center'});", btn)
        wd.execute_script("arguments[0].click();", btn)

        # 6) 클릭 후 새 목록이 그려질 때까지 대기
        #    -> 첫 번째 글 주소가 바뀌면 다음 페이지가 로딩된 것 (최대 약 5초 확인)
        for _ in range(10):
            time.sleep(0.5)
            firsts = wd.find_elements(By.CSS_SELECTOR, "div.item_group a.link_cont")
            if firsts and firsts[0].get_attribute("href") != first_before:
                break
        wait()

    return post_list[:max_urls]


# ─────────────────────────────────────────────────────────────
# [CODE 2] 글 하나에 들어가서 본문 수집
# ─────────────────────────────────────────────────────────────
def get_meta(soup, key):
    tag = soup.find("meta", attrs={"property": key}) or soup.find("meta", attrs={"name": key})
    return tag.get("content", "").strip() if tag else ""


def crawl_post(wd, url, list_date):
    wd.get(url)
    wait()                                   # 요청 사이 1~2초 대기
    soupPost = BeautifulSoup(wd.page_source, "html.parser")

    # 제목: <meta property="og:title">  (없으면 <title>)
    title = get_meta(soupPost, "og:title")
    if not title and soupPost.title:
        title = soupPost.title.get_text(strip=True)

    # 본문: 티스토리 에디터 본문 영역 (블로그 스킨마다 달라서 여러 개 시도)
    body = None
    for sel in ["div.tt_article_useless_p_margin", "div.contents_style",
                "div.entry-content", "div.article-view", "div.area_view", "article"]:
        body = soupPost.select_one(sel)
        if body:
            break
    if body is None:
        raise ValueError("본문 영역을 찾지 못함")
    for t in body(["script", "style", "noscript"]):
        t.decompose()
    text = body.get_text("\n", strip=True)
    text = re.sub(r"[​﻿\xa0]", " ", text)          # 눈에 안 보이는 공백 문자 제거
    lines = []
    for line in text.split("\n"):
        line = line.strip()
        if not line:
            continue
        if lines and re.fullmatch(r"[,.!?~)\]」』'\"]+", line):   # 쉼표·마침표만 있는 줄은 앞줄에 붙임
            lines[-1] += line
        else:
            lines.append(line)
    text = "\n".join(lines)
    if len(text) < 20:
        raise ValueError("본문이 너무 짧음")

    # 작성자: <meta name="by">  또는 <meta property="og.article.author">
    author = get_meta(soupPost, "by") or get_meta(soupPost, "og.article.author")

    # 작성일: <meta property="article:published_time" content="2026-11-01T20:14:12+09:00">
    date = get_meta(soupPost, "article:published_time")[:10] or list_date

    return [title, text, author, date]


# ─────────────────────────────────────────────────────────────
# [CODE 3] 실제 사용후기인지 판별
#   검색 결과에는 '○○ 순위', '고르는 기준 5가지', '성분·차이 정리' 같은
#   정보성 글도 섞여 있으므로 걸러낸다.
#   - 경험 점수: 본인이 직접 써 본 표현이 몇 종류 나오는가
#   - 정보 점수: 순위·비교·정리 같은 정보글 표현이 몇 종류 나오는가
#   -> 경험 점수 3 이상 & 경험 점수 > 정보 점수 이면 '사용후기'
#   (블로그 글 60개로 직접 확인해 보니 약 95% 맞음.)
# ─────────────────────────────────────────────────────────────
# 제목에 있으면 정보글일 가능성이 큰 표현
TITLE_INFO = [r"순위", r"TOP\s*\d*", r"\d+\s*가지", r"총정리", r"정리", r"비교", r"\bvs\b",
              r"고르는|고르기|선택법|선택\s*기준|기준", r"체크\s*포인트",
              r"(없애는|하는|먹는)\s*(법|방법)", r"관리법", r"차이", r"분석", r"믿어도", r"란\?|이란"]
# 제목에 있으면 후기일 가능성이 큰 표현
TITLE_REVIEW = [r"내돈내산", r"사용\s*후기|사용기|복용기|섭취\s*후기", r"(먹어|써|발라|사용해)\s*(본|봤)",
                r"솔직", r"\d+\s*(일|주|달|개월)"]
# 본문 속 '직접 경험' 표현
BODY_EXPERIENCE = [
    r"(먹어|써|발라|사용해|복용해|섭취해|마셔)\s*(봤|보았|본|보고|보면서)",
    r"(써|먹어|발라|사용해|해|마셔)\s*보니",
    r"(먹고|쓰고|바르고|사용하고|복용하고|섭취하고|챙겨\s*먹고)\s*(있|나서|난\s*뒤|난\s*후)",
    r"(사용|복용|섭취)하면서|(먹|바르|쓰)면서",
    r"내돈내산", r"직접\s*(구매|구입|사서|사용|써|먹|섭취|복용|발라)",
    r"(구매|구입|주문)\s*(했|해서|해\s*봤|하게\s*됐)",
    r"(\d+|한|두|세|일)\s*(일|주일?|달|개월)\s*(째|동안|간|정도\s*(먹|사용|써))",
    r"저는|제가|저도|저희|우리\s*(아이|아들|딸|남편|아기)|남편|딸이|아들이",
    r"더라(고요|구요|구여|고여|\.|ㅎ|ㅠ)",
    r"느껴졌|느꼈|느낌이\s*(들|났|좋)", r"마음에\s*들|만족스러|만족했",
    r"재구매", r"(효과를?|변화를?)\s*(봤|느꼈|느끼)",
]
# 본문 속 '정보글' 표현
BODY_INFO = [
    r"정리해\s*(드|봤|보)|정리했|정리합니다|정리하겠",
    r"알아보(겠|도록|았습니다)|알아볼게|살펴보(겠|도록)|살펴볼게|후기를?\s*살펴볼까요",
    r"체크\s*포인트", r"(선택|구매)\s*(기준|전\s*확인)", r"고르는\s*(법|방법|기준)",
    r"추천\s*(제품|리스트|TOP)", r"\d+\s*위[.:\s]", r"목차", r"\*\*\s*님",
]
# 본문에 있으면 무조건 제외 ("직접 먹어본 체험담이 아닙니다" 같은 문장)
NOT_REVIEW = r"체험담이\s*아니|직접\s*(먹어|사용해|써)\s*본\s*(것처럼|게\s*아니|것이\s*아니)|평가하기보다는|후기\s*목록과\s*제품\s*정보를\s*검토"


def count_hits(patterns, s):
    return sum(1 for p in patterns if re.search(p, s, re.I))


def is_review(title, text):
    """(후기여부 True/False, 경험점수, 정보점수)"""
    if re.search(NOT_REVIEW, text):
        return False, 0, 99
    t_info = count_hits(TITLE_INFO, title)
    t_rev = count_hits(TITLE_REVIEW, title)
    exp = count_hits(BODY_EXPERIENCE, text) + t_rev
    info = count_hits(BODY_INFO, text) + (2 if t_info and not t_rev else t_info)
    return (exp >= 3 and exp > info), exp, info


# ─────────────────────────────────────────────────────────────
# [CODE 0]
# ─────────────────────────────────────────────────────────────
def save_csv(rows, columns, fname):
    path = os.path.join(SAVE_DIR, fname)
    pd.DataFrame(rows, columns=columns).to_csv(path, encoding="utf-8-sig", mode="w", index=False)
    return path


def main():
    os.makedirs(SAVE_DIR, exist_ok=True)
    keywords = dict(list(KEYWORDS.items())[:1]) if TEST else KEYWORDS
    print("Tistory crawling >>>>>>>>>>>>>>>>>>>>>>>>>>  (TEST =", TEST, ")")

    wd = webdriver.Chrome()
    summary = {}
    all_result = []

    try:
        for category, keyword in keywords.items():
            print("\n■ 검색어: %s  (카테고리: %s)" % (keyword, category))
            result = []       # 사용후기
            excluded = 0      # 걸러낸 글 개수

            post_list = collect_post_urls(wd, keyword, MAX_CANDIDATES)     # [CODE 1]
            print("   → 글 주소 %d개 수집 완료, 본문 수집 시작 (목표: 후기 %d개)" % (len(post_list), MAX_POSTS))

            for i, (url, list_date) in enumerate(post_list, start=1):
                if len(result) >= MAX_POSTS:
                    break
                try:
                    title, text, author, date = crawl_post(wd, url, list_date)    # [CODE 2]
                except Exception as e:
                    # 글 하나에서 에러가 나면 건너뛰고 계속 진행
                    print("   (%d/%d) 건너뜀(에러): %s - %s" % (i, len(post_list), type(e).__name__, str(e)[:60]))
                    continue

                ok, exp, info = is_review(title, text)                          # [CODE 3]
                row = ["tistory", category, keyword, title, text, author, date, url]
                if ok:
                    result.append(row)
                    print("   (%d/%d) 후기 %d개째: %s" % (i, len(post_list), len(result), title[:40]))
                else:
                    excluded += 1
                    print("   (%d/%d) 제외(후기 아님, 경험%d/정보%d): %s" % (i, len(post_list), exp, info, title[:40]))

            summary[category] = (len(result), excluded)
            all_result.extend(result)

            if not TEST:
                path = save_csv(result, COLUMNS, "tistory_%s.csv" % category)
                print("   %s 파일저장 완료 (%d개)" % (path, len(result)))
    finally:
        wd.quit()

    if TEST:
        path = save_csv(all_result, COLUMNS, "tistory_test.csv")
        print("\n%s 파일저장 완료" % path)

    print("\n========== 카테고리별 수집 개수 ==========")
    print("  %-12s %6s %6s" % ("카테고리", "후기", "제외"))
    for category, (n_ok, n_ex) in summary.items():
        print("  %-12s %5d개 %5d개" % (category, n_ok, n_ex))
    print("  %-12s %5d개 %5d개" % ("합계", sum(v[0] for v in summary.values()), sum(v[1] for v in summary.values())))


if __name__ == "__main__":
    main()
