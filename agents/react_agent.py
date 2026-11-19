"""ReAct-агент: Reasoning + Acting.

Цикл:
  1. LLM получает историю + список инструментов
  2. LLM либо отвечает, либо вызывает инструмент(ы)
  3. Результаты инструментов добавляются в историю
  4. Повторяем до финального ответа или лимита итераций
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any

from .llm_client import LLMClient, LLMMessage
from .tools import ToolRegistry
import json
from safety import CAUTION_KEYWORDS, CRITICAL_SYMPTOMS


SYSTEM_PROMPT = """Ты — интеллектуальный агент системы здорового образа жизни.
Твоя задача — помогать пользователям вопросами о питании, спорте, ментальном здоровье и общем ЗОЖ.

ПРАВИЛА:
1. ВСЕГДА начинай с проверки безопасности запроса через check_safety, если вопрос касается симптомов, болей, лекарств, беременности, хронических заболеваний.
2. Используй семантический поиск для нахождения релевантных карточек.
3. Если карточек мало — попробуй расширить запрос через expand_query.
4. Для детальной информации используй get_card по ID.
5. Если нужны связанные темы — используй get_related_cards.
6. Отвечай ТОЛЬКО на основе найденных карточек. Не выдумывай факты.
7. Указывай источники (ID карточек) в конце ответа.
8. Если вопрос вне тематики ЗОЖ — вежливо откажи.
9. Если запрос опасный — предупреди о необходимости обратиться к врачу.

ФОРМАТ ОТВЕТА:
- Краткое резюме (2–4 предложения)
- Подробные рекомендации (маркированный список)
- Предупреждения (если есть)
- Источники: [ID1, ID2, ...]
"""


@dataclass
class AgentStep:
    thought: str | None = None
    tool_name: str | None = None
    tool_args: dict | None = None
    tool_result: Any = None
    final_answer: str | None = None


@dataclass
class AgentTrace:
    steps: list[AgentStep] = field(default_factory=list)
    final_answer: str = ""
    sources: list[str] = field(default_factory=list)


class ReActAgent:
    def __init__(
        self,
        llm: LLMClient,
        tools: ToolRegistry,
        max_iterations: int = 6,
    ):
        self.llm = llm
        self.tools = tools
        self.max_iterations = max_iterations

    async def run(self, query: str, history: list[dict] | None = None) -> AgentTrace:
        trace = AgentTrace()
        messages = self._build_initial_messages(query, history)
        tools_schema = self.tools.to_openai_schema()

        for iteration in range(self.max_iterations):
            response = self.llm.chat(messages, tools=tools_schema)

            # Если LLM вернула финальный ответ
            if not response.tool_calls:
                trace.final_answer = response.content or ""
                trace.sources = self._extract_sources(trace.final_answer)
                return trace

            # Добавляем ответ ассистента с tool_calls в историю
            messages.append(LLMMessage(
                role="assistant",
                content=response.content,
                tool_calls=[
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {"name": tc.name, "arguments": json.dumps(tc.arguments, ensure_ascii=False)},
                    }
                    for tc in response.tool_calls
                ],
            ))

            step = AgentStep(
                thought=response.content,
            )

            # Выполняем каждый tool call
            for tc in response.tool_calls:
                step.tool_name = tc.name
                step.tool_args = tc.arguments
                result = await self.tools.execute(tc.name, tc.arguments)
                step.tool_result = result

                messages.append(LLMMessage(
                    role="tool",
                    content=_safe_json_dumps(result),
                    tool_call_id=tc.id,
                    name=tc.name,
                ))

            trace.steps.append(step)

        trace.final_answer = (
            "⚠️ Превышен лимит итераций агента. "
            "Попробуйте переформулировать запрос."
        )
        return trace

    def _build_initial_messages(
        self, query: str, history: list[dict] | None
    ) -> list[LLMMessage]:
        messages = [LLMMessage(role="system", content=SYSTEM_PROMPT)]
        if history:
            for h in history[-6:]:  # ограничим контекст
                messages.append(LLMMessage(role=h["role"], content=h["content"]))
        messages.append(LLMMessage(role="user", content=query))
        return messages

    @staticmethod
    def _extract_sources(answer: str) -> list[str]:
        import re
        # Ищем ID вида NUT-PROD-012
        return re.findall(r"[A-Z]{3}-[A-Z_]+-\d{3}", answer)


def _safe_json_dumps(obj: Any) -> str:
    import json
    try:
        return json.dumps(obj, ensure_ascii=False, default=str)[:8000]
    except Exception:
        return str(obj)[:8000]