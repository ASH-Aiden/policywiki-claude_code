// PolicyWiki AI 검색 UI — publish_site.py 가 assets/ai.js 로 복사해 전 페이지에 로드
(function () {
  const css = `
  #pw-ai-fab{position:fixed;right:20px;bottom:20px;z-index:99;border:none;border-radius:24px;
    padding:10px 16px;font-size:14px;font-weight:600;cursor:pointer;color:#fff;
    background:var(--md-primary-fg-color,#4051b5);box-shadow:0 3px 10px rgba(0,0,0,.3)}
  #pw-ai-wrap{position:fixed;inset:0;z-index:100;display:none;background:rgba(0,0,0,.45)}
  #pw-ai-box{position:absolute;right:16px;bottom:16px;width:min(560px,calc(100vw - 32px));
    max-height:min(78vh,760px);display:flex;flex-direction:column;border-radius:12px;
    background:var(--md-default-bg-color,#fff);color:var(--md-default-fg-color,#222);
    box-shadow:0 8px 40px rgba(0,0,0,.45);overflow:hidden}
  #pw-ai-head{display:flex;align-items:center;gap:8px;padding:10px 14px;font-weight:700;
    background:var(--md-primary-fg-color,#4051b5);color:#fff}
  #pw-ai-head span{flex:1}
  #pw-ai-close{background:none;border:none;color:#fff;font-size:18px;cursor:pointer}
  #pw-ai-form{display:flex;gap:6px;padding:10px 12px;border-bottom:1px solid rgba(128,128,128,.25)}
  #pw-ai-q{flex:1;padding:8px 10px;border:1px solid rgba(128,128,128,.4);border-radius:8px;
    font-size:14px;background:var(--md-default-bg-color,#fff);color:inherit}
  .pw-ai-btn{border:none;border-radius:8px;padding:8px 12px;font-size:13px;font-weight:600;
    cursor:pointer;background:var(--md-primary-fg-color,#4051b5);color:#fff}
  .pw-ai-btn.alt{background:rgba(128,128,128,.25);color:inherit}
  #pw-ai-out{overflow-y:auto;padding:12px 14px;font-size:14px;line-height:1.65}
  #pw-ai-out .ans{white-space:pre-wrap;margin-bottom:12px}
  #pw-ai-out .src{margin:6px 0;padding:8px 10px;border-radius:8px;background:rgba(128,128,128,.12)}
  #pw-ai-out .src a{font-weight:600;text-decoration:none}
  #pw-ai-out .src small{opacity:.75}
  #pw-ai-out .hint{opacity:.7;font-size:13px}
  .pw-cite{color:var(--md-primary-fg-color,#4051b5);font-weight:700;text-decoration:none}`;
  const st = document.createElement("style"); st.textContent = css; document.head.appendChild(st);

  const fab = document.createElement("button");
  fab.id = "pw-ai-fab"; fab.textContent = "🤖 AI 검색";
  const wrap = document.createElement("div");
  wrap.id = "pw-ai-wrap";
  wrap.innerHTML = `
    <div id="pw-ai-box">
      <div id="pw-ai-head"><span>🤖 PolicyWiki AI 검색</span>
        <button id="pw-ai-close" title="닫기">✕</button></div>
      <form id="pw-ai-form">
        <input id="pw-ai-q" placeholder="예: 최근 반도체 보조금 동향은? / 석유화학 구조조정 보고서 찾아줘" maxlength="300">
        <button type="submit" class="pw-ai-btn">AI 답변</button>
        <button type="button" id="pw-ai-searchonly" class="pw-ai-btn alt">검색만</button>
      </form>
      <div id="pw-ai-out"><div class="hint">수집된 노트 전체(정밀·대략요약)를 의미 기반으로 찾고,
        찾은 자료만 근거로 답합니다. 답변 속 [번호]는 아래 출처로 연결됩니다.</div></div>
    </div>`;
  document.body.appendChild(fab); document.body.appendChild(wrap);

  const out = wrap.querySelector("#pw-ai-out");
  const input = wrap.querySelector("#pw-ai-q");
  const root = location.pathname.replace(/(20_Notes|30_Industries|40_Reports|10_Raw)\/.*$/, "")
                 .replace(/[^/]*$/, "");
  const esc = (s) => s.replace(/[&<>"]/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));

  function render(d) {
    let h = "";
    if (d.error) h += `<div class="hint">⚠ ${esc(d.error)}</div>`;
    if (d.answer) {
      let a = esc(d.answer).replace(/\[(\d{1,2})\]/g,
        (m, n) => `<a class="pw-cite" href="#pw-src-${n}">[${n}]</a>`);
      h += `<div class="ans">${a}</div>`;
    }
    if (d.sources && d.sources.length) {
      h += `<div style="font-weight:700;margin:4px 0">출처 ${d.sources.length}건</div>`;
      for (const s of d.sources) {
        const orig = s.url ? ` · <a href="${esc(s.url)}" target="_blank" rel="noopener">원문↗</a>` : "";
        h += `<div class="src" id="pw-src-${s.n}">
          <a href="${root}${encodeURI(s.path)}">[${s.n}] ${esc(s.title)}</a><br>
          <small>${esc(s.industry)} · ${esc(s.date)} · 유사도 ${s.score}${orig}</small><br>
          <small>${esc(s.snippet || "")}</small></div>`;
      }
    } else if (!d.error) {
      h += `<div class="hint">관련 자료를 찾지 못했습니다.</div>`;
    }
    out.innerHTML = h;
  }

  async function ask(mode) {
    const q = input.value.trim();
    if (q.length < 2) return;
    out.innerHTML = `<div class="hint">${mode === "answer" ? "자료를 찾고 답변을 작성하는 중… (수 초)" : "의미 검색 중…"}</div>`;
    try {
      const r = await fetch(root + "api/ask", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ q, mode }),
      });
      render(await r.json());
    } catch (e) {
      out.innerHTML = `<div class="hint">⚠ 요청 실패: ${esc(String(e))}</div>`;
    }
  }

  fab.onclick = () => { wrap.style.display = "block"; input.focus(); };
  wrap.querySelector("#pw-ai-close").onclick = () => (wrap.style.display = "none");
  wrap.onclick = (e) => { if (e.target === wrap) wrap.style.display = "none"; };
  wrap.querySelector("#pw-ai-form").onsubmit = (e) => { e.preventDefault(); ask("answer"); };
  wrap.querySelector("#pw-ai-searchonly").onclick = () => ask("search");
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") wrap.style.display = "none";
  });
})();
