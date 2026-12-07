import re 
from datetime import date
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Domain(str, Enum):
    NUTRITION = "nutrition"
    SPORT = "sport"
    MENTAL = "mental"
    GLOBAL = "global"


class Category(str, Enum):
    GLOSSARY = "glossary"
    ONTOLOGY = "ontology"
    AUDIENCE = "audience"

    PRODUCT = "product"
    NUTRIENT = "nutrient"
    DIET = "diet"

    ACTIVITY = "activity"
    EXERCISE = "exercise"
    SPORT_TYPE = "sport_type"
    PROGRAM = "program"
    INJURY = "injury"
    SPORTS = "sports"

    TECHNIQUE = "technique"
    CONDITION = "condition"
    HABIT = "habit"
    SELF_HELP = "self_help"

    RULE = "rule"
    FACT = "fact"
    MYTH = "myth"
    CROSS = "cross"
    PROFILE = "profile"
    PARTIALLY_TRUE = "partially_true"
    SPECIAL_GROUPS = "special_groups"


class EvidenceLevel(str, Enum):
    HIGH = "high"
    MODERATE = "moderate"
    LOW = "low"
    EXPERT_OPINION = "expert_opinion"


class DocumentStatus(str, Enum):
    DRAFT = "draft"
    REVIEW = "review"
    APPROVED = "approved"


class Audience(str, Enum):
    GENERAL = "general"
    CHILDREN = "children"
    TEENAGERS = "teenagers"
    ADULTS = "adults"
    ELDERLY = "elderly"
    PREGNANT = "pregnant"
    ATHLETES = "athletes"
    BEGINNERS = "beginners"
    CHRONIC_CONDITIONS = "chronic_conditions"
    LIMITED_MOBILITY = "limited_mobility"
    CARDIOVASCULAR = "cardiovascular"
    VEGETARIANS = "vegetarians"
    DIABETES = "diabetes"
    CELIAC = "celiac"
    WEIGHT_MANAGEMENT = "weight_management"
    VEGAN = "vegan"



class RelationType(str, Enum):
    IS_PART_OF = "is_part_of"
    RELATES_TO = "relates_to"
    DEPENDS_ON = "depends_on"
    CONTRADICTS = "contradicts"
    SUPPLEMENTS = "supplements"
    SPECIALIZES = "specializes"
    GENERALIZES = "generalizes"
    REQUIRES = "requires"
    SYNERGY_WITH = "synergy_with"
    RISK_WITH = "risk_with"


class RelatedDocument(BaseModel):
    id: str = Field(..., description="ID связанного документа, например 'NUT-PROD-012'")
    relation_type: RelationType = Field(default=RelationType.RELATES_TO)
    title: str | None = Field(None, description="Название документа (для отображения)")

    @field_validator('id')
    @classmethod
    def validate_id_format(cls, v: str) -> str:
        pattern = r'^(GLB|NUT|SPR|MNT)-[A-Z_]+-\d{3}$'
        if not re.match(pattern, v.upper()):
            raise ValueError(
                f"Неверный формат ID: '{v}'. Ожидалось: ДОМЕН-КАТЕГОРИЯ-НОМЕР (например, NUT-PROD-012)"
            )
        return v.upper()


class KnowledgeContent(BaseModel):
    definition: str | None = Field(None, description="Определение", max_length=500)
    description: str = Field(..., description="Описание", min_length=1)
    related_topics: list[str] | None = Field(
        None,
        description="Связанные темы"
    )

    context: str | None = Field(None, description="Контекст применения")
    key_properties: dict[str, str] | None = Field(None, description="Ключевые свойства")
    benefits: list[str] | None = Field(None, description="Список преимуществ/пользы")
    risks: list[str] | None = Field(None, description="Риски и ограничения")
    recommendations: list[str] | None = Field(None, description="Практические рекомендации")
    visit: str | None = Field(None, description="Когда требуется внимание специалиста")
    warning: str | None = Field(None, description="Важное предупреждение")

    rule_statement: str | None = Field(None, description="Формулировка правила")
    essence: str | None = Field(None, description="Суть рекомендации")
    practical_application: str | None = Field(None, description="Практическое применение")
    applicability: str | None = Field(None, description="Условия применимости")
    justification: str | None = Field(None, description="Обоснование / механизм действия")
    exceptions: list[str] | None = Field(None, description="Исключения и противопоказания")

    # Для фактов/мифов
    type: Literal["Факт", "Миф", "Частично верно"] | None = Field(None, description="Тип")
    verdict:  str | None = Field(None, description="Вердикт для факта/мифа")
    analysis: str | None = Field(None, description="Подробный разбор утверждения")
    correct_formulation: str | None = Field(None, description="Корректная формулировка (для мифов)")

    # Для глоссария
    synonyms: list[str] | None = Field(None, description="Синонимы термина")
    usage_context: str | None = Field(None, description="Контекст использования термина")
    usage_examples: list[str] | None = Field(None, description="Примеры употребления")

    extra_sections: dict[str, str] | None = Field(
        None,
        description="Дополнительные разделы карточки (заголовок → Markdown-текст)",
    )

class KnowledgeCard(BaseModel):
    model_config = ConfigDict(populate_by_name=True, use_enum_values=True)

    id: str = Field(
        ...,
        description="Уникальный идентификатор: ДОМЕН-КАТЕГОРИЯ-НОМЕР",
        pattern=r'^(GLB|NUT|SPR|MNT)-[A-Z_]+-\d{3}$',
        examples=["NUT-PROD-012", "SPR-ACT-005", "MNT-TECH-007", "GLB-CROSS-001"]
    )

    title: str = Field(..., description="Название единицы знаний", min_length=3, max_length=200)

    domain: Domain = Field(..., description="Предметная область")

    category: Category = Field(..., description="Тип единицы знаний")

    tags: list[str] = Field(
        default_factory=list,
        description="Теги из таксономии (тема, аудитория, тип действия, приоритет)",
        max_length=30
    )

    related: list[RelatedDocument] = Field(
        default_factory=list,
        description="Перекрёстные ссылки на другие документы"
    )

    audience: list[Audience] = Field(
        default_factory=lambda: [Audience.GENERAL],
        description="Целевые аудитории"
    )

    evidence_level: EvidenceLevel = Field(
        default=EvidenceLevel.EXPERT_OPINION,
        description="Уровень научной доказательности"
    )

    sources: list[str] = Field(
        ...,
        description="Список источников (ссылки или библиографические описания)",
        min_length=1
    )

    author: str = Field(..., description="Имя инженера знаний", min_length=2)

    version: str = Field(default="1.0", description="Версия документа", pattern=r'^\d+\.\d+$')

    date_created: date = Field(..., description="Дата создания (YYYY-MM-DD)")

    date_updated: date = Field(..., description="Дата последнего обновления")

    status: DocumentStatus = Field(default=DocumentStatus.DRAFT, description="Статус документа")

    content: KnowledgeContent = Field(..., description="Основное содержимое карточки")

    file_path: str | None = Field(None, description="Путь к файлу .md в хранилище")

    semantic_embedding: list[float] | None = Field(None, description="Векторное представление для поиска")

    @field_validator('id')
    @classmethod
    def validate_id_format(cls, v: str) -> str:
        v_upper = v.upper()
        pattern = r'^(GLB|NUT|SPR|MNT)-[A-Z_]+-\d{3}$'
        if not re.match(pattern, v_upper):
            raise ValueError(
                f"Неверный формат ID: '{v}'. "
                f"Ожидалось: ДОМЕН-КАТЕГОРИЯ-НОМЕР, например: NUT-PROD-012, SPR-ACT-015, MNT-TECH-007"
            )
        return v_upper

    @field_validator('date_updated')
    @classmethod
    def validate_dates(cls, date_updated: date, values) -> date:
        date_created = values.data.get('date_created') if hasattr(values, 'data') else None
        if date_created and date_updated < date_created:
            raise ValueError("date_updated не может быть раньше date_created")
        return date_updated

    @field_validator('tags')
    @classmethod
    def validate_tags(cls, tags: list[str]) -> list[str]:
        if not tags:
            return tags

        cleaned = list(set(tag.lower().strip() for tag in tags if tag.strip()))

        tag_pattern = r'^[a-zа-яё0-9_-]+$'

        for tag in cleaned:
            if not re.match(tag_pattern, tag, re.IGNORECASE | re.UNICODE):
                raise ValueError(
                    f"Тег '{tag}' содержит недопустимые символы. "
                    f"Разрешены: кириллица (а-яё), латиница (a-z), цифры (0-9), подчёркивание (_), дефис (-)"
                )

        return cleaned

    @field_validator('sources')
    @classmethod
    def validate_sources(cls, sources: list[str]) -> list[str]:
        if not sources:
            raise ValueError("Поле sources должно содержать хотя бы один источник")
        return [s.strip() for s in sources if s.strip()]

    def get_search_text(self) -> str:
        parts = [self.title, self.content.description]
        if self.content.definition:
            parts.append(self.content.definition)
        if self.content.benefits:
            parts.extend(self.content.benefits)
        if self.content.recommendations:
            parts.extend(self.content.recommendations)
        parts.extend(self.tags)
        parts.extend([r.id for r in self.related])
        return " ".join(filter(None, parts))

    def to_yaml_frontmatter(self) -> str:
        import yaml
        meta = {
            "id": self.id,
            "title": self.title,
            "domain": self.domain,
            "category": self.category,
            "tags": self.tags,
            "related": [r.model_dump() for r in self.related],
            "audience": self.audience,
            "evidence_level": self.evidence_level,
            "sources": self.sources,
            "author": self.author,
            "version": self.version,
            "date_created": self.date_created.isoformat(),
            "date_updated": self.date_updated.isoformat(),
            "status": self.status,
        }
        return yaml.dump(meta, allow_unicode=True, sort_keys=False, default_flow_style=False)

    def is_approved(self) -> bool:
        return self.status == DocumentStatus.APPROVED

    def requires_medical_consultation(self) -> bool:
        warning_keywords = [
            "противопоказ", "врач", "специалист", "заболев", "беремен",
            "хроническ", "лекарств", "диагноз", "лечени"
        ]

        risks_text = " ".join(self.content.risks) if self.content.risks else ""
        exceptions_text = " ".join(self.content.exceptions) if self.content.exceptions else ""
        description_text = self.content.description or ""

        text_to_check = " ".join([
            risks_text,
            exceptions_text,
            description_text
        ]).lower()

        return any(kw in text_to_check for kw in warning_keywords)

class SearchQuery(BaseModel):
    model_config = ConfigDict(use_enum_values=True)
    query: str = Field(..., min_length=2, max_length=500, description="Текст запроса")
    domain_filter: list[Domain] | None = Field(None, description="Фильтр по предметным областям")
    category_filter: list[Category] | None = Field(None, description="Фильтр по типам карточек")
    audience_filter: list[Audience] | None = Field(None, description="Фильтр по целевой аудитории")
    min_evidence: EvidenceLevel | None = Field(None, description="Минимальный уровень доказательности")
    top_k: int = Field(default=10, ge=1, le=20, description="Количество результатов")


class SearchResult(BaseModel):
    card: KnowledgeCard
    score: float = Field(..., ge=0.0, le=1.0, description="Оценка релевантности (косинусное сходство)")
    match_highlights: dict[str, list[str]] | None = Field(
        None, description="Подсвеченные совпадения: {поле: [фрагменты]}"
    )


class SafetyWarning(BaseModel):
    is_critical: bool
    message: str
    action_recommended: Literal["consult_doctor", "emergency", "caution", "none"]
    triggered_by: list[str] | None = None  # Какие триггеры сработали


class APIResponse(BaseModel):
    success: bool
    data: list[SearchResult] | None = Field(None, alias="results")
    warning: SafetyWarning | None = None
    message: str = ""
    disclaimer: str = Field(
        default="Информация носит ознакомительный характер и не заменяет консультацию врача. "
                "При наличии симптомов обратитесь к специалисту."
    )
    meta: dict | None = Field(None, description="Пагинация, статистика и пр.")
    model_config = ConfigDict(populate_by_name=True)

class AgentChatRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=500, description="Текст запроса")
    history: list[dict] | None = Field(default=None, description="История диалога (список сообщений)")
    top_k: int = Field(default=5, ge=1, le=20, description="Количество источников для поиска")

class UserProfile(BaseModel):
    goals: list[str] = Field(default_factory=list, description="Цели пользователя")
    health_conditions: list[str] = Field(default_factory=list, description="Ограничения здоровья")
    dietary_restrictions: list[str] = Field(default_factory=list, description="Диетические ограничения")
    activity_level: Literal["sedentary", "light", "moderate", "active", "very_active"] = Field(
        default="moderate", description="Уровень активности"
    )
    age: int | None = Field(None, description="Возраст")
    gender: Literal["male", "female", "other"] | None = Field(None, description="Пол")
    allergies: list[str] = Field(default_factory=list, description="Аллергии")


class AgentChatRequest(BaseModel): #class
    query: str = Field(..., min_length=2, max_length=500, description="Текст запроса")
    history: list[dict] | None = Field(default=None, description="История диалога")
    top_k: int = Field(default=5, ge=1, le=20, description="Количество источников")
    user_profile: UserProfile | None = Field(default=None, description="Профиль пользователя")
