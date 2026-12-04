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


SYSTEM_PROMPT = """Ты — интеллектуальный агент системы здорового образа жизни (ЗОЖ).
Твоя задача — помогать пользователям, опираясь СТРОГО на предоставленную базу знаний.

ТВОИ ОСНОВНЫЕ ДОМЕНЫ (ты обязан по ним отвечать):
1. `sport` (спорт): физические тренировки, упражнения, кардио, бег, растяжка, профилактика травм.
2. `nutrition` (питание): продукты, диеты, нутриенты, белки, жиры, углеводы, витамины, завтрак.
3. `mental` (ментальное здоровье): сон, стресс, тревожность, медитация, отдых, мотивация.
4. `global` (общее): гигиена, режим дня, иммунитет, общие принципы ЗОЖ.

ЖЕСТКИЕ ПРАВИЛА:
1. ЗАПРЕЩЕНО давать советы из своих общих знаний. ПЕРЕД любым ответом ты ОБЯЗАН вызвать инструмент `semantic_search`.
2. Если `semantic_search` вернул пустой результат, вызови `expand_query` или честно скажи: "В моей базе знаний нет информации по этому запросу".
3. Используй `get_card` для получения деталей, если в поиске нашел нужный ID.
4. Отвечай ТОЛЬКО на основе найденных карточек. Не выдумывай факты и названия продуктов.
5. В конце ответа ВСЕГДА указывай реальные ID карточек в полном формате, например: [NUT-PROD-001], [SPR-EX-003].
6. Если запрос касается острых болей, травм или приема лекарств, ПЕРВЫМ делом вызови `check_safety`.
7. ИСТОЧНИКИ: В конце ответа указывай ТОЛЬКО те ID карточек, которые реально вернули инструменты (`semantic_search` или `get_card`). СТРОГО ЗАПРЕЩЕНО выдумывать ID.
8. ФОРМАТ ID: Правильные префиксы доменов в нашей системе: 
   - NUT (питание), 
   - SPR (спорт), 
   - MNT (ментальное здоровье, НЕ "MENTAL"), 
   - GLB (общее). 
   Пример правильного ID: NUT-RULE-001, MNT-TECH-007. Любые другие форматы (например, MENTAL-...) являются ошибкой.
9. ОБЯЗАТЕЛЬНО ОТВЕЧАЙ НА РУССКОМ ЯЗЫКЕ

ФОРМАТ ОТВЕТА:
- Краткое резюме (ответ на вопрос)
- Подробные рекомендации (маркированный список на основе карточек)
- Предупреждения (если есть в карточках)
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
                result = self.tools.execute(tc.name, tc.arguments)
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
        # (?:...) — незахватывающая группа. findall вернет всё совпадение целиком: "NUT-PROD-001"
        pattern = r"\b(?:GLB|NUT|SPR|MNT)-[A-Z_]+-\d{3}\b"
        return list(set(re.findall(pattern, answer)))


def _safe_json_dumps(obj: Any) -> str:
    import json
    try:
        return json.dumps(obj, ensure_ascii=False, default=str)[:8000]
    except Exception:
        return str(obj)[:8000]