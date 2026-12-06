"""Профиль пользователя с целями и ограничениями"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Literal


@dataclass
class UserProfile:
    """Профиль пользователя с целями и ограничениями"""

    # Цели
    goals: list[str] = field(default_factory=list)  # ["похудение", "набор_массы", "улучшение_сна"]

    # Ограничения здоровья
    health_conditions: list[str] = field(default_factory=list)  # ["диабет", "гипертония"]

    # Ограничения питания
    dietary_restrictions: list[str] = field(default_factory=list)  # ["вегетарианство", "без_глютена"]

    # Уровень активности
    activity_level: Literal["sedentary", "light", "moderate", "active", "very_active"] = "moderate"

    # Возраст
    age: int | None = None

    # Пол
    gender: Literal["male", "female", "other"] | None = None

    # Аллергии
    allergies: list[str] = field(default_factory=list)

    def to_prompt_context(self) -> str:
        """Преобразовать профиль в текст для промпта"""
        parts = []

        if self.goals:
            parts.append(f"Цели пользователя: {', '.join(self.goals)}")

        if self.health_conditions:
            parts.append(f"Ограничения здоровья: {', '.join(self.health_conditions)}")

        if self.dietary_restrictions:
            parts.append(f"Диетические ограничения: {', '.join(self.dietary_restrictions)}")

        if self.allergies:
            parts.append(f"Аллергии: {', '.join(self.allergies)}")

        if self.age:
            parts.append(f"Возраст: {self.age}")

        if self.gender:
            parts.append(f"Пол: {self.gender}")

        parts.append(f"Уровень активности: {self.activity_level}")

        return "\n".join(parts) if parts else "Профиль пользователя не указан"