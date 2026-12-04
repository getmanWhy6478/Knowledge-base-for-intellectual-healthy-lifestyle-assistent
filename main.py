import os
from dotenv import load_dotenv
load_dotenv()

os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
os.environ["HF_HUB_DISABLE_PROGRESS_BARS"] = "1"

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from models import APIResponse, SearchQuery, AgentChatRequest
from safety import (
    build_api_response,
    check_query_safety,
    evaluate_card_safety,
    format_safety_footer,
)
from search_engine import SearchEngine

from agents.llm_client import LLMClient
from agents.orchestrator import AgentOrchestrator

search_engine: SearchEngine | None = None
orchestrator: AgentOrchestrator | None = None


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator:
    global search_engine, orchestrator

    print("🔄 Инициализация поискового движка...")
    try:
        search_engine = SearchEngine(kb_path="knowledge_base")
        print("✅ Поисковый движок готов!")
    except Exception as e:
        print(f"❌ Ошибка инициализации поискового движка: {e}")
        search_engine = None

    llm = None
    if os.getenv("OPENAI_BASE_URL") or os.getenv("LLM_PROVIDER") == "ollama":
        try:
            print("🔄 Подключение к LLM...")
            llm = LLMClient(
                provider=os.getenv("LLM_PROVIDER", "ollama"),
                model=os.getenv("LLM_MODEL", "qwen2.5:7b"),
                base_url=os.getenv("OPENAI_BASE_URL", "http://localhost:11434/v1"),
                api_key=os.getenv("OPENAI_API_KEY", "ollama"),
            )
            health = llm.health_check()
            if health.get("status") == "ok":
                print(f"✅ LLM подключена: {health['current_model']}")
            else:
                print(f"⚠️ LLM недоступна: {health.get('error')}")
                llm = None
        except Exception as e:
            print(f"⚠️ Ошибка инициализации LLM: {e}")
            llm = None

    orchestrator = AgentOrchestrator(
        search_engine=search_engine,
        safety_checker=check_query_safety,
        llm=llm
    )
    print("✅ Оркестратор готов!")
    yield


app = FastAPI(
    title="Health Lifestyle Assistant",
    version="1.0",
    description="Интеллектуальный помощник по здоровому образу жизни",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/", response_class=HTMLResponse)
async def root():
    try:
        with open("static/index.html", "r", encoding="utf-8") as f:
            return HTMLResponse(content=f.read())
    except FileNotFoundError:
        return HTMLResponse(content="<h1>Ошибка: index.html не найден</h1>", status_code=500)


@app.post("/api/search", response_model=APIResponse)
async def search_endpoint(query: SearchQuery):
    if not search_engine:
        raise HTTPException(status_code=503, detail="Search engine not initialized")

    if search_engine.validator:
        is_valid, error_msg, suggestions = search_engine.validator.validate(query.query)
        if not is_valid and error_msg:
            return APIResponse(
                success=True,
                results=[],
                message=error_msg,
                meta={"suggestions": suggestions} if suggestions else None,
            )

    safety_warning = check_query_safety(query.query)
    if safety_warning.is_critical:
        return build_api_response([], safety_warning)

    results = search_engine.search(query)
    return build_api_response(
        results=results,
        safety_warning=safety_warning if safety_warning.action_recommended != "none" else None,
        message=f"Найдено {len(results)} рекомендаций",
    )


@app.get("/api/card/{card_id}")
async def get_card(card_id: str):
    if not search_engine:
        raise HTTPException(status_code=503, detail="Search engine not initialized")

    card = search_engine.get_card_by_id(card_id)
    if not card:
        raise HTTPException(status_code=404, detail="Card not found")

    return {
        "success": True,
        "card": card,
        "safety_note": format_safety_footer(card) if evaluate_card_safety(card) else None,
    }


DOMAIN_TITLES: dict[str, str] = {
    "mental": "Ментальное здоровье",
    "nutrition": "Питание",
    "sport": "Спорт",
    "global": "Общее",
}

CATEGORY_TITLES: dict[str, str] = {
    "cross": "Междисциплинарные связи",
    "glossary": "Глоссарий",
    "ontology": "Онтология",
    "fact": "Факты",
    "myth": "Мифы",
    "partially_true": "Частично верно",
    "rule": "Правила",
    "condition": "Расстройства",
    "habit": "Привычки",
    "self_help": "Самопомощь",
    "technique": "Техники",
    "diet": "Диеты",
    "nutrient": "Нутриенты",
    "product": "Продукты",
    "special_groups": "Для специальных групп",
    "activity": "Занятия",
    "exercise": "Упражнения",
    "injury": "Травмы",
    "program": "Программы",
    "sports": "Виды спорта",
    "profiles": "Профили аудитории",
}


@app.get("/api/browse/domains")
async def browse_domains():
    """Список доменов"""
    if not search_engine:
        raise HTTPException(status_code=503, detail="Search engine not initialized")

    counts: dict[str, int] = {}
    for c in search_engine.cards:
        d = getattr(c.domain, "value", c.domain)
        counts[d] = counts.get(d, 0) + 1

    domains = [
        {"id": d, "title": DOMAIN_TITLES.get(d, d), "count": counts[d]}
        for d in sorted(counts.keys())
    ]
    return {"success": True, "domains": domains, "total": len(search_engine.cards)}


@app.get("/api/browse/domains/{domain_id}/categories")
async def browse_categories(domain_id: str):
    """Список категорий внутри домена"""
    if not search_engine:
        raise HTTPException(status_code=503, detail="Search engine not initialized")

    domain_id = domain_id.strip().lower()
    categories_count: dict[str, int] = {}
    for c in search_engine.cards:
        d = getattr(c.domain, "value", c.domain)
        if d != domain_id:
            continue
        cat = getattr(c.category, "value", c.category)
        categories_count[cat] = categories_count.get(cat, 0) + 1

    if not categories_count:
        raise HTTPException(status_code=404, detail="Domain not found or empty")

    categories = [
        {"id": cat, "title": CATEGORY_TITLES.get(cat, cat), "count": categories_count[cat]}
        for cat in sorted(categories_count.keys())
    ]
    return {"success": True, "domain": domain_id, "categories": categories}


@app.get("/api/browse/domains/{domain_id}/categories/{category_id}/cards")
async def browse_cards(domain_id: str, category_id: str):
    """Список карточек по домену и категории"""
    if not search_engine:
        raise HTTPException(status_code=503, detail="Search engine not initialized")

    domain_id = domain_id.strip().lower()
    category_id = category_id.strip().lower()
    cards = []
    for c in search_engine.cards:
        d = getattr(c.domain, "value", c.domain)
        cat = getattr(c.category, "value", c.category)
        if d != domain_id or cat != category_id:
            continue
        cards.append(
            {
                "id": c.id,
                "title": c.title,
                "evidence_level": getattr(c.evidence_level, "value", c.evidence_level),
                "tags": c.tags,
                "audience": [getattr(a, "value", a) for a in (c.audience or [])],
                "updated": c.date_updated.isoformat() if getattr(c, "date_updated", None) else None,
            }
        )

    if not cards:
        raise HTTPException(status_code=404, detail="No cards found for domain/category")

    cards.sort(key=lambda x: (x["title"] or "").lower())
    return {"success": True, "domain": domain_id, "category": category_id, "cards": cards, "count": len(cards)}


@app.post("/api/agent/chat", response_model=APIResponse)
async def agent_chat(request: AgentChatRequest):
    if not orchestrator:
        raise HTTPException(status_code=503, detail="Orchestrator not initialized")
    return await orchestrator.chat(query=request.query, history=request.history)


@app.get("/health")
async def health_check():
    """Проверка работоспособности API"""
    return {
        "status": "ok",
        "search_engine_ready": search_engine is not None,
        "cards_loaded": len(search_engine.cards) if search_engine else 0,
    }


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)