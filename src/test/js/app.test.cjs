// node --test src/test/js/app.test.cjs
const {test} = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const {readFileSync} = require("node:fs");
const {webcrypto} = require("node:crypto");
const path = require("node:path");

const script = readFileSync(path.join(__dirname, "../../main/resources/static/app.js"), "utf8");
const bank = "BNK경남은행";
const uuid = /^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/;

function element(tagName) {
    const selectors = new Map();
    return {
        tagName, children: [], events: {}, style: {setProperty() {}}, classList: {toggle() {}},
        get firstElementChild() { return this.children[0]; },
        addEventListener(event, fn) { this.events[event] = fn; },
        querySelector(key) {
            if (key === ".starter-questions") {
                return this.children.find(child => child.className === "starter-questions") ?? null;
            }
            if (!selectors.has(key)) selectors.set(key, element());
            return selectors.get(key);
        },
        querySelectorAll() { return []; },
        appendChild(child) {
            this.children.push(child);
            child.remove = () => { this.children = this.children.filter(item => item !== child); };
        },
        replaceChildren() { this.children = []; },
        focus() { this.focused = true; }, blur() {}, scrollIntoView() {}
    };
}

const chatKey = "bnk.tabChat.v1";

function storage(initial = null) {
    const entries = new Map([[chatKey, initial]]);
    return {
        getItem(key) { return entries.get(key) ?? null; },
        setItem(key, value) { entries.set(key, value); },
        removeItem(key) { entries.delete(key); },
        snapshot() { return JSON.parse(this.getItem(chatKey)); }
    };
}

function chat(crypto = webcrypto, {
    mobile = false, replay = false, sessionStorage = storage(), navigation = "navigate",
    timeOrigin = Date.now(), wasDiscarded = false
} = {}) {
    const document = {...element(), body: element(), documentElement: element(), createElement: element};
    document.wasDiscarded = wasDiscarded;
    const requests = [];
    const window = {
        ...element(), crypto, matchMedia: () => ({...element(), matches: mobile}), sessionStorage,
        performance: {timeOrigin, getEntriesByType: () => [{type: navigation}]}
    };
    const context = vm.createContext({
        window,
        AbortController, document,
        // Intentionally allow aborted requests to finish out of order.
        fetch: (url, {signal, body}) => new Promise(resolve => requests.push({
            url, signal, body: JSON.parse(body),
            reply: (answer, status = "DIRECT", citations = [], tabState = "signed.state", historyId = null) =>
                resolve({ok: true, json: () => ({answer, status, citations, tabState, historyId})})
        }))
    });
    vm.runInContext(script, context);
    const get = selector => document.querySelector(selector);
    const select = bank => get("#bank-picker").events.click({target: {closest: () => ({dataset: {bank}})}});
    if (!replay) select(bank);
    const leave = (persisted = false) => window.events.pagehide({persisted});
    return {get, select, requests, ask: context.ask, messages: get("#chat-messages"), sessionStorage, leave,
        appendUser: context.appendUser, appendBot: context.appendBot,
        send: get("#chat-form").querySelector(".chat-send")};
}

function starters(messages) {
    return messages.querySelector(".starter-questions")?.querySelector(".starter-grid").children ?? [];
}

test("each keyboard-accessible starter sends the displayed question once in the selected bank's session", async () => {
    const {get, select, requests, messages, send} = chat();
    const questions = ["어떤 상품이 있나요?", "매달 30만원씩 1년 모으고 싶어요", "예금과 적금은 어떻게 달라요?"];
    const otherBank = "BNK부산은행";
    for (const [i, question] of questions.entries()) {
        if (i === 1) get("#chat-new").events.click();
        if (i === 2) {
            get("#chatbot-close").events.click();
            select(otherBank);
        }
        const buttons = starters(messages);
        assert.deepEqual(buttons.map(button => button.textContent), questions);
        assert.ok(buttons.every(button => button.tagName === "button" && button.type === "button"));
        assert.ok(buttons[0].focused);
        assert.equal(requests.length, i);
        const turn = buttons[i].events.click();
        await buttons[i].events.click();
        assert.equal(requests.length, i + 1);
        assert.equal(send.disabled, true);
        assert.equal(starters(messages).length, 0);
        const {url, body, reply} = requests[i];
        assert.equal(url, "/api/ask");
        assert.match(body.sessionId, uuid);
        assert.notEqual(body.sessionId, requests[i - 1]?.body.sessionId);
        assert.deepEqual(body, {question, bank: i === 2 ? otherBank : bank, sessionId: body.sessionId, tabState: ""});
        assert.ok(messages.children[2].innerHTML.includes(question));
        reply("답변");
        await turn;
        assert.equal(starters(messages).length, 0);
        assert.equal(send.disabled, false);
    }
});

test("mobile starters avoid focusing the input and preserve a draft for manual follow-up", async () => {
    const {get, requests, messages} = chat(webcrypto, {mobile: true});
    const input = get("#chat-input");
    input.value = "  조건은요?  ";
    const turn = starters(messages)[0].events.click();
    assert.ok(!input.focused);
    requests[0].reply("상품 안내");
    await turn;
    const submit = () => get("#chat-form").events.submit({preventDefault() {}});
    const followUp = submit();
    assert.equal(requests[1].body.question, "조건은요?");
    assert.equal(requests[1].body.tabState, "signed.state");
    assert.ok(!("history" in requests[1].body));
    requests[1].reply("조건 안내");
    await followUp;

    get("#chat-new").events.click();
    input.value = "  ";
    await submit();
    assert.equal(starters(messages).length, 3);
    input.value = "매달 10만원";
    const manual = submit();
    assert.equal(starters(messages).length, 0);
    requests[2].reply("안내");
    await manual;
});

test("offline transcript rendering never adds starter buttons or sends requests", () => {
    const {appendUser, appendBot, messages, requests} = chat(webcrypto, {replay: true});
    appendUser("상품");
    appendBot("답변");
    assert.deepEqual(messages.children.map(row => row.className), ["user-row", "bot-row"]);
    assert.equal(requests.length, 0);
});

test("natural-language reset keeps the bank and replaces the UUID, history and transcript", async () => {
    const {requests, messages, ask, send} = chat();
    const first = ask("상품");
    requests[0].reply("답변");
    await first;
    const reset = ask("처음부터");
    assert.match(requests[0].body.sessionId, uuid);
    assert.equal(requests[1].body.sessionId, requests[0].body.sessionId);
    assert.equal(requests[1].body.tabState, "signed.state");
    requests[1].reply("경남은행 상담을 다시 시작합니다.", "RESET");
    await reset;
    assert.equal(send.disabled, false);
    assert.equal(messages.children.length, 3);
    assert.equal(starters(messages).length, 3);
    assert.match(messages.children[0].innerHTML, /경남은행 상담을 다시 시작합니다/);
    const next = ask("안녕");
    assert.equal(requests[2].body.bank, bank);
    assert.notEqual(requests[2].body.sessionId, requests[1].body.sessionId);
    assert.equal(requests[2].body.tabState, "");
    requests[2].reply("안녕하세요");
    await next;
});

test("late reset cannot clear a new bank's pending question or unlock its send button", async () => {
    const {requests, messages, ask, send, get, select} = chat();
    const first = ask("이전 질문");
    get("#chatbot-close").events.click();
    assert.equal(messages.children.length, 0);
    assert.ok(requests[0].signal.aborted);
    select("BNK부산은행");
    const second = ask("새 질문");
    assert.equal(requests[1].body.bank, "BNK부산은행");
    assert.notEqual(requests[0].body.sessionId, requests[1].body.sessionId);
    requests[0].reply("늦게 도착한 답변", "RESET");
    await first;
    assert.equal(send.disabled, true);
    assert.match(messages.children[2].innerHTML, /새 질문/);
    requests[1].reply("새 답변");
    await second;
    assert.match(messages.children[3].querySelector(".bot-bubble").innerHTML, /새 답변/);
    assert.equal(send.disabled, false);
});

test("new chat rotates the UUID even on LAN previews without randomUUID", async () => {
    const {requests, ask, get, messages} = chat({getRandomValues: webcrypto.getRandomValues.bind(webcrypto)});
    const first = ask("이전 질문");
    get("#chat-new").events.click();
    requests[0].reply("이전 답변");
    await first;
    assert.equal(messages.children.length, 3);
    assert.equal(starters(messages).length, 3);
    const second = ask("새 질문");
    assert.match(requests[1].body.sessionId, uuid);
    assert.notEqual(requests[0].body.sessionId, requests[1].body.sessionId);
    assert.equal(requests[1].body.tabState, "");
    requests[1].reply("새 답변");
    await second;
});

test("only the expandable evidence contains the PDF, exact excerpts and page numbers", async () => {
    const {requests, messages, ask} = chat();
    const turn = ask("가입 조건");
    const snippet = "원문".repeat(80);
    const citation = {documentId: 17, institution: bank, title: "정기예금 <설명서> · 3쪽", score: 0.987, snippet};
    requests[0].reply(["답변: 확인했어요.", "확인했어요.", "단, 예외가 있어요.", "status: OK", "[CLARIFY]", "- score: 0.987", snippet].join("\n"),
        "OK", [citation, citation, {...citation, documentId: 18, title: "정기예금 <설명서> · 4쪽", snippet: "다른 문구\n<발췌>"}]);
    await turn;
    const html = messages.children[3].querySelector(".bot-bubble").innerHTML;
    assert.doesNotMatch(html, /status|CLARIFY|score|0\.987|<설명서>|<발췌>/);
    assert.equal(html.split("확인했어요.").length, 2);
    assert.match(html, /단, 예외가 있어요./);
    const [answer, evidence] = html.split("<details");
    assert.ok(!answer.includes(snippet));
    assert.match(evidence, /<summary>답변근거<\/summary>/);
    assert.equal(evidence.split(snippet).length, 2);
    assert.equal(evidence.split("PDF 원문 다운로드").length, 2);
    assert.ok(evidence.includes("/api/documents/17/download?bank=" + encodeURIComponent(bank)));
    assert.match(evidence, /정기예금 &lt;설명서&gt;[\s\S]*3쪽[\s\S]*4쪽[\s\S]*다른 문구[\s\S]*&lt;발췌&gt;/);
    assert.equal(requests.length, 1);
});

test("foreign citations and outages never replace the signed state", async () => {
    const {requests, messages, ask} = chat();
    const first = ask("질문");
    requests[0].reply("다른 은행 답변", "OK", [{institution: "BNK부산은행", documentId: 2, title: "상품", snippet: "다른 출처"}]);
    await first;
    assert.match(messages.children[3].querySelector(".bot-bubble").textContent, /표시하지 않았습니다/);
    const second = ask("질문");
    requests[1].reply("잠시 후 다시 시도해 주세요.", "FALLBACK");
    await second;
    const third = ask("안녕");
    assert.equal(requests[2].body.tabState, "");
    requests[2].reply("안녕하세요.");
    await third;
    assert.doesNotMatch(messages.children[7].querySelector(".bot-bubble").innerHTML, /답변근거|DIRECT|PDF/);
});

test("a bank notice, outage or invalid state keeps the last valid token without feedback links", async () => {
    const {requests, messages, ask} = chat();
    const first = ask("금액");
    requests[0].reply("답변", "DIRECT", [], "opaque-1.SIGNED");
    await first;
    assert.doesNotMatch(messages.children.at(-1).querySelector(".bot-bubble").innerHTML, /feedback|도움됨|개선 필요/);
    for (const [status, token] of [["DIRECT", null], ["FALLBACK", "bad"], ["DIRECT", ""], ["OK", 123]]) {
        const turn = ask("기간은요?");
        const request = requests.at(-1);
        assert.equal(request.body.tabState, "opaque-1.SIGNED");
        request.reply("안내", status, [], token);
        await turn;
    }
    const last = ask("다시");
    assert.equal(requests.at(-1).body.tabState, "opaque-1.SIGNED");
    requests.at(-1).reply("답변");
    await last;
});

test("end discards the draft and prevents a pending answer from re-opening the chat", async () => {
    const {requests, messages, ask, get, select} = chat();
    const turn = ask("첫 질문");
    get("#chat-input").value = "작성 중";
    get("#chat-end").events.click();
    assert.ok(requests[0].signal.aborted);
    requests[0].reply("늦은 답변");
    await turn;
    assert.equal(get("#chat-input").value, "");
    assert.equal(get("#chatbot-panel").hidden, true);
    assert.equal(get("#bank-picker").hidden, false);
    assert.equal(messages.children.length, 0);
    select(bank);
    const next = ask("새 질문");
    assert.notEqual(requests[1].body.sessionId, requests[0].body.sessionId);
    assert.equal(requests[1].body.tabState, "");
    requests[1].reply("답변");
    await next;
});

test("comparison columns keep the supplied order, escaping and exceptions", async () => {
    const {requests, messages, ask} = chat();
    const turn = ask("비교");
    requests[0].reply("조건을 비교했어요.\n| 항목 | A | B |\n| --- | --- | --- |\n| 기간 | 6개월 | <미확인> |\n단, 예외가 있어요.");
    await turn;
    const html = messages.children[3].querySelector(".bot-bubble").innerHTML;
    assert.match(html, /<th scope="col">A<\/th><th scope="col">B<\/th>/);
    assert.match(html, /<th scope="row">기간<\/th><td>6개월<\/td><td>&lt;미확인&gt;<\/td>/);
    assert.match(html, /<\/table><p>단, 예외가 있어요./);
});

function reload(sessionStorage, options = {}) {
    return chat(webcrypto, {sessionStorage, replay: true, navigation: "reload", ...options});
}

async function answeredChat() {
    const page = chat();
    const turn = page.ask("<img src=x onerror=alert(1)> 가입 조건");
    page.requests[0].reply("가입 <조건>", "OK", [{
        institution: bank, documentId: 17, title: "<svg> · 3쪽", snippet: "<script>내용</script>",
        sourceUrl: "javascript:alert(1)", score: 0.987
    }], "opaque.signature");
    await turn;
    return page;
}

test("reload restores the UUID, signed state and escaped transcript with bank-scoped evidence", async () => {
    const page = await answeredChat();
    const {sessionStorage} = page;
    const {sessionId} = page.requests[0].body;
    assert.equal(sessionStorage.snapshot().sessionId, sessionId);
    assert.equal(sessionStorage.snapshot().turns.length, 1);
    assert.doesNotMatch(sessionStorage.getItem(chatKey), /bot-bubble|answer-text|historyId|0\.987/);
    page.leave();
    const next = reload(sessionStorage);
    assert.equal(next.requests.length, 0);
    assert.equal(next.get("#bank-title").textContent, bank);
    assert.equal(starters(next.messages).length, 0);
    assert.match(next.messages.children[2].innerHTML, /&lt;img src=x/);
    const html = next.messages.children[3].querySelector(".bot-bubble").innerHTML;
    assert.match(html, /가입 &lt;조건&gt;[\s\S]*&lt;svg&gt;[\s\S]*3쪽[\s\S]*&lt;script&gt;/);
    assert.doesNotMatch(html, /<svg|<script|javascript:|feedback|opaque/);
    assert.ok(html.includes("/api/documents/17/download?bank=" + encodeURIComponent(bank)));
    const follow = next.ask("금액은요?");
    assert.deepEqual(next.requests[0].body, {bank, question: "금액은요?", sessionId, tabState: "opaque.signature"});
    next.requests[0].reply("확인해 드릴게요");
    await follow;
    assert.equal(sessionStorage.snapshot().turns.length, 2);
    next.leave();
    assert.equal(reload(sessionStorage).messages.children.length, 6);
});

test("reload during a pending request resumes the last completed turn only", async () => {
    const page = await answeredChat();
    const pending = page.ask("미완료");
    page.leave();
    assert.ok(page.requests[1].signal.aborted);
    const next = reload(page.sessionStorage);
    const follow = next.ask("다음 질문");
    assert.equal(next.requests[0].body.tabState, "opaque.signature");
    page.requests[1].reply("지연", "RESET");
    await pending;
    assert.equal(next.send.disabled, true);
    next.requests[0].reply("새 답변", "DIRECT", [], "new.signature");
    await follow;
    assert.equal(page.sessionStorage.snapshot().tabState, "new.signature");
    assert.doesNotMatch(page.sessionStorage.getItem(chatKey), /미완료|지연/);
});

test("new chat, reset, bank change, end and bfcache remove the previous conversation immediately", async () => {
    for (const action of ["#chat-new", "RESET", "#chatbot-close", "#chat-end", "bfcache"]) {
        const page = await answeredChat();
        const {sessionStorage} = page;
        sessionStorage.setItem("unrelated", "keep");
        const id = sessionStorage.snapshot().sessionId;
        if (action === "RESET") {
            const reset = page.ask("처음부터");
            page.requests[1].reply("새 상담", "RESET");
            await reset;
        } else if (action === "bfcache") {
            page.leave(true);
        } else {
            page.get(action).events.click();
        }
        assert.equal(sessionStorage.getItem("unrelated"), "keep");
        if (action === "#chat-new" || action === "RESET") {
            const saved = sessionStorage.snapshot();
            assert.equal(saved.bank, bank);
            assert.notEqual(saved.sessionId, id);
            assert.deepEqual(saved.turns, []);
            assert.equal(saved.tabState, "");
        } else {
            assert.equal(sessionStorage.getItem(chatKey), null);
            assert.equal(page.messages.children.length, 0);
        }
        page.leave();
        assert.doesNotMatch(sessionStorage.getItem(chatKey) ?? "", /opaque|가입/);
    }
});

test("copied tabs and new or restored windows discard inherited storage", async () => {
    const page = await answeredChat();
    const {sessionStorage} = page;
    const liveCopy = storage(sessionStorage.getItem(chatKey));
    assert.equal(reload(liveCopy).messages.children.length, 0);
    assert.equal(liveCopy.getItem(chatKey), null);
    assert.equal(sessionStorage.snapshot().turns.length, 1);
    page.leave();
    for (const options of [{navigation: "navigate"}, {navigation: "back_forward"},
        {wasDiscarded: true}, {timeOrigin: Date.now() + 60000}]) {
        const copy = storage(sessionStorage.getItem(chatKey));
        assert.equal(reload(copy, options).messages.children.length, 0);
        assert.equal(copy.getItem(chatKey), null);
    }
});

test("invalid, foreign-bank or corrupted snapshots are dropped before any rendering", async () => {
    const page = await answeredChat();
    page.leave();
    const {sessionStorage} = page;
    for (const mutate of [
        data => { data.bank = "BNK부산은행"; },
        data => { data.bank = "<img>"; },
        data => { data.sessionId = "bad"; },
        data => { data.tabState = {}; },
        data => { data.turns[0].answer = "BNK 부산 은행"; },
        data => { data.turns[0].citations[0].institution = "BNK부산은행"; },
        data => { data.turns[0].citations[0].documentId = "1/../../"; },
        data => { data.turns[0].citations.push(null); },
        data => { data.turns.push(null); }
    ]) {
        const snapshot = sessionStorage.snapshot();
        mutate(snapshot);
        const copy = storage(JSON.stringify(snapshot));
        assert.equal(reload(copy).messages.children.length, 0);
        assert.equal(copy.getItem(chatKey), null);
    }
    const corrupted = storage("{incomplete");
    assert.equal(reload(corrupted).messages.children.length, 0);
    assert.equal(corrupted.getItem(chatKey), null);
});

test("denied or full storage never falls back to server history or a stale snapshot", async () => {
    for (const sessionStorage of [null, storage()]) {
        const page = chat(webcrypto, {sessionStorage});
        if (sessionStorage) sessionStorage.setItem = () => { throw new Error("quota"); };
        const first = page.ask("첫 질문");
        page.requests[0].reply("답변");
        await first;
        if (sessionStorage) assert.equal(sessionStorage.getItem(chatKey), null);
        const second = page.ask("이어서");
        assert.equal(page.requests[1].body.tabState, "signed.state");
        assert.ok(!("history" in page.requests[1].body));
        page.requests[1].reply("다음 답변");
        await second;
        page.get("#chat-end").events.click();
    }
});
