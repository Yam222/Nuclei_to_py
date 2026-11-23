# ---------------------------------------------------------
# Matcher 데이터 모델 및 검증
#
# 역할:
# - 스캐너가 지원하는 Matcher 종류를 정의한다.
# - Matcher 규칙과 검사값을 MatcherRule 객체에 저장한다.
# - 각 Matcher에 필요한 설정값이 올바른지 검증한다.
#
# 현재 검증을 구현한 Matcher:
# - status
# - word
# - size
# - regex
# ---------------------------------------------------------

# 데이터 저장용 클래스를 간단하게 만들기 위해 사용한다.
from dataclasses import dataclass, field

# Matcher 종류를 정해진 값으로 제한하기 위해 사용한다.
from enum import Enum

# condition에 "or" 또는 "and"만 사용할 수 있도록 표시한다.
from typing import Literal

# 정규표현식 문법을 검사하기 위해 사용한다.
import re


# 스캐너가 지원하는 Matcher 종류를 정의한다.
class MatcherType(str, Enum):
    WORD = "word"        # 응답에서 특정 문자열을 검사한다.
    REGEX = "regex"      # 정규표현식으로 응답 내용을 검사한다.
    BINARY = "binary"    # 16진수로 표현된 바이너리 패턴을 검사한다.
    STATUS = "status"    # HTTP 상태 코드를 검사한다.
    SIZE = "size"        # 응답 데이터의 크기를 검사한다.
    DSL = "dsl"          # DSL 조건식을 사용하여 응답을 검사한다.
    XPATH = "xpath"      # XPath 표현식으로 HTML/XML 내용을 검사한다.
    LLM = "llm"          # 프로젝트에서 추가한 사용자 정의 Matcher다.


# Matcher 규칙과 검사값을 하나의 객체로 저장한다.
@dataclass
class MatcherRule:
    # 기본 정보
    # 현재 규칙에서 실행할 Matcher 종류다.
    type: MatcherType
    # status Matcher에서 허용할 HTTP 상태 코드 목록이다.
    status: list[int] = field(default_factory=list)
    # word Matcher에서 찾을 문자열 목록이다.
    words: list[str] = field(default_factory=list)
    # 하나의 Matcher 안에 여러 검사값이 있을 때 적용할 조건이다.
    condition: Literal["or", "and"] = "or"
    # 검사할 응답 부분이다. 예: body, header, all
    part: str = ""
    # True이면 원래 검사 결과를 반대로 뒤집는다.
    negative: bool = False

    # Matcher별 검사값
    # size Matcher에서 허용할 응답 크기 목록이다.
    size: list[int] = field(default_factory=list)
    # regex Matcher에서 사용할 정규표현식 목록이다.
    regex: list[str] = field(default_factory=list)
    # binary Matcher에서 사용할 16진수 패턴 목록이다.
    binary: list[str] = field(default_factory=list)
    # DSL Matcher에서 사용할 조건식 목록이다.
    dsl: list[str] = field(default_factory=list)
    # XPath Matcher에서 사용할 XPath 표현식 목록이다.
    xpath: list[str] = field(default_factory=list)
    # Matcher를 구별하기 위한 선택적인 이름이다.
    name: str = ""

    # 세부 동작 설정
    # word 값을 해석할 인코딩 방식이다. 예: hex
    encoding: str = ""
    # True이면 word Matcher에서 대소문자를 구분하지 않는다.
    case_insensitive: bool = False
    # True이면 모든 검사값이 일치해야 한다.
    match_all: bool = False
    # True이면 Matcher 결과를 외부 결과에 표시하지 않는다.
    internal: bool = False


# MatcherRule에 잘못된 설정값이 있는지 검사한다.
# 문제가 없으면 아무것도 반환하지 않고, 문제가 있으면 예외를 발생시킨다.
def validate_matcher_rule(rule: MatcherRule) -> None:

    # part가 문자열인지 검사한다.
    if not isinstance(rule.part, str):
        raise TypeError(
            f"part는 문자열이어야 합니다: {rule.part}"
        )

    # part는 빈 문자열, body, header, all만 허용한다.
    if rule.part not in ("", "body", "header", "all"):
        raise ValueError(
            f"지원하지 않는 part입니다: {rule.part}"
        )

    # name이 문자열인지 검사한다.
    if not isinstance(rule.name, str):
        raise TypeError(
            f"name은 문자열이어야 합니다: {rule.name}"
        )

    # True 또는 False만 사용할 수 있는 설정을 묶는다.
    boolean_settings = (
        ("negative", rule.negative),
        ("case_insensitive", rule.case_insensitive),
        ("match_all", rule.match_all),
        ("internal", rule.internal),
    )

    # 각 설정값이 bool 자료형인지 검사한다.
    for setting_name, setting_value in boolean_settings:
        if not isinstance(setting_value, bool):
            raise TypeError(
                f"{setting_name}은 True 또는 False여야 합니다: "
                f"{setting_value}"
            )

    # condition이 문자열인지 검사한다.
    if not isinstance(rule.condition, str):
        raise TypeError(
            f"condition은 문자열이어야 합니다: {rule.condition}"
        )


    # condition은 "or"와 "and"만 허용한다.
    if rule.condition not in ("or", "and"):
        raise ValueError(
            f"잘못된 condition입니다: {rule.condition}"
        )

    # status Matcher를 검증한다.
    if rule.type == MatcherType.STATUS:

        # 상태 코드 목록이 비어 있는지 검사한다.
        if not rule.status:
            raise ValueError(
                "status Matcher에는 상태 코드가 필요합니다."
            )

        # 상태 코드를 하나씩 검사한다.
        for status_code in rule.status:

            # 상태 코드가 정수인지 검사한다.
            if not isinstance(status_code, int):
                raise TypeError(
                    f"HTTP 상태 코드는 정수여야 합니다: {status_code}"
                )

            # HTTP 상태 코드의 범위를 검사한다.
            if status_code < 100 or status_code > 599:
                raise ValueError(
                    f"잘못된 HTTP 상태 코드입니다: {status_code}"
                )

    # word Matcher를 검증한다.
    elif rule.type == MatcherType.WORD:

        # 검사할 문자열 목록이 비어 있는지 검사한다.
        if not rule.words:
            raise ValueError(
                "word Matcher에는 검사할 문자열이 필요합니다."
            )

        # 문자열을 하나씩 검사한다.
        for word in rule.words:

            # word가 문자열인지 검사한다.
            if not isinstance(word, str):
                raise TypeError(
                    f"word Matcher의 값은 문자열이어야 합니다: {word}"
                )

            # 빈 문자열과 공백만 있는 문자열을 막는다.
            if not word.strip():
                raise ValueError(
                    "word Matcher에는 빈 문자열을 사용할 수 없습니다."
                )

        # 일반 문자열과 hex 인코딩만 허용한다.
        if rule.encoding not in ("", "hex"):
            raise ValueError(
                f"지원하지 않는 encoding입니다: {rule.encoding}"
            )

        # hex 사용 시 문자열이 올바른 16진수인지 검사한다.
        if rule.encoding == "hex":
            for word in rule.words:
                try:
                    bytes.fromhex(word)

                except ValueError as error:
                    raise ValueError(
                        f"올바르지 않은 hex 문자열입니다: {word}"
                    ) from error

    # size Matcher를 검증한다.
    elif rule.type == MatcherType.SIZE:

        # 응답 크기 목록이 비어 있는지 검사한다.
        if not rule.size:
            raise ValueError(
                "size Matcher에는 응답 크기가 필요합니다."
            )

        # 응답 크기를 하나씩 검사한다.
        for size_value in rule.size:

            # 응답 크기가 정수인지 검사한다.
            if not isinstance(size_value, int):
                raise TypeError(
                    f"응답 크기는 정수여야 합니다: {size_value}"
                )

            # 응답 크기는 음수가 될 수 없다.
            if size_value < 0:
                raise ValueError(
                    f"응답 크기는 0 이상이어야 합니다: {size_value}"
                )

    # regex Matcher를 검증한다.
    elif rule.type == MatcherType.REGEX:

        # 정규표현식 목록이 비어 있는지 검사한다.
        if not rule.regex:
            raise ValueError(
                "regex Matcher에는 정규표현식이 필요합니다."
            )

        # 정규표현식을 하나씩 검사한다.
        for pattern in rule.regex:

            # 정규표현식이 문자열인지 검사한다.
            if not isinstance(pattern, str):
                raise TypeError(
                    f"정규표현식은 문자열이어야 합니다: {pattern}"
                )

            # 빈 문자열과 공백만 있는 문자열을 막는다.
            if not pattern.strip():
                raise ValueError(
                    "빈 정규표현식은 사용할 수 없습니다."
                )

            try:
                # 정규표현식을 컴파일하여 문법을 검사한다.
                re.compile(pattern)

            except re.error as error:
                raise ValueError(
                    f"올바르지 않은 정규표현식입니다: {pattern}"
                ) from error

    # binary Matcher를 검증한다.
    elif rule.type == MatcherType.BINARY:

        # 바이너리 패턴 목록이 비어 있는지 검사한다.
        if not rule.binary:
            raise ValueError(
                "binary Matcher에는 16진수 패턴이 필요합니다."
            )

        # 바이너리 패턴을 하나씩 검사한다.
        for binary_pattern in rule.binary:

            # 바이너리 패턴이 문자열인지 검사한다.
            if not isinstance(binary_pattern, str):
                raise TypeError(
                    f"binary 패턴은 문자열이어야 합니다: {binary_pattern}"
                )

            # 빈 문자열과 공백만 있는 문자열을 막는다.
            if not binary_pattern.strip():
                raise ValueError(
                    "빈 binary 패턴은 사용할 수 없습니다."
                )

            try:
                # 16진수 문자열을 bytes로 변환하여 문법을 검사한다.
                bytes.fromhex(binary_pattern)

            except ValueError as error:
                raise ValueError(
                    f"올바르지 않은 binary 패턴입니다: {binary_pattern}"
                ) from error

    # DSL Matcher를 검증한다.
    elif rule.type == MatcherType.DSL:

        # DSL 조건식 목록이 비어 있는지 검사한다.
        if not rule.dsl:
            raise ValueError(
                "DSL Matcher에는 조건식이 필요합니다."
            )

        # DSL 조건식을 하나씩 검사한다.
        for expression in rule.dsl:

            # DSL 조건식이 문자열인지 검사한다.
            if not isinstance(expression, str):
                raise TypeError(
                    f"DSL 조건식은 문자열이어야 합니다: {expression}"
                )

            # 빈 문자열과 공백만 있는 조건식을 막는다.
            if not expression.strip():
                raise ValueError(
                    "빈 DSL 조건식은 사용할 수 없습니다."
                )        

    # XPath Matcher를 검증한다.
    elif rule.type == MatcherType.XPATH:

        # XPath 표현식 목록이 비어 있는지 검사한다.
        if not rule.xpath:
            raise ValueError(
                "XPath Matcher에는 XPath 표현식이 필요합니다."
            )

        # XPath 표현식을 하나씩 검사한다.
        for xpath_expression in rule.xpath:

            # XPath 표현식이 문자열인지 검사한다.
            if not isinstance(xpath_expression, str):
                raise TypeError(
                    f"XPath 표현식은 문자열이어야 합니다: {xpath_expression}"
                )

            # 빈 문자열과 공백만 있는 표현식을 막는다.
            if not xpath_expression.strip():
                raise ValueError(
                    "빈 XPath 표현식은 사용할 수 없습니다."
                )

# LLM 보류

