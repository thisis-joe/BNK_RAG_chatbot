"""Re-render frozen synthetic turns with each revision's actual HTML/CSS/answer renderers."""
import argparse
import json
from pathlib import Path
import subprocess

STATIC = "src/main/resources/static/"
PUBLIC = Path("docs/results/08")


def render(revision):
    def source(name):
        return subprocess.check_output(["git", "show", revision + ":" + STATIC + name], text=True)
    page = source("index.html")
    css = source("style.css")
    js = source("app.js")
    # The page is inert except for evidence panels. No network or history writes.
    script = """
    const records = JSON.parse(document.getElementById("records").textContent);
    picker.hidden = true;
    selectedBank = records.at(-1).bank;
    bankTitle.textContent = selectedBank;
    panel.hidden = false;
    setChatOpen(true);
    chatDate.textContent = "2026년 12월 13일 · 기록 재생";
    for (const r of records) {
        appendUser(r.question);
        const body = typeof renderEvidence === 'function'
          ? renderAnswer(r.answer, r.citations) + renderEvidence(r.citations, r.bank)
          : renderAnswer(r.answer) + renderCitations(r.citations) + renderEvidenceAction(r.historyId, r.citations);
        appendBot(body + renderFeedbackActions(r.historyId));
    }
    for (const element of document.querySelectorAll("button,input")) element.disabled = true;
    for (const link of document.querySelectorAll("a")) link.removeAttribute("href");
    messages.scrollTop = 0;
    """
    page = page.replace('<link rel="stylesheet" href="/style.css">', "<style>" + css + "</style>")
    return page.replace('<script src="/app.js"></script>',
                        '<script id="records" type="application/json">RECORDS</script><script>' + js + script + '</script>')


def lines(path):
    return [json.loads(row) for row in path.read_text().splitlines()]


def build(groups, output, revision):
    styles = """body{margin:0;font:15px system-ui;background:#eff2f6;color:#18233a}
nav{display:flex;flex-wrap:wrap;align-items:center;gap:10px;padding:10px 16px}
button,select{font:inherit;padding:6px;background:white;border:1px solid #aab2bd;border-radius:6px}
iframe{display:block;margin:auto;background:white;height:calc(100dvh - 86px);border:0;width:100%}
iframe.narrow{max-width:375px} small{color:#454f62}"""
    templates = {"current": render(revision)}
    if any(kind == "before" for kind, *_ in groups):
        templates["before"] = render("7e92653")
    data = json.dumps([templates, groups], ensure_ascii=False).replace("<", r"\u003c")
    page = """<!doctype html><html lang=ko><meta charset=utf-8>
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; frame-src 'self' about:; img-src data:">
<title>상담 화면 검수</title><style>STYLES</style>
<nav><strong>상담 화면 검수</strong><select aria-label="상담 선택"></select>
<button id="size">375px 보기</button><button id="next">다음 상담</button>
<small>실측 응답 재생 · 입력과 다운로드는 비활성화됩니다.</small></nav>
<iframe sandbox="allow-scripts" title="상담 화면"></iframe>
<script>
const [templates, cases] = DATA;
const select = document.querySelector("select"), frame = document.querySelector("iframe");
cases.forEach(([,name],i)=>select.add(new Option(name,i)));
function show(){
  const [kind,name,rows] = cases[select.selectedIndex];
  frame.srcdoc = templates[kind].replace("RECORDS",()=>JSON.stringify(rows).replaceAll("<","\\\\u003c"));
}
select.onchange=show;
document.querySelector("#next").onclick=()=>{select.selectedIndex=(select.selectedIndex+1)%cases.length;show()};
document.querySelector("#size").onclick=e=>{e.target.textContent=frame.classList.toggle("narrow")?"전체 너비 보기":"375px 보기"};
show();
</script></html>"""
    output.write_text(page.replace("STYLES", styles).replace("DATA", data))


def screen_groups(cases, actual):
    """Retain pre-reset turns but never show old messages under a new bank."""
    groups = []
    for case in cases:
        if not case["screen"]:
            continue
        frames = []
        for i, turn in enumerate(case["turns"], 1):
            record = actual[case["id"], i].get("response") or {}
            if not frames or turn["action"] in ("switch", "new") or record.get("status") == "RESET":
                frames.append([])
            frames[-1].append(dict(question=turn["question"], bank=turn["bank"], historyId=i,
                                   answer=record.get("answer", ""), citations=record.get("citations") or []))
        for part, frame in enumerate(frames, 1):
            label = case["id"] if len(frames) == 1 else f"{case['id']} ({part}/{len(frames)})"
            groups.append(("current", label, frame))
    return groups


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--revision", required=True)
    parser.add_argument("--holdout", type=Path)
    parser.add_argument("--current", type=Path, default=PUBLIC / "dev-v2-4b.jsonl")
    args = parser.parse_args()
    if args.holdout:
        from holdout.corpus import load
        cases, _, _ = load()
        actual = {(r["id"], r["turn"]): r for r in lines(args.holdout / "results.jsonl")}
        groups = screen_groups(cases, actual)
        build(groups, args.holdout / "screens.html", args.revision)
    else:
        original = lines(PUBLIC / "baseline.jsonl")
        latest = lines(args.current)
        groups = [("before", "수정 전 · 처음 세 질문", original[:3]), ("current", "수정 후 · 처음 세 질문", latest[:3])]
        for key in dict.fromkeys(r["case"] for r in latest):
            rows = [r for r in latest if r["case"] == key]
            groups.append(("current", key + " · " + rows[0]["expected"], rows))
        build(groups, PUBLIC / "screens.html", args.revision)


if __name__ == "__main__":
    main()
