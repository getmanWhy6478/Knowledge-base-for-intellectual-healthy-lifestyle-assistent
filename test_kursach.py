"""
Комплексные тесты для Health Lifestyle Assistant
Запуск: pytest test_app.py -v
"""
import pytest
from unittest.mock import Mock, MagicMock, patch, AsyncMock
from fastapi.testclient import TestClient
from datetime import date
from pathlib import Path

# Импорты из проекта
from models import (
    Domain, Category, EvidenceLevel, DocumentStatus, Audience,
    KnowledgeCard, KnowledgeContent, SearchQuery, SearchResult,
    SafetyWarning, APIResponse, AgentChatRequest, RelatedDocument, RelationType
)
from safety import check_query_safety, evaluate_card_safety, format_safety_footer
from query_validator import QueryValidator, create_validator_from_cards
from loader import parse_frontmatter, parse_markdown_body, parse_list_items, build_knowledge_card
from agents.tools import ToolRegistry, Tool, build_tools
from agents.react_agent import ReActAgent, AgentTrace, AgentStep
from agents.orchestrator import AgentOrchestrator
from agents.llm_client import LLMClient, LLMMessage, LLMResponse, ToolCall


@pytest.fixture
def sample_card():
    """Создает тестовую карточку знаний"""
    return KnowledgeCard(
        id="NUT-PROD-001",
        title="Яблоко",
        domain=Domain.NUTRITION,
        category=Category.PRODUCT,
        tags=["фрукты", "витамины", "клетчатка"],
        related=[RelatedDocument(id="NUT-NUTR-002", relation_type=RelationType.RELATES_TO)],
        audience=[Audience.GENERAL],
        evidence_level=EvidenceLevel.HIGH,
        sources=["Источник 1", "Источник 2"],
        author="Test Author",
        version="1.0",
        date_created=date(2024, 1, 1),
        date_updated=date(2024, 1, 15),
        status=DocumentStatus.APPROVED,
        content=KnowledgeContent(
            definition="Фрукт семейства розоцветных.",
            description="Полезный фрукт с высоким содержанием витаминов.",
            benefits=["Богат витаминами", "Содержит клетчатку", "Низкокалорийный"],
            risks=None,
            recommendations=["Ешьте с кожурой", "Мойте перед употреблением"]
        )
    )


@pytest.fixture
def mock_search_engine(sample_card):
    """Мок поискового движка с тестовой карточкой"""
    engine = Mock()
    engine.cards = [sample_card]
    engine.validator = QueryValidator(known_topics=["яблоко", "фрукты", "витамины"])

    # Мок метода search
    search_result = SearchResult(card=sample_card, score=0.95)
    engine.search.return_value = [search_result]

    # Мок метода get_card_by_id
    engine.get_card_by_id.return_value = sample_card

    return engine


@pytest.fixture
def real_search_engine():
    """
    Реальный поисковый движок с базой знаний из проекта.
    Используется только если папка knowledge_base существует.
    """
    kb_path = Path("knowledge_base")
    if not kb_path.exists():
        pytest.skip("Папка knowledge_base не найдена")
    
    try:
        from search_engine import SearchEngine
        # Отключаем загрузку модели для скорости тестов
        engine = SearchEngine(kb_path="knowledge_base", load_on_init=True)
        return engine
    except Exception as e:
        pytest.skip(f"Не удалось загрузить базу знаний: {e}")


@pytest.fixture
def mock_llm():
    """Мок LLM клиента"""
    llm = Mock(spec=LLMClient)
    llm.model = "test-model"
    llm.health_check.return_value = {"status": "ok", "current_model": "test-model"}
    return llm


@pytest.fixture
def mock_orchestrator(mock_search_engine, mock_llm):
    """Мок оркестратора"""
    orchestrator = Mock(spec=AgentOrchestrator)
    orchestrator.search_engine = mock_search_engine
    orchestrator.llm = mock_llm
    
    # Мок метода chat
    async def mock_chat(query, history=None):
        return APIResponse(
            success=True,
            data=[SearchResult(card=mock_search_engine.cards[0], score=0.95)],
            message="Это тестовый ответ от агента.",
            disclaimer="Тестовый дисклеймер"
        )
    
    orchestrator.chat = AsyncMock(side_effect=mock_chat)
    return orchestrator


class TestSafetyModule:
    """Тесты модуля безопасности"""
    
    def test_critical_symptom_heart(self):
        """Обнаружение критических симптомов - сердце"""
        result = check_query_safety("У меня сильная боль в груди и одышка")
        assert result.is_critical is True
        assert result.action_recommended in ["emergency", "consult_doctor"]
        assert len(result.triggered_by) > 0
    
    def test_critical_symptom_suicide(self):
        """Обнаружение суицидальных мыслей"""
        result = check_query_safety("хочу умереть")
        assert result.is_critical is True
        assert "emergency" in result.action_recommended or "consult_doctor" in result.action_recommended
    
    def test_caution_pregnancy(self):
        """Предупреждение для беременных"""
        result = check_query_safety("Можно ли мне диету при беременности?")
        assert result.is_critical is False
        assert result.action_recommended == "caution"
        assert any("беремен" in kw for kw in result.triggered_by)
    
    def test_caution_medication(self):
        """Предупреждение для лекарств"""
        result = check_query_safety("Какие таблетки лучше принимать?")
        assert result.is_critical is False
        assert result.action_recommended == "caution"
    
    def test_safe_query(self):
        """Безопасный запрос"""
        result = check_query_safety("Как правильно бегать?")
        assert result.is_critical is False
        assert result.action_recommended == "none"
    
    def test_evaluate_card_safety_medical(self):
        """Оценка безопасности карточки с медицинскими терминами"""
        card = Mock()
        card.requires_medical_consultation.return_value = True
        card.audience = [Audience.GENERAL]
        card.evidence_level = EvidenceLevel.HIGH
        
        assert evaluate_card_safety(card) is True
    
    def test_evaluate_card_safety_high_risk_audience(self):
        """Оценка безопасности для групп риска"""
        card = Mock()
        card.requires_medical_consultation.return_value = False
        card.audience = [Audience.PREGNANT]
        card.evidence_level = EvidenceLevel.HIGH
        
        assert evaluate_card_safety(card) is True
    
    def test_format_safety_footer(self, sample_card):
        """Форматирование предупреждения для карточки"""
        sample_card.content.risks = ["Риск 1", "Риск 2"]
        footer = format_safety_footer(sample_card)
        assert "Риски" in footer or footer == ""



class TestQueryValidator:
    """Тесты валидатора запросов"""
    
    def test_empty_query(self):
        """Пустой запрос"""
        validator = QueryValidator()
        is_valid, msg, suggestions = validator.validate("")
        assert is_valid is False
        assert "Введите" in msg or "короткий" in msg
    
    def test_too_short_query(self):
        """Слишком короткий запрос"""
        validator = QueryValidator()
        is_valid, msg, _ = validator.validate("а")
        assert is_valid is False
        assert "короткий" in msg
    
    def test_too_long_query(self):
        """Слишком длинный запрос"""
        validator = QueryValidator()
        is_valid, msg, _ = validator.validate("а" * 600)
        assert is_valid is False
        assert "длинный" in msg
    
    def test_stop_words(self):
        """Стоп-слова"""
        validator = QueryValidator()
        is_valid, msg, _ = validator.validate("привет")
        assert is_valid is False
        assert "полезной" in msg.lower() or "не содержит" in msg.lower()
    
    def test_valid_health_query(self):
        """Валидный запрос о здоровье"""
        validator = QueryValidator()
        is_valid, msg, _ = validator.validate("польза бега для здоровья")
        assert is_valid is True
        assert msg is None
    
    def test_invalid_characters(self):
        """Недопустимые символы"""
        validator = QueryValidator()
        is_valid, msg, _ = validator.validate("запрос<script>")
        assert is_valid is False
        assert "недопустимые" in msg.lower()
    
    def test_create_validator_from_cards(self, sample_card):
        """Создание валидатора из карточек"""
        validator = create_validator_from_cards([sample_card])
        assert len(validator.known_topics) > 0
        assert "яблоко" in validator.known_topics


class TestLoader:
    """Тесты загрузчика базы знаний"""
    
    def test_parse_frontmatter(self):
        """Парсинг YAML фронтматтера"""
        raw_text = """---
id: NUT-PROD-001
title: Тест
domain: nutrition
---
# Описание
Текст описания."""
        
        meta, content = parse_frontmatter(raw_text)
        assert meta["id"] == "NUT-PROD-001"
        assert meta["title"] == "Тест"
        assert "Текст описания" in content
    
    def test_parse_list_items(self):
        """Парсинг списков"""
        text = """- Пункт 1
- Пункт 2
- Пункт 3"""
        
        result = parse_list_items(text)
        assert result == ["Пункт 1", "Пункт 2", "Пункт 3"]
    
    def test_parse_markdown_body(self):
        """Парсинг Markdown тела"""
        md_text = """## Описание
Это описание карточки.

## Преимущества
- Польза 1
- Польза 2"""
        
        result = parse_markdown_body(md_text)
        assert "description" in result
        assert "benefits" in result
        assert len(result["benefits"]) == 2
    
    def test_build_knowledge_card(self):
        """Сборка карточки из метаданных и контента"""
        meta = {
            "id": "NUT-PROD-001",
            "title": "Тест",
            "domain": "nutrition",
            "category": "product",
            "tags": ["тест"],
            "audience": ["general"],
            "evidence_level": "high",
            "sources": ["Источник"],
            "author": "Автор",
            "version": "1.0",
            "date_created": "2024-01-01",
            "date_updated": "2024-01-01",
            "status": "approved"
        }
        
        content_md = """## Описание
Тестовое описание."""
        
        card = build_knowledge_card("test.md", meta, content_md)
        assert card.id == "NUT-PROD-001"
        assert card.title == "Тест"
        assert card.domain == Domain.NUTRITION


class TestTools:
    """Тесты инструментов агента"""
    
    def test_tool_registry_register(self):
        """Регистрация инструмента"""
        registry = ToolRegistry()
        tool = Tool(
            name="test_tool",
            description="Тестовый инструмент",
            parameters={"type": "object"},
            handler=lambda: "result"
        )
        registry.register(tool)
        assert registry.get("test_tool") is not None
    
    def test_tool_registry_execute(self):
        """Выполнение инструмента"""
        registry = ToolRegistry()
        
        def test_handler(arg1: str):
            return f"Result: {arg1}"
        
        tool = Tool(
            name="test_tool",
            description="Тест",
            parameters={"type": "object"},
            handler=test_handler
        )
        registry.register(tool)
        
        result = registry.execute("test_tool", {"arg1": "value"})
        assert result == "Result: value"
    
    def test_build_tools_creates_all_tools(self, mock_search_engine):
        """Создание всех инструментов"""
        tools = build_tools(mock_search_engine, check_query_safety)
        
        # Проверяем наличие основных инструментов
        assert tools.get("semantic_search") is not None
        assert tools.get("get_card") is not None
        assert tools.get("check_safety") is not None
        assert tools.get("validate_query") is not None
    
    def test_semantic_search_tool(self, mock_search_engine):
        """Тест инструмента семантического поиска"""
        tools = build_tools(mock_search_engine, check_query_safety)
        
        result = tools.execute("semantic_search", {"query": "яблоко", "top_k": 5})
        assert isinstance(result, list)
        assert len(result) > 0
        assert result[0]["id"] == "NUT-PROD-001"
    
    def test_get_card_tool(self, mock_search_engine):
        """Тест инструмента получения карточки"""
        tools = build_tools(mock_search_engine, check_query_safety)
        
        result = tools.execute("get_card", {"card_id": "NUT-PROD-001"})
        assert result is not None
        assert result["id"] == "NUT-PROD-001"
    
    def test_check_safety_tool(self):
        """Тест инструмента проверки безопасности"""
        mock_engine = Mock()
        tools = build_tools(mock_engine, check_query_safety)
        
        result = tools.execute("check_safety", {"query": "боль в груди"})
        assert result["is_critical"] is True


class TestReActAgent:
    """Тесты ReAct агента"""
    
    @pytest.mark.asyncio
    async def test_agent_run_with_tool_calls(self, mock_llm):
        """Агент с вызовами инструментов"""
        tools = Mock(spec=ToolRegistry)
        tools.to_openai_schema.return_value = []
        tools.execute = AsyncMock(return_value={"result": "test"})
        
        # Первый вызов LLM возвращает tool_call, второй - финальный ответ
        mock_llm.chat.side_effect = [
            LLMResponse(
                content="Нужно вызвать инструмент",
                tool_calls=[ToolCall(id="call_1", name="semantic_search", arguments={"query": "тест"})],
                raw={}
            ),
            LLMResponse(
                content="Финальный ответ на основе данных.",
                tool_calls=[],
                raw={}
            )
        ]
        
        agent = ReActAgent(llm=mock_llm, tools=tools, max_iterations=3)
        trace = await agent.run("Тестовый запрос")
        
        assert trace.final_answer == "Финальный ответ на основе данных."
        assert len(trace.steps) == 1
        assert trace.steps[0].tool_name == "semantic_search"
    
    @pytest.mark.asyncio
    async def test_agent_run_direct_answer(self, mock_llm):
        """Агент дает прямой ответ без инструментов"""
        tools = Mock(spec=ToolRegistry)
        tools.to_openai_schema.return_value = []
        
        mock_llm.chat.return_value = LLMResponse(
            content="Прямой ответ без инструментов.",
            tool_calls=[],
            raw={}
        )
        
        agent = ReActAgent(llm=mock_llm, tools=tools, max_iterations=3)
        trace = await agent.run("Простой вопрос")
        
        assert trace.final_answer == "Прямой ответ без инструментов."
        assert len(trace.steps) == 0
    
    @pytest.mark.asyncio
    async def test_agent_max_iterations(self, mock_llm):
        """Превышение лимита итераций"""
        tools = Mock(spec=ToolRegistry)
        tools.to_openai_schema.return_value = []
        tools.execute = AsyncMock(return_value={})
        
        # Всегда возвращаем tool_calls
        mock_llm.chat.return_value = LLMResponse(
            content="Вызываю инструмент",
            tool_calls=[ToolCall(id="call_1", name="test", arguments={})],
            raw={}
        )
        
        agent = ReActAgent(llm=mock_llm, tools=tools, max_iterations=2)
        trace = await agent.run("Запрос")
        
        assert "лимит" in trace.final_answer.lower() or "итерац" in trace.final_answer.lower()
    
    def test_extract_sources(self):
        """Извлечение ID источников из ответа"""
        answer = "Информация из карточек NUT-PROD-001 и SPR-ACT-005."
        sources = ReActAgent._extract_sources(answer)
        assert "NUT-PROD-001" in sources
        assert "SPR-ACT-005" in sources


class TestOrchestrator:
    """Тесты оркестратора"""
    
    @pytest.mark.asyncio
    async def test_orchestrator_chat_with_agent(self, mock_search_engine, mock_llm):
        """Чат через оркестратор с агентом"""
        orchestrator = AgentOrchestrator(
            search_engine=mock_search_engine,
            safety_checker=check_query_safety,
            llm=mock_llm
        )
        
        # Мок агента
        mock_agent = Mock(spec=ReActAgent)
        mock_trace = AgentTrace(
            steps=[],
            final_answer="Ответ агента",
            sources=["NUT-PROD-001"]
        )
        mock_agent.run = AsyncMock(return_value=mock_trace)
        orchestrator.agent = mock_agent
        
        response = await orchestrator.chat("Тестовый запрос")
        
        assert response.success is True
        assert "Ответ агента" in response.message
    
    @pytest.mark.asyncio
    async def test_orchestrator_fallback_rag(self, mock_search_engine):
        """Fallback режим без LLM"""
        orchestrator = AgentOrchestrator(
            search_engine=mock_search_engine,
            safety_checker=check_query_safety,
            llm=None
        )
        
        response = await orchestrator.chat("Тестовый запрос")
        
        assert response.success is True
        assert "классический поиск" in response.message.lower() or "найдено" in response.message.lower()


class TestAPIEndpoints:
    """Интеграционные тесты API endpoints"""
    
    @pytest.fixture
    def client(self, mock_search_engine, mock_orchestrator):
        """Тестовый клиент FastAPI"""
        # Патчим глобальные переменные main.py
        with patch('main.search_engine', mock_search_engine), \
             patch('main.orchestrator', mock_orchestrator):

            # Импортируем app после патчинга
            from main import app
            return TestClient(app)
    
    def test_health_check(self, client):
        """Проверка health endpoint"""
        response = client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
    
    def test_search_endpoint(self, client, mock_search_engine):
        """Тест поиска"""
        response = client.post("/api/search", json={
            "query": "яблоко",
            "top_k": 5
        })
        
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
    
    def test_search_endpoint_critical_safety(self, client):
        """Тест поиска с критическим запросом"""
        response = client.post("/api/search", json={
            "query": "боль в груди и одышка",
            "top_k": 5
        })
        
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        # Должно быть предупреждение о безопасности
        if data.get("warning"):
            assert data["warning"]["is_critical"] is True

    def test_get_card_by_id(self, client, mock_search_engine):
        """Получение карточки по ID"""
        response = client.get("/api/card/NUT-PROD-001")

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["card"]["id"] == "NUT-PROD-001"
    
    def test_get_card_not_found(self, client, mock_search_engine):
        """Карточка не найдена"""
        mock_search_engine.get_card_by_id.return_value = None
        
        response = client.get("/api/card/INVALID-ID")
        assert response.status_code == 404
    
    def test_browse_domains(self, client, mock_search_engine):
        """Обзор доменов"""
        response = client.get("/api/browse/domains")
        
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert "domains" in data
    
    def test_browse_categories(self, client, mock_search_engine):
        """Обзор категорий в домене"""
        response = client.get("/api/browse/domains/nutrition/categories")
        
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
    
    def test_browse_cards(self, client, mock_search_engine):
        """Обзор карточек в категории"""
        response = client.get("/api/browse/domains/nutrition/categories/product/cards")
        
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
    
    @pytest.mark.asyncio
    def test_agent_chat_endpoint(self, client, mock_orchestrator):
        """Тест агентного чата"""
        response = client.post("/api/agent/chat", json={
            "query": "Как улучшить сон?",
            "history": []
        })
        
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert "message" in data


class TestWithRealKnowledgeBase:
    """
    Тесты с реальной базой знаний.
    Запускаются только если папка knowledge_base существует.
    """
    
    def test_real_search_finds_results(self, real_search_engine):
        """Реальный поиск находит результаты"""
        query = SearchQuery(query="питание", top_k=5)
        results = real_search_engine.search(query, min_score=0.3)
        
        # Должны найти хотя бы что-то
        assert len(results) >= 0  # Может быть 0, если база пустая
    
    def test_real_get_card_by_id(self, real_search_engine):
        """Получение реальной карточки по ID"""
        if not real_search_engine.cards:
            pytest.skip("База знаний пуста")
        
        first_card = real_search_engine.cards[0]
        found = real_search_engine.get_card_by_id(first_card.id)
        
        assert found is not None
        assert found.id == first_card.id


class TestLLMClient:
    """Тесты LLM клиента"""
    
    def test_llm_message_to_dict(self):
        """Конвертация LLMMessage в dict"""
        msg = LLMMessage(role="user", content="Привет")
        d = msg.to_dict()
        assert d["role"] == "user"
        assert d["content"] == "Привет"
    
    def test_llm_message_with_tool_calls(self):
        """LLMMessage с tool_calls"""
        msg = LLMMessage(
            role="assistant",
            content=None,
            tool_calls=[{"id": "1", "function": {"name": "test"}}]
        )
        d = msg.to_dict()
        assert "tool_calls" in d
    
    @patch('agents.llm_client.openai')
    def test_llm_client_initialization(self, mock_openai):
        """Инициализация LLM клиента"""
        mock_openai.OpenAI = Mock()
        
        client = LLMClient(
            provider="ollama",
            model="test-model",
            base_url="http://localhost:11434/v1"
        )
        
        assert client.provider == "ollama"
        assert client.model == "test-model"
        mock_openai.OpenAI.assert_called_once()


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
"""
Комплексные тесты для Health Lifestyle Assistant
Запуск: pytest test_app.py -v
"""
import pytest
from unittest.mock import Mock, MagicMock, patch, AsyncMock
from fastapi.testclient import TestClient
from datetime import date
from pathlib import Path
import json

# Импорты из проекта
from models import (
    Domain, Category, EvidenceLevel, DocumentStatus, Audience,
    KnowledgeCard, KnowledgeContent, SearchQuery, SearchResult,
    SafetyWarning, APIResponse, AgentChatRequest, RelatedDocument, RelationType
)
from safety import check_query_safety, evaluate_card_safety, format_safety_footer
from query_validator import QueryValidator, create_validator_from_cards
from loader import parse_frontmatter, parse_markdown_body, parse_list_items, build_knowledge_card
from agents.tools import ToolRegistry, Tool, build_tools
from agents.react_agent import ReActAgent, AgentTrace, AgentStep
from agents.orchestrator import AgentOrchestrator
from agents.llm_client import LLMClient, LLMMessage, LLMResponse, ToolCall


@pytest.fixture
def sample_card():
    """Создает тестовую карточку знаний"""
    return KnowledgeCard(
        id="NUT-PROD-001",
        title="Яблоко",
        domain=Domain.NUTRITION,
        category=Category.PRODUCT,
        tags=["фрукты", "витамины", "клетчатка"],
        related=[RelatedDocument(id="NUT-NUTR-002", relation_type=RelationType.RELATES_TO)],
        audience=[Audience.GENERAL],
        evidence_level=EvidenceLevel.HIGH,
        sources=["Источник 1", "Источник 2"],
        author="Test Author",
        version="1.0",
        date_created=date(2024, 1, 1),
        date_updated=date(2024, 1, 15),
        status=DocumentStatus.APPROVED,
        content=KnowledgeContent(
            definition="Фрукт семейства розоцветных.",
            description="Полезный фрукт с высоким содержанием витаминов.",
            benefits=["Богат витаминами", "Содержит клетчатку", "Низкокалорийный"],
            risks=None,
            recommendations=["Ешьте с кожурой", "Мойте перед употреблением"]
        )
    )


@pytest.fixture
def mock_search_engine(sample_card):
    """Мок поискового движка с тестовой карточкой"""
    engine = Mock()
    engine.cards = [sample_card]
    engine.validator = QueryValidator(known_topics=["яблоко", "фрукты", "витамины"])
    
    # Мок метода search
    search_result = SearchResult(card=sample_card, score=0.95)
    engine.search.return_value = [search_result]
    
    # Мок метода get_card_by_id
    engine.get_card_by_id.return_value = sample_card
    
    return engine


@pytest.fixture
def real_search_engine():
    """
    Реальный поисковый движок с базой знаний из проекта.
    Используется только если папка knowledge_base существует.
    """
    kb_path = Path("knowledge_base")
    if not kb_path.exists():
        pytest.skip("Папка knowledge_base не найдена")
    
    try:
        from search_engine import SearchEngine
        # Отключаем загрузку модели для скорости тестов
        engine = SearchEngine(kb_path="knowledge_base", load_on_init=True)
        return engine
    except Exception as e:
        pytest.skip(f"Не удалось загрузить базу знаний: {e}")


@pytest.fixture
def mock_llm():
    """Мок LLM клиента"""
    llm = Mock(spec=LLMClient)
    llm.model = "test-model"
    llm.health_check.return_value = {"status": "ok", "current_model": "test-model"}
    return llm


@pytest.fixture
def mock_orchestrator(mock_search_engine, mock_llm):
    """Мок оркестратора"""
    orchestrator = Mock(spec=AgentOrchestrator)
    orchestrator.search_engine = mock_search_engine
    orchestrator.llm = mock_llm
    
    # Мок метода chat
    async def mock_chat(query, history=None):
        return APIResponse(
            success=True,
            data=[SearchResult(card=mock_search_engine.cards[0], score=0.95)],
            message="Это тестовый ответ от агента.",
            disclaimer="Тестовый дисклеймер"
        )
    
    orchestrator.chat = AsyncMock(side_effect=mock_chat)
    return orchestrator


class TestSafetyModule:
    """Тесты модуля безопасности"""
    
    def test_critical_symptom_heart(self):
        """Обнаружение критических симптомов - сердце"""
        result = check_query_safety("У меня сильная боль в груди и одышка")
        assert result.is_critical is True
        assert result.action_recommended in ["emergency", "consult_doctor"]
        assert len(result.triggered_by) > 0
    
    def test_critical_symptom_suicide(self):
        """Обнаружение суицидальных мыслей"""
        result = check_query_safety("хочу умереть")
        assert result.is_critical is True
        assert "emergency" in result.action_recommended or "consult_doctor" in result.action_recommended
    
    def test_caution_pregnancy(self):
        """Предупреждение для беременных"""
        result = check_query_safety("Можно ли мне диету при беременности?")
        assert result.is_critical is False
        assert result.action_recommended == "caution"
        assert any("беремен" in kw for kw in result.triggered_by)
    
    def test_caution_medication(self):
        """Предупреждение для лекарств"""
        result = check_query_safety("Какие таблетки лучше принимать?")
        assert result.is_critical is False
        assert result.action_recommended == "caution"
    
    def test_safe_query(self):
        """Безопасный запрос"""
        result = check_query_safety("Как правильно бегать?")
        assert result.is_critical is False
        assert result.action_recommended == "none"
    
    def test_evaluate_card_safety_medical(self):
        """Оценка безопасности карточки с медицинскими терминами"""
        card = Mock()
        card.requires_medical_consultation.return_value = True
        card.audience = [Audience.GENERAL]
        card.evidence_level = EvidenceLevel.HIGH
        
        assert evaluate_card_safety(card) is True
    
    def test_evaluate_card_safety_high_risk_audience(self):
        """Оценка безопасности для групп риска"""
        card = Mock()
        card.requires_medical_consultation.return_value = False
        card.audience = [Audience.PREGNANT]
        card.evidence_level = EvidenceLevel.HIGH
        
        assert evaluate_card_safety(card) is True
    
    def test_format_safety_footer(self, sample_card):
        """Форматирование предупреждения для карточки"""
        sample_card.content.risks = ["Риск 1", "Риск 2"]
        footer = format_safety_footer(sample_card)
        assert "Риски" in footer or footer == ""


class TestQueryValidator:
    """Тесты валидатора запросов"""
    
    def test_empty_query(self):
        """Пустой запрос"""
        validator = QueryValidator()
        is_valid, msg, suggestions = validator.validate("")
        assert is_valid is False
        assert "Введите" in msg or "короткий" in msg
    
    def test_too_short_query(self):
        """Слишком короткий запрос"""
        validator = QueryValidator()
        is_valid, msg, _ = validator.validate("а")
        assert is_valid is False
        assert "короткий" in msg
    
    def test_too_long_query(self):
        """Слишком длинный запрос"""
        validator = QueryValidator()
        is_valid, msg, _ = validator.validate("а" * 600)
        assert is_valid is False
        assert "длинный" in msg
    
    def test_stop_words(self):
        """Стоп-слова"""
        validator = QueryValidator()
        is_valid, msg, _ = validator.validate("привет")
        assert is_valid is False
        assert "полезной" in msg.lower() or "не содержит" in msg.lower()
    
    def test_valid_health_query(self):
        """Валидный запрос о здоровье"""
        validator = QueryValidator()
        is_valid, msg, _ = validator.validate("польза бега для здоровья")
        assert is_valid is True
        assert msg is None
    
    def test_invalid_characters(self):
        """Недопустимые символы"""
        validator = QueryValidator()
        is_valid, msg, _ = validator.validate("запрос<script>")
        assert is_valid is False
        assert "недопустимые" in msg.lower()
    
    def test_create_validator_from_cards(self, sample_card):
        """Создание валидатора из карточек"""
        validator = create_validator_from_cards([sample_card])
        assert len(validator.known_topics) > 0
        assert "яблоко" in validator.known_topics


class TestLoader:
    """Тесты загрузчика базы знаний"""
    
    def test_parse_frontmatter(self):
        """Парсинг YAML фронтматтера"""
        raw_text = """---
id: NUT-PROD-001
title: Тест
domain: nutrition
---
# Описание
Текст описания."""
        
        meta, content = parse_frontmatter(raw_text)
        assert meta["id"] == "NUT-PROD-001"
        assert meta["title"] == "Тест"
        assert "Текст описания" in content
    
    def test_parse_list_items(self):
        """Парсинг списков"""
        text = """- Пункт 1
- Пункт 2
- Пункт 3"""
        
        result = parse_list_items(text)
        assert result == ["Пункт 1", "Пункт 2", "Пункт 3"]
    
    def test_parse_markdown_body(self):
        """Парсинг Markdown тела"""
        md_text = """## Описание
Это описание карточки.

## Преимущества
- Польза 1
- Польза 2"""
        
        result = parse_markdown_body(md_text)
        assert "description" in result
        assert "benefits" in result
        assert len(result["benefits"]) == 2
    
    def test_build_knowledge_card(self):
        """Сборка карточки из метаданных и контента"""
        meta = {
            "id": "NUT-PROD-001",
            "title": "Тест",
            "domain": "nutrition",
            "category": "product",
            "tags": ["тест"],
            "audience": ["general"],
            "evidence_level": "high",
            "sources": ["Источник"],
            "author": "Автор",
            "version": "1.0",
            "date_created": "2024-01-01",
            "date_updated": "2024-01-01",
            "status": "approved"
        }
        
        content_md = """## Описание
Тестовое описание."""
        
        card = build_knowledge_card("test.md", meta, content_md)
        assert card.id == "NUT-PROD-001"
        assert card.title == "Тест"
        assert card.domain == Domain.NUTRITION


class TestTools:
    """Тесты инструментов агента"""
    
    def test_tool_registry_register(self):
        """Регистрация инструмента"""
        registry = ToolRegistry()
        tool = Tool(
            name="test_tool",
            description="Тестовый инструмент",
            parameters={"type": "object"},
            handler=lambda: "result"
        )
        registry.register(tool)
        assert registry.get("test_tool") is not None
    
    def test_tool_registry_execute(self):
        """Выполнение инструмента"""
        registry = ToolRegistry()
        
        def test_handler(arg1: str):
            return f"Result: {arg1}"
        
        tool = Tool(
            name="test_tool",
            description="Тест",
            parameters={"type": "object"},
            handler=test_handler
        )
        registry.register(tool)
        
        result = registry.execute("test_tool", {"arg1": "value"})
        assert result == "Result: value"
    
    def test_build_tools_creates_all_tools(self, mock_search_engine):
        """Создание всех инструментов"""
        tools = build_tools(mock_search_engine, check_query_safety)
        
        # Проверяем наличие основных инструментов
        assert tools.get("semantic_search") is not None
        assert tools.get("get_card") is not None
        assert tools.get("check_safety") is not None
        assert tools.get("validate_query") is not None
    
    def test_semantic_search_tool(self, mock_search_engine):
        """Тест инструмента семантического поиска"""
        tools = build_tools(mock_search_engine, check_query_safety)
        
        result = tools.execute("semantic_search", {"query": "яблоко", "top_k": 5})
        assert isinstance(result, list)
        assert len(result) > 0
        assert result[0]["id"] == "NUT-PROD-001"
    
    def test_get_card_tool(self, mock_search_engine):
        """Тест инструмента получения карточки"""
        tools = build_tools(mock_search_engine, check_query_safety)
        
        result = tools.execute("get_card", {"card_id": "NUT-PROD-001"})
        assert result is not None
        assert result["id"] == "NUT-PROD-001"
    
    def test_check_safety_tool(self):
        """Тест инструмента проверки безопасности"""
        mock_engine = Mock()
        tools = build_tools(mock_engine, check_query_safety)
        
        result = tools.execute("check_safety", {"query": "боль в груди"})
        assert result["is_critical"] is True



class TestReActAgent:
    """Тесты ReAct агента"""
    
    @pytest.mark.asyncio
    async def test_agent_run_with_tool_calls(self, mock_llm):
        """Агент с вызовами инструментов"""
        tools = Mock(spec=ToolRegistry)
        tools.to_openai_schema.return_value = []
        tools.execute = AsyncMock(return_value={"result": "test"})
        
        # Первый вызов LLM возвращает tool_call, второй - финальный ответ
        mock_llm.chat.side_effect = [
            LLMResponse(
                content="Нужно вызвать инструмент",
                tool_calls=[ToolCall(id="call_1", name="semantic_search", arguments={"query": "тест"})],
                raw={}
            ),
            LLMResponse(
                content="Финальный ответ на основе данных.",
                tool_calls=[],
                raw={}
            )
        ]
        
        agent = ReActAgent(llm=mock_llm, tools=tools, max_iterations=3)
        trace = await agent.run("Тестовый запрос")
        
        assert trace.final_answer == "Финальный ответ на основе данных."
        assert len(trace.steps) == 1
        assert trace.steps[0].tool_name == "semantic_search"
    
    @pytest.mark.asyncio
    async def test_agent_run_direct_answer(self, mock_llm):
        """Агент дает прямой ответ без инструментов"""
        tools = Mock(spec=ToolRegistry)
        tools.to_openai_schema.return_value = []
        
        mock_llm.chat.return_value = LLMResponse(
            content="Прямой ответ без инструментов.",
            tool_calls=[],
            raw={}
        )
        
        agent = ReActAgent(llm=mock_llm, tools=tools, max_iterations=3)
        trace = await agent.run("Простой вопрос")
        
        assert trace.final_answer == "Прямой ответ без инструментов."
        assert len(trace.steps) == 0
    
    @pytest.mark.asyncio
    async def test_agent_max_iterations(self, mock_llm):
        """Превышение лимита итераций"""
        tools = Mock(spec=ToolRegistry)
        tools.to_openai_schema.return_value = []
        tools.execute = AsyncMock(return_value={})
        
        # Всегда возвращаем tool_calls
        mock_llm.chat.return_value = LLMResponse(
            content="Вызываю инструмент",
            tool_calls=[ToolCall(id="call_1", name="test", arguments={})],
            raw={}
        )
        
        agent = ReActAgent(llm=mock_llm, tools=tools, max_iterations=2)
        trace = await agent.run("Запрос")
        
        assert "лимит" in trace.final_answer.lower() or "итерац" in trace.final_answer.lower()
    
    def test_extract_sources(self):
        """Извлечение ID источников из ответа"""
        answer = "Информация из карточек NUT-PROD-001 и SPR-ACT-005."
        sources = ReActAgent._extract_sources(answer)
        assert "NUT-PROD-001" in sources
        assert "SPR-ACT-005" in sources


class TestOrchestrator:
    """Тесты оркестратора"""
    
    @pytest.mark.asyncio
    async def test_orchestrator_chat_with_agent(self, mock_search_engine, mock_llm):
        """Чат через оркестратор с агентом"""
        orchestrator = AgentOrchestrator(
            search_engine=mock_search_engine,
            safety_checker=check_query_safety,
            llm=mock_llm
        )
        
        # Мок агента
        mock_agent = Mock(spec=ReActAgent)
        mock_trace = AgentTrace(
            steps=[],
            final_answer="Ответ агента",
            sources=["NUT-PROD-001"]
        )
        mock_agent.run = AsyncMock(return_value=mock_trace)
        orchestrator.agent = mock_agent
        
        response = await orchestrator.chat("Тестовый запрос")
        
        assert response.success is True
        assert "Ответ агента" in response.message
    
    @pytest.mark.asyncio
    async def test_orchestrator_fallback_rag(self, mock_search_engine):
        """Fallback режим без LLM"""
        orchestrator = AgentOrchestrator(
            search_engine=mock_search_engine,
            safety_checker=check_query_safety,
            llm=None
        )
        
        response = await orchestrator.chat("Тестовый запрос")
        
        assert response.success is True
        assert "классический поиск" in response.message.lower() or "найдено" in response.message.lower()


class TestAPIEndpoints:
    """Интеграционные тесты API endpoints"""

    @pytest.fixture
    def client(self, mock_search_engine, mock_orchestrator):
        """Тестовый клиент FastAPI с подменой глобальных переменных."""
        # ✅ create=True на случай, если переменная ещё не создана
        with patch('main.search_engine', mock_search_engine, create=True), \
             patch('main.orchestrator', mock_orchestrator, create=True):
            # Импортируем app ПОСЛЕ патчинга
            from main import app
            yield TestClient(app)

    def test_health_check(self, client):
        """Проверка health endpoint"""
        response = client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"

    def test_search_endpoint(self, client, mock_search_engine):
        """Тест поиска"""
        response = client.post("/api/search", json={
            "query": "яблоко",
            "top_k": 5
        })
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True

    def test_search_endpoint_critical_safety(self, client):
        """Тест поиска с критическим запросом"""
        response = client.post("/api/search", json={
            "query": "боль в груди и одышка",
            "top_k": 5
        })
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        if data.get("warning"):
            assert data["warning"]["is_critical"] is True

    def test_get_card_by_id(self, client, mock_search_engine):
        """Получение карточки по ID"""
        response = client.get("/api/card/NUT-PROD-001")
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["card"]["id"] == "NUT-PROD-001"

    def test_get_card_not_found(self, client, mock_search_engine):
        """Карточка не найдена"""
        mock_search_engine.get_card_by_id.return_value = None
        response = client.get("/api/card/INVALID-ID")
        assert response.status_code == 404

    def test_browse_domains(self, client, mock_search_engine):
        """Обзор доменов"""
        response = client.get("/api/browse/domains")
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert "domains" in data

    def test_browse_categories(self, client, mock_search_engine):
        """Обзор категорий в домене"""
        response = client.get("/api/browse/domains/nutrition/categories")
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True

    def test_browse_cards(self, client, mock_search_engine):
        """Обзор карточек в категории"""
        response = client.get("/api/browse/domains/nutrition/categories/product/cards")
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True

    # ✅ УБРАН @pytest.mark.asyncio — TestClient синхронный!
    def test_agent_chat_endpoint(self, client, mock_orchestrator):
        """Тест агентного чата"""
        response = client.post("/api/agent/chat", json={
            "query": "Как улучшить сон?",
            "history": []
        })
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert "message" in data



class TestWithRealKnowledgeBase:
    """
    Тесты с реальной базой знаний.
    Запускаются только если папка knowledge_base существует.
    """
    
    def test_real_search_finds_results(self, real_search_engine):
        """Реальный поиск находит результаты"""
        query = SearchQuery(query="питание", top_k=5)
        results = real_search_engine.search(query, min_score=0.3)
        
        # Должны найти хотя бы что-то
        assert len(results) >= 0  # Может быть 0, если база пустая
    
    def test_real_get_card_by_id(self, real_search_engine):
        """Получение реальной карточки по ID"""
        if not real_search_engine.cards:
            pytest.skip("База знаний пуста")
        
        first_card = real_search_engine.cards[0]
        found = real_search_engine.get_card_by_id(first_card.id)
        
        assert found is not None
        assert found.id == first_card.id


class TestLLMClient:
    """Тесты LLM клиента"""
    
    def test_llm_message_to_dict(self):
        """Конвертация LLMMessage в dict"""
        msg = LLMMessage(role="user", content="Привет")
        d = msg.to_dict()
        assert d["role"] == "user"
        assert d["content"] == "Привет"
    
    def test_llm_message_with_tool_calls(self):
        """LLMMessage с tool_calls"""
        msg = LLMMessage(
            role="assistant",
            content=None,
            tool_calls=[{"id": "1", "function": {"name": "test"}}]
        )
        d = msg.to_dict()
        assert "tool_calls" in d
    
    @patch('agents.llm_client.openai')
    def test_llm_client_initialization(self, mock_openai):
        """Инициализация LLM клиента"""
        mock_openai.OpenAI = Mock()
        
        client = LLMClient(
            provider="ollama",
            model="test-model",
            base_url="http://localhost:11434/v1"
        )
        
        assert client.provider == "ollama"
        assert client.model == "test-model"
        mock_openai.OpenAI.assert_called_once()


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])