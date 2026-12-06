const API_BASE_URL = '';
const AGENT_CHAT_ENDPOINT = '/api/agent/chat';
const BROWSE_DOMAINS_ENDPOINT = '/api/browse/domains';
const RELEVANCE_THRESHOLD = 0.4;

// Элементы интерфейса Агента
const searchInput = document.getElementById('queryInput');
const searchButton = document.getElementById('searchButton');
const loader = document.getElementById('loader');
const disclaimerArea = document.getElementById('disclaimerArea');

const agentAnswerArea = document.getElementById('agentAnswerArea');
const agentMessage = document.getElementById('agentMessage');
const agentTraceContent = document.getElementById('agentTraceContent');

const sourcesArea = document.getElementById('sourcesArea');
const sourcesList = document.getElementById('sourcesList');
const safetyArea = document.getElementById('safetyArea');

//  Элементы интерфейса Обзора Базы 
const tabSearch = document.getElementById('tabSearch');
const tabBrowse = document.getElementById('tabBrowse');
const searchPanel = document.getElementById('searchPanel');
const browsePanel = document.getElementById('browsePanel');
const domainSelect = document.getElementById('domainSelect');
const categorySelect = document.getElementById('categorySelect');
const cardsList = document.getElementById('cardsList');
const cardDetail = document.getElementById('cardDetail');
const browseCount = document.getElementById('browseCount');
const cardMeta = document.getElementById('cardMeta');

let chatHistory = [];
let currentMode = 'search';
let currentBrowse = { domain: '', category: '' };
let browseInitialized = false;

document.addEventListener('DOMContentLoaded', () => {
    // Обработчики чата
    if (searchButton) searchButton.addEventListener('click', () => performAgentChat());
    if (searchInput) {
        searchInput.addEventListener('keypress', (e) => {
            if (e.key  'Enter') performAgentChat();
        });
    }

    // Обработчики навигации
    if (tabSearch) tabSearch.addEventListener('click', () => setMode('search'));
    if (tabBrowse) tabBrowse.addEventListener('click', () => setMode('browse'));

    // Обработчики обзора базы (оригинальная логика)
    if (domainSelect) domainSelect.addEventListener('change', onDomainChange);
    if (categorySelect) categorySelect.addEventListener('change', onCategoryChange);

    showDisclaimer();
    console.log('✅ Health Assistant (Agent + Browse) initialized');
});

// 
// 1. УПРАВЛЕНИЕ РЕЖИМАМИ (ТАБЫ)
// 
function setMode(mode) {
    if (mode !== 'search' && mode !== 'browse') return;
    currentMode = mode;

    if (tabSearch) tabSearch.classList.toggle('active', mode  'search');
    if (tabBrowse) tabBrowse.classList.toggle('active', mode  'browse');

    if (searchPanel) searchPanel.style.display = mode  'search' ? 'block' : 'none';
    if (browsePanel) browsePanel.style.display = mode  'browse' ? 'block' : 'none';

    if (mode  'browse') {
        initBrowseIfNeeded();
    }
}
window.setMode = setMode;

// 
// 2. АГЕНТНЫЙ ЧАТ (НОВАЯ ЛОГИКА)
// 
async function performAgentChat() {
    const query = searchInput ? searchInput.value.trim() : '';
    if (!query || query.length < 2) {
        showNotification('⚠️ Введите осмысленный запрос (минимум 2 символа)', 'warning');
        return;
    }

    showLoader(true);
    clearAgentResults();

    try {
        chatHistory.push({ role: "user", content: query });

        const response = await fetch(`${API_BASE_URL}${AGENT_CHAT_ENDPOINT}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                query: query,
                history: chatHistory.slice(-6),
                top_k: 5
            })
        });

        if (!response.ok) {
            const err = await response.json().catch(() => ({}));
            throw new Error(err.detail || `HTTP ${response.status}`);
        }

        const data = await response.json();

        if (data.message) {
            chatHistory.push({ role: "assistant", content: data.message });
        }

        renderAgentResponse(data);

    } catch (error) {
        console.error('❌ Ошибка агента:', error);
        showError(`Ошибка соединения: ${error.message}`);
    } finally {
        showLoader(false);
    }
}

function renderAgentResponse(data) {
    // 1. Предупреждения безопасности
    if (data.warning && data.warning.message) {
        const isCritical = data.warning.is_critical;
        const className = isCritical ? 'alert-critical' : 'alert-warning';
        const icon = isCritical ? '🚨' : '⚠️';
        const actionText = getActionText(data.warning.action_recommended);

        safetyArea.innerHTML = `
            <div class="alert ${className}">
                <div class="alert-icon">${icon}</div>
                <div class="alert-content">
                    <h3>${isCritical ? 'Требуется медицинская помощь' : 'Обратите внимание'}</h3>
                    <p>${escapeHtml(data.warning.message)}</p>
                    ${actionText ? `<div class="alert-action">${actionText}</div>` : ''}
                </div>
            </div>
        `;
    }

    // 2. Ответ агента
    if (data.message) {
        agentMessage.innerHTML = processMarkdown(data.message);
        agentAnswerArea.style.display = 'block';
    } else {
        agentMessage.innerHTML = '<p>Агент не смог сформировать ответ. Попробуйте переформулировать запрос.</p>';
        agentAnswerArea.style.display = 'block';
    }

    // 3. След рассуждений (Trace)
    if (data.meta && data.meta.agent_trace && data.meta.agent_trace.length > 0) {
        const traceHtml = data.meta.agent_trace.map((step) => {
            if (step.tool) {
                return `
                    <div class="trace-step">
                        <span class="trace-tool">🛠 ${step.tool}</span>
                        <span style="color:var(--text-secondary)">${escapeHtml(JSON.stringify(step.args || {}))}</span>
                    </div>
                `;
            }
            return `<div class="trace-step" style="color:var(--text-secondary); font-style:italic;">${escapeHtml(step.thought || '')}</div>`;
        }).join('');
        agentTraceContent.innerHTML = traceHtml;
    } else {
        agentTraceContent.innerHTML = '<div style="color:var(--text-secondary)">След рассуждений недоступен (использован fallback-режим).</div>';
    }

    // 4. Источники (Карточки) - используем упрощенный рендер для списка источников
    const results = data.data || data.results || [];
    if (results && results.length > 0) {
        sourcesList.innerHTML = results.map(item => {
            const card = item.card || item;
            return createSourceCardHtml(card);
        }).join('');
        sourcesArea.style.display = 'block';
    } else {
        sourcesArea.style.display = 'none';
    }

    if (data.disclaimer) {
        showDisclaimer(data.disclaimer);
    }
}

function createSourceCardHtml(card) {
    if (!card) return '';
    const tagsHtml = (card.tags || []).slice(0, 5).map(t => `<span class="tag">${escapeHtml(t)}</span>`).join('');
    const desc = (card.content && card.content.description) ? processMarkdown(card.content.description) : '';

    return `
        <article class="knowledge-card" style="margin-bottom: 15px;">
            <header class="card-header">
                <div class="card-title" style="font-size: 1.15rem;">${escapeHtml(card.title || 'Без названия')}</div>
                <div class="card-meta">
                    <span class="card-domain">${escapeHtml(card.domain || '')}</span>
                    <span class="card-category">${escapeHtml(card.category || '')}</span>
                    <span style="margin-left:auto; font-size:0.8rem; color:var(--text-light)">${escapeHtml(card.id || '')}</span>
                </div>
            </header>
            <div class="card-content">
                ${desc ? `<div class="card-description">${desc}</div>` : ''}
                ${tagsHtml ? `<div class="card-tags">${tagsHtml}</div>` : ''}
            </div>
        </article>
    `;
}

function clearAgentResults() {
    if (agentAnswerArea) agentAnswerArea.style.display = 'none';
    if (sourcesArea) sourcesArea.style.display = 'none';
    if (safetyArea) safetyArea.innerHTML = '';
}

// 
// 3. ОБЗОР БАЗЫ ЗНАНИЙ (ОРИГИНАЛЬНАЯ ЛОГИКА)
// 
async function initBrowseIfNeeded() {
    if (browseInitialized) return;
    browseInitialized = true;
    await loadDomains();
}

async function loadDomains() {
    try {
        showLoader(true);
        const res = await fetch(`${API_BASE_URL}${BROWSE_DOMAINS_ENDPOINT}`);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        const domains = data.domains || [];

        if (!domainSelect) return;
        domainSelect.innerHTML = `<option value="">— выберите —</option>` +
            domains.map(d => `<option value="${escapeHtml(d.id)}">${escapeHtml(d.title || d.id)} (${d.count})</option>`).join('');

        resetBrowseSelections({ keepDomain: false });
    } catch (e) {
        showError(`Не удалось загрузить структуру базы: ${e.message}`);
    } finally {
        showLoader(false);
    }
}

function resetBrowseSelections({ keepDomain }) {
    if (!keepDomain && domainSelect) domainSelect.value = '';
    if (categorySelect) {
        categorySelect.value = '';
        categorySelect.disabled = true;
        categorySelect.innerHTML = `<option value="">— выберите —</option>`;
    }
    if (cardsList) cardsList.innerHTML = '';
    if (browseCount) browseCount.textContent = '';
    if (cardMeta) cardMeta.textContent = '';
    if (cardDetail) {
        cardDetail.className = 'card-detail-empty';
        cardDetail.textContent = 'Выберите карточку слева, чтобы увидеть содержимое.';
    }
    currentBrowse = {
        domain: keepDomain && domainSelect ? (domainSelect.value || '') : '',
        category: ''
    };
}

async function onDomainChange() {
    const domain = domainSelect ? (domainSelect.value || '') : '';
    currentBrowse.domain = domain;
    currentBrowse.category = '';

    if (!domain) {
        resetBrowseSelections({ keepDomain: false });
        return;
    }

    try {
        showLoader(true);
        const res = await fetch(`${API_BASE_URL}/api/browse/domains/${encodeURIComponent(domain)}/categories`);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        const categories = data.categories || [];

        if (!categorySelect) return;
        categorySelect.disabled = false;
        categorySelect.innerHTML = `<option value="">— выберите —</option>` +
            categories.map(c => `<option value="${escapeHtml(c.id)}">${escapeHtml(c.title || c.id)} (${c.count})</option>`).join('');

        if (cardsList) cardsList.innerHTML = '';
        if (browseCount) browseCount.textContent = '';
        if (cardMeta) cardMeta.textContent = '';
        if (cardDetail) {
            cardDetail.className = 'card-detail-empty';
            cardDetail.textContent = 'Выберите категорию, чтобы увидеть карточки.';
        }
    } catch (e) {
        showError(`Не удалось загрузить категории: ${e.message}`);
    } finally {
        showLoader(false);
    }
}

async function onCategoryChange() {
    const domain = domainSelect ? (domainSelect.value || '') : '';
    const category = categorySelect ? (categorySelect.value || '') : '';
    currentBrowse.domain = domain;
    currentBrowse.category = category;

    if (!domain || !category) {
        if (cardsList) cardsList.innerHTML = '';
        if (browseCount) browseCount.textContent = '';
        if (cardMeta) cardMeta.textContent = '';
        if (cardDetail) {
            cardDetail.className = 'card-detail-empty';
            cardDetail.textContent = 'Выберите карточку слева, чтобы увидеть содержимое.';
        }
        return;
    }

    try {
        showLoader(true);
        const res = await fetch(`${API_BASE_URL}/api/browse/domains/${encodeURIComponent(domain)}/categories/${encodeURIComponent(category)}/cards`);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        const cards = data.cards || [];

        if (browseCount) browseCount.textContent = `Найдено: ${cards.length}`;
        renderCardsList(cards);

        if (cardDetail) {
            cardDetail.className = 'card-detail-empty';
            cardDetail.textContent = cards.length ? 'Выберите карточку слева, чтобы увидеть содержимое.' : 'В этой категории нет карточек.';
        }
    } catch (e) {
        showError(`Не удалось загрузить карточки: ${e.message}`);
    } finally {
        showLoader(false);
    }
}

function renderCardsList(cards) {
    if (!cardsList) return;
    if (!cards || cards.length  0) {
        cardsList.innerHTML = `<div class="cards-list-empty">Карточек не найдено.</div>`;
        return;
    }
    cardsList.innerHTML = cards.map(c => `
        <button class="card-item" type="button" data-card-id="${escapeHtml(c.id)}" onclick="openCardById('${escapeHtml(c.id)}')">
            <div class="card-item-title">${escapeHtml(c.title || c.id)}</div>
            <div class="card-item-meta">
                <span class="pill">${escapeHtml(c.evidence_level || '')}</span>
                <span class="pill muted">${escapeHtml((c.updated || '').slice(0, 10))}</span>
            </div>
        </button>
    `).join('');
}

async function openCardById(cardId) {
    if (!cardId) return;
    try {
        showLoader(true);
        document.querySelectorAll('.card-item').forEach(el => {
            el.classList.toggle('active', el.dataset && el.dataset.cardId  cardId);
        });

        const res = await fetch(`${API_BASE_URL}/api/card/${encodeURIComponent(cardId)}`);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        const card = data.card;
        if (!card) throw new Error('Пустой ответ');

        if (cardMeta) {
            const parts = [
                card.domain ? `domain: ${card.domain}` : '',
                card.category ? `category: ${card.category}` : '',
                card.id ? `id: ${card.id}` : '',
            ].filter(Boolean);
            cardMeta.textContent = parts.join(' • ');
        }

        if (cardDetail) {
            cardDetail.className = 'card-detail';
            // Используем ПОЛНЫЙ оригинальный рендер карточки
            cardDetail.innerHTML = createCardHtml(card, null, 0);
        }
    } catch (e) {
        showError(`Не удалось открыть карточку: ${e.message}`);
    } finally {
        showLoader(false);
    }
}
window.openCardById = openCardById;


// 
// 4. ПОЛНЫЙ РЕНДЕР КАРТОЧКИ (ОРИГИНАЛЬНЫЙ)
// 
function createCardHtml(card, score, index) {
    if (!card) return '';

    const tagsHtml = (card.tags || []).map(tag => `<span class="tag">${escapeHtml(tag)}</span>`).join('');

    const scoreHtml = score ? `
        <div class="relevance-score">
            🔍 Релевантность: ${(score * 100).toFixed(0)}%
        </div>
    ` : '';

    const propertiesHtml = card.content && card.content.key_properties ? `
        <div class="card-properties">
            <h4>📊 Ключевые свойства:</h4>
            <ul>
                ${Object.entries(card.content.key_properties)
                    .slice(0, 4)
                    .map(([key, value]) => `<li><strong>${processMarkdown(key)}:</strong> ${processMarkdown(value)}</li>`)
                    .join('')}
            </ul>
        </div>
    ` : '';

    const benefitsHtml = card.content && card.content.benefits ? `
        <div class="card-benefits">
            <h4>✅ Преимущества:</h4>
            <ul>
                ${(card.content.benefits || []).slice(0, 3).map(b => `<li>${processMarkdown(b)}</li>`).join('')}
            </ul>
        </div>
    ` : '';

    const ruleStatementHtml = card.content && card.content.rule_statement ? `
        <div class="card-section">
            <h4>📜 Формулировка правила:</h4>
            <div class="card-section-text">${processMarkdown(card.content.rule_statement)}</div>
        </div>
    ` : '';

    const essenceHtml = card.content && card.content.essence ? `
        <div class="card-section">
            <h4>💡 Суть рекомендации:</h4>
            <div class="card-section-text">${processMarkdown(card.content.essence)}</div>
        </div>
    ` : '';

    const practicalApplicationHtml = card.content && card.content.practical_application ? `
        <div class="card-section">
            <h4>🔧 Практическое применение:</h4>
            <div class="card-section-text">${processMarkdown(card.content.practical_application)}</div>
        </div>
    ` : '';

    const specialwarningHtml = card.content && card.content.warning ? `
        <div class="card-warning" style="margin: 20px 0; padding: 15px 20px; background: var(--warning-light); border-radius: var(--radius-small); border-left: 4px solid var(--warning-color);">
            <strong>⚠️ Важное предупреждение:</strong>
            <div style="margin-top: 8px; color: var(--text-primary);">${processMarkdown(card.content.warning)}</div>
        </div>
    ` : '';

    const recommendationsHtml = card.content && card.content.recommendations ? `
        <div class="card-recommendations">
            <h4>💡 Рекомендации:</h4>
            <ul>
                ${(card.content.recommendations || []).slice(0, 8).map(r => `<li>${processMarkdown(r)}</li>`).join('')}
            </ul>
        </div>
    ` : '';

    const sourcesHtml = card.sources ? `
        <div class="card-sources">
            <h4>📚 Источники:</h4>
            <ol>
                ${(card.sources || []).slice(0, 3).map(s => `<li>${processMarkdown(s)}</li>`).join('')}
            </ol>
        </div>
    ` : '';

    const relatedTopicsHtml = card.content && card.content.related_topics ? `
        <div class="card-related-topics">
            <h4>🔗 Связанные темы:</h4>
            <div class="related-topics-list">
                ${(card.content.related_topics || []).map(topic => {
                    const match = topic.match(/([A-Z0-9\-]+)\s*—\s*(.+?)\s*\((\w+)\)/);
                    if (match) {
                        const cardId = match[1];
                        const title = match[2];
                        const relationType = match[3];
                        return `
                            <a href="#" class="related-topic-link" onclick="openCardById('${cardId}'); return false;">
                                <span class="topic-id">${cardId}</span>
                                <span class="topic-title">${processMarkdown(title)}</span>
                                <span class="topic-type">${processMarkdown(relationType)}</span>
                            </a>
                        `;
                    }
                    return `<span class="related-topic-plain">${processMarkdown(topic)}</span>`;
                }).join('')}
            </div>
        </div>
    ` : '';

    const renderTextSection = (title, text, icon) => {
        const value = (text || '').trim();
        if (!value) return '';
        return `
            <div class="card-section">
                <h4>${icon ? `${icon} ` : ''}${processMarkdown(title)}</h4>
                <div class="card-section-text">${processMarkdown(value)}</div>
            </div>
        `;
    };

    const renderListSection = (title, items, icon, maxItems = 5) => {
        const list = Array.isArray(items) ? items.filter(Boolean) : [];
        if (!list.length) return '';
        return `
            <div class="card-section">
                <h4>${icon ? `${icon} ` : ''}${processMarkdown(title)}</h4>
                <ul>
                    ${list.slice(0, maxItems).map(x => `<li>${processMarkdown(String(x))}</li>`).join('')}
                </ul>
            </div>
        `;
    };

    const crossSectionsHtml = (card.content && card.content.extra_sections) ? (
        Object.entries(card.content.extra_sections).map(([title, body]) =>
            renderTextSection(title, body, '📎')
        ).join('')
    ) : '';

    const extraSectionsHtml = (card.content ? `
        ${renderTextSection('Тип', card.content.type, '🏷️')}
        ${renderTextSection('Вердикт', card.content.verdict, '🧾')}
        ${renderTextSection('Разбор', card.content.analysis, '🔎')}
        ${renderTextSection('Доказательная база', card.content.justification, '🧠')}
        ${renderListSection('Риски и ограничения', card.content.risks, '⚠️', 6)}
        ${renderListSection('Исключения и противопоказания', card.content.exceptions, '⛔', 6)}
        ${renderTextSection('Условия применимости', card.content.applicability, '🧭')}
        ${renderTextSection('Контекст', card.content.context, '🗺️')}
        ${renderTextSection('Корректная формулировка', card.content.correct_formulation, '✅')}
        ${renderListSection('Синонимы', card.content.synonyms, '🔁', 8)}
        ${renderTextSection('Контекст использования', card.content.usage_context, '🗣️')}
        ${renderListSection('Примеры употребления', card.content.usage_examples, '✍️', 6)}
        ${renderTextSection('Когда требуется внимание специалиста', card.content.visit, '👨‍⚕️')}
    ` : '');

    return `
        <article class="knowledge-card" data-card-id="${escapeHtml(card.id || '')}">
            <header class="card-header">
                <h3 class="card-title">${escapeHtml(card.title || 'Без названия')}</h3>
                <div class="card-meta">
                    <span class="card-category">${escapeHtml(card.category || '')}</span>
                    <span class="card-domain">${escapeHtml(card.domain || '')}</span>
                    ${scoreHtml}
                </div>
            </header>
            <div class="card-content">
                ${(card.content && card.content.definition) ? `
                    <div class="card-definition">
                        <strong>Определение:</strong> ${processMarkdown(card.content.definition)}
                    </div>
                ` : ''}
                ${(() => {
                    const rawDesc = (card.content && card.content.description) ? String(card.content.description).trim() : '';
                    const rawDef = (card.content && card.content.definition) ? String(card.content.definition).trim() : '';
                    const typeVal = (card.content && card.content.type) ? String(card.content.type).trim() : '';
                    if (!rawDesc) return '';
                    const descNorm = rawDesc.replace(/\r\n/g, '\n');
                    const defNorm = rawDef.replace(/\r\n/g, '\n');
                    if (defNorm && descNorm  defNorm) return '';
                    if (defNorm && /^определение\s*\n/i.test(descNorm)) {
                        const body = descNorm.replace(/^определение\s*\n/i, '').trim();
                        if (body  defNorm) return '';
                    }
                    if (typeVal) {
                        const esc = typeVal.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
                        if (new RegExp(`^тип\\s*\\n\\s*${esc}\\s*$`, 'i').test(descNorm)) return '';
                        if (descNorm  typeVal) return '';
                    }
                    return `<div class="card-description">${processMarkdown(rawDesc)}</div>`;
                })()}
                ${specialwarningHtml}
                ${ruleStatementHtml}
                ${essenceHtml}
                ${propertiesHtml}
                ${benefitsHtml}
                ${practicalApplicationHtml}
                ${recommendationsHtml}
                ${crossSectionsHtml}
                ${extraSectionsHtml}
                ${sourcesHtml}
                ${relatedTopicsHtml}
            </div>
            <footer class="card-footer">
                <div class="card-tags">${tagsHtml}</div>
                <div class="card-evidence">
                    📊 Доказательность: <strong>${processMarkdown(card.evidence_level || 'N/A')}</strong>
                </div>
            </footer>
        </article>
    `;
}


// 
// 5. УТИЛИТЫ И ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
// 
function getActionText(action) {
    const actions = {
        'emergency': '🚑 Вызовите скорую помощь: 103 или 112',
        'consult_doctor': '👨‍⚕️ Обратитесь к врачу в ближайшее время',
        'caution': '💡 Проконсультируйтесь со специалистом перед применением рекомендаций',
        'none': ''
    };
    return actions[action] || '';
}

function showLoader(show) {
    if (loader) loader.style.display = show ? 'block' : 'none';
    if (searchButton) {
        searchButton.disabled = show;
        searchButton.textContent = show ? '⏳ Думаю...' : '🚀 Спросить';
    }
    if (searchInput) searchInput.disabled = show;
}

function showError(message) {
    if (!safetyArea) return;
    safetyArea.innerHTML = `
        <div class="alert alert-error">
            <div class="alert-icon">❌</div>
            <div class="alert-content">
                <h3>Ошибка</h3>
                <p>${escapeHtml(message)}</p>
            </div>
        </div>
    `;
}

function showNotification(message, type = 'info') {
    const notification = document.createElement('div');
    notification.className = `notification notification-${type}`;
    notification.textContent = message;
    document.body.appendChild(notification);
    setTimeout(() => notification.classList.add('show'), 10);
    setTimeout(() => {
        notification.classList.remove('show');
        setTimeout(() => notification.remove(), 300);
    }, 3000);
}

function showDisclaimer(customText) {
    if (!disclaimerArea) return;
    const text = customText || 'Информация носит ознакомительный характер и не заменяет консультацию врача. При наличии симптомов обратитесь к специалисту.';
    disclaimerArea.innerHTML = `
        <div class="disclaimer">
            <strong>⚠️ Важное предупреждение:</strong>
            <p>${escapeHtml(text)}</p>
        </div>
    `;
}

function escapeHtml(text) {
    if (!text) return '';
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

function processMarkdown(text) {
    if (!text) return '';
    const parts = splitMarkdownBlocks(String(text));
    return parts.map(part => {
        switch (part.type) {
            case 'heading':
                return renderHeading(part);
            case 'list':
                return renderList(part);
            case 'quote':
                return renderQuote(part);
            case 'hr':
                return '<hr class="md-hr">';
            case 'table':
                return renderMarkdownTable(part.rows);
            case 'code':
                return renderCodeBlock(part);
            case 'text':
            default:
                // Проверяем, не является ли текст только источником
                if (isOnlySource(part.text)) {
                    return renderSourceBlock(part.text);
                }
                return `<p>${processMarkdownInline(part.text)}</p>`;
        }
    }).join('\n');
}

function isOnlySource(text) {
    // Проверяем, состоит ли текст только из ссылок на источники
    const cleaned = text.replace(/\[([A-Z]{2,}-[A-Z_]+-\d{3})\]/g, '').trim();
    return cleaned.length  0 && /\[([A-Z]{2,}-[A-Z_]+-\d{3})\]/.test(text);
}

function renderSourceBlock(text) {
    // Извлекаем все ID источников
    const matches = text.match(/\[([A-Z]{2,}-[A-Z_]+-\d{3})\]/g) || [];
    if (matches.length  0) return '';

    const sources = matches.map(m => {
        const id = m.slice(1, -1); // Убираем скобки
        return `<span class="source-tag">${id}</span>`;
    }).join(' ');

    return `<div class="sources-block"><strong>Источники:</strong> ${sources}</div>`;
}

function splitMarkdownBlocks(text) {
    const lines = text.replace(/\r\n/g, '\n').split('\n');
    const parts = [];
    let buffer = [];
    let tableBuffer = [];
    let listBuffer = [];
    let quoteBuffer = [];

    const flushText = () => {
        if (buffer.length) {
            const joined = buffer.join('\n').trim();
            if (joined) parts.push({ type: 'text', text: joined });
            buffer = [];
        }
    };
    const flushTable = () => {
        if (!tableBuffer.length) return;
        const rows = tableBuffer
            .filter(line => line.trim())
            .map(line => line.trim().replace(/^\|/, '').replace(/\|$/, '').split('|')
                .map(cell => cell.trim()));
        if (rows.length >= 2 && rows.some(r => r.some(c => c))) {
            parts.push({ type: 'table', rows });
        } else {
            buffer.push(...tableBuffer);
        }
        tableBuffer = [];
    };
    const flushList = () => {
        if (!listBuffer.length) return;
        const items = listBuffer.map(l => l.trim());
        const ordered = /^\s*\d+[.)]\s+/.test(items[0]);
        parts.push({ type: 'list', ordered, items });
        listBuffer = [];
    };
    const flushQuote = () => {
        if (!quoteBuffer.length) return;
        parts.push({ type: 'quote', text: quoteBuffer.map(l => l.replace(/^>\s?/, '')).join('\n').trim() });
        quoteBuffer = [];
    };
    const flushAll = () => { flushQuote(); flushList(); flushTable(); flushText(); };

    const isTableLine = (line) => /^\s*\|.+\|\s*$/.test(line);
    const isHeading = (line) => /^#{1,6}\s+\S/.test(line);
    const isListItem = (line) => /^\s*([-*]|\d+[.)])\s+\S/.test(line);
    const isQuote = (line) => /^>\s?/.test(line);
    const isHr = (line) => /^\s*([-*_])\s*\1\s*\1[\s\1]*$/.test(line) && line.trim().length >= 3;
    const isCodeFence = (line) => /^```/.test(line);
    const isSourceOnly = (line) => /^\s*\[([A-Z]{2,}-[A-Z_]+-\d{3})\]\s*$/.test(line);

    let inCode = false;
    let codeLang = '';
    let codeLines = [];

    for (const line of lines) {
        // Блоки кода с ```
        if (isCodeFence(line)) {
            if (!inCode) {
                flushAll();
                inCode = true;
                codeLang = line.replace(/^```/, '').trim();
                codeLines = [];
            } else {
                parts.push({ type: 'code', lang: codeLang, text: codeLines.join('\n') });
                inCode = false;
                codeLines = [];
                codeLang = '';
            }
            continue;
        }
        if (inCode) {
            codeLines.push(line);
            continue;
        }

        // Строка только с источником
        if (isSourceOnly(line)) {
            flushAll();
            buffer.push(line);
            continue;
        }

        // Горизонтальная линия
        if (isHr(line)) {
            flushAll();
            parts.push({ type: 'hr' });
            continue;
        }

        // Заголовок
        if (isHeading(line)) {
            flushAll();
            const m = line.match(/^(#{1,6})\s+(.*)$/);
            parts.push({ type: 'heading', level: m[1].length, text: m[2].trim() });
            continue;
        }

        // Таблица
        if (isTableLine(line)) {
            flushQuote(); flushList(); flushText();
            tableBuffer.push(line);
            continue;
        } else if (tableBuffer.length) {
            flushTable();
        }

        // Цитата
        if (isQuote(line)) {
            flushList(); flushText();
            quoteBuffer.push(line);
            continue;
        } else if (quoteBuffer.length) {
            flushQuote();
        }

        // Список
        if (isListItem(line)) {
            flushText();
            listBuffer.push(line);
            continue;
        } else if (listBuffer.length) {
            flushList();
        }

        // Обычный текст
        buffer.push(line);
    }

    // Дочистка
    if (inCode) {
        parts.push({ type: 'code', lang: codeLang, text: codeLines.join('\n') });
    }
    flushAll();

    return parts.length ? parts : [{ type: 'text', text }];
}

function renderList(part) {
    const tag = part.ordered ? 'ol' : 'ul';
    const items = part.items.map(item => {
        // Убираем маркер списка (-, *, 1.)
        const content = item.replace(/^\s*([-*]|\d+[.)])\s+/, '');

        // Проверяем, не является ли пункт только источником
        if (isOnlySource(content)) {
            return null; // Пропускаем источники в списках
        }

        return `<li>${processMarkdownInline(content)}</li>`;
    }).filter(Boolean); // Убираем null

    if (items.length  0) return '';

    return `<${tag} class="md-list">${items.join('')}</${tag}>`;
}

function renderHeading(part) {
    const level = Math.min(Math.max(part.level, 1), 6);
    const tag = `h${level}`;
    return `<${tag} class="md-h${level}">${processMarkdownInline(part.text)}</${tag}>`;
}

function renderQuote(part) {
    return `<blockquote class="md-quote">${processMarkdown(part.text)}</blockquote>`;
}

function renderCodeBlock(part) {
    const langClass = part.lang ? ` language-${escapeHtml(part.lang)}` : '';
    return `<pre class="md-code-block"><code class="${langClass}">${escapeHtml(part.text)}</code></pre>`;
}

function renderMarkdownTable(rows) {
    if (!rows || rows.length < 2) return '';
    const isSeparator = (row) => row.every(cell => /^:?-{3,}:?$/.test(cell));
    let header = rows[0];
    let body = rows.slice(1);
    if (body.length && isSeparator(body[0])) {
        body = body.slice(1);
    } else if (isSeparator(header)) {
        header = body[0] || header;
        body = body.slice(1);
    }
    const thead = `<thead><tr>${header.map(h => `<th>${processMarkdownInline(h)}</th>`).join('')}</tr></thead>`;
    const tbody = body.length
        ? `<tbody>${body.map(row =>
            `<tr>${row.map(cell => `<td>${processMarkdownInline(cell)}</td>`).join('')}</tr>`
        ).join('')}</tbody>`
        : '';
    return '<div class="md-table-wrap"><table class="md-table">' + thead + tbody + '</table></div>';
}

function processMarkdownInline(text) {
    if (!text) return '';
    let processed = escapeHtml(text);
    // Инлайн-код (до жирного/курсива, чтобы не ломался)
    processed = processed.replace(/`([^`]+?)`/g, '<code class="md-inline-code">$1</code>');
    // Жирный + курсив
    processed = processed.replace(/\*\*\*(.+?)\*\*\*/g, '<strong><em>$1</em></strong>');
    // Жирный
    processed = processed.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
    // Курсив
    processed = processed.replace(/(?<!\*)\*([^*]+?)\*(?!\*)/g, '<em>$1</em>');
    // Ссылки [текст](url)
    processed = processed.replace(/\[([^\]]+)\]\(([^)]+)\)/g,
        '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>');
    // Переносы строк
    processed = processed.replace(/\n/g, '<br>');
    return processed;
}

// Горячие клавиши
document.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key  'k') {
        e.preventDefault();
        if (searchInput) searchInput.focus();
    }
    if (e.key  'Escape') {
        if (searchInput) searchInput.blur();
        clearAgentResults();
    }
});