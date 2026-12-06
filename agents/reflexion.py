"""Рефлексия: самопроверка релевантности и обоснованности"""
from __future__ import annotations
from dataclasses import dataclass
from .llm_client import LLMClient, LLMMessage


@dataclass
class ReflexionResult:
    """Результат рефлексии"""
    is_relevant: bool  # ISREL
    is_supported: bool  # ISSUP
    relevance_score: float
    support_score: float
    hallucinations: list[str]
    suggestions: list[str]


class ReflexionJudge:
    """LLM-as-a-judge: проверяет релевантность и обоснованность ответа"""

    def __init__(self, llm: LLMClient):
        self.llm = llm

    async def judge(self, query: str, answer: str, sources: list[str]) -> ReflexionResult:
        """Проверить ответ на релевантность и обоснованность"""
        prompt = f"""Ты — судья качества ответа. Проверь ответ по двум критериям:

Запрос пользователя: {query}

Ответ агента:
{answer}

Источники (карточки):
{chr(10).join(f'- {s}' for s in sources)}

Критерий 1: ISREL (Релевантность)
- Насколько ответ соответствует запросу? (0.0 - 1.0)
- Отвечает ли ответ на вопрос пользователя?

Критерий 2: ISSUP (Обоснованность)
- Насколько ответ подтверждён источниками? (0.0 - 1.0)
- Все ли факты есть в источниках?
- Есть ли галлюцинации (выдуманная информация)?

Формат ответа:
ISREL: [число 0.0-1.0]
ISSUP: [число 0.0-1.0]
Галлюцинации: [список или "нет"]
Рекомендации: [список улучшений или "нет"]"""

        response = self.llm.chat([LLMMessage(role="user", content=prompt)])

        is_relevant = False
        is_supported = False
        relevance_score = 0.0
        support_score = 0.0
        hallucinations = []
        suggestions = []

        if response.content:
            import re

            # Извлечь ISREL
            isrel_match = re.search(r'ISREL:\s*([\d.]+)', response.content)
            if isrel_match:
                relevance_score = float(isrel_match.group(1))
                is_relevant = relevance_score >= 0.7

            # Извлечь ISSUP
            issup_match = re.search(r'ISSUP:\s*([\d.]+)', response.content)
            if issup_match:
                support_score = float(issup_match.group(1))
                is_supported = support_score >= 0.7

            # Извлечь галлюцинации
            hall_match = re.search(r'Галлюцинации:\s*(.+)', response.content)
            if hall_match:
                hall_text = hall_match.group(1).strip()
                if hall_text.lower() != 'нет':
                    hallucinations = [h.strip() for h in hall_text.split(',')]

            # Извлечь рекомендации
            sugg_match = re.search(r'Рекомендации:\s*(.+)', response.content)
            if sugg_match:
                sugg_text = sugg_match.group(1).strip()
                if sugg_text.lower() != 'нет':
                    suggestions = [s.strip() for s in sugg_text.split(',')]

        return ReflexionResult(
            is_relevant=is_relevant,
            is_supported=is_supported,
            relevance_score=relevance_score,
            support_score=support_score,
            hallucinations=hallucinations,
            suggestions=suggestions
        )