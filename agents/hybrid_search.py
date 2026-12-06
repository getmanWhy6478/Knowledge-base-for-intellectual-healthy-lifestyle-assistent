"""Гибридный поиск: векторный + графовый обход связей"""
from __future__ import annotations
from dataclasses import dataclass
from models import KnowledgeCard, SearchResult


@dataclass
class HybridSearchResult:
    """Результат гибридного поиска"""
    card: KnowledgeCard
    vector_score: float
    graph_score: float
    combined_score: float


class HybridSearchEngine:
    """Гибридный поиск: векторный поиск + графовый обход связей"""

    def __init__(self, search_engine):
        self.search_engine = search_engine

    def search(self, query: str, top_k: int = 5) -> list[HybridSearchResult]:
        """Выполнить гибридный поиск"""
        from models import SearchQuery

        # 1. Векторный поиск
        sq = SearchQuery(query=query, top_k=top_k)
        vector_results = self.search_engine.search(sq, min_score=0.3)

        # 2. Графовый обход связей
        graph_results = self._graph_traversal(vector_results)

        # 3. Комбинирование результатов
        combined = self._combine_results(vector_results, graph_results)

        return combined[:top_k]

    def _graph_traversal(self, initial_results: list[SearchResult]) -> list[SearchResult]:
        """Обход графа связей: найти связанные карточки"""
        expanded_results = []
        seen_ids = {r.card.id for r in initial_results}

        for result in initial_results:
            # Получить связанные карточки
            for related in result.card.related:
                if related.id not in seen_ids:
                    related_card = self.search_engine.get_card_by_id(related.id)
                    if related_card:
                        # Понизить score для связанных карточек
                        expanded_results.append(SearchResult(
                            card=related_card,
                            score=result.score * 0.7,  # Пониженный score
                            match_highlights=None
                        ))
                        seen_ids.add(related.id)

        return expanded_results

    def _combine_results(
            self,
            vector_results: list[SearchResult],
            graph_results: list[SearchResult]
    ) -> list[HybridSearchResult]:
        """Комбинировать векторные и графовые результаты"""
        combined_map = {}

        # Векторные результаты
        for r in vector_results:
            combined_map[r.card.id] = HybridSearchResult(
                card=r.card,
                vector_score=r.score,
                graph_score=0.0,
                combined_score=r.score
            )

        # Графовые результаты
        for r in graph_results:
            if r.card.id in combined_map:
                # Уже есть — обновить score
                existing = combined_map[r.card.id]
                existing.graph_score = r.score
                existing.combined_score = (existing.vector_score * 0.7 + existing.graph_score * 0.3)
            else:
                # Новая карточка
                combined_map[r.card.id] = HybridSearchResult(
                    card=r.card,
                    vector_score=0.0,
                    graph_score=r.score,
                    combined_score=r.score * 0.3
                )

        # Сортировка по комбинированному score
        results = list(combined_map.values())
        results.sort(key=lambda x: x.combined_score, reverse=True)

        return results