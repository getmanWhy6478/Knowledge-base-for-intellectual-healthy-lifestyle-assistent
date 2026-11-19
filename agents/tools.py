"""Инструменты агента — обёртки над существующими компонентами."""
from __future__ import annotations
import json
from dataclasses import dataclass, field
from typing import Any, Callable

from models import (
    Audience, Category, Domain, EvidenceLevel, KnowledgeCard, SearchQuery,
)


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict
    handler: Callable[..., Any]
    is_safe: bool = True  # можно вызывать без подтверждения


class ToolRegistry:
    """Реестр инструментов + генерация OpenAI-совместимой схемы."""

    def __init__(self):
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def to_openai_schema(self) -> list[dict]:
        return [
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.parameters,
                },
            }
            for t in self._tools.values()
        ]

    async def execute(self, name: str, arguments: dict) -> dict:
        tool = self._tools.get(name)
        if not tool:
            return {"error": f"Неизвестный инструмент: {name}"}
        try:
            result = tool.handler(**arguments)
            return _serialize(result)
        except Exception as e:
            return {"error": f"Ошибка выполнения {name}: {e}"}


def _serialize(obj: Any) -> Any:
    """Приводим результат к JSON-совместимому виду."""
    if obj is None or isinstance(obj, (str, int, float, bool)):
        return obj
    if isinstance(obj, list):
        return [_serialize(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _serialize(v) for k, v in obj.items()}
    if hasattr(obj, "model_dump"):
        return obj.model_dump()
    return str(obj)


def build_tools(search_engine, safety_checker) -> ToolRegistry:
    reg = ToolRegistry()

    # 1. Семантический поиск
    def semantic_search(
        query: str,
        domain: str | None = None,
        category: str | None = None,
        audience: str | None = None,
        min_evidence: str | None = None,
        top_k: int = 5,
    ) -> list[dict]:
        """Семантический поиск по базе знаний ЗОЖ."""
        domain_filter = [Domain(domain)] if domain else None
        category_filter = None
        if category:
            try:
                category_filter = [Category(category)]
            except ValueError:
                category_filter = None
        audience_filter = None
        if audience:
            try:
                audience_filter = [Audience(audience)]
            except ValueError:
                audience_filter = None
        min_ev = None
        if min_evidence:
            try:
                min_ev = EvidenceLevel(min_evidence)
            except ValueError:
                min_ev = None

        sq = SearchQuery(
            query=query,
            domain_filter=domain_filter,
            category_filter=category_filter,
            audience_filter=audience_filter,
            min_evidence=min_ev,
            top_k=min(max(top_k, 1), 20),
        )
        results = search_engine.search(sq, min_score=0.3)
        return [
            {
                "id": r.card.id,
                "title": r.card.title,
                "domain": r.card.domain,
                "category": r.card.category,
                "score": round(r.score, 3),
                "evidence_level": r.card.evidence_level,
                "snippet": (r.card.content.description or "")[:300],
            }
            for r in results
        ]

    reg.register(Tool(
        name="semantic_search",
        description="Семантический поиск по базе знаний ЗОЖ. "
                    "Возвращает релевантные карточки с оценкой сходства.",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Текст запроса"},
                "domain": {"type": "string", "enum": ["nutrition", "sport", "mental", "global"]},
                "category": {"type": "string", "description": "Тип карточки: product, exercise, technique, myth, fact, rule..."},
                "audience": {"type": "string", "description": "Аудитория: general, children, elderly, athletes..."},
                "min_evidence": {"type": "string", "enum": ["high", "moderate", "low", "expert_opinion"]},
                "top_k": {"type": "integer", "default": 5},
            },
            "required": ["query"],
        },
        handler=semantic_search,
    ))

    # 2. Получение карточки по ID
    def get_card(card_id: str) -> dict | None:
        """Получить полную карточку по ID (например, NUT-PROD-012)."""
        card = search_engine.get_card_by_id(card_id)
        if not card:
            return None
        return _serialize(card)

    reg.register(Tool(
        name="get_card",
        description="Получить полную карточку знаний по её ID. "
                    "ID имеет формат ДОМЕН-КАТЕГОРИЯ-НОМЕР, например NUT-PROD-012.",
        parameters={
            "type": "object",
            "properties": {
                "card_id": {"type": "string", "description": "ID карточки"},
            },
            "required": ["card_id"],
        },
        handler=get_card,
    ))

    # 3. Связанные карточки
    def get_related_cards(card_id: str) -> list[dict]:
        """Получить связанные с карточкой документы."""
        card = search_engine.get_card_by_id(card_id)
        if not card:
            return []
        out = []
        for rel in card.related:
            linked = search_engine.get_card_by_id(rel.id)
            if linked:
                out.append({
                    "id": linked.id,
                    "title": linked.title,
                    "relation_type": rel.relation_type,
                })
        return out

    reg.register(Tool(
        name="get_related_cards",
        description="Получить карточки, связанные с указанной (перекрёстные ссылки).",
        parameters={
            "type": "object",
            "properties": {"card_id": {"type": "string"}},
            "required": ["card_id"],
        },
        handler=get_related_cards,
    ))

    # 4. Проверка безопасности
    def check_safety(query: str) -> dict:
        """Проверить запрос на наличие опасных симптомов/ситуаций."""
        warning = safety_checker(query)
        return _serialize(warning)

    reg.register(Tool(
        name="check_safety",
        description="Проверить запрос пользователя на медицинские риски. "
                    "Обязательно вызывайте перед ответом на вопросы о симптомах, "
                    "болях, лекарствах, беременности.",
        parameters={
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        },
        handler=check_safety,
    ))

    # 5. Валидация запроса
    def validate_query(query: str) -> dict:
        """Валидировать запрос и получить подсказки."""
        if not search_engine.validator:
            return {"valid": True}
        is_valid, error_msg, suggestions = search_engine.validator.validate(query)
        return {
            "valid": is_valid,
            "error": error_msg,
            "suggestions": suggestions,
        }

    reg.register(Tool(
        name="validate_query",
        description="Проверить корректность запроса пользователя и получить подсказки.",
        parameters={
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        },
        handler=validate_query,
    ))

    # 6. Навигация по доменам/категориям
    def browse_knowledge_base(domain: str | None = None) -> dict:
        """Обзор структуры базы знаний: домены и категории с количеством карточек."""
        counts: dict[str, dict[str, int]] = {}
        for c in search_engine.cards:
            d = getattr(c.domain, "value", c.domain)
            cat = getattr(c.category, "value", c.category)
            if domain and d != domain:
                continue
            counts.setdefault(d, {})
            counts[d][cat] = counts[d].get(cat, 0) + 1
        return {"structure": counts, "total": len(search_engine.cards)}

    reg.register(Tool(
        name="browse_knowledge_base",
        description="Посмотреть структуру базы знаний: какие домены и категории есть, "
                    "сколько в них карточек. Полезно, когда запрос общий.",
        parameters={
            "type": "object",
            "properties": {
                "domain": {"type": "string", "description": "Опционально: конкретный домен"},
            },
        },
        handler=browse_knowledge_base,
    ))

    # 7. Расширение запроса
    def expand_query(query: str) -> dict:
        """Подобрать синонимы и связанные термины для расширения запроса."""
        # Простая эвристика + известные темы из валидатора
        synonyms = {
            "похудеть": ["снижение веса", "дефицит калорий", "метаболизм"],
            "стресс": ["тревога", "напряжение", "кортизол", "релаксация"],
            "сон": ["бессонница", "режим сна", "мелатонин"],
            "белок": ["протеин", "аминокислоты"],
            "тренировка": ["упражнения", "физическая нагрузка", "спорт"],
        }
        q = query.lower()
        expansions = []
        for key, syns in synonyms.items():
            if key in q:
                expansions.extend(syns)
        if search_engine.validator and search_engine.validator.known_topics:
            # добавим ближайшие темы
            expansions.extend(search_engine.validator.known_topics[:3])
        return {"original": query, "expansions": list(set(expansions))[:8]}

    reg.register(Tool(
        name="expand_query",
        description="Расширить запрос синонимами и связанными терминами для лучшего поиска.",
        parameters={
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        },
        handler=expand_query,
    ))

    return reg