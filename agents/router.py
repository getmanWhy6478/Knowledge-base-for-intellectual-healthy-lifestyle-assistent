"""Маршрутизатор запросов: классификация домена и типа задачи"""
from __future__ import annotations
import re
from dataclasses import dataclass
from models import Domain, Category


@dataclass
class RouteDecision:
    """Решение маршрутизатора"""
    domain: Domain | None
    category: Category | None
    confidence: float
    reasoning: str


class QueryRouter:
    """Классифицирует запрос и выбирает домен/категорию"""

    def __init__(self):
        # Ключевые слова для доменов
        self.domain_keywords = {
            Domain.NUTRITION: [
                "питан", "еда", "продукт", "диет", "калор", "белок", "жир", "углевод",
                "витамин", "минерал", "овощ", "фрукт", "мясо", "рыба", "молоко"
            ],
            Domain.SPORT: [
                "трениров", "упражн", "спорт", "бег", "ходьб", "плаван", "велосипед",
                "силов", "кардио", "растяж", "размин", "вынослив", "сила"
            ],
            Domain.MENTAL: [
                "стресс", "тревож", "сон", "отдых", "медитаци", "дыхани", "настроение",
                "мотивация", "усталость", "выгорани", "концентрация", "память"
            ],
            Domain.GLOBAL: [
                "здоров", "иммунитет", "профилактик", "гигиен", "режим", "вода", "питьё"
            ]
        }

        # Ключевые слова для категорий
        self.category_keywords = {
            Category.RULE: ["правило", "рекоменд", "норм", "стандарт"],
            Category.FACT: ["факт", "исследован", "доказан", "наука"],
            Category.MYTH: ["миф", "заблужден", "неправда", "ошибочн"],
            Category.PRODUCT: ["продукт", "еда", "блюдо"],
            Category.EXERCISE: ["упражнен", "движен", "техника"],
            Category.TECHNIQUE: ["техник", "метод", "способ"],
            Category.HABIT: ["привычк", "рутин", "регулярн"]
        }

    def route(self, query: str, keywords: list[str]) -> RouteDecision:
        """Классифицировать запрос"""
        query_lower = query.lower()

        # Определить домен
        domain_scores = {}
        for domain, keywords_list in self.domain_keywords.items():
            score = sum(1 for kw in keywords_list if kw in query_lower)
            domain_scores[domain] = score

        best_domain = max(domain_scores, key=domain_scores.get) if domain_scores else None
        domain_score = domain_scores.get(best_domain, 0) if best_domain else 0

        # Определить категорию
        category_scores = {}
        for category, keywords_list in self.category_keywords.items():
            score = sum(1 for kw in keywords_list if kw in query_lower)
            category_scores[category] = score

        best_category = max(category_scores, key=category_scores.get) if category_scores else None
        category_score = category_scores.get(best_category, 0) if best_category else 0

        # Общая уверенность
        max_possible = 5  # Максимальное количество совпадений
        confidence = min((domain_score + category_score) / (max_possible * 2), 1.0)

        reasoning = f"Домен: {best_domain.value if best_domain else 'не определён'} (score={domain_score}), " \
                    f"Категория: {best_category.value if best_category else 'не определена'} (score={category_score})"

        return RouteDecision(
            domain=best_domain,
            category=best_category,
            confidence=confidence,
            reasoning=reasoning
        )