"""9(무관·애매)를 Gemini로 다시 판별하고, 무관을 뺀 학습용 파일을 만든다.
gemini_label.py, youtube_common.csv와 같은 폴더에서 실행:
    $env:GEMINI_API_KEY="키"
    python gemini_second.py
결과: youtube_final.csv (전체), train.csv (9 제외, 학습용). 멈추면 다시 실행하면 이어서 함.
"""
import os, time
import pandas as pd
from gemini_label import ask, BATCH, WAIT, MODEL

CACHE = "second_cache.csv"
COLUMNS = ["id", "source", "category", "title", "text", "label"]


def main():
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise SystemExit("GEMINI_API_KEY 환경변수를 설정하세요.")
    df = pd.read_csv("youtube_labeling2.csv", encoding="utf-8-sig")
    done = {}
    if os.path.exists(CACHE):
        c = pd.read_csv(CACHE, encoding="utf-8-sig")
        done = dict(zip(c.id.astype(str), c.label))

    todo = [i for i in df.index[df.label == 9] if str(df.id[i]) not in done]
    print(f"다시 판별할 댓글 {len(todo)}개 / 모델 {MODEL}")
    for start in range(0, len(todo), BATCH):
        part = todo[start:start + BATCH]
        answer = ask([{"id": int(i), "title": str(df.title[i])[:80], "comment": str(df.text[i])[:500]}
                      for i in part], key)
        if answer is None:
            raise SystemExit("계속 실패합니다. 하루 한도일 수 있으니 나중에 다시 실행하세요.")
        for a in answer:
            if a.get("id") in part and a.get("label") in (0, 1, 2, 9):
                done[str(df.id[a["id"]])] = a["label"]
        pd.DataFrame(done.items(), columns=["id", "label"]).to_csv(CACHE, index=False, encoding="utf-8-sig")
        print(f"  {min(start + BATCH, len(todo))}/{len(todo)}")
        time.sleep(WAIT)

    missing = sum(str(df.id[i]) not in done for i in df.index[df.label == 9])
    if missing:
        raise SystemExit(f"{missing}개가 빠졌습니다. 다시 실행하세요.")
    df["label"] = [done.get(str(i), v) if v == 9 else v for i, v in zip(df.id, df.label)]
    df["label"] = df.label.astype(int)
    df[COLUMNS].to_csv("youtube_final.csv", index=False, encoding="utf-8-sig")
    train = df[df.label != 9]
    train[COLUMNS].to_csv("train.csv", index=False, encoding="utf-8-sig")
    print(df.label.value_counts().sort_index().to_string())
    print(f"train.csv {len(train)}행, 오인 우려(1·2) {train.label.isin([1, 2]).mean():.1%}")


if __name__ == "__main__":
    main()
