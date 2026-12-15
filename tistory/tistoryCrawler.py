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

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

KEYWORDS = {
    "diet": "다이어트 보조제 후기",
    "hairloss": "탈모샴푸 후기",
    "acne": "여드름 화장품 후기",
    "probiotics": "유산균 후기",
}

MAX_POSTS = 5 if TEST else 50
MAX_CANDIDATES = MAX_POSTS * 3
MAX_PAGES = 10

SEARCH_URL = "https://www.tistory.com/search?keyword=%s&type=post&sort=ACCURACY&page=1"

# 저장 폴더
SAVE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")
COLUMNS = ["source", "category", "keyword", "title", "text", "author", "date", "url"]


def wait():
    """요청 사이 1~2초 대기 (서버 부담 줄이기 + 차단 방지)"""
    time.sleep(random.uniform(1, 2))


# 검색결과 주소 모으기
def collect_post_urls(wd, keyword, max_urls):
    url = SEARCH_URL % urllib.parse.quote_plus(keyword)
    wd.get(url)
    time.sleep(3)

    post_list = []
    seen = set()

    for page in range(1, MAX_PAGES + 1):
        html = wd.page_source
        soupTS = BeautifulSoup(html, "html.parser")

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

        next_no = page + 1
        first_before = items[0].select_one("a.link_cont")["href"] if items else ""
        buttons = wd.find_elements(
            By.XPATH,
            "//div[contains(@class,'paging_tistory')]//a[contains(@class,'link_paging') and normalize-space()='%d']" % next_no,
        )
        if buttons:
            btn = buttons[0]
        else:
            nexts = wd.find_elements(By.CSS_SELECTOR, "div.paging_tistory button.btn_next")
            if not nexts or nexts[0].get_attribute("disabled") is not None:
                print("   마지막 페이지입니다.")
                break
            btn = nexts[0]
        wd.execute_script("arguments[0].scrollIntoView({block: 'center'});", btn)
        wd.execute_script("arguments[0].click();", btn)

        for _ in range(10):
            time.sleep(0.5)
            firsts = wd.find_elements(By.CSS_SELECTOR, "div.item_group a.link_cont")
            if firsts and firsts[0].get_attribute("href") != first_before:
                break
        wait()

    return post_list[:max_urls]

# 글 하나에 들어가서 본문 수집
def get_meta(soup, key):
    tag = soup.find("meta", attrs={"property": key}) or soup.find("meta", attrs={"name": key})
    return tag.get("content", "").strip() if tag else ""


def crawl_post(wd, url, list_date):
    wd.get(url)
    wait()                                   
    soupPost = BeautifulSoup(wd.page_source, "html.parser")

    title = get_meta(soupPost, "og:title")
    if not title and soupPost.title:
        title = soupPost.title.get_text(strip=True)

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
    text = re.sub(r"[​﻿\xa0]", " ", text)
    lines = []
    for line in text.split("\n"):
        line = line.strip()
        if not line:
            continue
        if lines and re.fullmatch(r"[,.!?~)\]」』'\"]+", line):
            lines[-1] += line
        else:
            lines.append(line)
    text = "\n".join(lines)
    if len(text) < 20:
        raise ValueError("본문이 너무 짧음")

    author = get_meta(soupPost, "by") or get_meta(soupPost, "og.article.author")

    date = get_meta(soupPost, "article:published_time")[:10] or list_date

    return [title, text, author, date]

# 실제 사용후기인지 판별
TITLE_INFO = [r"순위", r"TOP\s*\d*", r"\d+\s*가지", r"총정리", r"정리", r"비교", r"\bvs\b",
              r"고르는|고르기|선택법|선택\s*기준|기준", r"체크\s*포인트",
              r"(없애는|하는|먹는)\s*(법|방법)", r"관리법", r"차이", r"분석", r"믿어도", r"란\?|이란"]

TITLE_REVIEW = [r"내돈내산", r"사용\s*후기|사용기|복용기|섭취\s*후기", r"(먹어|써|발라|사용해)\s*(본|봤)",
                r"솔직", r"\d+\s*(일|주|달|개월)"]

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

BODY_INFO = [
    r"정리해\s*(드|봤|보)|정리했|정리합니다|정리하겠",
    r"알아보(겠|도록|았습니다)|알아볼게|살펴보(겠|도록)|살펴볼게|후기를?\s*살펴볼까요",
    r"체크\s*포인트", r"(선택|구매)\s*(기준|전\s*확인)", r"고르는\s*(법|방법|기준)",
    r"추천\s*(제품|리스트|TOP)", r"\d+\s*위[.:\s]", r"목차", r"\*\*\s*님",
]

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
            result = []       
            excluded = 0     

            post_list = collect_post_urls(wd, keyword, MAX_CANDIDATES)     
            print("   → 글 주소 %d개 수집 완료, 본문 수집 시작 (목표: 후기 %d개)" % (len(post_list), MAX_POSTS))

            for i, (url, list_date) in enumerate(post_list, start=1):
                if len(result) >= MAX_POSTS:
                    break
                try:
                    title, text, author, date = crawl_post(wd, url, list_date)  
                except Exception as e:
                    
                    print("   (%d/%d) 건너뜀(에러): %s - %s" % (i, len(post_list), type(e).__name__, str(e)[:60]))
                    continue

                ok, exp, info = is_review(title, text)                          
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
