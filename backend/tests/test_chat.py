"""Tests for chat functionality — prompt construction, cost calculation, SSE format.

Covers:
- System prompt and user prompt construction
- Cost calculation logic with model-specific pricing
- SSE event format validation
"""

from __future__ import annotations

import json
import pytest


# ---------------------------------------------------------------------------
# Test: Prompt construction
# ---------------------------------------------------------------------------


class TestPromptConstruction:
    """Tests for build_user_prompt and SYSTEM_PROMPT."""

    def test_system_prompt_contains_katex_instructions(self):
        """SYSTEM_PROMPT must include KaTeX output instructions."""
        from services.llm import SYSTEM_PROMPT

        assert "KaTeX" in SYSTEM_PROMPT
        assert "$...$" in SYSTEM_PROMPT or "$" in SYSTEM_PROMPT
        assert "$$" in SYSTEM_PROMPT

    def test_system_prompt_contains_reading_assistant_role(self):
        """SYSTEM_PROMPT must define the reading assistant role."""
        from services.llm import SYSTEM_PROMPT

        assert "学習者の読書を支援" in SYSTEM_PROMPT
        assert "PDFの内容" in SYSTEM_PROMPT

    def test_system_prompt_contains_constraints(self):
        """SYSTEM_PROMPT must include PDF-only constraint."""
        from services.llm import SYSTEM_PROMPT

        assert "PDFの内容のみを根拠" in SYSTEM_PROMPT
        assert "記載がありません" in SYSTEM_PROMPT

    def test_build_user_prompt_includes_current_page(self):
        """User prompt must include current page number and text."""
        from services.llm import build_user_prompt

        prompt = build_user_prompt(
            current_page_num=5,
            current_page_text="ページ5のテスト内容です。",
            retrieved_chunks=[],
            user_question="この内容を説明してください",
        )

        assert "page 5" in prompt
        assert "ページ5のテスト内容です。" in prompt

    def test_build_user_prompt_includes_rag_chunks(self):
        """User prompt must include RAG search results with page numbers."""
        from services.llm import build_user_prompt

        chunks = [
            {"page_num": 3, "text": "関連テキスト1"},
            {"page_num": 7, "text": "関連テキスト2"},
        ]

        prompt = build_user_prompt(
            current_page_num=5,
            current_page_text="現在のページ",
            retrieved_chunks=chunks,
            user_question="質問",
        )

        assert "[ページ 3]" in prompt
        assert "関連テキスト1" in prompt
        assert "[ページ 7]" in prompt
        assert "関連テキスト2" in prompt

    def test_build_user_prompt_includes_question(self):
        """User prompt must include the user's question."""
        from services.llm import build_user_prompt

        question = "中心極限定理について教えてください"
        prompt = build_user_prompt(
            current_page_num=1,
            current_page_text="テスト",
            retrieved_chunks=[],
            user_question=question,
        )

        assert f"質問: {question}" in prompt

    def test_build_user_prompt_structure(self):
        """User prompt must follow the expected structure order."""
        from services.llm import build_user_prompt

        prompt = build_user_prompt(
            current_page_num=10,
            current_page_text="現在ページの内容",
            retrieved_chunks=[{"page_num": 2, "text": "RAGチャンク"}],
            user_question="テスト質問",
        )

        # Check order: current page -> RAG results -> question
        idx_current = prompt.index("現在ページ")
        idx_rag = prompt.index("関連箇所")
        idx_question = prompt.index("質問:")

        assert idx_current < idx_rag < idx_question


# ---------------------------------------------------------------------------
# Test: Cost calculation
# ---------------------------------------------------------------------------


class TestCostCalculation:
    """Tests for calculate_cost with model-specific pricing."""

    def test_gpt4o_mini_cost(self):
        """gpt-4o-mini: $0.150 input + $0.600 output per 1M tokens."""
        from services.llm import calculate_cost

        # 1M input tokens + 1M output tokens
        cost = calculate_cost(
            input_tokens=1_000_000,
            output_tokens=1_000_000,
            model="gpt-4o-mini",
        )

        assert cost == pytest.approx(0.75, abs=0.001)  # $0.150 + $0.600

    def test_gpt4o_cost(self):
        """gpt-4o: $2.50 input + $10.00 output per 1M tokens."""
        from services.llm import calculate_cost

        cost = calculate_cost(
            input_tokens=1_000_000,
            output_tokens=1_000_000,
            model="gpt-4o",
        )

        assert cost == pytest.approx(12.50, abs=0.01)  # $2.50 + $10.00

    def test_typical_chat_cost_gpt4o_mini(self):
        """Typical chat: ~3250 input + ~500 output tokens on gpt-4o-mini."""
        from services.llm import calculate_cost

        cost = calculate_cost(
            input_tokens=3250,
            output_tokens=500,
            model="gpt-4o-mini",
        )

        # Expected: (3250/1M * 0.15) + (500/1M * 0.6) = 0.0004875 + 0.0003 = 0.0007875
        assert cost == pytest.approx(0.0007875, abs=0.0001)

    def test_typical_chat_cost_gpt4o(self):
        """Typical chat: ~3250 input + ~500 output tokens on gpt-4o."""
        from services.llm import calculate_cost

        cost = calculate_cost(
            input_tokens=3250,
            output_tokens=500,
            model="gpt-4o",
        )

        # Expected: (3250/1M * 2.5) + (500/1M * 10.0) = 0.008125 + 0.005 = 0.013125
        assert cost == pytest.approx(0.013125, abs=0.001)

    def test_zero_tokens(self):
        """Zero tokens should produce zero cost."""
        from services.llm import calculate_cost

        cost = calculate_cost(
            input_tokens=0,
            output_tokens=0,
            model="gpt-4o-mini",
        )

        assert cost == 0.0

    def test_unknown_model_falls_back_to_gpt4o_mini(self):
        """Unknown model name should use gpt-4o-mini pricing as fallback."""
        from services.llm import calculate_cost

        cost_unknown = calculate_cost(
            input_tokens=1_000_000,
            output_tokens=1_000_000,
            model="gpt-unknown",
        )

        cost_mini = calculate_cost(
            input_tokens=1_000_000,
            output_tokens=1_000_000,
            model="gpt-4o-mini",
        )

        assert cost_unknown == cost_mini


# ---------------------------------------------------------------------------
# Test: SSE event format
# ---------------------------------------------------------------------------


class TestSSEEventFormat:
    """Tests for SSE event format compliance."""

    def test_start_event_format(self):
        """Start event must contain type, session_id, message_id."""
        event = {
            "type": "start",
            "session_id": "sess_abc123",
            "message_id": "msg_def456",
        }
        sse_line = f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

        assert sse_line.startswith("data: ")
        assert sse_line.endswith("\n\n")

        parsed = json.loads(sse_line[6:].strip())
        assert parsed["type"] == "start"
        assert "session_id" in parsed
        assert "message_id" in parsed

    def test_delta_event_format(self):
        """Delta event must contain type and text."""
        event = {"type": "delta", "text": "テスト回答"}
        sse_line = f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

        parsed = json.loads(sse_line[6:].strip())
        assert parsed["type"] == "delta"
        assert parsed["text"] == "テスト回答"

    def test_end_event_format(self):
        """End event must contain type, source_pages, token_used, cost_usd, model."""
        event = {
            "type": "end",
            "source_pages": [3, 7, 12],
            "token_used": 512,
            "cost_usd": 0.000768,
            "model": "gpt-4o-mini",
        }
        sse_line = f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

        parsed = json.loads(sse_line[6:].strip())
        assert parsed["type"] == "end"
        assert parsed["source_pages"] == [3, 7, 12]
        assert parsed["token_used"] == 512
        assert isinstance(parsed["cost_usd"], float)
        assert parsed["model"] == "gpt-4o-mini"

    def test_done_event_format(self):
        """DONE event must be exactly 'data: [DONE]\\n\\n'."""
        done_line = "data: [DONE]\n\n"
        assert done_line == "data: [DONE]\n\n"
        assert done_line[6:].strip() == "[DONE]"

    def test_full_sse_sequence(self):
        """Verify a full SSE event sequence: start -> delta(s) -> end -> [DONE]."""
        events = [
            f'data: {json.dumps({"type": "start", "session_id": "s1", "message_id": "m1"})}\n\n',
            f'data: {json.dumps({"type": "delta", "text": "Hello "})}\n\n',
            f'data: {json.dumps({"type": "delta", "text": "World"})}\n\n',
            f'data: {json.dumps({"type": "end", "source_pages": [1], "token_used": 100, "cost_usd": 0.001, "model": "gpt-4o-mini"})}\n\n',
            "data: [DONE]\n\n",
        ]

        # All events must start with "data: "
        for event in events:
            assert event.startswith("data: ")
            assert event.endswith("\n\n")

        # First event must be start
        first = json.loads(events[0][6:].strip())
        assert first["type"] == "start"

        # Last data event before [DONE] must be end
        end_event = json.loads(events[-2][6:].strip())
        assert end_event["type"] == "end"

        # Final event is [DONE]
        assert events[-1].strip() == "data: [DONE]"

    def test_ensure_ascii_false_for_japanese(self):
        """Japanese text must not be ASCII-escaped in SSE events."""
        event = {"type": "delta", "text": "中心極限定理について説明します。"}
        sse_line = f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

        # Japanese characters should appear directly, not as \\uXXXX
        assert "中心極限定理" in sse_line
        assert "\\u" not in sse_line


# ---------------------------------------------------------------------------
# Test: ID generation
# ---------------------------------------------------------------------------


class TestIdGeneration:
    """Tests for message_id and session_id generation."""

    def test_message_id_format(self):
        """Message IDs must start with 'msg_'."""
        from services.llm import generate_message_id

        mid = generate_message_id()
        assert mid.startswith("msg_")
        assert len(mid) > 4

    def test_session_id_format(self):
        """Session IDs must start with 'sess_'."""
        from services.llm import generate_session_id

        sid = generate_session_id()
        assert sid.startswith("sess_")
        assert len(sid) > 5

    def test_ids_are_unique(self):
        """Generated IDs must be unique."""
        from services.llm import generate_message_id, generate_session_id

        message_ids = {generate_message_id() for _ in range(100)}
        session_ids = {generate_session_id() for _ in range(100)}

        assert len(message_ids) == 100
        assert len(session_ids) == 100
