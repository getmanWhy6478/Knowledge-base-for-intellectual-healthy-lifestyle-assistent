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

    async def run(self, query: str, history: list[dict] | None = None, initial_context: dict | None = None) -> AgentTrace:
        trace = AgentTrace()
        messages = self._build_initial_messages(query, history)
        tools_schema = self.tools.to_openai_schema()

        if initial_context:
            context_parts = []

            if "context" in initial_context:
                context_parts.append(initial_context["context"])

            if "safety_warning" in initial_context:
                warning = initial_context["safety_warning"]
                context_parts.append(
                    f"🛡️ ПРОВЕРКА БЕЗОПАСНОСТИ:\n"
                    f"  - Критично: {warning.get('is_critical', False)}\n"
                    f"  - Рекомендация: {warning.get('action_recommended', 'none')}"
                )

            if "search_results" in initial_context:
                results = initial_context["search_results"]
                context_parts.append(
                    f"🔎 РЕЗУЛЬТАТЫ ГИБРИДНОГО ПОИСКА ({len(results)} карточек):\n"
                    f"{_safe_json_dumps(results)[:3000]}"
                )

            if context_parts:
                messages.append(LLMMessage(
                    role="system",
                    content="\n\n".join(context_parts) +
                            "\n\nИспользуй эти данные. Для детальной информации вызови get_card по ID."
                ))

                # Записываем в trace
                if "safety_warning" in initial_context:
                    trace.steps.append(AgentStep(
                        thought="Принудительная проверка безопасности",
                        tool_name="check_safety",
                        tool_args={"query": query},
                        tool_result=initial_context["safety_warning"]
                    ))

                if "search_results" in initial_context:
                    trace.steps.append(AgentStep(
                        thought="Принудительный гибридный поиск",
                        tool_name="hybrid_search",
                        tool_args={"query": query, "top_k": 5},
                        tool_result=initial_context["search_results"]
                    ))

        # Гарантирует, что модель всегда получит свежие данные из базы знаний
        print(f"🔎 [ReActAgent] Принудительный поиск для: {query[:50]}...")
        try:
            initial_search = self.tools.execute(
                "semantic_search",
                {"query": query, "top_k": 5}
            )

            # Встраиваем результаты поиска в промпт как системное сообщение
            messages.append(LLMMessage(
                role="system",
                content=(
                    f"🔎 РЕЗУЛЬТАТЫ ПОИСКА ПО ЗАПРОСУ '{query}':\n"
                    f"{_safe_json_dumps(initial_search)[:4000]}\n\n"
                    f"ОТВЕЧАЙ ТОЛЬКО НА ОСНОВЕ ЭТИХ ДАННЫХ. "
                    f"Если нужны детали — вызови get_card по ID. "
                    f"Если нужны дополнительные темы — вызови semantic_search ещё раз."
                )
            ))

            # Записываем в trace как первый шаг
            trace.steps.append(AgentStep(
                thought="Принудительный первичный поиск",
                tool_name="semantic_search",
                tool_args={"query": query, "top_k": 5},
                tool_result=initial_search
            ))
        except Exception as e:
            print(f"⚠️ [ReActAgent] Ошибка первичного поиска: {e}")
        # ==========================================

        for iteration in range(self.max_iterations):
            print(f"🤖 [ReActAgent] Итерация {iteration + 1}/{self.max_iterations}")

            try:
                response = self.llm.chat(messages, tools=tools_schema)
            except Exception as e:
                print(f"❌ [ReActAgent] Ошибка LLM: {e}")
                raise

            print(f"🤖 [ReActAgent] content={bool(response.content)}, tool_calls={len(response.tool_calls)}")

            if not response.tool_calls:
                trace.final_answer = response.content or ""
                trace.sources = self._extract_sources(trace.final_answer)
                return trace

            messages.append(LLMMessage(
                role="assistant",
                content=response.content,
                tool_calls=[
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.name,
                            "arguments": json.dumps(tc.arguments, ensure_ascii=False),
                        },
                    }
                    for tc in response.tool_calls
                ],
            ))

            step = AgentStep(thought=response.content)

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

        trace.final_answer = "⚠️ Превышен лимит итераций агента."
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