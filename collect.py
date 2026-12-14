import os
import time
import random
import pandas as pd
from dotenv import load_dotenv
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from googleapiclient.discovery import build

# .env 파일에서 환경변수 불러오기
load_dotenv()
API_KEY = os.getenv("YOUTUBE_API_KEY")
SCROLL_COUNT = 3

CATEGORY_KEYWORDS = {
    "diet": "다이어트 보조제 후기",
    "hairloss": "탈모완화 제품 후기",
    "acne": "여드름 크림 후기",
    "probiotics": "유산균 후기",
}

COMMON_FILTER_WORDS = ["치료", "완치", "나았", "약 대신", "약 끊", "무조건", "100%", "부작용 없"]
CATEGORY_FILTER_WORDS = {
    "diet": ["지방 분해", "지방 태", "식욕억제", "위고비", "먹기만 해도"],
    "hairloss": ["발모", "머리 났", "머리 자라", "미녹시딜"],
    "acne": ["흉터 없어", "염증 사라", "피부과 안 가", "항생제"],
    "probiotics": ["변비", "장염", "아토피", "면역"],
}

# 1단계: Selenium(동적 크롤링)으로 영상 URL 수집
def get_video_urls_selenium(category_keywords, scroll_count=3):
    options = Options()
    options.add_argument("--start-maximized")
    driver = webdriver.Chrome(options=options)
    
    collected_videos = []
    seen_ids = set()

    for category, kw in category_keywords.items():
        search_url = f"https://www.youtube.com/results?search_query={kw}"
        driver.get(search_url)
        time.sleep(3)

        for _ in range(scroll_count):
            driver.execute_script("window.scrollTo(0, document.documentElement.scrollHeight);")
            time.sleep(random.uniform(1.5, 2.5))

        video_elements = driver.find_elements(By.CSS_SELECTOR, "a#video-title")
        
        for el in video_elements:
            href = el.get_attribute("href")
            title = el.get_attribute("title")
            
            if href and "watch?v=" in href:
                video_id = href.split("watch?v=")[1].split("&")[0]
                if video_id not in seen_ids:
                    seen_ids.add(video_id)
                    collected_videos.append({
                        "category": category,
                        "keyword": kw,
                        "video_id": video_id,
                        "url": f"https://www.youtube.com/watch?v={video_id}",
                        "title": title
                    })
                    
    driver.quit()
    print(f"[1단계 완료] 총 {len(collected_videos)}개의 고유 영상 URL 수집 완료")
    return collected_videos

# 오인 표현 필터링 단어 매칭 함수
def find_matched_words(text, category):
    target_words = COMMON_FILTER_WORDS + CATEGORY_FILTER_WORDS.get(category, [])
    matched = [word for word in target_words if word in text]
    return ", ".join(matched) if matched else ""

# 2단계: YouTube 공식 API로 댓글 본문 수집
def get_comments_official_api(video_list, api_key, max_comments_per_video=200):
    youtube = build("youtube", "v3", developerKey=api_key)
    final_rows = []

    for idx, video in enumerate(video_list):
        video_id = video["video_id"]
        category = video["category"]
        print(f"[{idx+1}/{len(video_list)}] ({category}) 댓글 수집 중: {video['title'][:25]}...")
        
        try:
            request = youtube.commentThreads().list(
                part="snippet",
                videoId=video_id,
                maxResults=100,
                textFormat="plainText",
                order="relevance"
            )
            
            fetched_count = 0
            while request and fetched_count < max_comments_per_video:
                response = request.execute()
                
                for item in response.get("items", []):
                    snippet = item["snippet"]["topLevelComment"]["snippet"]
                    clean_text = snippet["textDisplay"].replace("\n", " ")
                    matched_words = find_matched_words(clean_text, category)
                    
                    final_rows.append({
                        "platform": "YouTube",
                        "category": category,
                        "keyword": video["keyword"],
                        "url": video["url"],
                        "title": video["title"],
                        "content": clean_text,
                        "date": snippet["publishedAt"][:10],
                        "likes": snippet["likeCount"],
                        "matched_words": matched_words,
                        "label": ""
                    })
                    fetched_count += 1
                    if fetched_count >= max_comments_per_video:
                        break
                
                if "nextPageToken" in response and fetched_count < max_comments_per_video:
                    request = youtube.commentThreads().list(
                        part="snippet",
                        videoId=video_id,
                        pageToken=response["nextPageToken"],
                        maxResults=100,
                        textFormat="plainText",
                        order="relevance"
                    )
                else:
                    break
                    
        except Exception as e:
            print(f"  -> 댓글 수집 건너뜀 (사유: {e})")
            continue

    return pd.DataFrame(final_rows)

# 실행 및 CSV 저장
if __name__ == "__main__":
    videos = get_video_urls_selenium(CATEGORY_KEYWORDS, scroll_count=SCROLL_COUNT)
    df_youtube = get_comments_official_api(videos, API_KEY, max_comments_per_video=200)
    
    print(f"\n[최종 완료] 총 {len(df_youtube)}건의 댓글 데이터 수집 완료!")
    print(df_youtube["category"].value_counts())
    
    df_youtube.to_csv("youtube_reviews_dataset.csv", index=False, encoding="utf-8-sig")