// PolicyWiki 검색 쪽(search.html) — publish_site.py 가 assets/pw_search.js 로 복사한다. (2026-11-22)
//
// 왜 따로 만들었나: 머티리얼 내장 검색은 색인이 23MB(원문 사본·옛 브리핑까지 8,050항목)이고 영어 설정이라
//  한국어에서 띄어쓰기·부분어를 못 찾고, 같은 문서가 여러 번 나왔다.
// 여기서는 ①문서 요약만 담은 가벼운 색인(assets/search_meta.json, 본문은 search_body.json 을 뒤에서 받음)을 쓰고
//  ②띄어쓰기·기호를 지운 글로 부분 일치를 보며('수출 통제'='수출통제', '센터'→'데이터센터')
//  ③이슈 목록의 정규식을 동의어 사전으로 써서('데이터센터' → data center·データセンター 문서까지)
//  ④제목 > 키워드·이슈·기관 > 한줄요약 > 본문 순으로 무게를 주고 최근 문서를 조금 올린다.
//  'AI에게 묻기'는 /api/ask(Workers AI 무료 티어)에 묻는다 — 뜻으로 찾은 문서에 위 검색의 상위 문서를 더해 근거로 준다.
(function () {
  var root = document.getElementById('pwq-root');
  if (!root) return;
  var base = (window.PW && window.PW.base) || new URL('.', location.href).href;
  var $ = function (id) { return document.getElementById(id); };
  var input = $('pwq'), list = $('pwq-list'), sum = $('pwq-sum'), more = $('pwq-more'), issueBox = $('pwq-issue'), aiOut = $('pwq-aiout');
  var fPeriod = $('pwq-period'), fSort = $('pwq-sort'), fInd = $('pwq-ind'), fOrg = $('pwq-org');
  var META = null, bodyReady = false, last = [], pendingAI = false;
  var st = { q: '', period: 'all', ind: '', org: '', sort: 'rel', shown: 30 };
  var MAP = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' };
  var esc = function (s) { return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) { return MAP[c]; }); };
  var SQ = /[\s·‧ㆍ・,.:;'"‘’“”「」『』()\[\]{}<>\/\\|~\-–—_!?*]+/g;
  var norm = function (s) { return String(s || '').toLowerCase().normalize('NFKC').replace(SQ, ''); };
  var today = new Date();

  function days(d) { if (!d) return 9999; var t = new Date(d + 'T00:00:00'); return isNaN(t) ? 9999 : Math.round((today - t) / 864e5); }
  function ymd(d) { return d && d.length >= 10 ? ('’' + d.slice(2, 4) + '.' + (+d.slice(5, 7)) + '.' + (+d.slice(8, 10)) + '.') : (d || ''); }

  // ---------- 자료 ----------
  function prep() {
    META.issues.forEach(function (it) { try { it._rx = new RegExp(it.rx, 'i'); } catch (e) { it._rx = null; } it._n = norm(it.n); });
    META.docs.forEach(function (d) {
      var names = (d.i || []).map(function (k) { return META.issues[k].n; }).join(' ');
      d._t = norm(d.t + ' ' + (d.o || ''));
      d._k = norm((d.k || '') + ' ' + names + ' ' + (d.n || ''));
      d._g = norm((d.g || '') + ' ' + (d.c || ''));
      d._s = norm(d.s || '');
      d._b = '';
      d._age = days(d.d || d.a);
    });
  }
  function load() {
    fetch(base + 'assets/search_meta.json').then(function (r) { return r.json(); }).then(function (m) {
      META = m; prep(); run();
      return fetch(base + 'assets/search_body.json').then(function (r) { return r.json(); });
    }).then(function (b) {
      if (!b) return;
      META.docs.forEach(function (d, i) { d.b = b[i] || ''; d._b = norm(d.b); });
      bodyReady = true;
      if (st.q) run();
    }).catch(function (e) { if (!META) sum.innerHTML = '검색 자료를 불러오지 못했습니다(' + esc(String(e)) + ').'; })
      .then(function () {            // 윗줄의 'AI 검색'으로 넘어온 경우: 색인을 다 받은 뒤에 묻는다(낱말로 찾은 문서를 근거로 주기 위해)
        if (pendingAI && META) { pendingAI = false; ask('answer'); }
      });
  }

  // ---------- 찾기 ----------
  function parse(q) {
    // 1) "따옴표" 안은 그대로 한 낱말  2) 이슈 정규식에 걸리는 구간은 띄어쓰기가 있어도 한 낱말로 묶는다
    //    ('수출 통제'·'data center' → 이슈 '첨단 반도체 수출통제'·'AI 데이터센터·전력' 의 문서까지)  3) 나머지는 띄어쓰기로 나눈다
    var terms = [], m, re = /"([^"]+)"/g;
    while ((m = re.exec(q))) terms.push({ raw: m[1], n: norm(m[1]), iss: [] });
    var rest = q.replace(re, function (s) { return new Array(s.length + 1).join(' '); });
    var spans = [];
    META.issues.forEach(function (it, i) {
      if (!it._rx) return;
      var x = it._rx.exec(rest);
      if (!x || x[0].replace(/\s/g, '').length < 2) return;
      var a = x.index, z = x.index + x[0].length;
      while (a > 0 && !/\s/.test(rest[a - 1])) a--;
      while (z < rest.length && !/\s/.test(rest[z])) z++;
      spans.push({ a: a, z: z, iss: [i] });
    });
    // 겹치는 구간은 긴 쪽만 남긴다('반도체 보조금' 은 반도체 보조금 이슈로만 — 그 안의 '보조금' 이 가리키는 넓은 이슈는 버린다). 같은 구간이면 이슈를 합친다
    spans.sort(function (p, r) { return (r.z - r.a) - (p.z - p.a); });
    var merged = [];
    spans.forEach(function (s) {
      for (var k = 0; k < merged.length; k++) {
        var l = merged[k];
        if (s.a === l.a && s.z === l.z) { l.iss = l.iss.concat(s.iss); return; }
        if (s.a < l.z && l.a < s.z) return;
      }
      merged.push(s);
    });
    merged.sort(function (p, r) { return p.a - r.a; });
    var pos = 0, plain = '';
    merged.forEach(function (s) {
      plain += rest.slice(pos, s.a) + ' ';
      terms.push({ raw: rest.slice(s.a, s.z), n: norm(rest.slice(s.a, s.z)), iss: s.iss });
      pos = s.z;
    });
    plain += rest.slice(pos);
    plain.split(/\s+/).forEach(function (w) {
      var n = norm(w);
      if (!n) return;
      var iss = [];
      if (n.length >= 3) META.issues.forEach(function (it, i) { if (it._n.indexOf(n) >= 0) iss.push(i); });   // 이슈 이름의 일부(세 글자 이상일 때만 — 두 글자는 너무 넓게 걸린다)
      terms.push({ raw: w, n: n, iss: iss });
    });
    var seen = {};
    return terms.filter(function (t) { if (!t.n || seen[t.n]) return false; seen[t.n] = 1; return true; });
  }
  function search() {
    var terms = parse(st.q);
    if (!terms.length) return { terms: terms, hits: [], issues: [] };
    var joined = terms.length > 1 ? terms.map(function (t) { return t.n; }).join('') : '';
    var hits = [];
    META.docs.forEach(function (d) {
      var score = 0, bodyOnly = false;
      for (var k = 0; k < terms.length; k++) {
        var t = terms[k], n = t.n, s = 0;
        if (d._t.indexOf(n) >= 0) s = 10 + (d._t.indexOf(n) === 0 ? 3 : 0);
        else if (d._k.indexOf(n) >= 0) s = 6;
        else if (d._g.indexOf(n) >= 0) s = 6;
        else if (d._s.indexOf(n) >= 0) s = 4;
        else if (t.iss.length && d.i && d.i.some(function (x) { return t.iss.indexOf(x) >= 0; })) s = 5;
        else if (d._b && d._b.indexOf(n) >= 0) { s = 1.5; bodyOnly = true; }
        if (!s) return;                                  // 모든 낱말이 들어 있어야 한다
        score += s;
      }
      if (joined) score += d._t.indexOf(joined) >= 0 ? 6 : (d._k.indexOf(joined) >= 0 || d._s.indexOf(joined) >= 0) ? 3 : 0;   // 낱말들이 붙어서 그대로 나오면 더 위로
      score += d._age <= 30 ? 2 : d._age <= 90 ? 1 : 0;   // 최근 문서를 조금 올린다
      if (d.y === 'b') score += 1;                        // 우리가 쓴 브리프
      hits.push({ d: d, score: score, bodyOnly: bodyOnly });
    });
    var iss = {};
    terms.forEach(function (t) { t.iss.forEach(function (i) { iss[i] = 1; }); });
    return { terms: terms, hits: hits, issues: Object.keys(iss).map(Number) };
  }
  function passPeriod(d) {
    if (st.period === 'all') return true;
    if (st.period === 'y') return (d.d || '').slice(0, 4) === String(today.getFullYear());
    return d._age <= +st.period;
  }

  // ---------- 그리기 ----------
  function hl(text, terms) {
    var out = esc(text);
    terms.forEach(function (t) {
      var chars = Array.from(t.n).map(function (c) { return esc(c).replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); });
      if (!chars.length || chars.length > 40) return;
      try { out = out.replace(new RegExp('(' + chars.join('[\\s·\\-]*') + ')(?![^<]*>)', 'gi'), '<mark>$1</mark>'); } catch (e) {}
    });
    return out;
  }
  function snippet(d, terms) {
    if (!d.b) return '';
    for (var k = 0; k < terms.length; k++) {
      var chars = Array.from(terms[k].n).map(function (c) { return c.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); });
      var m; try { m = new RegExp(chars.join('[\\s·\\-]*'), 'i').exec(d.b); } catch (e) { m = null; }
      if (m) { var a = Math.max(0, m.index - 50), z = Math.min(d.b.length, m.index + m[0].length + 90); return (a ? '… ' : '') + d.b.slice(a, z) + (z < d.b.length ? ' …' : ''); }
    }
    return '';
  }
  function row(h, terms) {
    var d = h.d, meta = [d.c, ymd(d.d), d.v].filter(Boolean).join(' · ');
    var mark = d.y === 'b' ? '<span class="mark">브리프</span>' : (d.w ? '<span class="mark">' + esc(d.w) + ' 브리프 수록</span>' : '');
    var one = d.s ? '<p class="s full">' + hl(d.s, terms) + '</p>' : '';
    if (h.bodyOnly) { var sn = snippet(d, terms); if (sn) one += '<p class="s full sn">' + hl(sn, terms) + '</p>'; }
    var acts = ['<a href="' + base + encodeURI(d.p) + '">' + (d.y === 'b' ? '전문' : '요약') + '</a>'];
    if (d.u) acts.push('<a class="ex" href="' + esc(d.u) + '" target="_blank" rel="noopener">원문</a>');
    return '<div class="row"><div class="src">' + esc(d.g || '') + '<span>' + esc(meta) + '</span></div><div><div class="t"><a href="' + base + encodeURI(d.p) + '">' +
           hl(d.t, terms) + '</a>' + mark + '</div>' + one + '</div><div class="act">' + acts.join(' · ') + '</div></div>';
  }
  function counts(hits, key) {
    var c = {};
    hits.forEach(function (h) { var v = h.d[key]; if (v) c[v] = (c[v] || 0) + 1; });
    return Object.keys(c).map(function (k) { return [k, c[k]]; }).sort(function (a, b) { return b[1] - a[1]; });
  }
  function facet(box, items, cur, name) {
    box.innerHTML = items.map(function (x) {
      return '<div><a href="#" data-f="' + name + '" data-v="' + esc(x[0]) + '"' + (cur === x[0] ? ' class="on"' : '') + '>' + esc(x[0]) + '</a><i></i><b>' + x[1] + '</b></div>';
    }).join('') || '<div class="fn">해당 없음</div>';
  }
  function run() {
    if (!META) return;
    st.q = input.value.trim();
    sync();
    if (!st.q) { empty(); return; }
    var r = search(), terms = r.terms;
    var inPeriod = r.hits.filter(function (h) { return passPeriod(h.d); });
    facet(fInd, counts(inPeriod.filter(function (h) { return !st.org || h.d.g === st.org; }), 'n'), st.ind, 'ind');
    facet(fOrg, counts(inPeriod.filter(function (h) { return !st.ind || h.d.n === st.ind; }), 'g').slice(0, 10), st.org, 'org');
    var hits = inPeriod.filter(function (h) { return (!st.ind || h.d.n === st.ind) && (!st.org || h.d.g === st.org); });
    hits.sort(st.sort === 'new' ? function (a, b) { return (b.d.d || '').localeCompare(a.d.d || '') || b.score - a.score; }
                                : function (a, b) { return b.score - a.score || (b.d.d || '').localeCompare(a.d.d || ''); });
    // 질문 문장처럼 '모든 낱말 포함'으로는 하나도 안 나올 때: 물음말·조사를 떼고 낱말의 60% 이상이 걸린 문서를 대신 보여 준다
    var loose = false;
    if (!hits.length && !r.hits.length) {
      hits = candidates(st.q).map(function (c) { return { d: c.d, score: c.score, bodyOnly: false }; }).filter(function (h) { return passPeriod(h.d); });
      loose = hits.length > 0;
    }
    last = hits;
    issueBox.innerHTML = r.issues.length ? '<span class="lab">이슈</span>' + r.issues.map(function (i) {
      var it = META.issues[i]; return '<a href="' + base + 'wiki/' + encodeURI(it.s) + '.html">' + esc(it.n) + ' <b>' + it.c + '</b></a>';
    }).join('') : '';
    var note = bodyReady ? '' : ' · 본문까지 찾는 중';
    sum.innerHTML = loose ? ('낱말을 모두 담은 문서는 없어, 주요 낱말이 들어간 문서 <b>' + hits.length + '건</b>을 최근 것부터 보여 드립니다. 물음으로 넣었다면 ‘AI에게 묻기’를 눌러 보세요.')
                  : hits.length ? ('<b>' + hits.length.toLocaleString() + '건</b>' + (r.hits.length !== hits.length ? ' (거르기 전 ' + r.hits.length.toLocaleString() + '건)' : '') + note)
                                : ('찾은 문서가 없습니다' + note + '. 낱말을 줄이거나 <a href="#" id="pwq-sem">뜻이 가까운 문서 찾기(AI)</a>를 써 보세요.');
    list.innerHTML = hits.slice(0, st.shown).map(function (h) { return row(h, terms); }).join('');
    more.innerHTML = hits.length > st.shown ? '<a href="#" id="pwq-morebtn">나머지 ' + (hits.length - st.shown).toLocaleString() + '건 가운데 30건 더 보기</a>' : '';
    if (hits.length && hits.length < 6) more.innerHTML += '<a href="#" id="pwq-sem">낱말이 달라도 뜻이 가까운 문서 찾기(AI)</a>';
  }
  function empty() {
    issueBox.innerHTML = ''; more.innerHTML = ''; last = [];
    fInd.innerHTML = '<div class="fn">찾을 말을 넣으면 산업별 건수가 나옵니다</div>'; fOrg.innerHTML = '';
    var recent = META.docs.filter(function (d) { return d.y !== 'b'; }).sort(function (a, b) { return (b.a || '').localeCompare(a.a || '') || (b.d || '').localeCompare(a.d || ''); }).slice(0, 12);
    sum.innerHTML = '문서 ' + META.docs.length.toLocaleString() + '건에서 찾습니다. 아래는 최근에 들어온 문서입니다.';
    list.innerHTML = recent.map(function (d) { return row({ d: d }, []); }).join('');
  }
  function sync() {
    var p = new URLSearchParams();
    if (st.q) p.set('q', st.q);
    if (st.period !== 'all') p.set('period', st.period);
    if (st.ind) p.set('ind', st.ind);
    if (st.org) p.set('org', st.org);
    if (st.sort !== 'rel') p.set('sort', st.sort);
    var s = p.toString();
    try { history.replaceState(null, '', location.pathname + (s ? '?' + s : '')); } catch (e) {}
    [fPeriod, fSort].forEach(function (box) {
      Array.prototype.forEach.call(box.querySelectorAll('a'), function (a) { a.className = (st[a.getAttribute('data-f')] === a.getAttribute('data-v')) ? 'on' : ''; });
    });
  }

  // ---------- AI ----------
  // 질문 문장('최근 반도체 수출통제 동향은?')은 '모든 낱말 포함'으로 찾으면 아무것도 안 나온다.
  // 물음말·군말을 빼고 조사를 뗀 낱말로, 낱말의 60% 이상이 제목·키워드·기관·한줄요약에 걸린 문서를 최근 것부터 고른다.
  var STOP = {};
  ('최근 요즘 요새 동향 현황 전망 정리 요약 설명 알려줘 알려 말해줘 말해 무엇 뭐 어떤 어떻게 왜 대한 대해 대해서 관련 관련된 관한 관하여 있는 있나 있어 ' +
   '인가 인지 찾아줘 찾아 보고서 문서 자료 내용 주요 그리고 및 또는 좀 것 수 등 무엇인가 어디 언제 누가 얼마나').split(' ').forEach(function (w) { STOP[w] = 1; });
  var JOSA = /^(.{2,}?)(은|는|이|가|을|를|의|에|에서|으로|로|과|와|도|만|이란|란|에는|에서는|에서의|인가요|인가|입니까|일까|하나요|한가요)$/;
  function candidates(q) {
    var groups = [], seen = {};
    q.replace(/["“”‘’'?!.,;:()\[\]]/g, ' ').split(/\s+/).forEach(function (w) {
      if (!w) return;
      var m = JOSA.exec(w);
      if (STOP[w] || (m && STOP[m[1]])) return;
      var forms = [norm(w)];
      if (m && norm(m[1]) !== forms[0]) forms.push(norm(m[1]));
      forms = forms.filter(function (n) { return n.length >= 2; });
      if (!forms.length || seen[forms[0]]) return;
      seen[forms[0]] = 1;
      groups.push(forms);
    });
    if (!groups.length || !META) return [];
    var need = Math.max(1, Math.ceil(groups.length * 0.6)), res = [];
    META.docs.forEach(function (d) {
      var hit = 0, score = 0;
      groups.forEach(function (forms) {
        var s = 0;
        forms.forEach(function (n) {
          var v = d._t.indexOf(n) >= 0 ? 10 : (d._k.indexOf(n) >= 0 || d._g.indexOf(n) >= 0) ? 6 : d._s.indexOf(n) >= 0 ? 4 : (d._b && d._b.indexOf(n) >= 0) ? 1 : 0;
          if (v > s) s = v;
        });
        if (s >= 4) hit++;
        score += s;
      });
      if (hit >= need) res.push({ d: d, score: score + (d._age <= 30 ? 3 : d._age <= 90 ? 2 : d._age <= 365 ? 1 : 0) });
    });
    res.sort(function (a, b) { return b.score - a.score || (b.d.d || '').localeCompare(a.d.d || ''); });
    return res.slice(0, 8);
  }
  function cite(text) {
    return esc(text).replace(/\[(\d{1,2})\]/g, function (m, n) { return '<a href="#pwq-src-' + n + '">[' + n + ']</a>'; });
  }
  function renderAI(d, mode) {
    var h = '<div class="lab">' + (mode === 'answer' ? 'AI 답변' : '뜻이 가까운 문서(AI)') + '</div>';
    if (d.error) h += '<p class="wait">' + esc(d.error) + '</p>';
    if (d.answer) {
      h += '<div class="ans">' + d.answer.split(/\n{2,}/).map(function (p) { return '<p>' + cite(p).replace(/\n/g, '<br>') + '</p>'; }).join('') + '</div>' +
           '<p class="fn">수집한 문서의 요약을 근거로 AI가 쓴 답입니다. 번호를 눌러 근거 문서를 확인하세요.</p>';
    }
    if (d.sources && d.sources.length) {
      h += '<ol class="srcs">' + d.sources.map(function (s) {
        var o = s.url ? ' · <a class="ex" href="' + esc(s.url) + '" target="_blank" rel="noopener">원문</a>' : '';
        return '<li id="pwq-src-' + s.n + '"><span>' + s.n + '</span><div><a href="' + base + encodeURI(s.path || '') + '">' + esc(s.title) + '</a>' +
               '<em>' + esc([s.industry, s.date].filter(Boolean).join(' · ')) + o + '</em>' + (mode === 'search' && s.snippet ? '<p>' + esc(s.snippet.slice(0, 180)) + '…</p>' : '') + '</div></li>';
      }).join('') + '</ol>';
    } else if (!d.error) h += '<p class="wait">가까운 문서를 찾지 못했습니다.</p>';
    aiOut.innerHTML = h;
  }
  function ask(mode) {
    var q = input.value.trim();
    if (q.length < 2) { input.focus(); return; }
    aiOut.hidden = false;
    aiOut.innerHTML = '<div class="lab">' + (mode === 'answer' ? 'AI 답변' : '뜻이 가까운 문서(AI)') + '</div><p class="wait">' +
                      (mode === 'answer' ? '문서를 찾고 답을 쓰는 중입니다(몇 초).' : '뜻이 가까운 문서를 찾는 중입니다.') + '</p>';
    // AI 의 근거: ①화면의 낱말 검색 상위 문서(본문에서만 걸린 것은 빼고) ②질문 문장에서 뽑은 낱말로 느슨하게 찾은 문서(candidates).
    //  뜻 검색(Vectorize)만으로는 오래된 문서·관련 없는 문서가 섞여 나왔다(2026-11-22 시험: '최근 반도체 수출통제 동향'에 2023년 분기 보고서 8건).
    var picked = last.filter(function (h) { return !h.bodyOnly; }).slice(0, 5).concat(candidates(q)), seenP = {};
    var extra = picked.filter(function (h) { if (seenP[h.d.p]) return false; seenP[h.d.p] = 1; return true; }).slice(0, 8).map(function (h) {
      var d = h.d; return { title: d.t, date: d.d || '', industry: d.n || '', path: d.p, url: d.u || '', snippet: ((d.s || '') + ' ' + (d.b || '')).slice(0, 900) };
    });
    fetch(base + 'api/ask', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ q: q, mode: mode, extra: extra }) })
      .then(function (r) { return r.json(); }).then(function (d) { renderAI(d, mode); })
      .catch(function (e) { aiOut.innerHTML = '<div class="lab">AI</div><p class="wait">요청에 실패했습니다(' + esc(String(e)) + '). 미리보기 서버에서는 AI 기능이 동작하지 않습니다.</p>'; });
  }

  // ---------- 이어 붙이기 ----------
  var timer = null;
  input.addEventListener('input', function () { clearTimeout(timer); timer = setTimeout(function () { st.shown = 30; run(); }, 140); });
  $('pwq-form').addEventListener('submit', function (e) { e.preventDefault(); st.shown = 30; run(); });
  $('pwq-ai').addEventListener('click', function () { run(); ask('answer'); });
  root.addEventListener('click', function (e) {
    var a = e.target.closest ? e.target.closest('a') : null;
    if (!a) return;
    if (a.id === 'pwq-morebtn') { e.preventDefault(); st.shown += 30; run(); return; }
    if (a.id === 'pwq-sem') { e.preventDefault(); ask('search'); return; }
    var f = a.getAttribute('data-f');
    if (f) { e.preventDefault(); var v = a.getAttribute('data-v'); st[f] = (f === 'ind' || f === 'org') && st[f] === v ? '' : v; st.shown = 30; run(); }
  });
  var qp = new URLSearchParams(location.search);
  if (qp.get('q')) input.value = qp.get('q');
  ['period', 'ind', 'org', 'sort'].forEach(function (k) { if (qp.get(k)) st[k] = qp.get(k); });
  var wantAI = qp.get('ai') === '1';
  if (wantAI && input.value.trim().length >= 2) {
    pendingAI = true;
    aiOut.hidden = false;
    aiOut.innerHTML = '<div class="lab">AI 답변</div><p class="wait">문서를 찾는 중입니다.</p>';
  }
  load();
  if (wantAI || !input.value) input.focus();
})();
