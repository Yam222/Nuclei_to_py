"""
<Evaluator>
템플릿에 정의된 검증 규칙과 웹서버 응답 데이터를 받아서
각 매처 함수를 실행하고 and 또는 or 조건에 따라 취약점 발견 여부를  최종 종합 판정하는 역할.
"""

from .matcher import MATCH_FUNCTIONS
from .models import MatcherRule
from .response_adapter import ResponseData
from .result import MatchResult


class Evaluator:
    def evaluate(
        self,
        rules: list[MatcherRule],
        response_data: ResponseData,
        match_functions: dict | None = None
    ) -> MatchResult:
        results = []
        matched_rule_types = []

        # 별도의 함수 목록을 전달하지 않으면 matcher.py의 기본 목록을 사용
        if match_functions is None:
            match_functions = MATCH_FUNCTIONS

        # 1. 룰이 아예 없으면 매칭 실패 처리
        if not rules:
            return MatchResult(
                is_matched=False,
                matched_rules=[],
                log="No rules provided for evaluation."
            )

        # 2. 매처 목록 순회 및 개별 실행
        for rule in rules:
            rule_type = rule.type.value
            match_func = match_functions.get(rule_type)

            # 지원하지 않는 룰 타입일 경우 예외 처리
            if not match_func:
                raise ValueError(f"지원하지 않는 룰 타입입니다: {rule.type}")

            # 개별 매처 실행 결과 받기
            result = match_func(rule, response_data)

            # 결과가 객체 형태든 불리언이든 유연하게 처리
            is_success = result.success if hasattr(result, 'success') else bool(result)

            results.append(is_success)

            if is_success:
                matched_rule_types.append(rule_type)

        # 3. 룰에 지정된 condition("and" / "or")에 따른 동적 종합 판정
        condition = getattr(rules[0], 'condition', 'or').lower()

        if condition == "and":
            is_matched = all(results)
        elif condition == "or":
            is_matched = any(results)
        else:
            is_matched = any(results)

        # 4. 최종 MatchResult 생성 반환
        return MatchResult(
            is_matched=is_matched,
            matched_rules=matched_rule_types,
            log=f"Evaluated {len(rules)} rules with condition '{condition}'. Result: {is_matched}"
        )
