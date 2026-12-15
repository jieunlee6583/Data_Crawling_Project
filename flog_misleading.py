"""
과장/오인유도 자동 라벨링 (제미나이 + 규칙)

결과
  1) naver_blog_flagged.csv : 원본 8개 칼럼 + label + 근거 칼럼들
       label       : 최종 라벨 (USE_GEMINI=True면 제미나이 판단)
                     0 = 정상   1 = 과장   2 = 오인   9 = 무관/판단불가
       rule_label  : 정규식 규칙이 판단한 0/1/2 (비교용)
       gemini_reason : 제미나이가 그렇게 판단한 이유
  2) review_list.xlsx : 직접 확인할 리뷰만 모은 파일 (REVIEW_LABELS에서 고르기, 지금은 1·2)
       → label 칸을 0/1/2/9로 고치고 저장 (key_sentences = 효과를 말하는 문장만 뽑은 것)
       → 다시 만들 때 예전 파일은 backup 폴더에 자동 보관
       → python apply_review.py 실행하면 최종 파일(naver_blog_labeled.csv) 완성
  3) gemini_cache.csv : 제미나이 답을 저장해두는 파일 (자동 생성)
       → 중간에 멈추거나 하루 한도에 걸려도, 다시 실행하면 이어서 진행

준비: pip install google-genai python-dotenv
      같은 폴더의 .env 파일에  GEMINI_API_KEY=발급받은키
"""

import os
import re
import json
import time

import pandas as pd
from dotenv import load_dotenv

# 같은 폴더의 .env 파일에서 GEMINI_API_KEY 읽어오기
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
NAVER_API_KEY = os.getenv("GEMINI_API_KEY")

INPUT_CSV = "naver_blog_reviews.csv"
OUTPUT_CSV = "naver_blog_flagged.csv"
REVIEW_XLSX = "review_list.xlsx"
REVIEW_LABELS = [1, 2]                 # review_list.xlsx에 넣을 label (9도 보려면 [1, 2, 9])
GOLD_XLSX = "gold_sheet.xlsx"          # 내가 직접 판단한 60개 (읽기만 함)
USE_GOLD = True                        # True = gold_sheet의 human_label을 최종 label로 우선 적용          # 내가 직접 판단한 60개 (있으면 정확도 비교)

USE_GEMINI = True                      # False로 바꾸면 예전처럼 규칙만 사용
KEEP_OLD_LABEL = True                  # 제미나이 답이 없는 리뷰는 기존 label 그대로 두기
ASK_GEMINI = False                     # False = 새로 묻지 않고 gemini_cache.csv에 받아둔 답만 사용
                                       #         (API 키 없어도 실행됨). 이어서 라벨링하려면 True
GEMINI_CACHE = "gemini_cache.csv"
BATCH = 10                             # 한 번에 제미나이에게 보낼 리뷰 수
MAX_CHARS = 2500                       # 리뷰 하나당 보낼 최대 글자 수
WAIT = 7                               # 요청 사이 쉬는 시간(초)

# ── 2 = 오인: 구체적인 기간·수치·치료 효과를 사실처럼 말하는 표현 ──
MISLEAD_PATTERNS = {
    "단기간_수치효과": r"\d+\s*(일|주|주일|개월|달)\s*(만에|만|동안|안에).{0,20}?\d+(\.\d+)?\s*(kg|키로|킬로|cm|센치)",
    "단기간_완전해결": r"(\d+\s*(일|주|주일|개월|달)|하루|일주일|한\s*달)\s*(만에|만).{0,25}?(싹|완전|깨끗|말끔|사라|없어|나았)",
    "완전해결_단정": r"(싹|완전히|깨끗이|말끔히|100\s*%).{0,10}(사라|없어|나았|해결|치료)",
    "완치_치료표현": r"(완치|치료\s*됐|치료\s*되|병원\s*안\s*가도|약보다\s*낫)",
    # "무조건 빠져요", "누구나 효과 봐요", "효과 보장", "부작용 전혀 없음"
    # (그냥 "부작용 없이 잘 먹어요", "누구나 먹기 편해요"는 일반 후기라 제외)
    "보장_단정": r"((무조건|누구나|확실하게|백\s*프로|100\s*%)\s*.{0,8}?(효과|빠지|빠져|빠짐|나아|좋아|사라)|효과\s*보장|부작용\s*(이\s*|은\s*)?전혀\s*없)",
    "모발_재생": r"(머리카락이\s*다시|모발이\s*(다시\s*)?났|발모\s*효과|머리가\s*났)",
}

# ── 1 = 과장: 구체적 사실 주장 없이 감정적으로 부풀린 표현 ──
EXAGGERATE_PATTERNS = {
    "과장_수식어": r"(기적|인생템|역대급\s*효과|신세계)",
}

SPONSOR = r"(?:소정의\s*원고료|제품을?\s*제공\s*받|협찬|업체로부터|체험단)"

# ── 규칙만 쓸 때(USE_GEMINI=False) 애매함 판단용 ──
CRITIQUE = r"(거짓말|사기|허위|과장\s*광고|속지\s*마|믿지\s*마|말도\s*안\s*되|낚이|의심|불가능|광고\s*같|\?)"
CORE_WORDS = {
    "diet": r"(다이어트|체지방|감량|체중|kg|키로|살)",
    "hairloss": r"(탈모|모발|머리카락|두피|머리숱)",
    "acne": r"(여드름|트러블|피부|뾰루지|흉터)",
    "probiotics": r"(유산균|프로바이오틱스|장\s*건강|변비|배변|장)",
}


# ═════════════════ 규칙(정규식) 판단 ═════════════════
def find_spans(patterns, text):
    """걸린 패턴 이름과 위치 목록"""
    hits = []
    for name, p in patterns.items():
        for m in re.finditer(p, text, re.IGNORECASE):
            hits.append((name, m.start(), m.end()))
    return hits


def analyze(row):
    text = f"{row['title']} {row['text']}"
    mislead = find_spans(MISLEAD_PATTERNS, text)
    exagg = find_spans(EXAGGERATE_PATTERNS, text)
    hits = mislead + exagg
    names = sorted({h[0] for h in hits})
    rule_label = 2 if mislead else (1 if exagg else 0)

    reasons = []
    if hits:
        if any(re.search(CRITIQUE, text[max(0, s - 40):e + 40]) for _, s, e in hits):
            reasons.append("비판글일 수 있음")
        for m in re.finditer(MISLEAD_PATTERNS["단기간_수치효과"], text, re.IGNORECASE):
            num = re.findall(r"(\d+(?:\.\d+)?)\s*(?:kg|키로|킬로|cm|센치)", m.group(), re.IGNORECASE)
            if num and float(num[-1]) <= 3:
                reasons.append("수치가 작음")
                break
    core = CORE_WORDS.get(row["category"])
    if core and not re.search(core, text):
        reasons.append("제품과 관련 없는 글일 수 있음")

    parts = dict.fromkeys(text[max(0, s - 60):e + 60] for _, s, e in sorted(hits, key=lambda h: h[1]))
    return pd.Series({
        "rule_label": rule_label,
        "matched_patterns": ",".join(names),
        "rule_review_reason": ", ".join(dict.fromkeys(reasons)),
        "snippet": " … ".join(list(parts)[:3]),
    })


# ═════════════════ 제미나이 판단 ═════════════════
GEMINI_RULES = """너는 건강기능식품·화장품 리뷰를 분류하는 검수자야.
카테고리: diet(다이어트 보조제), hairloss(탈모 완화 제품), acne(여드름·트러블 크림), probiotics(유산균)

각 리뷰를 아래 기준으로 하나만 골라.
0 = 정상: 사용 경험을 담담하게 말하거나 개인차를 언급함. 단점도 말함.
          과장 광고를 비판·경고하는 글, 성분·효능을 설명하는 정보성 글도 0.
1 = 과장: 구체적인 기간·수치·치료 주장 없이 느낌만 크게 부풀림.
          예) "인생템", "기적의 크림", "역대급 효과", "신세계", "효과 미쳤다"
2 = 오인: 소비자가 사실로 잘못 믿을 만한 구체적 주장을 본인 체험처럼 단정함.
          예) "2주 만에 20kg 빠짐", "한 달 만에 탈모 싹 사라짐", "변비 완치",
              "약 끊었어요", "부작용 전혀 없음", "누구나 무조건 효과"
9 = 무관/판단불가: 해당 제품 후기가 아니거나(일상글, 광고 링크만 있음 등) 판단할 수 없음.

주의
- 과장 표현과 오인 표현이 둘 다 있으면 2.
- 협찬·광고 표시가 있다는 것만으로는 1이나 2가 아님. 내용으로 판단.
- "~라고들 하는데 사실이 아니다", "~는 거짓말" 같은 부정·비판 문맥은 0.
- reason은 판단 근거가 된 표현을 짧게(30자 이내) 한국어로."""


def clean(s):
    s = re.sub(r"http\S+|www\.\S+", " ", str(s))
    s = re.sub(r"#\S+", " ", s).replace("​", " ")
    return re.sub(r"\s+", " ", s).strip()


def gemini_setup():
    """제미나이 연결 + 쓸 수 있는 최신 flash 모델 고르기"""
    from google import genai
    from google.genai import types
    from pydantic import BaseModel

    if not NAVER_API_KEY:
        raise SystemExit("❌ .env에서 NAVER_API_KEY를 못 찾았어요. 파일 이름과 내용을 확인하세요.")
    client = genai.Client(api_key=NAVER_API_KEY)

    # 쓸 수 있는 flash 모델을 최신순으로 정렬 → 첫 번째 모델이 바쁘면(503) 다음 모델로 바꿔서 시도
    skip = ("lite", "preview", "exp", "image", "tts", "live", "audio", "thinking", "embedding")
    names = [m.name.replace("models/", "") for m in client.models.list()]
    flash = [n for n in names if "flash" in n and not any(s in n for s in skip)]
    version = lambda n: [float(x) for x in re.findall(r"\d+(?:\.\d+)?", n)] or [0]
    models = sorted(flash, key=version, reverse=True)
    if os.getenv("GEMINI_MODEL"):          # .env에 GEMINI_MODEL=모델이름 을 적으면 그걸 맨 앞에
        models = [os.getenv("GEMINI_MODEL")] + [m for m in models if m != os.getenv("GEMINI_MODEL")]

    class Item(BaseModel):
        id: int
        label: int
        reason: str

    config = types.GenerateContentConfig(
        system_instruction=GEMINI_RULES,
        response_mime_type="application/json",
        response_schema=list[Item],
        temperature=0,
    )
    return client, models, config, Item


class DailyLimit(Exception):
    """하루 무료 한도 초과"""


def gemini_ask(client, state, config, Item, rows):
    """리뷰 묶음 하나를 보내고 [(id, label, reason), ...]을 받음
    state = {"models": [모델 목록], "i": 지금 쓰는 모델 번호}"""
    parts = [f"리뷰 {len(rows)}개를 분류해서 id, label, reason을 JSON 배열로 답해줘.\n"]
    for _, r in rows.iterrows():
        parts.append(f"### id: {r['id']} / 카테고리: {r['category']}\n"
                     f"제목: {clean(r['title'])}\n본문: {clean(r['text'])[:MAX_CHARS]}\n")
    prompt = "\n".join(parts)

    busy = 0                                   # 503(서버 바쁨)이 연속으로 난 횟수
    for attempt in range(10):
        model = state["models"][state["i"]]
        try:
            resp = client.models.generate_content(model=model, contents=prompt, config=config)
            items = resp.parsed if resp.parsed is not None else [Item(**x) for x in json.loads(resp.text)]
            return [(it.id, it.label, it.reason) for it in items]
        except Exception as e:
            msg = str(e)
            if "429" in msg or "RESOURCE_EXHAUSTED" in msg:
                if "PerDay" in msg or "per day" in msg.lower():
                    raise DailyLimit()
                print("   분당 한도 → 60초 쉬고 다시 시도")
                time.sleep(60)
            elif "503" in msg or "UNAVAILABLE" in msg or "overloaded" in msg.lower():
                busy += 1
                if busy >= 3 and state["i"] + 1 < len(state["models"]):
                    state["i"] += 1            # 같은 모델이 3번 연속 바쁘면 다음 모델로
                    busy = 0
                    print(f"   {model} 서버가 계속 바빠서 {state['models'][state['i']]}(으)로 바꿔서 시도")
                else:
                    wait = min(30 * 2 ** (busy - 1), 240)   # 30초 → 60초 → 120초 … 점점 길게
                    print(f"   서버가 바쁨(503) → {wait}초 쉬고 다시 시도")
                    time.sleep(wait)
            else:
                print(f"   오류({attempt + 1}/10): {msg[:150]}")
                time.sleep(10)
    raise SystemExit("❌ 계속 실패해서 멈췄어요. 지금까지 한 건 저장됐으니 잠시 후 다시 실행하면 이어서 해요.")


def gemini_label_all(df):
    """전체 리뷰를 제미나이로 라벨링 (이미 받은 건 gemini_cache.csv에서 재사용)"""
    done = pd.DataFrame(columns=["id", "gemini_label", "gemini_reason"])
    if os.path.exists(GEMINI_CACHE):
        done = pd.read_csv(GEMINI_CACHE, encoding="utf-8-sig")
    todo = df[~df["id"].isin(done["id"])]

    if len(todo) and not ASK_GEMINI:
        print(f"ASK_GEMINI=False → 새로 묻지 않고 받아둔 제미나이 답 {len(done)}개만 사용")
    if len(todo) and ASK_GEMINI:
        client, models, config, Item = gemini_setup()
        state = {"models": models, "i": 0}
        print(f"제미나이({models[0]}) 라벨링: 전체 {len(df)}개 중 남은 {len(todo)}개")
        for start in range(0, len(todo), BATCH):
            rows = todo.iloc[start:start + BATCH]
            want = set(rows["id"])
            try:
                answer = gemini_ask(client, state, config, Item, rows)
            except DailyLimit:
                print("⏸ 오늘 무료 한도를 다 썼어요. 지금까지 받은 것만 반영할게요."
                      " (내일 오후 4~5시 이후 다시 실행하면 이어서 해요)")
                break
            got = [r for r in answer if r[0] in want and r[1] in (0, 1, 2, 9)]
            out = pd.DataFrame(got, columns=["id", "gemini_label", "gemini_reason"]).drop_duplicates("id")
            out.to_csv(GEMINI_CACHE, mode="a", header=not os.path.exists(GEMINI_CACHE),
                       index=False, encoding="utf-8-sig")
            print(f"  {min(start + BATCH, len(todo))}/{len(todo)} 완료")
            time.sleep(WAIT)
        done = pd.read_csv(GEMINI_CACHE, encoding="utf-8-sig")

    done = done.drop_duplicates("id", keep="last")
    missing = len(set(df["id"]) - set(done["id"]))
    if missing and not KEEP_OLD_LABEL:
        raise SystemExit(f"⏸ 제미나이 답이 빠진 리뷰가 {missing}개 있어요. 한 번 더 실행하면 그것만 다시 물어봐요.")
    if missing:
        print(f"제미나이 답이 있는 {len(df) - missing}개만 바꾸고, 나머지 {missing}개는 기존 label 유지")
    return df.merge(done, on="id", how="left")


# ═════════════════ 확인용: 효과를 말하는 문장만 뽑기 ═════════════════
EFFECT_WORDS = re.compile(
    r"(효과|변화|빠졌|빠지|빠짐|감량|kg|키로|킬로|체중|체지방|붓기|식욕|"
    r"줄었|줄어|개선|좋아졌|좋아짐|좋아지|나아|사라|없어졌|없어지|나았|났어|났다|자라|굵어|"
    r"완치|치료|진정|흉터|트러블|여드름|뾰루지|머리카락|모발|두피|탈모|"
    r"변비|배변|쾌변|화장실|속이|장\s*건강|"
    r"만에|개월|주일|일주일|한\s*달|두\s*달|부작용|무조건|누구나|기적|인생템|신세계)")
RESULT_WORDS = re.compile(r"(빠졌|빠짐|줄었|좋아졌|좋아짐|사라|없어졌|나았|났어|났다|완치|굵어|효과\s*(봤|있|최고|대박))")
NUMBER = re.compile(r"\d+\s*(kg|키로|킬로|cm|일|주|개월|달|%)")


def key_sentences(text, max_n=6, max_len=150):
    """효과 문장에 점수를 매겨 상위 몇 개를 원래 순서대로"""
    text = clean(text)
    sents = [x.strip() for x in re.split(r"(?<=[.!?~])\s+|(?<=[요다죠음함])\s+", text) if len(x.strip()) >= 8]
    scored = []
    for i, x in enumerate(sents):
        score = len(set(EFFECT_WORDS.findall(x))) + 3 * len(RESULT_WORDS.findall(x)) + 2 * len(NUMBER.findall(x))
        if score > 0:
            scored.append((score, i, x))
    if not scored:
        return "\n".join("• " + x[:max_len] for x in sents[:2])
    top = sorted(sorted(scored, key=lambda t: -t[0])[:max_n], key=lambda t: t[1])
    return "\n".join("• " + x[:max_len] for _, _, x in top)


# ═════════════════ 실행 ═════════════════
def read_csv_any(path):
    """엑셀에서 저장하면 인코딩이 cp949로 바뀌는 경우가 있어서 둘 다 시도"""
    for enc in ["utf-8-sig", "cp949"]:
        try:
            return pd.read_csv(path, encoding=enc)
        except UnicodeDecodeError:
            continue
    raise ValueError(f"{path} 인코딩을 읽을 수 없어요")


def read_gold(df):
    """gold_sheet.xlsx 읽기 (저장·수정 안 함). 제목이 다르면 다른 글이니 제외"""
    if not os.path.exists(GOLD_XLSX):
        return pd.DataFrame()
    try:
        gold = pd.read_excel(GOLD_XLSX)
    except Exception:
        print(f"({GOLD_XLSX}를 읽지 못했어요. 엑셀에서 닫고 다시 실행하세요.)")
        return pd.DataFrame()
    gold["human_label"] = pd.to_numeric(gold["human_label"], errors="coerce")
    gold = gold[gold["human_label"].isin([0, 1, 2, 9])].copy()
    gold["human_label"] = gold["human_label"].astype(int)
    # 안전장치: 같은 row_id인데 제목이 다르면(파일 순서가 바뀐 경우) 반영하지 않음
    titles = df.set_index("id")["title"].astype(str).str.strip()
    same = gold["row_id"].map(titles) == gold["title"].astype(str).str.strip()
    if (~same).any():
        print(f"⚠️ gold_sheet {(~same).sum()}개는 제목이 최종 파일과 달라서 반영하지 않았어요.")
    return gold[same]


def main():
    df = read_csv_any(INPUT_CSV)
    if "label" in df.columns:                          # 이미 label이 붙어 있으면 기존 값으로 보관
        df = df.rename(columns={"label": "old_label"})
    df["title"] = df["title"].fillna("")
    df["text"] = df["text"].fillna("")
    df["id"] = df.index

    # 1) 규칙 판단 (항상 실행 → 비교용)
    df = pd.concat([df, df.apply(analyze, axis=1)], axis=1)
    full = df["title"] + " " + df["text"]
    df["is_sponsored"] = full.str.contains(SPONSOR, regex=True).astype(int)

    # 2) 최종 label 정하기
    if USE_GEMINI:
        df = gemini_label_all(df)
        has_gemini = df["gemini_label"].notna()
        if KEEP_OLD_LABEL and "old_label" in df.columns:
            df["label"] = df["gemini_label"].fillna(df["old_label"]).astype(int)   # 제미나이 답 없으면 기존 값
        else:
            df["label"] = df["gemini_label"].fillna(df["rule_label"]).astype(int)
        df["gemini_reason"] = df["gemini_reason"].fillna("")
        df["review_reason"] = ""
        df.loc[has_gemini & (df["label"] == 9), "review_reason"] = "제미나이: 무관/판단불가"
        df.loc[~has_gemini & (df["label"] == 9), "review_reason"] = "기존 label 9"
        print(f"\n제미나이 판단 적용: {has_gemini.sum()}개 / 기존 label 유지: {(~has_gemini).sum()}개")
    else:
        df["gemini_reason"] = ""
        df["review_reason"] = df["rule_review_reason"]
        df["label"] = df["rule_label"].where(df["review_reason"] == "", 9)

    # 2-1) 내가 직접 판단한 gold_sheet.xlsx 반영 (최우선, 파일은 읽기만 함)
    gold = read_gold(df)
    df["human_checked"] = 0
    if USE_GOLD and len(gold):
        hl = gold.set_index("row_id")["human_label"]
        df.loc[df["id"].isin(hl.index), "label"] = df["id"].map(hl)
        df.loc[df["id"].isin(hl.index), "human_checked"] = 1
        df["label"] = df["label"].astype(int)
        print(f"gold_sheet의 직접 판단 {len(hl)}개를 최종 label에 반영")
    df["need_review"] = (df["label"] == 9).astype(int)

    cols = ["source", "category", "keyword", "title", "text", "author", "date", "url",
            "label", "gemini_reason", "rule_label", "matched_patterns", "is_sponsored",
            "need_review", "review_reason", "id"]
    df[cols].to_csv(OUTPUT_CSV, index=False, encoding="utf-8-sig")

    # 3) 직접 확인할 리뷰만 엑셀로 (예전 파일은 backup 폴더에 보관)
    if os.path.exists(REVIEW_XLSX):
        os.makedirs("backup", exist_ok=True)
        stamp = time.strftime("%m%d_%H%M")
        os.replace(REVIEW_XLSX, os.path.join("backup", f"review_list_{stamp}.xlsx"))
    rv = df[df["label"].isin(REVIEW_LABELS) & (df["human_checked"] == 0)].copy()   # 이미 직접 본 건 제외
    rv["key_sentences"] = rv["text"].map(key_sentences)
    rv["text"] = rv["text"].str[:3000]
    rv = rv.rename(columns={"rule_label": "rule_guess"})
    rv[["id", "category", "label", "gemini_reason", "rule_guess", "title",
        "key_sentences", "url", "text"]].to_excel(REVIEW_XLSX, index=False)

    # 4) 결과 출력
    print("\n카테고리별 label 개수 (0=정상, 1=과장, 2=오인, 9=무관/판단불가)")
    print(pd.crosstab(df["category"], df["label"]))
    if USE_GEMINI:
        gm = df[df["gemini_label"].notna()]
        print(f"\n[제미나이가 판단한 {len(gm)}개: 규칙 판단(세로) vs 제미나이 판단(가로)]")
        print(pd.crosstab(gm["rule_label"], gm["gemini_label"].astype(int), margins=True, margins_name="합계"))

    if len(gold):
        g = gold.merge(df[["id", "rule_label", "gemini_label"]], left_on="row_id", right_on="id")
        print(f"\n[내가 직접 판단한 {len(g)}개 기준 일치율]")
        print(f"  규칙    : {(g['rule_label'] == g['human_label']).mean():.0%}")
        gg = g[g["gemini_label"].notna()]
        if len(gg):
            print(f"  제미나이: {(gg['gemini_label'] == gg['human_label']).mean():.0%} (제미나이가 판단한 {len(gg)}개 중)")

    print(f"\n확인용 리뷰(label {REVIEW_LABELS}): {len(rv)}개 / 전체 {len(df)}개 → {REVIEW_XLSX}")
    print(f"저장: {OUTPUT_CSV}")


if __name__ == "__main__":
    main()
