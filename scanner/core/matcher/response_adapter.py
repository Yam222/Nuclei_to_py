"""
<Response Adapter>
웹서버로부터 받아온 원본 HTTP 응답 객체를 엔진과 매처들이 공통으로 다루기 쉽도록
상태 코드, 헤더, 본문만 추출하는 역할.
"""

class ResponseData:
    def __init__(self, status_code: int, headers: dict, body: str, content: bytes):
        self.status_code = status_code
        self.headers = headers
        self.body = body
        self.content = content

def adapt_response(raw_response) -> ResponseData:
    # 원본 HTTP 응답 객체를 받아 ResponseData로 포장하는 코드 작성
    return ResponseData(
        status_code=raw_response.status_code,
        headers=dict(raw_response.headers),
        body=raw_response.text,
        content=raw_response.content
    )
