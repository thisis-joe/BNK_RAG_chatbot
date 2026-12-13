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

function element() {
    const selectors = new Map();
    return {
        children: [], events: {}, style: {setProperty() {}}, classList: {toggle() {}},
        addEventListener(event, fn) { this.events[event] = fn; },
        querySelector(key) {
            if (!selectors.has(key)) selectors.set(key, element());
            return selectors.get(key);
        },
        querySelectorAll() { return []; },
        appendChild(child) { this.children.push(child); },
        replaceChildren() { this.children = []; },
        focus() {}, blur() {}, scrollIntoView() {}
    };
}

function chat(crypto = webcrypto) {
    const document = {...element(), body: element(), documentElement: element(), createElement: element};
    const requests = [];
    const context = vm.createContext({
        window: {crypto, matchMedia: element, addEventListener() {}},
        AbortController, document,
        // Intentionally allow aborted requests to finish out of order.
        fetch: (url, {signal, body}) => new Promise(resolve => requests.push({
            url, signal, body: JSON.parse(body),
            reply: (answer, status = "DIRECT", citations = []) =>
                resolve({ok: true, json: () => ({answer, status, citations})})
        }))
    });
    vm.runInContext(script, context);
    const get = selector => document.querySelector(selector);
    const select = bank => get("#bank-picker").events.click({target: {closest: () => ({dataset: {bank}})}});
    select(bank);
    return {get, select, requests, ask: context.ask, messages: get("#chat-messages"),
        send: get("#chat-form").querySelector(".chat-send")};
}

test("natural-language reset keeps the bank and replaces the UUID, history and transcript", async () => {
    const {requests, messages, ask, send} = chat();
    const first = ask("상품");
    requests[0].reply("답변");
    await first;
    const reset = ask("처음부터");
    assert.match(requests[0].body.sessionId, uuid);
    assert.equal(requests[1].body.sessionId, requests[0].body.sessionId);
    assert.deepEqual(requests[1].body.history.map(m => m.content), ["상품", "답변"]);
    requests[1].reply("경남은행 상담을 다시 시작합니다.", "RESET");
    await reset;
    assert.equal(send.disabled, false);
    assert.equal(messages.children.length, 2);
    assert.match(messages.children[0].innerHTML, /경남은행 상담을 다시 시작합니다/);
    const next = ask("안녕");
    assert.equal(requests[2].body.bank, bank);
    assert.notEqual(requests[2].body.sessionId, requests[1].body.sessionId);
    assert.deepEqual(requests[2].body.history, []);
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
    assert.equal(messages.children.length, 2);
    const second = ask("새 질문");
    assert.match(requests[1].body.sessionId, uuid);
    assert.notEqual(requests[0].body.sessionId, requests[1].body.sessionId);
    assert.deepEqual(requests[1].body.history, []);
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

test("foreign citations and outages stay out of the next request history", async () => {
    const {requests, messages, ask} = chat();
    const first = ask("질문");
    requests[0].reply("다른 은행 답변", "OK", [{institution: "BNK부산은행", documentId: 2, title: "상품", snippet: "다른 출처"}]);
    await first;
    assert.match(messages.children[3].querySelector(".bot-bubble").textContent, /표시하지 않았습니다/);
    const second = ask("질문");
    requests[1].reply("잠시 후 다시 시도해 주세요.", "FALLBACK");
    await second;
    const third = ask("안녕");
    assert.deepEqual(requests[2].body.history, []);
    requests[2].reply("안녕하세요.");
    await third;
    assert.doesNotMatch(messages.children[7].querySelector(".bot-bubble").innerHTML, /답변근거|DIRECT|PDF/);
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
