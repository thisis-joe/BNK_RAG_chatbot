const picker = document.querySelector("#bank-picker");
const bankTitle = document.querySelector("#bank-title");
const panel = document.querySelector("#chatbot-panel");
const closeButton = document.querySelector("#chatbot-close");
const endButton = document.querySelector("#chat-end");
const newButton = document.querySelector("#chat-new");
const chatDate = document.querySelector("#chat-date");
const messages = document.querySelector("#chat-messages");
const form = document.querySelector("#chat-form");
const input = document.querySelector("#chat-input");
const mobileMedia = window.matchMedia("(max-width: 640px)");
const chatKey = "bnk.tabChat.v1";
const banks = ["BNK부산은행", "BNK경남은행"];
const sessionPattern = /^[a-f\d]{8}-[a-f\d]{4}-4[a-f\d]{3}-[89ab][a-f\d]{3}-[a-f\d]{12}$/i;
let pending = false;
let chatSessionId = null;
let sessionController = null;
let selectedBank = null;
let tabState = "";
let turns = [];

const starterQuestions = [
    "어떤 상품이 있나요?",
    "매달 30만원씩 1년 모으고 싶어요",
    "예금과 적금은 어떻게 달라요?"
];

const quickQuestions = {
    "정기예금": "정기예금 가입기간은 어떻게 되나요?",
    "정기적금": "정기적금 가입금액은 얼마인가요?",
    "중도해지": "정기예금 중도해지 시 이율은 어떻게 되나요?",
    "주요질문": ""
};

const representativeQuestions = [
    "정기예금 가입대상은 누구인가요?",
    "정기예금 가입기간은 어떻게 되나요?",
    "정기예금 만기 후 이율은 어떻게 되나요?",
    "정기예금 자동 재예치가 가능한가요?",
    "정기예금 일부 해지가 가능한가요?",
    "정기적금 가입금액은 얼마인가요?",
    "정기적금 우대이율 조건은 무엇인가요?",
    "정기적금 납입을 늦게 하면 어떻게 되나요?",
    "정기적금 중도해지 이율은 어떻게 되나요?",
    "정기적금 가입기간은 어떻게 되나요?"
];

function todayText() {
    const date = new Date();
    const year = date.getFullYear();
    const month = date.getMonth() + 1;
    const day = date.getDate();
    const weekday = ["일", "월", "화", "수", "목", "금", "토"][date.getDay()];
    return `${year}년 ${month}월 ${day}일(${weekday})`;
}

function isMobileChat() {
    return mobileMedia.matches;
}

function updateChatViewport() {
    const viewport = window.visualViewport;
    const width = viewport?.width ?? window.innerWidth;
    const height = viewport?.height ?? window.innerHeight;
    const top = viewport?.offsetTop ?? 0;

    document.documentElement.style.setProperty("--chat-viewport-width", `${width}px`);
    document.documentElement.style.setProperty("--chat-viewport-height", `${height}px`);
    document.documentElement.style.setProperty("--chat-viewport-top", `${top}px`);
}

function scrollMessagesToBottom() {
    messages.scrollTop = messages.scrollHeight;
}

function focusChatInput() {
    try {
        input.focus({preventScroll: true});
    } catch (error) {
        input.focus();
    }
}

function setChatOpen(isOpen) {
    document.documentElement.classList.toggle("chat-lock", isOpen);
    document.body.classList.toggle("chat-lock", isOpen);
    if (isOpen) {
        updateChatViewport();
    }
}

async function requestJson(url, options = {}) {
    const response = await fetch(url, {
        headers: {"Content-Type": "application/json"},
        ...options
    });
    if (!response.ok) {
        throw new Error(`요청 실패: ${response.status}`);
    }
    return response.json();
}

function escapeHtml(value) {
    return String(value ?? "")
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;")
        .replaceAll("'", "&#039;");
}

function renderAnswer(answer, citations = []) {
    const excerpts = new Set(citations.flatMap(c => c.snippet.split("\n")).filter(text => text.length >= 120));
    const metadata = /^(?:- )?(?:출처|근거 문서|사용 가능한 출처 파일 제목|점수|상태 코드|status|score)\s*[:：=]/i;
    const statusCode = /^\[?(?:OK|DIRECT|CLARIFY|INSUFFICIENT_EVIDENCE|NO_MATCH|NO_DOCUMENTS|RECOMMENDATION|LLM_FALLBACK|FALLBACK|RESET)\]?$/;
    const lines = String(answer ?? "").split(/\n+/)
        .map(line => line.trim().replace(/^(핵심 답변|확인 내용|추가 확인 필요|답변)\s*[:：]\s*/, ""))
        .filter(line => line && !metadata.test(line) && !statusCode.test(line))
        .filter(line => !/^\[(?:출처파일|SHA256|상품명|페이지)\]/.test(line))
        .filter(line => !excerpts.has(line.replace(/^- /, "")))
        .filter((line, i, all) => line !== all[i - 1]);

    let html = "";
    let inList = false;
    for (let i = 0; i < lines.length; i++) {
        const line = lines[i];
        // Only align explicitly columnar comparisons. Never infer missing values.
        if (line.startsWith("|") && /^\|(?:\s*:?-{3,}:?\s*\|){3}$/.test(lines[i + 1])) {
            const rows = [];
            let end = i;
            while (end < lines.length && /^\|[^|]*\|[^|]*\|[^|]*\|$/.test(lines[end])) {
                rows.push(lines[end++].slice(1, -1).split("|").map(cell => escapeHtml(cell.trim())));
            }
            if (rows.length >= 3) {
                if (inList) html += "</ul>";
                inList = false;
                html += '<table aria-label="상품 비교"><thead><tr><th scope="col">'
                    + rows[0].join('</th><th scope="col">') + '</th></tr></thead><tbody>';
                for (const [field, left, right] of rows.slice(2)) {
                    html += `<tr><th scope="row">${field}</th><td>${left}</td><td>${right}</td></tr>`;
                }
                html += "</tbody></table>";
                i = end - 1;
                continue;
            }
        }
        if (line.startsWith("- ")) {
            if (!inList) html += "<ul>";
            inList = true;
            html += `<li>${escapeHtml(line.slice(2).trim())}</li>`;
        } else {
            if (inList) html += "</ul>";
            inList = false;
            html += `<p>${escapeHtml(line)}</p>`;
        }
    }
    if (inList) html += "</ul>";
    if (!html) html = citations.length ? "아래 답변근거에서 원문을 확인해 주세요." : "답변을 확인할 수 없어요.";
    return `<div class="answer-text">${html}</div>`;
}

function mascotHtml() {
    return `
        <span class="mascot" aria-hidden="true">
            <span class="mascot-ear left"></span>
            <span class="mascot-ear right"></span>
            <span class="mascot-face">
                <span class="mascot-eye left"></span>
                <span class="mascot-eye right"></span>
                <span class="mascot-mouth"></span>
            </span>
            <span class="headset left"></span>
            <span class="headset right"></span>
        </span>
    `;
}

function appendBot(html, extraClass = "") {
    const row = document.createElement("div");
    row.className = "bot-row";
    row.innerHTML = `
        <div class="bot-avatar">${mascotHtml()}</div>
        <div class="bubble bot-bubble ${extraClass}">${html}</div>
    `;
    messages.appendChild(row);
    scrollMessagesToBottom();
    return row;
}

function appendUser(text) {
    messages.querySelector(".starter-questions")?.remove();
    const row = document.createElement("div");
    row.className = "user-row";
    row.innerHTML = `<div class="bubble user-bubble">${escapeHtml(text)}</div>`;
    messages.appendChild(row);
    scrollMessagesToBottom();
}

function renderEvidence(citations, bank) {
    if (!citations.length) return "";
    const files = new Map();
    for (const {documentId, title, snippet, sourceUrl} of citations) {
        // Spring appends the verified page to the title without changing the citation schema.
        const filename = title.replace(/ · \d+쪽$/, "");
        const page = title.slice(filename.length).replace(/^ · /, "");
        const key = JSON.stringify([filename, sourceUrl]);
        if (!files.has(key)) files.set(key, {filename, documentId, pages: new Map()});
        const {pages} = files.get(key);
        if (!pages.has(page)) pages.set(page, new Set());
        for (const part of snippet.split("\n")) pages.get(page).add(part);
    }

    const cards = Array.from(files.values(), ({filename, documentId, pages}) => {
        const url = `/api/documents/${encodeURIComponent(documentId)}/download?bank=${encodeURIComponent(bank)}`;
        const passages = Array.from(pages, ([page, parts]) => `
            <div class="evidence-page">
                <span>${escapeHtml(page)}</span>
                <div>${Array.from(parts, part => `<blockquote>${escapeHtml(part)}</blockquote>`).join("")}</div>
            </div>
        `).join("");
        return `
            <section>
                <strong>${escapeHtml(filename)}</strong>
                ${passages}
                <a href="${escapeHtml(url)}" download>PDF 원문 다운로드</a>
            </section>
        `;
    }).join("");

    return `<details class="evidence-panel"><summary>답변근거</summary>${cards}</details>`;
}

function renderFeedbackActions(historyId) {
    if (!Number.isSafeInteger(historyId) || historyId <= 0) {
        return "";
    }
    return `
        <div class="feedback-actions" data-history-id="${escapeHtml(historyId)}">
            <button type="button" data-rating="HELPFUL">도움됨</button>
            <button type="button" data-rating="NOT_HELPFUL">개선 필요</button>
            <span class="feedback-status" aria-live="polite"></span>
        </div>
    `;
}

function showRepresentativeQuestions() {
    appendUser("주요질문");
    const html = `
        <div class="question-list-intro">
            <p><strong>자주 확인하는 질문 10개입니다.</strong></p>
            <p>궁금한 항목을 누르면 바로 질문할 수 있어요.</p>
        </div>
        <div class="question-list">
            ${representativeQuestions.map((question, index) => `
                <button class="question-list-button" type="button" data-index="${index}">
                    <span>${index + 1}</span>
                    ${escapeHtml(question)}
                </button>
            `).join("")}
        </div>
    `;
    const row = appendBot(html, "question-list-bubble");
    row.querySelectorAll(".question-list-button").forEach((button) => {
        button.addEventListener("click", async () => {
            const question = representativeQuestions[Number(button.dataset.index)];
            if (!question) {
                return;
            }
            await ask(question);
        });
    });
}

async function submitFeedback(historyId, rating) {
    await requestJson(`/api/histories/${historyId}/feedback`, {
        method: "POST",
        signal: sessionController.signal,
        body: JSON.stringify({rating})
    });
}

function newSessionId() {
    if (window.crypto.randomUUID) return window.crypto.randomUUID();
    // randomUUID requires a secure context. LAN previews can still use getRandomValues.
    const bytes = window.crypto.getRandomValues(new Uint8Array(16));
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    return Array.from(bytes, (byte, i) =>
        ([4, 6, 8, 10].includes(i) ? "-" : "") + byte.toString(16).padStart(2, "0")
    ).join("");
}

function forgetChat() {
    try {
        window.sessionStorage.removeItem(chatKey);
    } catch {
        // Storage can be disabled. Keep the live conversation in memory only.
    }
}

function saveChat(leftAt = null) {
    try {
        window.sessionStorage.setItem(chatKey, JSON.stringify({
            bank: selectedBank, sessionId: chatSessionId, tabState, turns, leftAt
        }));
    } catch {
        // Never restore a stale prefix of a conversation after a quota failure.
        forgetChat();
    }
}

function restoreChat() {
    let saved;
    try {
        saved = JSON.parse(window.sessionStorage.getItem(chatKey));
    } catch {
        // Ignore corrupted or inaccessible storage.
    }
    forgetChat();
    // A duplicate can inherit sessionStorage, but not a handoff from a still-live page.
    // A reload starts navigation before pagehide. Allow for timer precision across documents.
    const timing = window.performance;
    if (!saved || timing?.getEntriesByType?.("navigation")?.[0]?.type !== "reload" || document.wasDiscarded
        || !Number.isFinite(saved.leftAt) || !Number.isFinite(timing.timeOrigin) || timing.timeOrigin > saved.leftAt + 1000
        || !banks.includes(saved.bank) || typeof saved.sessionId !== "string" || !sessionPattern.test(saved.sessionId)
        || typeof saved.tabState !== "string" || !Array.isArray(saved.turns)
        || !saved.turns.every(turn => turn?.bank === saved.bank && typeof turn.question === "string"
            && turn.question.trim() && validAnswer(turn, saved.bank))) return;

    changeSession(saved.bank, null, saved);
    for (const turn of turns) {
        appendUser(turn.question);
        displayAnswer(appendBot(""), turn);
    }
    scrollMessagesToBottom();
}

function changeSession(bank, resetAnswer, saved) {
    sessionController?.abort();
    sessionController = bank ? new AbortController() : null;
    chatSessionId = bank ? (saved?.sessionId ?? newSessionId()) : null;
    selectedBank = bank;
    tabState = saved?.tabState ?? "";
    turns = saved?.turns ?? [];
    pending = false;
    form.querySelector(".chat-send").disabled = false;
    input.value = "";
    messages.replaceChildren();
    picker.hidden = Boolean(bank);
    panel.hidden = !bank;
    setChatOpen(Boolean(bank));
    bankTitle.textContent = bank ?? "";
    if (bank) {
        saveChat();
        chatDate.textContent = todayText();
        welcome(resetAnswer);
    } else {
        forgetChat();
    }
}

function showStarterQuestions() {
    const starters = document.createElement("div");
    starters.className = "starter-questions";
    starters.innerHTML = `
        <p id="starter-hint"><strong>질문을 누르면 바로 전송돼요.</strong> 원하는 금액과 기간을 직접 적어도 돼요.</p>
        <div class="starter-grid" role="group" aria-labelledby="starter-hint"></div>
    `;
    const grid = starters.querySelector(".starter-grid");
    for (const question of starterQuestions) {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = question;
        button.addEventListener("click", () => {
            if (!isMobileChat()) focusChatInput();
            return ask(question);
        });
        grid.appendChild(button);
    }
    messages.appendChild(starters);
    grid.firstElementChild.focus();
}

function welcome(resetAnswer) {
    appendBot(resetAnswer ? renderAnswer(resetAnswer) : `
        <div class="welcome-card">
            <p><strong>안녕하세요.</strong></p>
            <p><strong>${escapeHtml(selectedBank)}</strong> 예적금 공시를 바탕으로 답해 드려요.</p>
            <p>이 탭에서 대화를 이어갈 수 있어요. 상담 종료를 누르면 대화가 삭제돼요.</p>
        </div>
    `);
    showStarterQuestions();

    const more = document.createElement("details");
    more.className = "more-questions";
    more.innerHTML = "<summary>다른 질문 보기</summary>";
    const quickGrid = document.createElement("div");
    quickGrid.className = "quick-grid";
    quickGrid.innerHTML = Object.keys(quickQuestions).map((label) => {
        return `<button class="quick-button" type="button" data-label="${escapeHtml(label)}">${escapeHtml(label)}</button>`;
    }).join("");
    more.appendChild(quickGrid);
    messages.appendChild(more);

    quickGrid.querySelectorAll(".quick-button").forEach((button) => {
        button.addEventListener("click", () => {
            more.open = false;
            if (button.dataset.label === "주요질문") {
                showRepresentativeQuestions();
                return;
            }
            input.value = quickQuestions[button.dataset.label];
            focusChatInput();
        });
    });
}

function validAnswer({answer, citations}, bank) {
    const otherBank = bank === "BNK부산은행" ? /경남(은행|뱅크)|bnk경남/i : /부산(은행|뱅크)|bnk부산/i;
    return typeof answer === "string" && answer.trim().length > 0 && !otherBank.test(answer.replace(/\s/g, ""))
        && Array.isArray(citations) && citations.every(c =>
            c?.institution === bank && Number.isSafeInteger(c.documentId) && c.documentId > 0
            && (c.sourceUrl == null || typeof c.sourceUrl === "string")
            && typeof c.title === "string" && c.title.trim() && typeof c.snippet === "string" && c.snippet.trim());
}

function displayAnswer(row, {answer, citations}, historyId) {
    const sessionId = chatSessionId;
    row.querySelector(".bot-bubble").innerHTML = `
        ${renderAnswer(answer, citations)}
        ${renderEvidence(citations, selectedBank)}
        ${renderFeedbackActions(historyId)}
    `;
    const evidence = row.querySelector(".evidence-panel");
    evidence?.addEventListener("toggle", () => {
        if (evidence.open && sessionId === chatSessionId) evidence.scrollIntoView({block: "nearest"});
    });
    row.querySelectorAll(".feedback-actions button").forEach((button) => {
        button.addEventListener("click", async () => {
            const actions = button.closest(".feedback-actions");
            const status = actions.querySelector(".feedback-status");
            actions.querySelectorAll("button").forEach((item) => {
                item.disabled = true;
            });
            try {
                await submitFeedback(actions.dataset.historyId, button.dataset.rating);
                if (sessionId === chatSessionId) status.textContent = "저장됨";
            } catch (error) {
                if (sessionId !== chatSessionId) return;
                status.textContent = "실패";
                actions.querySelectorAll("button").forEach((item) => {
                    item.disabled = false;
                });
            }
        });
    });
}

async function ask(question) {
    if (!selectedBank || pending) return;
    pending = true;
    form.querySelector(".chat-send").disabled = true;
    const sessionId = chatSessionId;
    appendUser(question);
    const loading = appendBot(`<span class="loading">답변을 찾고 있습니다...</span>`);

    try {
        const result = await requestJson("/api/ask", {
            signal: sessionController.signal,
            method: "POST",
            body: JSON.stringify({
                question,
                bank: selectedBank,
                sessionId,
                tabState
            })
        });
        if (sessionId !== chatSessionId) return;
        if (!validAnswer(result, selectedBank)) {
            loading.querySelector(".bot-bubble").textContent = "선택한 은행의 근거를 확인할 수 없어 답변을 표시하지 않았습니다.";
            return;
        }
        if (result.status === "RESET") {
            changeSession(selectedBank, result.answer);
            return;
        }
        displayAnswer(loading, result, result.historyId);
        if (result.status !== "FALLBACK" && typeof result.tabState === "string" && result.tabState.trim()) {
            tabState = result.tabState;
        }
        const citations = result.citations.map(({institution, documentId, title, snippet, sourceUrl}) =>
            ({institution, documentId, title, snippet, sourceUrl}));
        turns.push({bank: selectedBank, question, answer: result.answer, citations});
        saveChat();
    } catch (error) {
        if (sessionId !== chatSessionId) return;
        loading.querySelector(".bot-bubble").textContent = "답변을 가져오지 못했습니다. 잠시 후 다시 시도해 주세요.";
    } finally {
        if (sessionId === chatSessionId) {
            pending = false;
            form.querySelector(".chat-send").disabled = false;
        }
    }
    loading.scrollIntoView({block: "nearest"});
}

updateChatViewport();

window.addEventListener("resize", updateChatViewport);
if (mobileMedia.addEventListener) {
    mobileMedia.addEventListener("change", updateChatViewport);
} else if (mobileMedia.addListener) {
    mobileMedia.addListener(updateChatViewport);
}
if (window.visualViewport) {
    window.visualViewport.addEventListener("resize", () => {
        updateChatViewport();
        requestAnimationFrame(scrollMessagesToBottom);
    });
    window.visualViewport.addEventListener("scroll", updateChatViewport);
}

picker.addEventListener("click", (event) => {
    const button = event.target.closest("button[data-bank]");
    if (!button || !banks.includes(button.dataset.bank)) return;
    changeSession(button.dataset.bank);
});

newButton.addEventListener("click", () => changeSession(selectedBank));

function endChat() {
    input.blur();
    const previous = picker.querySelector(`[data-bank="${selectedBank}"]`);
    changeSession(null);
    previous?.focus();
}

closeButton.addEventListener("click", endChat);
endButton.addEventListener("click", endChat);

input.addEventListener("focus", () => {
    updateChatViewport();
    window.setTimeout(scrollMessagesToBottom, 250);
});

input.addEventListener("blur", updateChatViewport);

form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const question = input.value.trim();
    if (!selectedBank || pending || !question) {
        return;
    }
    input.value = "";
    await ask(question);
});

window.addEventListener("pagehide", event => {
    if (event.persisted) {
        // A page in the back/forward cache retains its DOM and JavaScript heap.
        changeSession(null);
    } else if (chatSessionId) {
        saveChat(Date.now());
        sessionController.abort();
        chatSessionId = null;
    }
});

restoreChat();
