"""Нормализация пользовательского запроса"""
from __future__ import annotations
import re
from dataclasses import dataclass


@dataclass
class NormalizedQuery:
    """Нормализованный запрос"""
    original: str
    normalized: str
    keywords: list[str]
    intent: str  # "information", "recommendation", "safety_check", "comparison"


class QueryNormalizer:
    """Нормализует запрос: очищает, извлекает ключевые слова, определяет интент"""

    def __init__(self):
        self.stop_words = {
            "как", "что", "где", "когда", "почему", "зачем", "можно", "нужно",
            "следует", "стоит", "лучше", "правильно", "пожалуйста", "помогите"
        }

        self.intent_patterns = {
            "safety_check": [
                r"бол[еи]т", r"симптом", r"опасн", r"можно ли", r"противопоказ",
                r"побочн", r"риск", r"вредн"
            ],
            "recommendation": [
                r"как.*лучш", r"совет", r"рекоменд", r"что.*делать", r"как.*правильно"
            ],
            "comparison": [
                r"разниц", r"отлич", r"сравн", r"что.*лучше", r"между"
            ],
            "information": [
                r"что.*такое", r"определен", r"расскаж", r"информаци"
            ]
        }

    def normalize(self, query: str) -> NormalizedQuery:
        """Нормализовать запрос"""
        # Очистка
        cleaned = query.strip()
        cleaned = re.sub(r'\s+', ' ', cleaned)  # Убрать лишние пробелы
        cleaned = cleaned.lower()

        # Извлечение ключевых слов
        words = re.findall(r'[а-яёa-z]{3,}', cleaned)
        keywords = [w for w in words if w not in self.stop_words]

        # Определение интента
        intent = self._detect_intent(cleaned)

        return NormalizedQuery(
            original=query,
            normalized=cleaned,
            keywords=keywords,
            intent=intent
        )

    def _detect_intent(self, query: str) -> str:
        """Определить интент запроса"""
        for intent, patterns in self.intent_patterns.items():
            for pattern in patterns:
                if re.search(pattern, query):
                    return intent
        return "information"  # По умолчанию