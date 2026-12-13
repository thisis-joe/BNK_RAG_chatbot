const picker = document.querySelector("#bank-picker");
const bankTitle = document.querySelector("#bank-title");
const panel = document.querySelector("#chatbot-panel");
const closeButton = document.querySelector("#chatbot-close");
const newButton = document.querySelector("#chat-new");
const chatDate = document.querySelector("#chat-date");
const messages = document.querySelector("#chat-messages");
const form = document.querySelector("#chat-form");
const input = document.querySelector("#chat-input");
const mobileMedia = window.matchMedia("(max-width: 640px)");
let pending = false;
let chatSessionId = null;
let sessionController = null;
let selectedBank = null;
let chatHistory = [];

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

function rememberChatTurn(role, content) {
    if (!content) {
        return;
    }
    chatHistory.push({role, content: String(content).slice(0, 1200)});
    chatHistory = chatHistory.slice(-12);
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

function formatAnswerLine(line) {
    const hiddenLabels = ["출처:", "근거 문서:", "사용 가능한 출처 파일 제목:"];
    for (const label of hiddenLabels) {
        if (line.startsWith(label)) {
            return "";
        }
    }

    const removableLabels = ["핵심 답변:", "확인 내용:", "추가 확인 필요:", "답변:"];
    for (const label of removableLabels) {
        if (line.startsWith(label)) {
            return escapeHtml(line.slice(label.length).trim());
        }
    }

    return escapeHtml(line);
}

function renderAnswer(answer) {
    const lines = String(answer ?? "")
        .split(/\n+/)
        .map((line) => line.trim())
        .filter(Boolean);

    let html = "";
    let inList = false;
    for (const line of lines) {
        if (line.startsWith("- ")) {
            if (!inList) {
                html += "<ul>";
                inList = true;
            }
            html += `<li>${escapeHtml(line.slice(2).trim())}</li>`;
            continue;
        }

        if (inList) {
            html += "</ul>";
            inList = false;
        }
        const formattedLine = formatAnswerLine(line);
        if (formattedLine) {
            html += `<p>${formattedLine}</p>`;
        }
    }

    if (inList) {
        html += "</ul>";
    }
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
    const row = document.createElement("div");
    row.className = "user-row";
    row.innerHTML = `<div class="bubble user-bubble">${escapeHtml(text)}</div>`;
    messages.appendChild(row);
    scrollMessagesToBottom();
}

function renderCitations(citations) {
    if (!citations || citations.length === 0) {
        return "";
    }

    const cards = citations.map((citation) => {
        const downloadUrl = citation.documentId
            ? `/api/documents/${encodeURIComponent(citation.documentId)}/download?bank=${encodeURIComponent(selectedBank)}`
            : "";
        const link = downloadUrl
            ? `<a href="${escapeHtml(downloadUrl)}" download>다운로드</a>`
            : "";
        return `
            <div class="citation-card">
                <span>자료</span>
                <strong>${escapeHtml(citation.title)}</strong>
                ${link}
            </div>
        `;
    }).join("");

    return `<div class="citation-list">${cards}</div>`;
}

function renderFeedbackActions(historyId) {
    if (!historyId) {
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

function renderEvidenceAction(historyId, citations = []) {
    if (!historyId || !citations || citations.length === 0) {
        return "";
    }
    return `
        <div class="evidence-actions" data-history-id="${escapeHtml(historyId)}">
            <button class="evidence-toggle" type="button" aria-expanded="false">답변근거</button>
            <span class="evidence-status" aria-live="polite"></span>
        </div>
    `;
}

function renderEvidencePanel(evidence) {
    const items = evidence.evidences || [];
    const itemHtml = items.map((item) => {
        const score = Number.isFinite(Number(item.score))
            ? Number(item.score).toFixed(3)
            : "-";
        const downloadUrl = item.documentId
            ? `/api/documents/${encodeURIComponent(item.documentId)}/download?bank=${encodeURIComponent(selectedBank)}`
            : "";
        const link = downloadUrl
            ? `<a href="${escapeHtml(downloadUrl)}" download>다운로드</a>`
            : "";
        return `
            <li>
                <div class="evidence-item-head">
                    <strong>${item.rank}. ${escapeHtml(item.title)}</strong>
                    <span>score ${escapeHtml(score)}</span>
                </div>
                <p>${escapeHtml(item.snippet || "발췌문이 없습니다.")}</p>
                ${link}
            </li>
        `;
    }).join("");

    return `
        <div class="evidence-panel">
            <p>${escapeHtml(evidence.summary)}</p>
            ${items.length ? `<ol>${itemHtml}</ol>` : ""}
        </div>
    `;
}

async function toggleEvidence(actions) {
    const button = actions.querySelector(".evidence-toggle");
    const status = actions.querySelector(".evidence-status");
    const existing = actions.querySelector(".evidence-panel");
    if (existing) {
        existing.remove();
        button.setAttribute("aria-expanded", "false");
        return;
    }

    button.disabled = true;
    status.textContent = "불러오는 중";
    try {
        const evidence = await requestJson(`/api/histories/${actions.dataset.historyId}/evidence`);
        actions.insertAdjacentHTML("beforeend", renderEvidencePanel(evidence));
        button.setAttribute("aria-expanded", "true");
        status.textContent = "";
    } catch (error) {
        status.textContent = "실패";
    } finally {
        button.disabled = false;
    }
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

function changeSession(bank, resetAnswer) {
    sessionController?.abort();
    sessionController = bank ? new AbortController() : null;
    chatSessionId = bank ? newSessionId() : null;
    selectedBank = bank;
    chatHistory = [];
    pending = false;
    form.querySelector(".chat-send").disabled = false;
    input.value = "";
    messages.replaceChildren();
    picker.hidden = Boolean(bank);
    panel.hidden = !bank;
    setChatOpen(Boolean(bank));
    if (bank) {
        bankTitle.textContent = bank;
        chatDate.textContent = todayText();
        welcome(resetAnswer);
        if (!isMobileChat()) focusChatInput();
    }
}

function welcome(resetAnswer) {
    appendBot(resetAnswer ? renderAnswer(resetAnswer) : `
        <div class="welcome-card">
            <p><strong>안녕하세요.</strong></p>
            <p><strong>${escapeHtml(selectedBank)}</strong> 예적금 공시를 바탕으로 답해 드려요.</p>
            <p>궁금한 상품이나 저축 계획을 편하게 말씀해 주세요.</p>
        </div>
    `);

    const quickGrid = document.createElement("div");
    quickGrid.className = "quick-grid";
    quickGrid.innerHTML = Object.keys(quickQuestions).map((label) => {
        return `<button class="quick-button" type="button" data-label="${escapeHtml(label)}">${escapeHtml(label)}</button>`;
    }).join("");
    messages.appendChild(quickGrid);

    quickGrid.querySelectorAll(".quick-button").forEach((button) => {
        button.addEventListener("click", () => {
            if (button.dataset.label === "주요질문") {
                showRepresentativeQuestions();
                return;
            }
            input.value = quickQuestions[button.dataset.label];
            focusChatInput();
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
                history: chatHistory.slice(-10)
            })
        });
        if (sessionId !== chatSessionId) return;
        if (result.citations?.some(citation => citation.institution !== selectedBank)) {
            loading.querySelector(".bot-bubble").textContent = "선택한 은행의 근거를 확인할 수 없어 답변을 표시하지 않았습니다.";
            return;
        }
        if (result.status === "RESET") {
            changeSession(selectedBank, result.answer);
            return;
        }
        loading.querySelector(".bot-bubble").innerHTML = `
            ${renderAnswer(result.answer)}
            ${renderCitations(result.citations)}
            ${renderEvidenceAction(result.historyId, result.citations)}
            ${renderFeedbackActions(result.historyId)}
        `;
        if (result.status !== "FALLBACK") {
            rememberChatTurn("user", question);
            rememberChatTurn("assistant", result.answer);
        }
        loading.querySelectorAll(".evidence-actions").forEach((actions) => {
            actions.querySelector(".evidence-toggle").addEventListener("click", async () => {
                await toggleEvidence(actions);
                if (sessionId === chatSessionId) scrollMessagesToBottom();
            });
        });
        loading.querySelectorAll(".feedback-actions button").forEach((button) => {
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
    } catch (error) {
        if (sessionId !== chatSessionId) return;
        loading.querySelector(".bot-bubble").textContent = "답변을 가져오지 못했습니다. 잠시 후 다시 시도해 주세요.";
    } finally {
        if (sessionId === chatSessionId) {
            pending = false;
            form.querySelector(".chat-send").disabled = false;
        }
    }
    scrollMessagesToBottom();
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
    if (!button) return;
    changeSession(button.dataset.bank);
});

newButton.addEventListener("click", () => changeSession(selectedBank));

closeButton.addEventListener("click", () => {
    input.blur();
    const previous = picker.querySelector(`[data-bank="${selectedBank}"]`);
    changeSession(null);
    previous.focus();
});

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
