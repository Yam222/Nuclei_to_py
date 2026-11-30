"""스캐너 메인: 템플릿 로드 -> 변수(ctx) -> 요청 생성 -> 전송 -> 매처 판정 -> 결과 출력.
(main.py 와 코드는 같고, 줄마다 설명 주석을 단 학습용 버전)

실행 (scanner/ 의 부모 폴더 = C:\\Code\\n\\nucleiToPy 에서):
    python -m scanner.main                                   # 기본: templet/http 전체, http://127.0.0.1:8080
    python -m scanner.main -t http://127.0.0.1:8080          # 타겟 지정
    python -m scanner.main -p scanner/templet/http/variables # 템플릿 폴더 또는 .yaml 파일 지정
    python -m scanner.main -v                                # 요청·매처 상세 출력

인가된 타겟(우리 실습 서버, DVWA 등)에만 사용할 것.
"""
# ── import ──────────────────────────────────────────────────────────────
import argparse                      # 명령줄 옵션(-t, -p, -v ...)을 읽는 표준 라이브러리
import sys                           # 표준 출력(sys.stdout) 설정을 바꾸려고 씀
from dataclasses import asdict       # dataclass 객체를 dict 로 바꾸는 함수 (MatcherRule 변환에 사용)
from pathlib import Path             # 파일 경로를 객체로 다루는 클래스 (/ 로 경로 이어붙이기 가능)

import httpx                         # HTTP 요청을 보내는 외부 라이브러리 (pip install httpx)

# ① YAML 파일 -> Template 객체. HTTP 가 아닌 템플릿이면 UnsupportedProtocolError 발생
from scanner.core.preprocessor.template_loader import load_template, UnsupportedProtocolError
# ②③ build_http_vars: 타겟 URL -> {BaseURL, Hostname ...}
#     generate_requests: 규칙 하나 -> 실제로 보낼 요청(RenderedHTTPRequest)을 하나씩 yield
from scanner.core.executor.http.http_compiler import build_http_vars, generate_requests
# ② build_context: 기본 변수 + 템플릿 variables: -> ctx(변수 장부)
#    render_text: 문자열 안의 {{...}} 를 ctx 값으로 채움
from scanner.core.common import build_context, render_text
# ⑤ 매처팀 코드
from scanner.core.matcher import (
    Evaluator,                       # 매처 규칙 + 응답 -> 판정 결과(MatchResult)
    MatcherType,                     # 매처 종류 Enum (MatcherType.WORD 등)
    ResponseData,                    # 응답을 담는 매처팀 클래스 (status_code, headers, body)
    adapt_response,                  # httpx 응답 -> ResponseData 로 포장
    MatcherRule as MatcherTeamRule,  # 매처팀 MatcherRule (우리 types 의 MatcherRule 과 이름이 같아서 별명 붙임)
)
from scanner.types.models import RenderedHTTPRequest   # 함수 인자 타입 표시용

# ── Windows 출력 설정 ───────────────────────────────────────────────────
try:                                     # Windows 콘솔(cp949)은 일부 특수문자를 못 찍음
    sys.stdout.reconfigure(errors="replace")   # 못 찍는 문자는 '?' 로 바꿔서 프로그램이 안 죽게
except Exception:                        # reconfigure 가 없는 환경이면
    pass                                 # 그냥 넘어감

# ── 상수 ────────────────────────────────────────────────────────────────
ROOT = Path(__file__).parent                       # 이 파일이 있는 폴더 = scanner/
DEFAULT_TARGET = "http://127.0.0.1:8080"           # -t 를 안 주면 쓸 타겟 (호스트 루트까지만)
DEFAULT_TEMPLATES = ROOT / "templet" / "http"      # -p 를 안 주면 쓸 템플릿 폴더 = scanner/templet/http

# 매처팀 matcher.py 의 _get_target_text() 가 받아 주는 part 값들
_PART_SUPPORTED = {"body", "header", "headers", "all", "raw"}
# 매처팀이 못 받는 part 를 받을 수 있는 값으로 바꿔 주는 표
#   ""           -> body   (YAML 에 part 를 안 쓰면 Nuclei 는 body 를 검사함)
#   content_type -> header (Content-Type 헤더 하나 대신 헤더 전체에서 찾음: 근사치)
#   response     -> all    (헤더 + 본문 전체)
_PART_ALIAS = {"": "body", "content_type": "header", "response": "all"}


class UnsupportedMatcher(Exception):               # 우리가 만든 예외 종류
    """지금 구조로 판정할 수 없는 매처 (part: body_2, interactsh 등)."""
    # 본문이 없는 클래스라 docstring 만 둠. raise UnsupportedMatcher("이유") 로 사용


# ─────────────────────────────────────────────────────────────────────────
# ④ 전송 (임시) ─ 신규 B 의 http_requester.py 가 나오면 이 함수만 바꾸면 됨
# ─────────────────────────────────────────────────────────────────────────
def send_request(client: httpx.Client, req: RenderedHTTPRequest) -> ResponseData:
    # req 에 들어 있는 method/url/headers/body 그대로 요청을 보냄
    #   content=req.body : body 가 None 이면 본문 없이 보냄
    raw = client.request(req.method, req.url, headers=req.headers, content=req.body)
    return adapt_response(raw)                    # httpx 응답 -> 매처팀 ResponseData 로 포장해서 반환


# ─────────────────────────────────────────────────────────────────────────
# ⑤ 판정
# ─────────────────────────────────────────────────────────────────────────
def to_matcher_rule(m, ctx: dict) -> MatcherTeamRule:
    """우리 MatcherRule(로더 출력) -> 매처팀 MatcherRule. {{ }} 는 ctx 로 미리 채움."""
    data = asdict(m)                               # dataclass -> dict  예) {"type": "word", "words": [...], ...}
    part = (data.get("part") or "").lower()        # part 꺼내기. None 이면 "" 로, 대문자는 소문자로
    part = _PART_ALIAS.get(part, part)             # 표에 있으면 바꾸고("" -> body), 없으면 그대로
    if part not in _PART_SUPPORTED:                # 바꿨는데도 매처팀이 못 받는 값이면 (body_2 등)
        raise UnsupportedMatcher(f"part '{m.part}' 미지원")   # 판정 불가로 처리
    data["part"] = part                            # 바꾼 part 를 다시 넣음

    for key in ("words", "regex"):                 # words 와 regex 두 칸에 대해
        filled = [render_text(v, ctx) for v in data[key]]   # 각 값의 {{marker}} 를 ctx 값으로 채움
        if any(v is None for v in filled):         # 하나라도 못 채웠으면 (ctx 에 없는 변수)
            raise UnsupportedMatcher(f"{key} 안의 변수를 채울 수 없음")   # 판정 불가
        data[key] = filled                         # 채운 값으로 교체

    try:
        data["type"] = MatcherType(data["type"])   # 문자열 "word" -> Enum MatcherType.WORD
    except ValueError:                             # Enum 에 없는 type 이면 ValueError 가 남
        raise UnsupportedMatcher(f"type '{m.type}' 미지원")
    return MatcherTeamRule(**data)                 # dict 를 인자로 풀어서 매처팀 MatcherRule 생성


def judge(rule, resp: ResponseData, ctx: dict, evaluator: Evaluator):
    """rule 의 매처들로 응답 하나를 판정. (matched, 판정불가 여부, 이유 목록) 반환."""
    if not rule.matchers:                          # 매처가 하나도 없는 규칙이면
        return False, True, ["매처 없음"]          # 매치 아님 + 판정 불가
    results, notes, unsure = [], [], False         # 매처별 결과 / 설명 메모 / 판정 못 한 게 있었는지
    for m in rule.matchers:                        # 매처를 하나씩
        try:
            team_rule = to_matcher_rule(m, ctx)    # 매처팀 형식으로 변환
            # 매처를 1개만 담아서 Evaluator 에 넘김.
            # (여러 개를 한 번에 넘기면 Evaluator 가 rules[0].condition 으로 묶어서,
            #  매처들 "사이" 조건인 matchers_condition 이 무시되기 때문)
            ok = evaluator.evaluate([team_rule], resp).is_matched
        except (UnsupportedMatcher, ValueError, RuntimeError) as e:  # 우리 쪽 미지원 + 매처팀 미지원 dsl·xpath 등
            ok, unsure = False, True               # 이 매처는 False 로 두고, 판정 불가 표시
            notes.append(f"{m.type}: {e}")         # 왜 못 했는지 메모
        if m.negative:                             # negative: true 면 "없어야 매치"
            ok = not ok                            # 결과 뒤집기 (매처팀 함수에 아직 없는 기능)
        results.append(ok)                         # 이 매처 결과 저장
        if ok:                                     # 맞았으면
            notes.append(f"{m.type}{'(' + m.part + ')' if m.part else ''} 일치")   # 예) "word(header) 일치"
    cond = (rule.matchers_condition or "or").lower()          # 매처들 사이 조건 (YAML: matchers-condition)
    matched = all(results) if cond == "and" else any(results) # and 면 전부 True, or 면 하나라도 True
    return matched, unsure, notes                  # 세 값을 튜플로 반환


# ─────────────────────────────────────────────────────────────────────────
# 템플릿 하나 스캔
# ─────────────────────────────────────────────────────────────────────────
def scan_template(path: Path, target: str, client: httpx.Client,
                  evaluator: Evaluator, verbose: bool) -> dict:
    try:
        tpl = load_template(str(path))                               # ① YAML -> Template
    except UnsupportedProtocolError as e:                            # HTTP 가 아닌 템플릿이면
        return {"file": path.name, "status": "SKIP", "detail": f"미지원 프로토콜 {e}"}   # 건너뜀

    ctx = build_context(tpl, build_http_vars(target))                # ② 변수 장부 (템플릿·타겟당 1번, 랜덤값 확정)
    sent = expected = 0                                              # 실제로 보낸 요청 수 / 원래 보내야 할 요청 수
    hits, errors, unsure_any = [], [], False                         # 매치된 URL / 연결 실패 / 판정 불가 있었는지

    for rule in tpl.requests:                                        # 템플릿 안의 요청 규칙 하나씩
        expected += len(rule.path) + len(rule.raw)                   # path·raw 개수 = 원래 보내야 할 요청 수
        for req in generate_requests(rule, ctx):                     # ③ 치환 끝난 요청을 하나씩 받음 ({{ }} 못 채운 건 자동 스킵)
            sent += 1                                                # 보낼 요청 1개 증가
            try:
                resp = send_request(client, req)                     # ④ 전송
            except httpx.HTTPError as e:                             # 연결 거부·타임아웃 등
                errors.append(f"{req.method} {req.url} -> {type(e).__name__}")   # 기록만 하고
                continue                                             # 다음 요청으로 (스캔은 계속)
            matched, unsure, notes = judge(rule, resp, ctx, evaluator)   # ⑤ 판정
            unsure_any |= unsure                                     # 한 번이라도 판정 불가였으면 True 유지 (|= 는 OR 누적)
            if verbose:                                              # -v 옵션이면 요청마다 상세 출력
                print(f"    [{resp.status_code}] {req.method} {req.url}"
                      f"  -> {'MATCH' if matched else '-'}  {'; '.join(notes)}")
            if matched:                                              # 매치됐으면
                hits.append(req.url)                                 # 증거로 URL 저장

    # 최종 상태 정하기 (위에서부터 먼저 걸리는 것)
    # VULN 취약 / SAFE 안전 / PART 일부 요청 못 보냄 / UNSURE 판정 못 한 매처 있음 / ERROR 연결 실패
    if hits:                                       # 하나라도 매치 -> 취약
        status = "VULN"
    elif errors and len(errors) == sent:           # 보낸 요청이 전부 연결 실패
        status = "ERROR"
    elif sent < expected:                          # 일부 요청을 못 보냄 (앞 응답에서 뽑아야 하는 값 때문)
        status = "PART"
    elif unsure_any:                               # 다 보냈지만 판정 못 한 매처가 있음
        status = "UNSURE"
    else:                                          # 다 보내고 다 판정했는데 매치 없음
        status = "SAFE"
    detail = f"요청 {sent}/{expected}"             # 예) "요청 3/5"
    if sent < expected:
        detail += " (일부 스킵: 앞 응답에서 뽑는 값 필요)"
    if unsure_any:
        detail += " (미지원 매처 있음, -v 로 확인)"
    if errors:
        detail += f", 연결 실패 {len(errors)}"
    # 결과를 dict 로 반환 (main 에서 출력·집계에 사용)
    return {"file": path.name, "id": tpl.id, "name": tpl.info.name,
            "severity": tpl.info.severity, "status": status, "detail": detail, "hits": hits}


def collect_templates(paths: list[str]) -> list[Path]:
    files: list[Path] = []                         # 찾은 .yaml 파일들을 담을 리스트
    for p in map(Path, paths):                     # 문자열 경로를 Path 로 바꿔 하나씩
        # 폴더면 하위 폴더까지 .yaml 을 전부 찾아 정렬해서 추가, 파일이면 그 파일만 추가
        files += sorted(p.rglob("*.yaml")) if p.is_dir() else [p]
    return files


# ─────────────────────────────────────────────────────────────────────────
# 진입점
# ─────────────────────────────────────────────────────────────────────────
def main() -> None:
    ap = argparse.ArgumentParser(description="nucleiToPy 스캐너 (인가된 타겟 전용)")   # 옵션 해석기
    ap.add_argument("-t", "--target", default=DEFAULT_TARGET, help="호스트 루트 URL (페이지 경로 X)")
    ap.add_argument("-p", "--templates", nargs="+", default=[str(DEFAULT_TEMPLATES)],   # nargs="+" : 여러 개 받기
                    help="템플릿 .yaml 파일 또는 폴더")
    ap.add_argument("--timeout", type=float, default=10.0)         # 요청 하나 최대 대기 시간(초)
    ap.add_argument("-v", "--verbose", action="store_true")         # 붙이면 True, 안 붙이면 False
    args = ap.parse_args()                                          # 실제 명령줄을 읽어서 args.target 등으로 사용

    files = collect_templates(args.templates)                       # 스캔할 템플릿 파일 목록
    print(f"타겟: {args.target}   템플릿: {len(files)}개\n")

    evaluator = Evaluator()                                         # 매처팀 판정기 1개 만들어서 재사용
    results = []                                                    # 템플릿별 결과 모음
    # httpx.Client: 연결을 재사용하는 클라이언트 (with 블록이 끝나면 자동으로 닫힘)
    #   verify=False          : 실습 서버의 자체 서명 인증서도 허용
    #   follow_redirects=False: 302 등을 따라가지 않음 (원래 응답을 그대로 판정해야 해서)
    with httpx.Client(verify=False, follow_redirects=False, timeout=args.timeout) as client:
        for path in files:                                          # 템플릿 하나씩
            if args.verbose:
                print(f"[{path.name}]")
            r = scan_template(path, args.target, client, evaluator, args.verbose)   # 스캔
            results.append(r)
            sev = f" [{r.get('severity')}]" if r.get("severity") else ""   # 위험도가 있으면 [high] 처럼 표시
            print(f"  {r['status']:5} {r['file']}{sev}  {r['detail']}")    # :5 = 5칸 맞춰 정렬
            for url in r.get("hits", [])[:3]:                       # 매치된 URL 은 최대 3개만 출력
                print(f"         ↳ {url}")

    # 상태별 개수 세기  예) {"VULN": 2, "SAFE": 1, ...}
    count = {s: sum(r["status"] == s for r in results)              # True 는 1 로 더해짐
             for s in ("VULN", "SAFE", "PART", "UNSURE", "ERROR", "SKIP")}
    print(f"\n결과: 전체 {len(results)}개  " + "  ".join(f"{k} {v}" for k, v in count.items() if v))   # 0개인 건 생략
    print("      (PART·UNSURE 는 '안전'이 아니라 '끝까지 판정 못 함')")


if __name__ == "__main__":        # python -m scanner.main 으로 직접 실행했을 때만 (import 될 때는 실행 안 됨)
    main()
