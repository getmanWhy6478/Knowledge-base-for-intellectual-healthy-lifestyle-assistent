"""Оркестратор с полной архитектурой: нормализация, маршрутизация, гибридный поиск, рефлексия"""
from __future__ import annotations
import re
from models import APIResponse, SearchResult, SafetyWarning, UserProfile
from .llm_client import LLMClient
from .tools import build_tools
from .react_agent import ReActAgent, AgentTrace
from .normalizer import QueryNormalizer
from .router import QueryRouter
from .hybrid_search import HybridSearchEngine
from .reflexion import ReflexionJudge
from .langgraph_agent import LangGraphAgent


class AgentOrchestrator:
    """Оркестратор с полной агентной архитектурой"""

    def __init__(
            self,
            search_engine,
            safety_checker,
            llm: LLMClient | None = None,
    ):
        self.search_engine = search_engine
        self.safety_checker = safety_checker
        self.tools = build_tools(search_engine, safety_checker)
        self.llm = llm
        self.agent: ReActAgent | None = None

        # Новые компоненты
        self.normalizer = QueryNormalizer()
        self.router = QueryRouter()
        self.hybrid_search = HybridSearchEngine(search_engine) if search_engine else None
        self.reflexion = ReflexionJudge(llm) if llm else None
        self.langgraph_agent = LangGraphAgent(llm) if llm else None

        if llm:
            self.agent = ReActAgent(llm=llm, tools=self.tools)

    async def chat(
            self,
            query: str,
            history: list[dict] | None = None,
            user_profile: UserProfile | None = None,
    ) -> APIResponse:
        """Главный вход: полная агентная обработка"""
        import traceback

        if not self.agent:
            return self._fallback_rag(query)

        try:
            print(f"🔄 [Orchestrator] Запуск полной агентной обработки: {query[:50]}...")

            # === ШАГ 1: Нормализация ===
            print("📝 [Orchestrator] Шаг 1: Нормализация запроса...")
            normalized = self.normalizer.normalize(query)
            print(f"   Интент: {normalized.intent}, Ключевые слова: {normalized.keywords}")

            # === ШАГ 2: Модуль безопасности ===
            print("🛡️ [Orchestrator] Шаг 2: Проверка безопасности...")
            safety_warning = self.safety_checker(query)

            if safety_warning.is_critical:
                print("⚠️ [Orchestrator] Критический риск — эскалация")
                return APIResponse(
                    success=True,
                    message=f"⚠️ {safety_warning.message}",
                    warning=safety_warning,
                    disclaimer="Система обнаружила критический риск. Требуется немедленная медицинская помощь."
                )

            # === ШАГ 3: Маршрутизация ===
            print("🔀 [Orchestrator] Шаг 3: Маршрутизация запроса...")
            route = self.router.route(query, normalized.keywords)
            print(f"   Домен: {route.domain}, Категория: {route.category}, Уверенность: {route.confidence:.2f}")

            # === ШАГ 4: Гибридный поиск ===
            print("🔎 [Orchestrator] Шаг 4: Гибридный поиск...")
            hybrid_results = self.hybrid_search.search(query, top_k=5)
            print(f"   Найдено: {len(hybrid_results)} карточек")

            # === ШАГ 5: Запуск агента с контекстом ===
            print("🤖 [Orchestrator] Шаг 5: Запуск агента...")

            # Подготовить контекст
            context_parts = [
                f"Нормализованный запрос: {normalized.normalized}",
                f"Интент: {normalized.intent}",
                f"Маршрут: домен={route.domain.value if route.domain else 'не определён'}, категория={route.category.value if route.category else 'не определена'}",
                f"Результаты поиска: {len(hybrid_results)} карточек"
            ]

            if user_profile:
                context_parts.append(f"Профиль пользователя: {user_profile.to_prompt_context()}")

            context = "\n".join(context_parts)

            trace: AgentTrace = await self.agent.run(
                query,
                history,
                initial_context={
                    "safety_warning": self._serialize_warning(safety_warning),
                    "search_results": [
                        {
                            "id": r.card.id,
                            "title": r.card.title,
                            "vector_score": r.vector_score,
                            "graph_score": r.graph_score,
                            "combined_score": r.combined_score
                        }
                        for r in hybrid_results
                    ],
                    "context": context
                }
            )

            print(f"✅ [Orchestrator] Агент завершил работу, шагов: {len(trace.steps)}")

            # === ШАГ 6: Рефлексия ===
            print("🔍 [Orchestrator] Шаг 6: Рефлексия (LLM-as-a-judge)...")
            valid_sources = self._collect_source_ids(trace)
            reflexion_result = await self.reflexion.judge(
                query,
                trace.final_answer,
                valid_sources
            )

            print(f"   ISREL: {reflexion_result.relevance_score:.2f}, ISSUP: {reflexion_result.support_score:.2f}")
            print(f"   Галлюцинации: {len(reflexion_result.hallucinations)}")

            # === ШАГ 7: Очистка и формирование ответа ===
            cleaned_message = self._sanitize_sources(trace.final_answer, valid_sources)
            trace.final_answer = cleaned_message

            sources_cards = self._collect_source_cards(valid_sources)
            search_results = [
                SearchResult(card=c, score=1.0) for c in sources_cards
            ]

            # === ШАГ 8: Структурированный выход ===
            structured_response = {
                "normalized_query": normalized.normalized,
                "intent": normalized.intent,
                "route": {
                    "domain": route.domain.value if route.domain else None,
                    "category": route.category.value if route.category else None,
                    "confidence": route.confidence
                },
                "reflexion": {
                    "is_relevant": reflexion_result.is_relevant,
                    "is_supported": reflexion_result.is_supported,
                    "relevance_score": reflexion_result.relevance_score,
                    "support_score": reflexion_result.support_score,
                    "hallucinations": reflexion_result.hallucinations
                },
                "sources": valid_sources
            }

            return APIResponse(
                success=True,
                data=search_results or None,
                message=trace.final_answer,
                warning=safety_warning if safety_warning.action_recommended != "none" else None,
                disclaimer="Ответ сгенерирован ИИ-агентом на основе базы знаний. Не является медицинской рекомендацией.",
                meta={
                    "agent_trace": [
                        {
                            "thought": s.thought,
                            "tool": s.tool_name,
                            "args": s.tool_args,
                        }
                        for s in trace.steps
                    ],
                    "structured_response": structured_response
                },
            )

        except Exception as e:
            print(f"❌ [Orchestrator] ОШИБКА: {type(e).__name__}: {e}")
            print(traceback.format_exc())
            print("🔄 [Orchestrator] Переключаемся на fallback-режим")

            fallback_response = self._fallback_rag(query)
            fallback_response.message = (
                f"⚠️ Агент столкнулся с ошибкой: {e}\n\n"
                f"Переключено на классический поиск:\n\n"
                f"{fallback_response.message}"
            )
            return fallback_response

    def _serialize_warning(self, warning) -> dict:
        """Сериализовать предупреждение"""
        return {
            "is_critical": warning.is_critical,
            "message": warning.message,
            "action_recommended": warning.action_recommended,
            "triggered_by": warning.triggered_by or []
        }

    def _collect_source_ids(self, trace: AgentTrace) -> list[str]:
        """Собираем уникальные реальные ID из шагов агента"""
        seen = set()

        for card_id in trace.sources:
            if self.search_engine.get_card_by_id(card_id):
                seen.add(card_id)

        if not seen:
            for step in trace.steps:
                if step.tool_name == "semantic_search" and isinstance(step.tool_result, list):
                    for item in step.tool_result:
                        cid = item.get("id")
                        if cid and self.search_engine.get_card_by_id(cid):
                            seen.add(cid)

        return list(seen)

    def _sanitize_sources(self, text: str, valid_sources: list[str]) -> str:
        if not valid_sources:
            pattern = r'\[?([A-Z]+-[A-Z_]+-\d{3})\]?'
            return re.sub(pattern, '', text)

        def replacer(match):
            full_match = match.group(0)
            card_id = match.group(1)
            if card_id in valid_sources:
                return full_match
            else:
                return ""

        pattern = r'\[?([A-Z]{2,}-[A-Z_]+-\d{3})\]?'
        cleaned_text = re.sub(pattern, replacer, text)
        cleaned_text = re.sub(r'Источники:\s*\n\s*', 'Источники: не найдены в базе.\n', cleaned_text)
        return cleaned_text.strip()

    def _collect_source_cards(self, valid_ids: list[str]) -> list:
        """Возвращает объекты карточек по списку ID"""
        cards = []
        for card_id in valid_ids:
            card = self.search_engine.get_card_by_id(card_id)
            if card:
                cards.append(card)
        return cards

    def _fallback_rag(self, query: str) -> APIResponse:
        from models import SearchQuery as SQ
        sq = SQ(query=query, top_k=5)
        results = self.search_engine.search(sq, min_score=0.3)
        safety_warning = self.safety_checker(query)
        return APIResponse(
            success=True,
            data=results or None,
            message=f"Найдено {len(results)} рекомендаций. (LLM недоступна — работает классический поиск)",
            warning=safety_warning if safety_warning.action_recommended != "none" else None,
        )