"""댓글 분류 모델 학습·평가 (TF-IDF + 로지스틱 회귀) - 80/20 분할 후 train.csv/test.csv 저장

준비: pip install scikit-learn pandas matplotlib
실행: python logistic_model.py merged_reviews_updated.csv        (칸: text, label 필요)
      python logistic_model.py merged_reviews_updated.csv multi  (0/1/2 세 분류. 기본은 0 vs 오인우려(1+2))
결과: train.csv, test.csv (코랩 사전학습 모델에도 똑같이 사용), results.txt, confusion_matrix.png, top_words.png, errors.csv
"""
import sys, platform
import numpy as np, pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report, confusion_matrix, f1_score
from sklearn.model_selection import StratifiedKFold, train_test_split
from sklearn.dummy import DummyClassifier

plt.rcParams["font.family"] = {"Windows": "Malgun Gothic", "Darwin": "AppleGothic"}.get(platform.system(), "NanumGothic")
plt.rcParams["axes.unicode_minus"] = False
SEED = 42

path = sys.argv[1] if len(sys.argv) > 1 else "merged_reviews_updated.csv"
multi = len(sys.argv) > 2 and sys.argv[2] == "multi"
df = pd.read_csv(path, encoding="utf-8-sig")
df["label"] = pd.to_numeric(df["label"], errors="coerce")
df = df[df.label.isin([0, 1, 2])].dropna(subset=["text"]).drop_duplicates("text").reset_index(drop=True)
df["text"] = df.text.astype(str).str.lstrip("'")
df["y"] = df.label.astype(int) if multi else (df.label >= 1).astype(int)
names = ["0 일반", "1 단정·과장", "2 치료·약대체"] if multi else ["0 일반", "오인우려(1+2)"]

out = []
def log(*a):
    s = " ".join(str(x) for x in a); print(s); out.append(s)

log(f"데이터 {len(df)}개, 분류: {'3분류' if multi else '2분류'}")
log("라벨 분포:", df.y.value_counts().sort_index().to_dict())
if "source" in df: log("사이트별:", df.source.value_counts().to_dict())
if df.y.value_counts().min() < 10:
    log("주의: 가장 적은 분류가 10개 미만이라 결과가 불안정합니다. 2분류를 권장합니다.")

def vec():
    # 한국어는 띄어쓰기·어미 변화가 많아 글자 n-gram이 형태소 분석 없이도 잘 작동
    return TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), min_df=2, sublinear_tf=True)

def model():
    return LogisticRegression(max_iter=2000, class_weight="balanced")

tr_idx, te_idx = train_test_split(df.index, test_size=0.2, stratify=df.y, random_state=SEED)
cols = [c for c in ["id", "source", "category", "text", "label", "y"] if c in df]
df.loc[tr_idx, cols].to_csv("train.csv", index=False, encoding="utf-8-sig")
df.loc[te_idx, cols].to_csv("test.csv", index=False, encoding="utf-8-sig")
X_tr, X_te, y_tr, y_te = df.text[tr_idx], df.text[te_idx], df.y[tr_idx], df.y[te_idx]
v = vec(); A = v.fit_transform(X_tr); B = v.transform(X_te)
clf = model().fit(A, y_tr); pred = clf.predict(B)

base = DummyClassifier(strategy="most_frequent").fit(A, y_tr).predict(B)
log("\n[기준선: 항상 다수 분류로 찍기] 정확도 %.3f, macro-F1 %.3f" % ((base == y_te).mean(), f1_score(y_te, base, average="macro", zero_division=0)))
log("[로지스틱 회귀]            정확도 %.3f, macro-F1 %.3f" % ((pred == y_te).mean(), f1_score(y_te, pred, average="macro")))
log("\n" + classification_report(y_te, pred, target_names=names[:len(set(y_te))] if len(set(y_te)) == len(names) else None, zero_division=0))

# 5겹 교차검증: 데이터가 적을 때 한 번 나눈 결과만 믿지 않기 위해
k = min(5, df.y.value_counts().min())
if k >= 2:
    scores = []
    for a, b in StratifiedKFold(k, shuffle=True, random_state=SEED).split(df.text, df.y):
        vv = vec(); m = model().fit(vv.fit_transform(df.text[a]), df.y[a])
        scores.append(f1_score(df.y[b], m.predict(vv.transform(df.text[b])), average="macro"))
    log(f"{k}겹 교차검증 macro-F1: 평균 {np.mean(scores):.3f} (±{np.std(scores):.3f})")

cm = confusion_matrix(y_te, pred)
fig, ax = plt.subplots(figsize=(4.5, 4))
ax.imshow(cm, cmap="Blues")
labels = names if len(names) == cm.shape[0] else list(range(cm.shape[0]))
ax.set_xticks(range(len(labels)), labels, rotation=20); ax.set_yticks(range(len(labels)), labels)
ax.set_xlabel("모델 예측"); ax.set_ylabel("실제 라벨"); ax.set_title("혼동행렬")
for i in range(cm.shape[0]):
    for j in range(cm.shape[1]):
        ax.text(j, i, cm[i, j], ha="center", va="center", color="white" if cm[i, j] > cm.max() / 2 else "black")
fig.tight_layout(); fig.savefig("confusion_matrix.png", dpi=200); plt.close(fig)

# 오인우려 쪽으로 가중치가 큰 단어
words = np.array(v.get_feature_names_out())
coef = clf.coef_[-1] if multi else clf.coef_[0]
idx = np.argsort(coef)[-15:]
fig, ax = plt.subplots(figsize=(5, 4.5))
ax.barh(words[idx], coef[idx], color="#c0504d")
ax.set_title("오인 우려로 분류할 때 중요한 표현" if not multi else "라벨 2로 분류할 때 중요한 표현")
fig.tight_layout(); fig.savefig("top_words.png", dpi=200); plt.close(fig)

err = pd.DataFrame({"text": X_te.values, "actual": y_te.values, "pred": pred})
err[err.actual != err.pred].to_csv("errors.csv", index=False, encoding="utf-8-sig")
log(f"\n틀린 댓글 {int((err.actual != err.pred).sum())}개 → errors.csv (오분류 원인 분석에 사용)")

# 사이트·분류별 오인우려 비율
if "source" in df:
    log("\n[사이트별 오인우려 비율]"); log((df.assign(flag=df.label >= 1).groupby("source").flag.agg(["mean", "size"])).round(3).to_string())
if "category" in df:
    log("\n[분류별 오인우려 비율]"); log((df.assign(flag=df.label >= 1).groupby("category").flag.agg(["mean", "size"])).round(3).to_string())

open("results.txt", "w", encoding="utf-8").write("\n".join(out))
print("\n저장: train.csv, test.csv, results.txt, confusion_matrix.png, top_words.png, errors.csv")