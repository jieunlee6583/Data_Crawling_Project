"""
라벨링용 엑셀 시트 만들기

naver_blog_flagged.csv에서 카테고리마다
  - 규칙에 걸린 글(rule_flag=1) 최대 75개
  - 안 걸린 글(rule_flag=0) 최대 75개
를 무작위로 뽑아 labeling_sheet.xlsx로 저장한다.

※ 라벨링할 때 규칙 결과가 보이면 판단이 따라가게 되므로(편향),
  시트에는 rule_flag / matched_patterns를 넣지 않는다.
  나중에 id로 다시 합쳐서 규칙 vs 사람 정답을 비교한다.

준비: pip install openpyxl
"""

import pandas as pd

INPUT_CSV = "naver_blog_flagged.csv"
OUTPUT_XLSX = "labeling_sheet.xlsx"
PER_GROUP = 25          # 카테고리별, 걸린 글/안 걸린 글 각각 몇 개씩
SEED = 42               # 같은 숫자면 매번 똑같이 뽑힘

def read_csv_any(path):
    """엑셀에서 저장하면 인코딩이 cp949로 바뀌는 경우가 있어서 둘 다 시도"""
    for enc in ["utf-8-sig", "cp949"]:
        try:
            return pd.read_csv(path, encoding=enc)
        except UnicodeDecodeError:
            continue
    raise ValueError(f"{path} 인코딩을 읽을 수 없어요")


df = read_csv_any(INPUT_CSV)
df["id"] = df.index     # 원본 행 번호 = 나중에 합칠 때 쓰는 열쇠

parts = []
for (cat, flag), g in df.groupby(["category", "rule_flag"]):
    parts.append(g.sample(n=min(PER_GROUP, len(g)), random_state=SEED))
sample = pd.concat(parts).sample(frac=1, random_state=SEED)   # 순서 섞기

sheet = sample[["id", "category", "title", "text", "url"]].copy()
sheet["text"] = sheet["text"].astype(str).str[:3000]   # 엑셀 칸에 너무 긴 글 방지
sheet["label"] = ""     # 1 = 오인유도, 0 = 정상, 2 = 애매함
sheet["memo"] = ""      # 판단 이유 (선택)

sheet.to_excel(OUTPUT_XLSX, index=False)
print(sample.groupby(["category", "rule_flag"]).size().unstack(fill_value=0))
print(f"\n총 {len(sheet)}개 → {OUTPUT_XLSX}")