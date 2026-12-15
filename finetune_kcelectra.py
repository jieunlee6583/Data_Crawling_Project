"""사전학습 한국어 모델(KcELECTRA) 미세조정 - 구글 코랩용

[코랩 사용법]
1) colab.research.google.com → 새 노트북 → 런타임 → 런타임 유형 변경 → T4 GPU
2) 왼쪽 폴더 아이콘에 train.csv, test.csv 업로드 (logistic_model.py가 만든 파일, 칸: text, y)
3) 첫 셀에:   !pip install -q transformers datasets accelerate
4) 둘째 셀에 이 파일 내용을 전부 붙여넣고 실행
결과: 화면에 정밀도/재현율/F1 출력, kc_results.txt, kc_test_pred.csv, kc_confusion.png
"""
import numpy as np, pandas as pd, torch
from torch import nn
from datasets import Dataset
from transformers import (AutoTokenizer, AutoModelForSequenceClassification,
                          Trainer, TrainingArguments)
from sklearn.metrics import classification_report, confusion_matrix, f1_score

MODEL = "beomi/KcELECTRA-base"   # 안 열리면 허깅페이스에서 'KcELECTRA' 검색해서 이름 교체
MAX_LEN = 256                    # 긴 블로그 글은 앞 256토큰만 사용
EPOCHS = 4
SEED = 42

tr = pd.read_csv("train.csv"); te = pd.read_csv("test.csv")
tr["text"] = tr.text.astype(str); te["text"] = te.text.astype(str)
labels_tr = tr.y.astype(int).values
n_cls = int(max(tr.y.max(), te.y.max())) + 1

tok = AutoTokenizer.from_pretrained(MODEL)
def enc(df):
    d = Dataset.from_dict({"text": df.text.tolist(), "labels": df.y.astype(int).tolist()})
    return d.map(lambda b: tok(b["text"], truncation=True, max_length=MAX_LEN), batched=True)
ds_tr, ds_te = enc(tr), enc(te)

# 오인우려 글이 적으므로 적은 쪽 오답에 더 큰 벌점을 준다 (클래스 가중치)
cnt = np.bincount(labels_tr, minlength=n_cls)
w = torch.tensor(len(labels_tr) / (n_cls * np.maximum(cnt, 1)), dtype=torch.float)

class WTrainer(Trainer):
    def compute_loss(self, model, inputs, return_outputs=False, **kwargs):
        labels = inputs.pop("labels")
        out = model(**inputs)
        loss = nn.CrossEntropyLoss(weight=w.to(out.logits.device))(out.logits, labels)
        return (loss, out) if return_outputs else loss

model = AutoModelForSequenceClassification.from_pretrained(MODEL, num_labels=n_cls)
args = TrainingArguments(
    output_dir="kc_out", num_train_epochs=EPOCHS, per_device_train_batch_size=16,
    per_device_eval_batch_size=32, learning_rate=3e-5, weight_decay=0.01,
    warmup_ratio=0.1, seed=SEED, save_strategy="no", logging_steps=20,
    report_to="none", fp16=torch.cuda.is_available())
trainer = WTrainer(model=model, args=args, train_dataset=ds_tr, tokenizer=tok)
trainer.train()

pred = trainer.predict(ds_te).predictions.argmax(-1)
y = te.y.astype(int).values
names = ["0 일반", "오인우려(1+2)"] if n_cls == 2 else ["0 일반", "1 단정·과장", "2 치료·약대체"]
rep = classification_report(y, pred, target_names=names, zero_division=0)
res = f"[KcELECTRA] 정확도 {(pred == y).mean():.3f}, macro-F1 {f1_score(y, pred, average='macro'):.3f}\n\n{rep}"
print(res); open("kc_results.txt", "w", encoding="utf-8").write(res)

te.assign(pred=pred).to_csv("kc_test_pred.csv", index=False, encoding="utf-8-sig")

import matplotlib.pyplot as plt
cm = confusion_matrix(y, pred)
fig, ax = plt.subplots(figsize=(4.5, 4)); ax.imshow(cm, cmap="Blues")
ax.set_xticks(range(n_cls), names, rotation=20); ax.set_yticks(range(n_cls), names)
ax.set_xlabel("predicted"); ax.set_ylabel("actual")
for i in range(n_cls):
    for j in range(n_cls):
        ax.text(j, i, cm[i, j], ha="center", va="center")
fig.tight_layout(); fig.savefig("kc_confusion.png", dpi=200)
