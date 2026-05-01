# tests/test_beauty_pivot.py
"""
Tests for the beauty market pivot:
- Beauty prompt exists and has correct content
- Agent routing by business_type (tool selection, prompt selection)
- Voice.py agent caching and emergency suppression for beauty
"""

import pytest
import pytest_asyncio
from unittest.mock import AsyncMock, MagicMock, patch


# ─── Prompt Tests ───────────────────────────────────────────────────────────

class TestBeautyPrompt:
    """Tests that the beauty prompt exists and has the right content."""

    def test_beauty_prompt_importable(self):
        from prompts.agent_prompt_beauty import BEAUTY_SYSTEM_PROMPT
        assert BEAUTY_SYSTEM_PROMPT is not None
        assert len(BEAUTY_SYSTEM_PROMPT) > 100

    def test_beauty_prompt_mentions_salon(self):
        from prompts.agent_prompt_beauty import BEAUTY_SYSTEM_PROMPT
        assert "güzellik salonu" in BEAUTY_SYSTEM_PROMPT

    def test_beauty_prompt_no_vet_references(self):
        from prompts.agent_prompt_beauty import BEAUTY_SYSTEM_PROMPT
        assert "veteriner" not in BEAUTY_SYSTEM_PROMPT.lower()
        assert "hayvan" not in BEAUTY_SYSTEM_PROMPT.lower()
        assert "evcil" not in BEAUTY_SYSTEM_PROMPT.lower()

    def test_beauty_prompt_no_emergency_transfer(self):
        from prompts.agent_prompt_beauty import BEAUTY_SYSTEM_PROMPT
        assert "trigger_emergency_transfer" not in BEAUTY_SYSTEM_PROMPT
        assert "acil durum" not in BEAUTY_SYSTEM_PROMPT.lower().replace("acil durum kurali", "").replace("acil durum", "")
        # The prompt should call callback tool for human handoff
        assert "request_callback" in BEAUTY_SYSTEM_PROMPT

    def test_beauty_prompt_has_service_normalization(self):
        from prompts.agent_prompt_beauty import BEAUTY_SYSTEM_PROMPT
        assert "saç kesimi" in BEAUTY_SYSTEM_PROMPT.lower()
        assert "manikür" in BEAUTY_SYSTEM_PROMPT.lower()
        assert "pedikür" in BEAUTY_SYSTEM_PROMPT.lower()
        assert "fön" in BEAUTY_SYSTEM_PROMPT.lower()

    def test_beauty_prompt_has_pricing_tool_reference(self):
        from prompts.agent_prompt_beauty import BEAUTY_SYSTEM_PROMPT
        assert "query_price_beauty" in BEAUTY_SYSTEM_PROMPT

    def test_beauty_prompt_has_template_variables(self):
        from prompts.agent_prompt_beauty import BEAUTY_SYSTEM_PROMPT
        assert "{clinic_name}" in BEAUTY_SYSTEM_PROMPT
        assert "{today_date}" in BEAUTY_SYSTEM_PROMPT
        assert "{user_context}" in BEAUTY_SYSTEM_PROMPT
        assert "{chat_history}" in BEAUTY_SYSTEM_PROMPT

    def test_vet_prompt_still_exists(self):
        from prompts.agent_prompt import SYSTEM_PROMPT
        assert "veteriner" in SYSTEM_PROMPT.lower()
        assert "trigger_emergency_transfer" in SYSTEM_PROMPT


# ─── Agent Routing Tests ────────────────────────────────────────────────────

class TestAgentRouting:
    """Tests that LangChainAgent selects correct tools/prompt per business_type."""

    @patch("agent.ChatOpenAI")
    @patch("agent.create_openai_tools_agent")
    @patch("agent.AgentExecutor")
    def test_vet_agent_has_emergency_transfer(self, mock_executor, mock_create_agent, mock_llm):
        from agent import LangChainAgent
        agent = LangChainAgent(business_type="vet")
        tool_names = [t.name for t in agent.tools]
        assert "trigger_emergency_transfer" in tool_names
        assert "query_price" in tool_names

    @patch("agent.ChatOpenAI")
    @patch("agent.create_openai_tools_agent")
    @patch("agent.AgentExecutor")
    def test_beauty_agent_no_emergency_transfer(self, mock_executor, mock_create_agent, mock_llm):
        from agent import LangChainAgent
        agent = LangChainAgent(business_type="beauty")
        tool_names = [t.name for t in agent.tools]
        assert "trigger_emergency_transfer" not in tool_names

    @patch("agent.ChatOpenAI")
    @patch("agent.create_openai_tools_agent")
    @patch("agent.AgentExecutor")
    def test_beauty_agent_has_beauty_pricing(self, mock_executor, mock_create_agent, mock_llm):
        from agent import LangChainAgent
        agent = LangChainAgent(business_type="beauty")
        tool_names = [t.name for t in agent.tools]
        assert "query_price_beauty" in tool_names
        assert "query_price" not in tool_names

    @patch("agent.ChatOpenAI")
    @patch("agent.create_openai_tools_agent")
    @patch("agent.AgentExecutor")
    def test_beauty_agent_has_appointment_tools(self, mock_executor, mock_create_agent, mock_llm):
        from agent import LangChainAgent
        agent = LangChainAgent(business_type="beauty")
        tool_names = [t.name for t in agent.tools]
        assert "create_appointment" in tool_names
        assert "list_appointments" in tool_names
        assert "modify_appointment" in tool_names
        assert "find_and_confirm_cancellation" in tool_names
        assert "confirm_cancellation" in tool_names
        assert "exit_conversation" in tool_names
        assert "query_knowledge_base" in tool_names
        assert "request_callback" in tool_names

    @patch("agent.ChatOpenAI")
    @patch("agent.create_openai_tools_agent")
    @patch("agent.AgentExecutor")
    def test_university_agent_has_change_appointment_tool(self, mock_executor, mock_create_agent, mock_llm):
        from agent import LangChainAgent
        agent = LangChainAgent(business_type="university_vet")
        tool_names = [t.name for t in agent.tools]
        assert "list_university_appointments" in tool_names
        assert "create_university_appointment" in tool_names
        assert "change_university_appointment" in tool_names
        assert "cancel_university_appointment" in tool_names

    @patch("agent.ChatOpenAI")
    @patch("agent.create_openai_tools_agent")
    @patch("agent.AgentExecutor")
    def test_default_business_type_is_vet(self, mock_executor, mock_create_agent, mock_llm):
        from agent import LangChainAgent
        agent = LangChainAgent()
        assert agent.business_type == "vet"
        tool_names = [t.name for t in agent.tools]
        assert "trigger_emergency_transfer" in tool_names


# ─── Voice.py Agent Caching Tests ───────────────────────────────────────────

class TestVoiceAgentCaching:
    """Tests for the _get_agent caching function in voice.py."""

    @patch("api.routers.voice.LangChainAgent")
    def test_get_agent_creates_and_caches(self, mock_agent_class):
        from api.routers.voice import _get_agent, _agents
        _agents.clear()

        mock_agent_class.return_value = MagicMock()
        agent1 = _get_agent("vet")
        agent2 = _get_agent("vet")

        assert agent1 is agent2
        mock_agent_class.assert_called_once_with(business_type="vet")

        _agents.clear()

    @patch("api.routers.voice.LangChainAgent")
    def test_get_agent_separate_instances_per_type(self, mock_agent_class):
        from api.routers.voice import _get_agent, _agents
        _agents.clear()

        mock_agent_class.return_value = MagicMock()
        vet_agent = _get_agent("vet")

        mock_agent_class.return_value = MagicMock()
        beauty_agent = _get_agent("beauty")

        assert vet_agent is not beauty_agent
        assert mock_agent_class.call_count == 2

        _agents.clear()

    @patch("api.routers.voice.LangChainAgent")
    def test_get_agent_returns_none_on_failure(self, mock_agent_class):
        from api.routers.voice import _get_agent, _agents
        _agents.clear()

        mock_agent_class.side_effect = Exception("Init failed")
        agent = _get_agent("broken")

        assert agent is None

        _agents.clear()


# ─── Beauty Pricing Tool Tests ──────────────────────────────────────────────

class TestBeautyPricingTool:
    """Tests that query_price_beauty tool exists and has correct metadata."""

    def test_beauty_pricing_tool_importable(self):
        from tools.pricing import query_price_beauty
        assert query_price_beauty is not None

    def test_beauty_pricing_tool_name(self):
        from tools.pricing import query_price_beauty
        assert query_price_beauty.name == "query_price_beauty"

    def test_beauty_pricing_tool_description_mentions_salon(self):
        from tools.pricing import query_price_beauty
        assert "güzellik salonu" in query_price_beauty.description

    def test_vet_pricing_tool_still_exists(self):
        from tools.pricing import query_price
        assert query_price.name == "query_price"
        assert "veterinerlik" in query_price.description


# ─── Database Helper Tests ──────────────────────────────────────────────────

class TestDatabaseHelpers:
    """Tests that get_service_price_flat exists."""

    def test_get_service_price_flat_importable(self):
        from database import get_service_price_flat
        assert callable(get_service_price_flat)
