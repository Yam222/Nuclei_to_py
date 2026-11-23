"""
<result>
Evaluator가 검증 끝낸 결과물을 담아두는 데이터 구조.
취약점을 찾았는지, 어떤 룰을 통과했는지, 어떤 로그가 있는지 포함.
"""

from pydantic import BaseModel
from typing import List

class MatchResult(BaseModel):
    is_matched: bool        # 최종 취약점 발견 여부 (True / False)
    matched_rules: List[str] # 성공한 규칙 타입 목록 (예: ['status', 'word'])
    log: str                # 상세 검증 로그
