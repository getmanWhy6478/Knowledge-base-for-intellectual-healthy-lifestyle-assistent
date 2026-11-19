from __future__ import annotations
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
            self.agent = ReActAgent(llm=llm, tools=self.tools)

    async def chat(
        self,
        query: str,
        history: list[dict] | None = None,
    ) -> APIResponse:
        """Главный вход: агентный чат."""
        if not self.agent:
            # Fallback — классический RAG без агента
            return self._fallback_rag(query)

        trace: AgentTrace = await self.agent.run(query, history)

        # Собираем карточки-источники из trace
        sources_cards = self._collect_source_cards(trace)
        search_results = [
            SearchResult(card=c, score=1.0) for c in sources_cards
        ]

        # Проверка безопасности итогового ответа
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
                "sources": trace.sources,
            },
        )

    def _collect_source_cards(self, trace: AgentTrace) -> list:
        """Собираем уникальные карточки, упомянутые в источниках."""
        seen = set()
        cards = []
        for card_id in trace.sources:
            if card_id in seen:
                continue
            card = self.search_engine.get_card_by_id(card_id)
            if card:
                cards.append(card)
                seen.add(card_id)
        # Если источников нет — возьмём результаты semantic_search из trace
        if not cards:
            for step in trace.steps:
                if step.tool_name == "semantic_search" and isinstance(step.tool_result, list):
                    for item in step.tool_result[:5]:
                        cid = item.get("id")
                        if cid and cid not in seen:
                            c = self.search_engine.get_card_by_id(cid)
                            if c:
                                cards.append(c)
                                seen.add(cid)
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