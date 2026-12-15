"""
티스토리 후기 1차 라벨링 (규칙 기반)

팀 공통 규칙(flag_misleading.py의 PATTERNS, SPONSOR와 같은 정규식)을 이 파일에 그대로 옮겨 와서
data/tistory_*.csv 4개에 1차 라벨을 붙여 data/tistory_labeling.csv로 저장한다.

더 엄격하게 하려고 친구 코드에 두 가지를 더했다.
  1) 글 전체가 아니라 '문장 단위'로 찾는다 (서로 다른 문장의 단어가 이어져 걸리는 것 방지)
  2) 부정·경고 문장은 뺀다 ("완치는 안 돼요", "누구나 효과 보는 건 아니에요", "과대광고 조심")

저장 컬럼
  matched_patterns : 걸린 규칙과 실제 문구 (규칙이름:문구)
  근거_문장        : 그 문구가 들어 있는 문장 (본문 전체를 안 읽어도 판단할 수 있게)
  rule_flag        : 1차 라벨 숫자. 규칙에 걸리면 1, 아니면 0 (친구 코드와 같은 형식)
  auto_type        : 1차 분류. 정상 / 과장 / 오인 (오인 표현이 하나라도 있으면 '오인')
  is_sponsored     : 협찬 표시가 있으면 1
  label            : 사람이 확인해서 채우는 최종 라벨 (0 = 정상, 1 = 과장, 2 = 의약품 오인, 9 = 애매함 / 팀 공통 기준)
  memo             : 판단 이유

실행: python flag_tistory.py  -> data/tistory_labeling.csv
"""

import glob
import os
import re

import pandas as pd

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")
OUTPUT_CSV = os.path.join(DATA_DIR, "tistory_labeling.csv")

# ---- 팀 공통 규칙 (flag_misleading.py와 같은 정규식) ----
PATTERNS = {
    # "2주만에 20kg", "한달 동안 10키로"
    "단기간_수치효과": r"\d+\s*(일|주|주일|개월|달)\s*(만에|만|동안|안에).{0,20}?\d+(\.\d+)?\s*(kg|키로|킬로|cm|센치)",
    # "한 달 만에 탈모 싹", "일주일 만에 여드름이 사라짐"
    "단기간_완전해결": r"(\d+\s*(일|주|주일|개월|달)|하루|일주일|한\s*달)\s*(만에|만).{0,25}?(싹|완전|깨끗|말끔|사라|없어|나았)",
    # "싹 사라졌어요", "100% 해결"
    "완전해결_단정": r"(싹|완전히|깨끗이|말끔히|100\s*%).{0,10}(사라|없어|나았|해결|치료)",
    "완치_치료표현": r"(완치|치료\s*됐|치료\s*되|병원\s*안\s*가도|약보다\s*낫)",
    "보장_단정": r"((무조건|누구나).{0,10}?(효과|빠지|빠져|빠졌|빠집|낫|나아|성공)|확실하게\s*효과|효과\s*보장|부작용\s*(전혀\s*)?없)",   # 무조건·누구나는 일상 말투가 많아 효과를 말할 때만
    "과장_수식어": r"((?<![가-힣])기적|인생템|역대급\s*효과|신세계)",   # 주기적·단기적·장기적이 걸리지 않게 단어 앞이 한글이면 제외
    "모발_재생": r"(머리카락이\s*다시|모발이\s*(다시\s*)?났|발모\s*효과|머리가\s*났)",
}
SPONSOR = r"소정의\s*원고료|제품을?\s*제공\s*받|협찬|업체로부터|체험단"

# 이 규칙들은 '병을 고친다'는 뜻이라 오인, 나머지는 과장
MEDICAL_RULES = {"완치_치료표현", "모발_재생"}
MEDICAL_WORDS = r"나았|치료"       # 다른 규칙이라도 걸린 문구에 이 말이 있으면 오인

# 부정·경고 문장: 이런 말이 같은 문장에 있으면 과장/오인 주장이 아님
NEGATION = r"같은\s*(문구|광고|표현)|는\s*(문장|문구)|아닙|아님|어렵|어려|는지\s*(꼼꼼히\s*)?(확인|체크|살펴)|아니|않|못\s|(수|순)\s*(는|가|도)?\s*없|보다는|안\s*(돼|되|됩)|과대|허위|불법|조심|주의|믿지|말고|광고\s*(에|를)\s*속"


def split_sentences(text):
    return [s for s in re.split(r"[.!?\n]+", text) if s.strip()]


def find_matches(text):
    """문장마다 규칙을 찾고, 부정·경고 문장은 건너뛴다. [(규칙이름, 문구, 문장), ...]"""
    found = {}
    for sent in split_sentences(text):
        if re.search(NEGATION, sent):
            continue
        for name, p in PATTERNS.items():
            if name in found:
                continue
            m = re.search(p, sent, re.IGNORECASE)
            if m:
                found[name] = (m.group(0), sent.strip()[:150])
    return [(name, phrase, sent) for name, (phrase, sent) in found.items()]


def classify(matches):
    if not matches:
        return "정상"
    for name, phrase, _ in matches:
        if name in MEDICAL_RULES or re.search(MEDICAL_WORDS, phrase):
            return "오인"
    return "과장"


def self_check():
    assert classify(find_matches("2주만에 20kg 빠졌어요")) == "과장"
    assert classify(find_matches("한 달 만에 탈모가 나았어요")) == "오인"
    assert classify(find_matches("머리가 났어요")) == "오인"
    assert classify(find_matches("완치는 안 돼요. 꾸준히 관리해야 해요")) == "정상"
    assert classify(find_matches("누구나 효과 보는 건 아니에요")) == "정상"
    assert classify(find_matches("완전히 사라진다고 말할 수는 없어요")) == "정상"
    assert classify(find_matches("무조건 강하게 씻는 것보다는 순하게")) == "정상"
    assert classify(find_matches("주기적으로 염색해요")) == "정상"
    assert classify(find_matches("부작용 없는지 꼼꼼히 확인하세요")) == "정상"
    assert classify(find_matches("기적 같은 효과")) == "과장"
    assert classify(find_matches("무조건 굶는 대신 이걸 드세요")) == "정상"
    assert classify(find_matches("누구나 효과 봐요")) == "과장"
    assert classify(find_matches("기적의 샴푸는 아닙니다")) == "정상"
    assert classify(find_matches("탈모는 완전히 막을 순 없어도")) == "정상"
    assert classify(find_matches("3일만에 5kg 감량 같은 문구")) == "정상"
    assert classify(find_matches("아침마다 한 포씩 먹고 있어요")) == "정상"


def main():
    self_check()

    files = [f for f in sorted(glob.glob(os.path.join(DATA_DIR, "tistory_*.csv"))) if "_test" not in f and "_labeling" not in f]
    df = pd.concat([pd.read_csv(f, encoding="utf-8-sig") for f in files], ignore_index=True)
    df.insert(0, "id", ["tistory_%d" % i for i in df.index])    # 팀원 데이터와 합쳐도 겹치지 않는 id

    full = (df["title"].fillna("") + "\n" + df["text"].fillna("")).astype(str)
    matches = full.apply(find_matches)
    df["matched_patterns"] = matches.apply(lambda ms: ", ".join("%s:%s" % (n, p) for n, p, _ in ms))
    df["근거_문장"] = matches.apply(lambda ms: " / ".join(dict.fromkeys(s for _, _, s in ms)))   # 걸린 문장만 보고 판단할 수 있게
    df["rule_flag"] = (matches.str.len() > 0).astype(int)
    df["auto_type"] = matches.apply(classify)
    df["is_sponsored"] = full.str.contains(SPONSOR, regex=True).astype(int)
    df["label"] = ""
    df["memo"] = ""

    # 라벨링할 때 보는 칸을 앞에, 긴 본문은 맨 뒤에
    cols = ["id", "source", "category", "title", "auto_type", "matched_patterns", "근거_문장", "label", "memo",
            "rule_flag", "is_sponsored", "keyword", "url", "text"]
    df[cols].to_csv(OUTPUT_CSV, index=False, encoding="utf-8-sig")

    print("카테고리별 1차 분류 개수")
    print(pd.crosstab(df["category"], df["auto_type"], margins=True, margins_name="합계"))
    print("\n총 %d개 -> %s" % (len(df), OUTPUT_CSV))


if __name__ == "__main__":
    main()
