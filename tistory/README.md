# 건강기능식품·화장품 후기 과장/의약품 오인 표현 탐지 – 데이터 수집

티스토리 블로그 후기를 수집해 과장 표현("15kg 빠졌어요")과 의약품 오인 표현("탈모 나았어요")을 찾는다.

## 폴더 구조
```
data_Crolling_Project/
├─ tistory/
│  └─ tistoryCrawler.py              # 티스토리 후기 동적 크롤러
├─ data/
│  ├─ tistory_diet.csv               # 사용후기 (분석용)
│  ├─ tistory_hairloss.csv
│  ├─ tistory_acne.csv
│  └─ tistory_probiotics.csv
└─ requirements.txt
```

## 실행
```
pip install -r requirements.txt
cd tistory
python tistoryCrawler.py
```
- 파일 맨 위 `TEST = True`: 첫 검색어로 후기 5개만 수집해서 `data/tistory_test.csv`로 저장
- `TEST = False`: 검색어 4개 × 후기 최대 50개 수집

## 검색어
| category | keyword |
|---|---|
| diet | 다이어트 보조제 후기 |
| hairloss | 탈모샴푸 후기 |
| acne | 여드름 화장품 후기 |
| probiotics | 유산균 후기 |

## 컬럼
| 컬럼 | 설명 |
|---|---|
| source | tistory |
| category | diet / hairloss / acne / probiotics |
| keyword | 검색어 |
| title | 글 제목 |
| text | 본문 |
| author | 블로그 이름 |
| date | 작성일 (YYYY-MM-DD) |
| url | 글 주소 |

인코딩: utf-8-sig (엑셀에서 한글 정상 표시)

## 사용후기 필터
검색 결과에는 '순위', '고르는 기준 5가지', '성분·차이 정리' 같은 정보글도 섞여 있다. 그래서 크롤러가 점수를 매겨 실제 사용후기만 남긴다.
- **경험 점수**: "먹어봤", "써보니", "저는", "3개월째", "내돈내산", "~더라고요" 같은 직접 경험 표현이 몇 종류 나오는지
- **정보 점수**: 제목의 "순위·비교·정리·기준"과 본문의 "정리해 드릴게요·알아보겠습니다·목차" 같은 정보글 표현이 몇 종류 나오는지
- **경험 점수가 3 이상이고 정보 점수보다 크면** 후기로 남긴다
- "직접 먹어본 체험담이 아닙니다"처럼 체험담이 아니라고 직접 밝힌 글은 무조건 제외한다
- 글 60개로 직접 확인해 보니 약 95%가 맞게 분류됐다.

참고: 쿠팡 파트너스나 체험단처럼 협찬을 받고 쓴 후기도 사용후기이므로 남긴다. 과장 표현이 많이 나올 수 있는 대상이라 분석에 필요하다.
