"""
라벨: 0 = 정상, 1 = 과장, 2 = 의약품 오인, 9 = 애매
"""

import os

import pandas as pd

LABEL_CSV = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "tistory_labeling.csv")


def main():
    df = pd.read_csv(LABEL_CSV, encoding="utf-8-sig")
    counts = df["label"].value_counts().reindex([0, 1, 2, 9], fill_value=0)

    print("전체 %d개  ->  0(정상) %d개, 1(과장) %d개, 2(오인) %d개, 9(애매) %d개"
          % (len(df), counts[0], counts[1], counts[2], counts[9]))
    print(pd.crosstab(df["category"], df["label"]).reindex(columns=[0, 1, 2, 9], fill_value=0))


if __name__ == "__main__":
    main()
