"""
오인유도 표현 1차 표시기 (규칙 기반)

수집한 CSV에 '오인유도 의심 표현'이 있는지 정규식으로 찾아 표시한다.
→ 이 결과를 그대로 정답으로 쓰는 게 아니라, 사람이 직접 라벨링할 때
  의심 글을 먼저 골라보는 용도 + 나중에 모델과 비교할 기준선(baseline)으로 쓴다.
"""

import re
import pandas as pd

INPUT_CSV = "naver_blog_reviews.csv"
OUTPUT_CSV = "naver_blog_flagged.csv"

PATTERNS = {
    # "2주만에 20kg", "한달 동안 10키로"
    "단기간_수치효과": r"\d+\s*(일|주|주일|개월|달)\s*(만에|만|동안|안에).{0,20}?\d+(\.\d+)?\s*(kg|키로|킬로|cm|센치)",
    # "한 달 만에 탈모 싹", "일주일 만에 여드름이 사라짐"
    "단기간_완전해결": r"(\d+\s*(일|주|주일|개월|달)|하루|일주일|한\s*달)\s*(만에|만).{0,25}?(싹|완전|깨끗|말끔|사라|없어|나았)",
    # "싹 사라졌어요", "100% 해결"
    "완전해결_단정": r"(싹|완전히|깨끗이|말끔히|100\s*%).{0,10}(사라|없어|나았|해결|치료)",
    "완치_치료표현": r"(완치|치료\s*됐|치료\s*되|병원\s*안\s*가도|약보다\s*낫)",
    "보장_단정": r"(무조건|누구나|확실하게\s*효과|효과\s*보장|부작용\s*(전혀\s*)?없)",
    "과장_수식어": r"(기적|인생템|역대급\s*효과|신세계)",
    "모발_재생": r"(머리카락이\s*다시|모발이\s*(다시\s*)?났|발모\s*효과|머리가\s*났)",
}

# 오인유도는 아니지만 모델 특징(feature)으로 쓸 수 있는 협찬 표시
SPONSOR = r"(소정의\s*원고료|제품을?\s*제공\s*받|협찬|업체로부터|체험단)"


def find_patterns(text):
    text = str(text)
    return [name for name, p in PATTERNS.items() if re.search(p, text, re.IGNORECASE)]


def read_csv_any(path):
    """엑셀에서 저장하면 인코딩이 cp949로 바뀌는 경우가 있어서 둘 다 시도"""
    for enc in ["utf-8-sig", "cp949"]:
        try:
            return pd.read_csv(path, encoding=enc)
        except UnicodeDecodeError:
            continue
    raise ValueError(f"{path} 인코딩을 읽을 수 없어요")


def main():
    df = read_csv_any(INPUT_CSV)
    full = df["title"].fillna("") + " " + df["text"].fillna("")
    df["matched_patterns"] = full.apply(lambda t: ",".join(find_patterns(t)))
    df["rule_flag"] = (df["matched_patterns"] != "").astype(int)
    df["is_sponsored"] = full.str.contains(SPONSOR, regex=True).astype(int)
    df["label"] = ""     # ← 사람이 직접 채울 칸 (1=오인유도, 0=정상)

    df.to_csv(OUTPUT_CSV, index=False, encoding="utf-8-sig")
    print(df.groupby("category")[["rule_flag", "is_sponsored"]].mean().round(2))
    print(f"\n저장: {OUTPUT_CSV}")


if __name__ == "__main__":
    main()