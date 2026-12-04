from __future__ import annotations
import re
from models import APIResponse, SearchResult
from .llm_client import LLMClient
from .tools import build_tools
from .react_agent import ReActAgent, AgentTrace


class AgentOrchestrator:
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
        if llm:
            try:
                self.agent = ReActAgent(llm=llm, tools=self.tools)
                print("🤖 [Orchestrator] Агент ReAct успешно создан и готов к работе!")
            except Exception as e:
                print(f"⚠️ [Orchestrator] Ошибка создания агента: {e}")
        else:
            print("⚠️ [Orchestrator] Объект LLM равен None. Будет использоваться fallback-режим (классический поиск).")

    async def chat(
        self,
        query: str,
        history: list[dict] | None = None,
    ) -> APIResponse:
        """Главный вход: агентный чат."""
        if not self.agent:
            return self._fallback_rag(query)

        trace: AgentTrace = await self.agent.run(query, history)

        #Очистка выдуманных источников из текста
        valid_sources = self._collect_source_ids(trace)
        cleaned_message = self._sanitize_sources(trace.final_answer, valid_sources)
        trace.final_answer = cleaned_message

        sources_cards = self._collect_source_cards(valid_sources)
        search_results = [
            SearchResult(card=c, score=1.0) for c in sources_cards
        ]

        safety_warning = self.safety_checker(query)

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
                "sources": valid_sources,
            },
        )

    def _collect_source_ids(self, trace: AgentTrace) -> list[str]:
        """Собираем уникальные реальные ID из шагов агента."""
        seen = set()
        # 1. Берем из явно извлеченных источников
        for card_id in trace.sources:
            if self.search_engine.get_card_by_id(card_id):
                seen.add(card_id)

        # 2. Если не нашли, берем из результатов semantic_search
        if not seen:
            for step in trace.steps:
                if step.tool_name == "semantic_search" and isinstance(step.tool_result, list):
                    for item in step.tool_result:
                        cid = item.get("id")
                        if cid and self.search_engine.get_card_by_id(cid):
                            seen.add(cid)
        return list(seen)

    def _sanitize_sources(self, text: str, valid_sources: list[str]) -> str:
        """
        Удаляет из текста любые упоминания ID, которых нет в valid_sources.
        Ловит форматы вроде [NUT-PROD-001], NUT-PROD-001, или даже выдуманные MENTAL-FACT-001.
        """
        if not valid_sources:
            # Если источников нет вообще, удаляем любые похожие на ID строки, чтобы не вводить в заблуждение
            pattern = r'\[?([A-Z]+-[A-Z_]+-\d{3})\]?'
            return re.sub(pattern, '', text)

        def replacer(match):
            full_match = match.group(0)  # например, "[MENTAL-FACT-001]" или "MENTAL-FACT-001"
            card_id = match.group(1)  # например, "MENTAL-FACT-001"

            if card_id in valid_sources:
                return full_match  # Оставляем, если ID реальный и запрошен
            else:
                return ""  # Удаляем выдуманный ID

        pattern = r'\[?([A-Z]{2,}-[A-Z_]+-\d{3})\]?'

        cleaned_text = re.sub(pattern, replacer, text)

        cleaned_text = re.sub(r'Источники:\s*\n\s*', 'Источники: не найдены в базе.\n', cleaned_text)
        return cleaned_text.strip()

    def _collect_source_cards(self, valid_ids: list[str]) -> list:
        """Возвращает объекты карточек по списку ID."""
        cards = []
        for card_id in valid_ids:
            card = self.search_engine.get_card_by_id(card_id)
            if card:
                cards.append(card)
        return cards

    def _fallback_rag(self, query: str) -> APIResponse:
        """Классический RAG без агента (если LLM недоступна)."""
        from models import SearchQuery as SQ
        sq = SQ(query=query, top_k=5)
        results = self.search_engine.search(sq, min_score=0.3)
        safety_warning = self.safety_checker(query)
        return APIResponse(
            success=True,
            data=results or None,
            message=f"Найдено {len(results)} рекомендаций. "
                    "(LLM недоступна — работает классический поиск)",
            warning=safety_warning if safety_warning.action_recommended != "none" else None,
        )