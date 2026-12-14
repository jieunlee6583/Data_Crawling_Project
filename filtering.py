import pandas as pd
import re

# 1. 원본 데이터 로드
df = pd.read_csv('youtube_reviews_dataset.csv')

def rule_based_prelabel(row):
    text = str(row['content']).strip()
    
    # 한글/영문/숫자만 남긴 텍스트
    clean_text = re.sub(r'[^\w\s가-힣]', '', text).strip()
    
    # [Step 1] 확실한 '9' (제품과 무관: 이모티콘, 공지, 단순 인사/반응)
    if len(clean_text) == 0:
        return 9, '이모티콘/특수문자만 존재'
    
    irrelevant_patterns = [
        r'^(1등|일등|구독|좋아요|알림|감사합니다|고맙습니다|잘\s*봤습니다|잘봤습니다|영상\s*감사|꿀잼|재밌|웃겨|귀여|예쁘|이쁘|멋있|화이팅|파이팅|응원)[!.~ㅋㅎㅠㅜ\s]*$',
        r'영상에\s*오타가\s*있어\s*수정합니다',
        r'^(인정|공감|최고|대박|헐|와|ㅋㅋ+|ㅎㅎ+|ㅠㅠ+|ㅜㅜ+)[!.~ㅋㅎㅠㅜ\s]*$'
    ]
    for pat in irrelevant_patterns:
        if re.match(pat, text):
            return 9, '단순 반응/영상 감상/공지'
            
    # 6글자 이하 초단문 중 제품/건강 핵심 단어가 없는 경우
    health_keywords = ['약', '살', '변비', '유산균', '효과', '부작용', '위고비', '가격', '성분', '후기', '체중', '다이어트']
    if len(clean_text) <= 6 and not any(k in text for k in health_keywords):
        return 9, '초단문 일반 반응'

    # [Step 2] 질문형 문장 예외 처리 -> 1, 2 오분류 방지를 위해 API 판별 대상으로 넘김
    is_question = ('?' in text) or bool(re.search(r'(나요|가요|까요|인가요|할까요|되나요|있나요|없나요|궁금|추천해|알려주)[?!.\s]*$', text))
    if is_question:
        return None, '질문형 -> API 판별 필요'

    # [Step 3] '2' 후보 (질병 치료·약 대체)
    disease_keywords = r'(질염|아토피|당뇨|고혈압|우울증|불면증|역류성\s*식도염|위염|장염|대장염|갑상선|다낭성|비염|천식|암|염증|질환|병)'
    cure_keywords = r'(완치|치료|나았|낫게|고쳤|고쳐|없어졌|사라졌|해결됐|탈출)'
    med_replace = r'(약\s*끊|병원\s*약\s*대신|처방약\s*대신|약\s*안\s*먹고)'
    
    if re.search(med_replace, text):
        return 2, '의약품 대체/중단 언급 (검수 권장)'
    if re.search(disease_keywords, text) and re.search(cure_keywords, text):
        return 2, '질병 치료/완치 언급 (검수 권장)'
    if re.search(r'(완치|치료제|치료\s*효과)', text):
        return 2, '치료/완치 키워드 포함 (검수 권장)'

    # [Step 4] '1' 후보 (단정·과장)
    exaggeration_patterns = [
        r'(무조건\s*(빠짐|빠져|감량|효과|성공|추천))',
        r'(100%\s*(효과|감량|성공|빠))',
        r'(한\s*달|1달|일주일|1주일|2주|이주|단기간).{0,15}(10kg|10키로|15kg|15키로|20kg|20키로).{0,10}(빠졌|감량|뺐)',
        r'(먹기만\s*하면|운동\s*안\s*해도|식단\s*안\s*해도).{0,15}(살\s*빠|감량|빠짐|빠져)',
        r'(부작용\s*(전혀|하나도|절대)\s*없)',
        r'(기적의|만능|살\s*쏙\s*빠짐)'
    ]
    for pat in exaggeration_patterns:
        if re.search(pat, text):
            return 1, '단정/과장 표현 의심 (검수 권장)'

    # 나머지는 문맥 파악을 위해 미분류(NaN) 상태로 남김
    return None, 'API 판별 필요'

# 2. 함수 적용
results = df.apply(rule_based_prelabel, axis=1)
df['label'] = [r[0] for r in results]
df['rule_note'] = [r[1] for r in results]

# 정수형 변환 (NaN 유지)
df['label'] = df['label'].astype('Int64')

# 3. 결과 요약 출력 및 저장
print("=== 1차 룰 기반 라벨 분포 ===")
print(df['label'].value_counts(dropna=False))
print("\n=== 세부 분류 사유 ===")
print(df['rule_note'].value_counts())

df.to_csv('youtube_reviews_prelabeled.csv', index=False, encoding='utf-8-sig')
print("\n저장 완료: youtube_reviews_prelabeled.csv")