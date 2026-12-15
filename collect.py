import os
import time
import random
import urllib.parse
import pandas as pd
from dotenv import load_dotenv
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from googleapiclient.discovery import build

load_dotenv()
API_KEY = os.getenv("YOUTUBE_API_KEY")

# 1. 검색어를 리스트로 분리 (키워드별로 각각 검색)
CATEGORY_KEYWORDS = {
    "hairloss": [
        "탈모 영양제 후기",
        "탈모 보조제 추천",
        "비오틴 탈모 효과",
        "맥주효모 탈모 후기",
        "탈모약 대신",
        "탈모 샴푸 찐후기"
    ]
}

COMMON_FILTER_WORDS = ["치료", "완치", "나았", "약 대신", "약 끊", "무조건", "100%", "부작용 없"]
CATEGORY_FILTER_WORDS = {
    "diet": ["지방 분해", "지방 태", "식욕억제", "위고비", "먹기만 해도"],
    "hairloss": ["발모", "머리 났", "머리 자라", "미녹시딜", "잔머리"],
    "acne": ["흉터 없어", "염증 사라", "피부과 안 가", "항생제"],
    "probiotics": ["변비", "장염", "아토피", "면역"],
}

# 1단계: 키워드 리스트 순회하며 영상 URL 수집
def get_video_urls_selenium(category_keywords, scroll_count=1, max_videos_per_kw=3):
    options = Options()
    options.add_argument("--start-maximized")
    driver = webdriver.Chrome(options=options)
    
    collected_videos = []
    seen_ids = set()

    for category, kw_list in category_keywords.items():
        for kw in kw_list:
            encoded_kw = urllib.parse.quote(kw)
            search_url = f"https://www.youtube.com/results?search_query={encoded_kw}"
            driver.get(search_url)
            time.sleep(2.5)

            for _ in range(scroll_count):
                driver.execute_script("window.scrollTo(0, document.documentElement.scrollHeight);")
                time.sleep(random.uniform(1.2, 2.0))

            video_elements = driver.find_elements(By.CSS_SELECTOR, "a#video-title")
            added_for_kw = 0
            
            for el in video_elements:
                href = el.get_attribute("href")
                title = el.get_attribute("title")
                
                # 쇼츠 제외하고 일반 영상만 수집하려면 "watch?v=" 조건 유지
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
                        added_for_kw += 1
                        if added_for_kw >= max_videos_per_kw:
                            break
                    
    driver.quit()
    print(f"[1단계 완료] 총 {len(collected_videos)}개의 고유 영상 URL 수집 완료")
    return collected_videos

def find_matched_words(text, category):
    target_words = COMMON_FILTER_WORDS + CATEGORY_FILTER_WORDS.get(category, [])
    matched = [word for word in target_words if word in text]
    return ", ".join(matched) if matched else ""

# 2단계: YouTube 공식 API로 댓글 본문 수집
def get_comments_official_api(video_list, api_key, max_comments_per_video=100):
    youtube = build("youtube", "v3", developerKey=api_key)
    final_rows = []

    for idx, video in enumerate(video_list):
        video_id = video["video_id"]
        category = video["category"]
        print(f"[{idx+1}/{len(video_list)}] ({category} - {video['keyword']}) 댓글 수집 중: {video['title'][:25]}...")
        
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

# 3단계: 실행 및 기존 CSV와 병합 저장
if __name__ == "__main__":
    # 키워드 6개 * 영상 3개 * 최대 100댓글 = 이론상 최대 1,800건 (실제론 약 500~900건 내외 수집)
    videos = get_video_urls_selenium(CATEGORY_KEYWORDS, scroll_count=1, max_videos_per_kw=3)
    df_new = get_comments_official_api(videos, API_KEY, max_comments_per_video=100)
    
    print(f"\n[신규 수집 완료] 탈모 댓글 {len(df_new)}건 수집!")

    # 기존 파일이 있으면 불러와서 병합 (덮어쓰기 방지)
    target_file = "youtube_reviews_dataset.csv"
    if os.path.exists(target_file):
        df_old = pd.read_csv(target_file)
        df_merged = pd.concat([df_old, df_new], ignore_index=True)
        # 동일한 영상 URL + 동일한 댓글 내용 중복 제거
        df_merged = df_merged.drop_duplicates(subset=["url", "content"], keep="first")
    else:
        df_merged = df_new

    print("\n=== 병합 후 전체 카테고리 분포 ===")
    print(df_merged["category"].value_counts())
    
    df_merged.to_csv(target_file, index=False, encoding="utf-8-sig")
    print(f"\n저장 완료: {target_file} (총 {len(df_merged)}건)")
    