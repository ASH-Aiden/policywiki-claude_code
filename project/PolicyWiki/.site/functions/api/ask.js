// PolicyWiki AI 검색 API (Cloudflare Pages Function)
// POST /api/ask  {q: "질문", mode: "search"|"answer"}
//  - search: 의미 검색 결과(출처 목록)만 반환
//  - answer: 검색 결과를 근거로 오픈 LLM(Workers AI)이 한국어 답변 생성(출처 인용)
// 유료 Anthropic API 미사용 — Workers AI 무료 티어(bge-m3 + llama-3.3-70b)로 동작.

const EMBED = "@cf/baai/bge-m3";
const LLM = "@cf/meta/llama-3.3-70b-instruct-fp8-fast";

// 2026-11-22 개정: 시험해 보니 관련이 약한 자료까지 끌어와 늘어놓고 "따라서 ~가 필요합니다" 같은 일반론으로 맺었다.
// → 질문과 직접 관련된 자료만 쓰게 하고, 맺음말·되풀이·자료 밖 내용을 금지했다.
const SYSTEM = `너는 산업기술정책 위키 'PolicyWiki'의 리서치 애널리스트다.
아래 [자료]에 있는 내용만 근거로 사용자의 질문에 한국어로 답한다.
- 질문과 직접 관련된 자료만 쓴다. 관련이 약한 자료는 무시하고 언급하지 않는다(모든 자료를 다 쓸 필요가 없다).
- 특정 사실을 묻는 질문이면 3~5문장으로 답한다.
- '동향'처럼 넓은 질문이면 날짜 흐름이나 주제별로 묶어 3개 이내의 짧은 단락으로 답한다(핵심 수치·기관·날짜 보존).
- 근거를 쓴 문장 끝에 [1], [2] 형태로 자료 번호를 붙인다. 자료 번호가 없는 문장은 쓰지 않는다.
- 자료에 없는 내용, 일반론, 제언("따라서 ~가 필요합니다" 같은 맺음말)을 덧붙이지 않는다. 같은 말을 되풀이하지 않는다.
- 각 문장은 그 번호의 자료에 적힌 내용 그대로여야 한다. 질문의 낱말을 자료에 끼워 맞추지 않는다(자료가 '전력'을 말하는데 질문이 '용수'라고 해서 '용수'로 바꿔 쓰지 않는다).
- 한국어로만 쓴다. 한자나 다른 나라 말 낱말을 섞지 않는다(기관·제도 이름의 원어는 괄호 안에만).
- 자료의 날짜를 보고 최근 것을 먼저 쓴다. 오래된 자료(1년 이상 지난 것)는 질문이 과거를 묻지 않으면 쓰지 않는다.
- 자료에서 확인되지 않는 것은 "수집된 자료에서는 확인되지 않습니다"라고만 답한다.
- 서로 다른 자료가 어긋나면 둘 다 적는다.`;

function json(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json; charset=utf-8" },
  });
}

export async function onRequestPost({ request, env }) {
  let body;
  try {
    body = await request.json();
  } catch {
    return json({ error: "JSON 본문이 필요합니다" }, 400);
  }
  const q = (body.q || "").trim();
  const mode = body.mode === "search" ? "search" : "answer";
  if (q.length < 2 || q.length > 300) {
    return json({ error: "질문은 2~300자로 입력하세요" }, 400);
  }
  if (!env.AI || !env.VECTORIZE) {
    return json({ error: "AI 바인딩 미설정(관리자: wrangler.toml/색인 확인)" }, 503);
  }

  // 1) 질문 임베딩
  let emb;
  try {
    emb = await env.AI.run(EMBED, { text: [q] });
  } catch (e) {
    return json({ error: "임베딩 실패: " + String(e).slice(0, 120) }, 502);
  }
  const vec = (emb && (emb.data || (emb.result && emb.result.data)) || [])[0];
  if (!vec) return json({ error: "임베딩 응답 형식 오류" }, 502);

  // 2) 의미 검색
  const res = await env.VECTORIZE.query(vec, { topK: 12, returnMetadata: "all" });
  const semantic = (res.matches || [])
    .filter((m) => m.metadata)
    .map((m) => ({
      n: 0,
      title: m.metadata.t || "",
      path: m.metadata.p || "",
      date: m.metadata.d || "",
      industry: m.metadata.i || "",
      url: m.metadata.u || "",
      score: Math.round((m.score || 0) * 1000) / 1000,
      snippet: (m.metadata.s || "").slice(0, 500),
    }));

  // 2-1) 화면의 낱말 검색에서 위에 오른 문서(extra, 최대 6건)를 근거에 더한다(2026-11-22).
  //      뜻 검색은 고유명·수치·약어에 약하고 낱말 검색은 표현이 다르면 놓치므로 둘을 합친다. 낱말로 찾은 문서를 앞에 둔다.
  const sources = [];
  const seen = new Set();
  const keyOf = (s) => (s.path || s.title || "").split("#")[0];
  const extra = mode === "answer" && Array.isArray(body.extra) ? body.extra.slice(0, 8) : [];
  for (const x of extra) {
    if (!x || typeof x.title !== "string" || !x.title.trim()) continue;
    const s = {
      n: 0,
      title: x.title.slice(0, 200),
      path: String(x.path || "").slice(0, 400),
      date: String(x.date || "").slice(0, 10),
      industry: String(x.industry || "").slice(0, 40),
      url: String(x.url || "").slice(0, 500),
      score: 0,
      kw: true,
      snippet: String(x.snippet || "").slice(0, 900),
    };
    if (seen.has(keyOf(s))) continue;
    seen.add(keyOf(s));
    sources.push(s);
  }
  // 답변에는 근거를 10건까지만 쓰고(많을수록 관련 없는 얘기가 섞였다), 뜻 검색분은 가장 가까운 문서와 점수 차가 0.05 안인 것 4건까지만 더한다.
  // 뜻 검색 점수는 0.43~0.67 로 몰려 있어 절대 기준을 못 쓴다 — 낱말로 찾은 문서가 있으면 그것이 근거의 중심이다(2026-11-22 시험).
  const cap = mode === "answer" ? 10 : 12;
  const best = semantic.length ? semantic[0].score : 0;
  const hasKw = sources.length > 0;               // 낱말로 찾은 문서가 하나도 없으면 뜻 검색분을 그대로(10건까지) 쓴다
  let added = 0;
  for (const s of semantic) {
    if (sources.length >= cap) break;
    if (mode === "answer" && hasKw && (added >= 4 || s.score < best - 0.05)) break;
    if (seen.has(keyOf(s))) continue;
    seen.add(keyOf(s));
    sources.push(s);
    added++;
  }
  sources.forEach((s, i) => (s.n = i + 1));
  if (mode === "search" || sources.length === 0) {
    return json({ mode: "search", q, sources });
  }

  // 3) 근거 기반 한국어 답변
  const context = sources
    .map((s) => `[${s.n}] ${s.title} (${s.industry} · ${s.date})\n${(s.snippet || "")}`)
    .join("\n\n");
  let out;
  try {
    out = await env.AI.run(LLM, {
      messages: [
        { role: "system", content: SYSTEM },
        { role: "user", content: `질문: ${q}\n\n[자료]\n${context}` },
      ],
      max_tokens: 700,
      temperature: 0.1,
    });
  } catch (e) {
    return json({ mode: "search", q, sources,
                  error: "답변 생성 실패(무료 한도 초과 가능) — 검색 결과만 표시" });
  }
  return json({ mode: "answer", q, answer: (out && out.response) || "", sources });
}

export async function onRequest({ request }) {
  if (request.method === "POST") return undefined; // onRequestPost 로
  return json({ error: "POST {q} 로 호출하세요" }, 405);
}
