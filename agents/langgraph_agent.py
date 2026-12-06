"""Пакет агентов: планирование, верификация, подбор альтернатив"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any
from .llm_client import LLMClient, LLMMessage


@dataclass
class Plan:
    """План действий агента"""
    steps: list[str]
    reasoning: str


@dataclass
class Verification:
    """Результат верификации"""
    is_valid: bool
    issues: list[str]
    suggestions: list[str]


@dataclass
class Alternative:
    """Альтернативный подход"""
    description: str
    confidence: float


class LangGraphAgent:
    """Агент с планированием, верификацией и подбором альтернатив"""

    def __init__(self, llm: LLMClient):
        self.llm = llm

    async def plan(self, query: str, context: str) -> Plan:
        """Создать план действий"""
        prompt = f"""Ты — агент-планировщик. Создай план действий для ответа на запрос.

Запрос: {query}

Контекст:
{context}

Создай план из 2-4 шагов. Каждый шаг должен быть конкретным действием.

Формат ответа:
1. [шаг 1]
2. [шаг 2]
...

Обоснование: [почему выбран этот план]"""

        response = self.llm.chat([LLMMessage(role="user", content=prompt)])

        steps = []
        reasoning = ""

        if response.content:
            lines = response.content.split('\n')
            for line in lines:
                if line.strip().startswith(('1.', '2.', '3.', '4.', '5.')):
                    step = re.sub(r'^\d+\.\s*', '', line.strip())
                    steps.append(step)
                elif line.strip().startswith('Обоснование:'):
                    reasoning = line.replace('Обоснование:', '').strip()

        return Plan(steps=steps, reasoning=reasoning)

    async def verify(self, answer: str, sources: list[str]) -> Verification:
        """Верифицировать ответ"""
        prompt = f"""Ты — агент-верификатор. Проверь ответ на соответствие источникам.

Ответ:
{answer}

Источники: {', '.join(sources)}

Проверь:
1. Все ли факты в ответе есть в источниках?
2. Нет ли противоречий?
3. Нет ли выдуманной информации?

Формат ответа:
Валиден: [да/нет]
Проблемы: [список проблем или "нет"]
Рекомендации: [список рекомендаций или "нет"]"""

        response = self.llm.chat([LLMMessage(role="user", content=prompt)])

        is_valid = True
        issues = []
        suggestions = []

        if response.content:
            if "Валиден: нет" in response.content or "Валиден: Нет" in response.content:
                is_valid = False

            lines = response.content.split('\n')
            for line in lines:
                if line.strip().startswith('Проблемы:'):
                    issues_text = line.replace('Проблемы:', '').strip()
                    if issues_text.lower() != 'нет':
                        issues = [i.strip() for i in issues_text.split(',')]
                elif line.strip().startswith('Рекомендации:'):
                    sugg_text = line.replace('Рекомендации:', '').strip()
                    if sugg_text.lower() != 'нет':
                        suggestions = [s.strip() for s in sugg_text.split(',')]

        return Verification(is_valid=is_valid, issues=issues, suggestions=suggestions)

    async def find_alternatives(self, query: str, failed_approach: str) -> list[Alternative]:
        """Найти альтернативные подходы"""
        prompt = f"""Ты — агент-стратег. Предложи альтернативные подходы к запросу.

Запрос: {query}
Неудачный подход: {failed_approach}

Предложи 2-3 альтернативных подхода.

Формат ответа:
1. [подход 1] (уверенность: X%)
2. [подход 2] (уверенность: Y%)
..."""

        response = self.llm.chat([LLMMessage(role="user", content=prompt)])

        alternatives = []
        if response.content:
            import re
            matches = re.findall(r'(\d+)\.\s*(.+?)\(уверенность:\s*(\d+)%\)', response.content)
            for match in matches:
                alternatives.append(Alternative(
                    description=match[1].strip(),
                    confidence=int(match[2]) / 100
                ))

        return alternatives