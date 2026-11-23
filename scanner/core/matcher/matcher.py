# ----------------------------------
# Matcher 실행 함수
#
# 역할:
# - HTTP 응답과 템플릿의 Matcher 조건을 비교하여 일치 여부를 판정한다.
# - rule.part에 따라 body / header / 전체 응답 중 검사할 영역을 선택한다.
# - 하나의 Matcher 안에 여러 조건이 있을 경우 condition(and/or)으로 결과를 결합한다.
#
# 지원 Matcher:
# - status : HTTP 상태 코드 검사
# - word   : 응답에 특정 문자열이 존재하는지 검사
# - size   : 응답 body의 크기 검사
# - regex  : 정규표현식 패턴 검사
# - binary : 16진수 바이너리 패턴 검사
# - dsl    : status_code, body 길이 등의 조건식 검사
# - xpath  : HTML/XML 구조에서 XPath와 일치하는 요소 검사
#
# 주요 보조 함수:
# - _get_body()         : HTTP 응답 body 가져오기
# - _get_headers_text() : HTTP 응답 header를 문자열로 변환
# - _get_target_text()  : part에 따라 검사할 응답 영역 선택
# - _combine()          : 여러 검사 결과를 AND / OR로 결합
#
# MATCH_FUNCTIONS:
# - Matcher type과 실제 실행할 match_xxx() 함수를 연결한다.
# ----------------------------------

import re  # 정규표현식(regex) 검사와 DSL 일부 문법 검사를 위해 사용
from typing import Callable  # 함수의 입력/출력 타입을 정의하기 위해 사용

from .models import MatcherRule  # 템플릿에서 읽어온 Matcher 조건 클래스
from .response_adapter import ResponseData  # HTTP 응답 데이터를 담는 클래스


# 모든 Matcher 함수가 따라야 하는 공통 형태
# MatcherRule과 ResponseData를 받아서 True/False를 반환
MatchFunction = Callable[[MatcherRule, ResponseData], bool]


# 응답 본문(body 또는 text)을 문자열로 가져옴
def _get_body(response_data) -> str:
    # response_data에 body 필드가 있는지 확인
    if hasattr(response_data, "body"):
        # body 값이 있으면 반환하고, None이면 빈 문자열 반환
        return response_data.body or ""

    # body가 없으면 기존에 사용하던 text 필드가 있는지 확인
    if hasattr(response_data, "text"):
        # text 값이 있으면 반환하고, None이면 빈 문자열 반환
        return response_data.text or ""

    # body와 text가 둘 다 없으면 빈 문자열 반환
    return ""


# 응답 헤더를 Matcher가 비교할 수 있도록 문자열로 변환
def _get_headers_text(response_data) -> str:
    # response_data.headers를 가져오고, 없으면 빈 딕셔너리 사용
    headers = getattr(response_data, "headers", {}) or {}

    # {"Server": "nginx"} 형태를 "Server: nginx" 형태의 문자열로 변환
    # 여러 헤더는 줄바꿈(\n)으로 연결
    return "\n".join(
        f"{key}: {value}"
        for key, value in headers.items()
    )


# rule.part 값에 따라 body, header, 전체 응답 중 검사할 부분을 선택
def _get_target_text(rule, response_data) -> str:
    # rule.part 값을 가져오고, 없으면 기본값 body 사용
    # BODY, Body처럼 들어와도 처리할 수 있도록 소문자로 변환
    part = getattr(rule, "part", "body").lower()

    # part가 body이면 응답 본문 반환
    if part == "body":
        return _get_body(response_data)

    # part가 header 또는 headers이면 응답 헤더 반환
    if part in ("header", "headers"):
        return _get_headers_text(response_data)

    # part가 all 또는 raw이면 헤더와 body를 합쳐서 반환
    if part in ("all", "raw"):
        return _get_headers_text(response_data) + "\n\n" + _get_body(response_data)

    # 지원하지 않는 part가 들어오면 오류 발생
    raise ValueError(f"Unsupported matcher part: {part}")


# 하나의 Matcher 안에서 나온 여러 True/False 결과를 AND 또는 OR로 결합
def _combine(results: list[bool], condition: str) -> bool:
    # 검사 결과가 하나도 없으면 일치하지 않은 것으로 처리
    if not results:
        return False

    # condition이 없으면 기본값 or 사용
    # AND, And처럼 들어와도 처리할 수 있도록 소문자로 변환
    condition = (condition or "or").lower()

    # condition이 and이면 모든 결과가 True일 때만 True
    if condition == "and":
        return all(results)

    # condition이 or이면 하나라도 True이면 True
    if condition == "or":
        return any(results)

    # and/or 이외의 값이면 잘못된 조건이므로 오류 발생
    raise ValueError(f"Unsupported matcher condition: {condition}")


# 응답 상태 코드가 rule.status에 포함되는지 검사
def match_status(rule, response_data) -> bool:
    # 템플릿의 status 목록을 가져오고, 없으면 빈 리스트 사용
    status_list = getattr(rule, "status", [])

    # 비교할 status 값이 없으면 False
    if not status_list:
        return False

    # 실제 응답 status_code가 템플릿의 status 목록에 있으면 True
    return response_data.status_code in status_list


# body 또는 header에 rule.words가 존재하는지 검사
def match_word(rule, response_data) -> bool:
    # 템플릿의 words 목록을 가져오고, 없으면 빈 리스트 사용
    words = getattr(rule, "words", [])

    # 검사할 word가 없으면 False
    if not words:
        return False

    # rule.part에 따라 body/header/all 중 검사할 문자열 선택
    target = _get_target_text(rule, response_data)

    # 각 word 검사 결과를 저장할 리스트
    results = []

    # 템플릿에 등록된 word를 하나씩 검사
    for word in words:
        # word가 target 문자열 안에 있으면 True, 없으면 False
        # 결과를 results 리스트에 저장
        results.append(str(word) in target)

    # 여러 word 결과를 condition(and/or)에 따라 최종 결합
    return _combine(
        results,
        getattr(rule, "condition", "or")
    )


# 응답 크기가 rule.size와 일치하는지 검사
def match_size(rule, response_data) -> bool:
    # 템플릿의 size 값을 가져오고, 없으면 빈 리스트 사용
    sizes = getattr(rule, "size", [])

    # size가 리스트가 아니라 정수 하나만 들어온 경우 리스트로 변환
    if isinstance(sizes, int):
        sizes = [sizes]

    # 비교할 size 값이 없으면 False
    if not sizes:
        return False

    # 응답 body를 UTF-8 bytes로 변환한 뒤 실제 byte 크기 계산
    body_size = len(_get_body(response_data).encode("utf-8"))

    # 계산한 body 크기가 템플릿의 size 목록에 있으면 True
    return body_size in sizes


# 응답 내용이 정규표현식과 일치하는지 검사
def match_regex(rule, response_data) -> bool:
    # 템플릿의 regex 목록을 가져오고, 없으면 빈 리스트 사용
    patterns = getattr(rule, "regex", [])

    # 검사할 정규표현식이 없으면 False
    if not patterns:
        return False

    # rule.part에 따라 regex를 적용할 body/header/all 선택
    target = _get_target_text(rule, response_data)

    # 각 regex 검사 결과를 저장
    results = []

    # 정규표현식을 하나씩 검사
    for pattern in patterns:
        try:
            # target 안에서 정규표현식과 일치하는 부분이 있는지 검색
            # 찾으면 객체가 반환되므로 True, 못 찾으면 None이므로 False
            matched = re.search(pattern, target) is not None

        # 정규표현식 문법 자체가 잘못된 경우
        except re.error as exc:
            raise ValueError(f"Invalid regex pattern: {pattern}") from exc

        # 현재 regex 검사 결과 저장
        results.append(matched)

    # 여러 regex 결과를 condition(and/or)에 따라 결합
    return _combine(
        results,
        getattr(rule, "condition", "or")
    )


# 응답의 bytes 데이터에 바이너리 패턴이 있는지 검사
def match_binary(rule, response_data) -> bool:
    # 템플릿의 binary 패턴 목록을 가져옴
    patterns = getattr(rule, "binary", [])

    # 검사할 binary 패턴이 없으면 False
    if not patterns:
        return False

    # 현재 응답 body 문자열을 bytes 형태로 변환
    # 잘못된 문자가 있어도 에러가 나지 않도록 ignore 사용
    body_bytes = _get_body(response_data).encode(
        "utf-8",
        errors="ignore"
    )

    # 각 binary 패턴 검사 결과 저장
    results = []

    # binary 패턴을 하나씩 검사
    for pattern in patterns:
        try:
            # "89504E47" 같은 16진수 문자열을 실제 bytes로 변환
            pattern_bytes = bytes.fromhex(pattern)

        # 16진수 형식이 잘못됐거나 타입이 이상한 경우
        except (ValueError, TypeError) as exc:
            raise ValueError(f"Invalid binary hex pattern: {pattern}") from exc

        # 변환된 binary 패턴이 응답 bytes 안에 있는지 검사
        results.append(pattern_bytes in body_bytes)

    # 여러 binary 결과를 condition(and/or)에 따라 결합
    return _combine(
        results,
        getattr(rule, "condition", "or")
    )


# status_code, body 길이 등을 DSL 조건식으로 검사
def match_dsl(rule, response_data) -> bool:
    # 템플릿의 DSL 조건식 목록을 가져옴
    expressions = getattr(rule, "dsl", [])

    # DSL 조건이 없으면 False
    if not expressions:
        return False

    # DSL 검사에 사용할 응답 body
    body = _get_body(response_data)

    # DSL 검사에 사용할 HTTP 상태 코드
    status_code = response_data.status_code

    # 응답 body의 byte 길이 계산
    content_length = len(body.encode("utf-8"))

    # 각 DSL 조건식 검사 결과 저장
    results = []

    # DSL 조건식을 하나씩 검사
    for expression in expressions:
        # 조건식 앞뒤의 불필요한 공백 제거
        expression = expression.strip()

        # status_code == 200 또는 status_code != 404 형태인지 검사
        status_match = re.fullmatch(
            r"status_code\s*(==|!=)\s*(\d+)",
            expression
        )

        # status_code 조건식과 일치한 경우
        if status_match:
            # 비교 연산자와 숫자 값을 분리
            operator, value = status_match.groups()

            # 문자열 숫자를 int로 변환
            value = int(value)

            # == 조건이면 실제 status_code와 같은지 검사
            if operator == "==":
                results.append(status_code == value)

            # != 조건이면 실제 status_code와 다른지 검사
            else:
                results.append(status_code != value)

            # 현재 DSL 검사를 끝내고 다음 조건식으로 이동
            continue

        # len(body) > 100 같은 body 길이 조건인지 검사
        length_match = re.fullmatch(
            r"len\(body\)\s*(==|!=|>=|<=|>|<)\s*(\d+)",
            expression
        )

        # body 길이 조건식과 일치한 경우
        if length_match:
            # 비교 연산자와 숫자 값을 분리
            operator, value = length_match.groups()

            # 문자열 숫자를 int로 변환
            value = int(value)

            # 연산자에 따라 실제 body 길이와 비교
            if operator == "==":
                result = content_length == value
            elif operator == "!=":
                result = content_length != value
            elif operator == ">":
                result = content_length > value
            elif operator == "<":
                result = content_length < value
            elif operator == ">=":
                result = content_length >= value
            else:
                result = content_length <= value

            # body 길이 비교 결과 저장
            results.append(result)

            # 현재 DSL 검사를 끝내고 다음 조건식으로 이동
            continue

        # 현재 구현에서 지원하지 않는 DSL 문법이면 오류 발생
        raise ValueError(f"Unsupported DSL expression: {expression}")

    # 여러 DSL 결과를 condition(and/or)에 따라 결합
    return _combine(
        results,
        getattr(rule, "condition", "or")
    )


# HTML/XML 응답에서 rule.xpath와 일치하는 요소가 있는지 검사
def match_xpath(rule, response_data) -> bool:
    # 템플릿의 XPath 목록을 가져옴
    xpath_list = getattr(rule, "xpath", [])

    # XPath 조건이 없으면 False
    if not xpath_list:
        return False

    try:
        # HTML/XML을 XPath로 검색하기 위해 lxml의 html 모듈 사용
        from xml import html

    # lxml 라이브러리가 설치되지 않은 경우
    except ImportError as exc:
        raise RuntimeError(
            "XPath matcher requires lxml"
        ) from exc

    # HTTP 응답 body 가져오기
    body = _get_body(response_data)

    # body가 비어 있으면 XPath 검색 불가능
    if not body:
        return False

    try:
        # 문자열 형태의 HTML을 XPath 검색이 가능한 트리 구조로 변환
        document = html.fromstring(body)

    # HTML/XML 파싱이 불가능한 경우 False
    except (ValueError, TypeError):
        return False

    # 각 XPath 검사 결과 저장
    results = []

    # XPath 표현식을 하나씩 검사
    for xpath_expression in xpath_list:
        try:
            # HTML/XML 문서에서 XPath 조건과 일치하는 요소 검색
            matched_nodes = document.xpath(xpath_expression)

        # XPath 문법이 잘못된 경우
        except Exception as exc:
            raise ValueError(
                f"Invalid XPath expression: {xpath_expression}"
            ) from exc

        # 일치하는 요소가 하나 이상 있으면 True
        # 아무것도 없으면 False
        results.append(bool(matched_nodes))

    # 여러 XPath 결과를 condition(and/or)에 따라 결합
    return _combine(
        results,
        getattr(rule, "condition", "or")
    )


# matcher type 문자열과 실제 실행할 Matcher 함수를 연결
MATCH_FUNCTIONS: dict[str, MatchFunction] = {
    "status": match_status,  # type=status이면 match_status 실행
    "word": match_word,      # type=word이면 match_word 실행
    "size": match_size,      # type=size이면 match_size 실행
    "regex": match_regex,    # type=regex이면 match_regex 실행
    "binary": match_binary,  # type=binary이면 match_binary 실행
    "dsl": match_dsl,        # type=dsl이면 match_dsl 실행
    "xpath": match_xpath,    # type=xpath이면 match_xpath 실행
}