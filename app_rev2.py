# -*- coding: utf-8 -*-
"""
AI 교육 운영 도우미 에이전트 v1.0
- 만든 사람: 윤준영 (생산 AI 개발 파트)
- 기능 1) 교육 운영: 신청자 자동 선정 -> 취합 표 -> 1인 맞춤 안내문
- 기능 2) 문의 자동응답: 자주 오는 문의는 즉시 답변, 모르는 건 담당자 전달 + 로그 기록
- 실행:  streamlit run app.py
"""

import io
import os
import json
import datetime
import pandas as pd
import streamlit as st

# v1: Claude 연동 (설치 안 돼 있으면 v0 키워드 모드로 자동 동작)
try:
    from anthropic import Anthropic
    _HAS_ANTHROPIC = True
except ImportError:
    _HAS_ANTHROPIC = False

# 현재 모델 문자열 (2026-06 기준). 더 저렴하게 쓰려면 "claude-haiku-4-5"
MODEL = "claude-sonnet-4-6"

# ----------------------------------------------------------------------
# 0. 설정값 (현업 상황에 맞게 여기만 바꾸면 됨)
# ----------------------------------------------------------------------
TOOLS = {
    "Python (Anaconda)": "https://www.anaconda.com/download",
    "VS Code": "https://code.visualstudio.com/download",
    "Claude Code": "https://docs.claude.com/claude-code",
}

# 문의 자동응답 지식베이스 (자주 오는 문의 + 답변). 항목을 추가할수록 똑똑해짐.
FAQ = [
    {
        "id": "net",
        "title": "설치/가이드 중 인터넷 연결이 끊김",
        "keywords": ["인터넷", "연결", "끊", "네트워크", "와이파이", "wifi", "오프라인", "다운로드 멈", "느려"],
        "answer": (
            "설치/다운로드 중 인터넷이 끊긴 경우:\n"
            "1) 받던 파일은 자동 재개가 안 되는 경우가 많으니, 받던 파일을 삭제하고 처음부터 다시 받아주세요.\n"
            "2) 사내망(방화벽)에서 외부 사이트가 막혀 끊기는 경우가 흔합니다. 사내망이라면 허용 사이트인지 확인하거나, "
            "가능하면 외부망(휴대폰 테더링 등)으로 다시 시도해 주세요.\n"
            "3) 그래도 안 되면 받으려던 '파일명 + 오류 화면 캡처'를 회신 주세요. 오프라인 설치본/대체 링크를 보내드립니다."
        ),
    },
    {
        "id": "perm",
        "title": "설치 권한 없음 / 관리자 권한 오류",
        "keywords": ["권한", "관리자", "admin", "설치가 안", "차단", "막혀", "허용"],
        "answer": (
            "사내 PC는 설치 권한이 제한된 경우가 많습니다.\n"
            "1) 설치 파일을 마우스 우클릭 -> '관리자 권한으로 실행'을 먼저 시도해 주세요.\n"
            "2) 그래도 막히면 IT 헬프데스크에 '교육용 SW 설치 권한 요청'을 넣어주세요. (필요 시 제가 요청서 양식을 드립니다.)"
        ),
    },
    {
        "id": "install_err",
        "title": "다운로드/설치 중 오류 메시지 발생",
        "keywords": ["설치 오류", "에러", "error", "안 깔", "실행이 안", "튕", "멈춤", "검은 화면"],
        "answer": (
            "설치 중 오류가 나면:\n"
            "1) 오류 메시지 '전체 문구'를 그대로 캡처해 주세요. 메시지마다 원인이 다릅니다.\n"
            "2) 기존에 깔다 만 버전이 있으면 먼저 제거 후 재설치하면 해결되는 경우가 많습니다.\n"
            "3) 캡처를 보내주시면 원인 확인 후 단계별로 원격 지원해 드리겠습니다."
        ),
    },
    {
        "id": "claude_code",
        "title": "Claude Code 설치/로그인 문제",
        "keywords": ["claude code", "클로드 코드", "로그인", "노드", "node", "npm", "터미널"],
        "answer": (
            "Claude Code 관련 문의:\n"
            "1) 먼저 Node.js가 설치돼 있어야 합니다. 터미널에 'node -v'를 입력해 버전이 나오는지 확인해 주세요.\n"
            "2) 로그인이 안 되면 사내망 차단 가능성이 높으니 외부망에서 다시 시도해 주세요.\n"
            "3) 설치 가이드: https://docs.claude.com/claude-code"
        ),
    },
    {
        "id": "schedule",
        "title": "교육 일정/장소/신청 방법 문의",
        "keywords": ["일정", "언제", "시간", "장소", "어디", "신청", "모집", "접수"],
        "answer": (
            "교육 일정/신청 관련은 공지된 안내문을 먼저 확인해 주세요.\n"
            "추가 문의는 신청 링크 하단의 운영 담당(윤준영)에게 회신 주시면 개별 안내드리겠습니다."
        ),
    },
    {
        "id": "account",
        "title": "계정/비밀번호 문의",
        "keywords": ["비밀번호", "계정", "아이디", "패스워드", "password", "초기화"],
        "answer": (
            "계정/비밀번호는 보안상 메신저로 직접 처리하지 않습니다.\n"
            "사내 계정 포털에서 '비밀번호 재설정'을 이용하시거나, IT 헬프데스크로 문의해 주세요."
        ),
    },
]

ESCALATION_MSG = (
    "이 문의는 자동응답 범위 밖이라 운영 담당(윤준영)에게 전달했습니다. "
    "확인 후 직접 회신드리겠습니다. (문의 내용은 기록되어 다음부터 자동응답에 반영됩니다.)"
)


# ----------------------------------------------------------------------
# 1. 핵심 로직 (Streamlit 없이도 동작 -> 테스트 쉬움)
# ----------------------------------------------------------------------
def load_sample() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"이름": "김민수", "부서": "해양팀", "직급": "사원", "경력년수": 2, "신청동기": "대시보드 직접 만들고 싶음", "이메일": "minsu@yard.com"},
            {"이름": "이서연", "부서": "생산관리", "직급": "대리", "경력년수": 5, "신청동기": "데이터 취합 자동화", "이메일": "seoyeon@yard.com"},
            {"이름": "박지훈", "부서": "품질", "직급": "주임", "경력년수": 3, "신청동기": "VLM 검증 관심", "이메일": "jihun@yard.com"},
            {"이름": "최유나", "부서": "해양팀", "직급": "사원", "경력년수": 1, "신청동기": "파이썬 기초부터", "이메일": "yuna@yard.com"},
            {"이름": "정태현", "부서": "설계", "직급": "과장", "경력년수": 9, "신청동기": "팀 도입 검토", "이메일": "taehyun@yard.com"},
            {"이름": "한지민", "부서": "생산관리", "직급": "사원", "경력년수": 1, "신청동기": "엑셀 반복작업 줄이기", "이메일": "jimin@yard.com"},
        ]
    )


def select_trainees(df: pd.DataFrame, depts, max_n: int) -> pd.DataFrame:
    result = df.copy()
    if depts:
        result = result[result["부서"].isin(depts)]
    result = result.sort_values("경력년수", ascending=True).head(max_n)
    result = result.reset_index(drop=True)
    result.insert(0, "선정번호", range(1, len(result) + 1))
    return result


def build_summary(df: pd.DataFrame) -> pd.DataFrame:
    return (
        df.groupby("부서")
        .agg(인원=("이름", "count"), 평균경력=("경력년수", "mean"))
        .round(1).reset_index().sort_values("인원", ascending=False)
    )


def make_guide_message(row, tools: dict) -> str:
    tool_lines = "\n".join(f"  - {name}: {url}" for name, url in tools.items())
    return (
        f"안녕하세요 {row['이름']} {row['직급']}님,\n\n"
        f"생산 AI 팀 AI 교육 과정에 선정되신 것을 축하드립니다. "
        f"({row['부서']} / 선정번호 {row['선정번호']})\n\n"
        f"교육 시작 전, 아래 툴을 미리 설치해 주세요.\n{tool_lines}\n\n"
        f"설치 중 막히는 부분이 있으면 언제든 회신 주시면 원격으로 도와드리겠습니다.\n\n"
        f"감사합니다.\n윤준영 드림 (생산 AI 개발 파트)"
    )


def to_excel_bytes(df: pd.DataFrame) -> bytes:
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="선정명단")
    return buffer.getvalue()


def answer_inquiry(text: str, faq=FAQ, threshold: int = 1):
    """문의 텍스트를 FAQ와 매칭. (matched_entry, score) 반환. 못 찾으면 (None, 0)."""
    t = (text or "").lower()
    best, best_score = None, 0
    for entry in faq:
        score = sum(1 for kw in entry["keywords"] if kw.lower() in t)
        if score > best_score:
            best, best_score = entry, score
    if best_score >= threshold:
        return best, best_score
    return None, 0


def answer_inquiry_llm(text: str, faq=FAQ):
    """v1: Claude로 의미 기반 자동응답. (answer, escalate, category) 반환.

    키워드가 안 겹쳐도 의미로 이해하고, 사람이 처리해야 할 건 스스로 escalate 판단.
    """
    client = Anthropic()  # ANTHROPIC_API_KEY 환경변수를 자동으로 읽음
    faq_context = "\n".join(f"- [{e['title']}] {e['answer']}" for e in faq)
    system = (
        "너는 조선소 '생산 AI 팀'의 AI 교육 운영 비서야. 담당자 윤준영을 대신해 교육생 문의에 답한다.\n"
        "말투는 정중하고 차분하며, 신입 교육생도 따라올 수 있게 단계적으로 설명한다.\n"
        "아래 [참고 지식]을 우선 활용하되, 없는 내용을 지어내지 마라.\n"
        "보안 사안(계정/비밀번호), 사내 권한 승인, 사람이 직접 처리해야 하거나 "
        "네가 확신할 수 없는 문의는 escalate=true 로 담당자에게 넘겨라.\n\n"
        f"[참고 지식]\n{faq_context}"
    )
    # 구조화 출력(structured outputs): 응답이 반드시 이 JSON 스키마를 따르도록 강제 ->
    # ```json 마크다운을 벗겨내는 식의 깨지기 쉬운 파싱이 필요 없음.
    resp = client.messages.create(
        model=MODEL,
        max_tokens=600,
        system=system,
        messages=[{"role": "user", "content": text}],
        output_config={
            "format": {
                "type": "json_schema",
                "schema": {
                    "type": "object",
                    "properties": {
                        "escalate": {"type": "boolean"},
                        "category": {"type": "string"},
                        "answer": {"type": "string"},
                    },
                    "required": ["escalate", "category", "answer"],
                    "additionalProperties": False,
                },
            }
        },
    )
    raw = next(b.text for b in resp.content if b.type == "text")
    data = json.loads(raw)
    return data.get("answer", ""), bool(data.get("escalate", False)), data.get("category", "")


# ----------------------------------------------------------------------
# 2. Streamlit 화면
# ----------------------------------------------------------------------
def render_operation_tab():
    st.subheader("1️⃣ 신청자 명단")
    uploaded = st.file_uploader("엑셀/CSV 업로드 (없으면 샘플로 진행)", type=["xlsx", "csv"])
    if uploaded is not None:
        df = pd.read_csv(uploaded) if uploaded.name.endswith(".csv") else pd.read_excel(uploaded)
    else:
        df = load_sample()
        st.info("샘플 명단으로 진행 중입니다. 실제 파일을 업로드하면 바뀝니다.")
    st.dataframe(df, use_container_width=True)

    st.subheader("2️⃣ 선정 기준")
    all_depts = sorted(df["부서"].unique().tolist())
    c1, c2 = st.columns(2)
    depts = c1.multiselect("부서 필터 (비우면 전체)", all_depts)
    max_n = c2.slider("선정 인원", 1, len(df), min(3, len(df)))
    selected = select_trainees(df, depts, max_n)

    st.subheader("3️⃣ 선정 결과 & 취합")
    st.dataframe(selected, use_container_width=True)
    st.markdown("**부서별 취합**")
    st.dataframe(build_summary(selected), use_container_width=True)
    st.download_button("📥 선정명단 엑셀 다운로드", data=to_excel_bytes(selected),
                       file_name="교육_선정명단.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    st.subheader("4️⃣ 맞춤 툴 다운로드 안내문")
    messages = [make_guide_message(row, TOOLS) for _, row in selected.iterrows()]
    for msg in messages:
        st.text(msg); st.divider()
    st.download_button("📥 안내문 전체 txt 다운로드",
                       data="\n\n==============================\n\n".join(messages),
                       file_name="교육_안내문_전체.txt", mime="text/plain")


def render_inquiry_tab():
    st.subheader("🤖 문의 자동응답 에이전트")
    st.caption("교육생이 보낸 문의를 붙여넣으면, 자주 오는 문의는 즉시 답변하고 모르는 건 담당자에게 전달합니다.")

    if "unanswered" not in st.session_state:
        st.session_state.unanswered = []

    # v1 토글: Claude 연동 + API 키가 있을 때만 켤 수 있음
    api_ready = _HAS_ANTHROPIC and bool(os.environ.get("ANTHROPIC_API_KEY"))
    use_ai = st.checkbox("🧠 AI 자동응답(v1) 사용", value=api_ready, disabled=not api_ready)
    if api_ready:
        st.caption(f"v1 모드: Claude({MODEL})가 의미로 이해하고 답합니다.")
    else:
        st.caption("v0 모드: 키워드 매칭. (v1을 켜려면 `pip install anthropic` 후 "
                   "환경변수 ANTHROPIC_API_KEY 설정)")

    question = st.text_area("문의 내용 붙여넣기", placeholder="예) 가이드 따라하다가 갑자기 인터넷이 끊겼어요")
    if st.button("자동 응답 생성", type="primary"):
        if not question.strip():
            st.warning("문의 내용을 입력해 주세요.")
        elif use_ai:
            try:
                answer, escalate, category = answer_inquiry_llm(question)
                if escalate:
                    st.error(f"❓ 담당자 전달 대상 (분류: {category or '미분류'})")
                    st.text(answer or ESCALATION_MSG)
                    st.session_state.unanswered.append(
                        {"시각": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "문의": question.strip()}
                    )
                else:
                    st.success(f"✅ AI 자동응답 (분류: {category or '일반'})")
                    st.text(answer)
            except Exception as e:
                st.warning(f"AI 응답 중 오류로 키워드 모드로 대체했습니다: {e}")
                entry, score = answer_inquiry(question)
                st.text(entry["answer"] if entry else ESCALATION_MSG)
        else:
            entry, score = answer_inquiry(question)
            if entry:
                st.success(f"✅ 자동응답 (분류: {entry['title']} · 신뢰도 {score})")
                st.text(entry["answer"])
            else:
                st.error("❓ 자동응답 범위 밖 — 담당자에게 전달합니다.")
                st.text(ESCALATION_MSG)
                st.session_state.unanswered.append(
                    {"시각": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "문의": question.strip()}
                )

    # 미답변 로그: 예상 못 한 문의를 모아 FAQ를 키우는 재료
    st.divider()
    st.markdown("**📋 미답변(전달) 로그**")
    if st.session_state.unanswered:
        log_df = pd.DataFrame(st.session_state.unanswered)
        st.dataframe(log_df, use_container_width=True)
        st.download_button("📥 미답변 로그 CSV", data=log_df.to_csv(index=False).encode("utf-8-sig"),
                           file_name="미답변_문의로그.csv", mime="text/csv")
        st.info("이 로그를 보고 상단 FAQ 목록에 항목을 추가하면, 다음부터는 자동으로 답합니다.")
    else:
        st.write("아직 전달된 문의가 없습니다.")

    with st.expander("이 에이전트가 지금 자동응답할 수 있는 문의 목록"):
        for e in FAQ:
            st.write(f"- {e['title']}")


def main():
    st.set_page_config(page_title="AI 교육 운영 도우미", page_icon="🚢")
    st.title("🚢 AI 교육 운영 도우미 에이전트 v1.0")

    # 사이드바 메뉴로 두 기능을 분리 (탭보다 안정적이고 항상 보임)
    menu = st.sidebar.radio("메뉴 선택", ["📚 교육 운영", "🤖 문의 자동응답"])
    st.sidebar.caption("← 위에서 기능을 바꿀 수 있어요")

    if menu == "📚 교육 운영":
        render_operation_tab()
    else:
        render_inquiry_tab()


if __name__ == "__main__":
    main()
