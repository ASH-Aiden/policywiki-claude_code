// PolicyWiki 사이트 공통 스크립트 (새 구성, 2026-11-22) — publish_site.py 가 assets/pw.js 로 복사한다.
//  1) 제호('PolicyWiki 산업정책')를 누르면 처음 쪽으로 간다.
//  2) 윗줄 오른쪽에 검색칸과 'AI 검색'을 둔다(머티리얼 내장 검색은 껐다 — 검색은 search.html 한 곳에서 한다).
//  3) '/' 를 누르면 검색칸으로 간다.
(function () {
  var logo = document.querySelector('a.md-header__button.md-logo') || document.querySelector('a.md-logo');
  var home = logo ? logo.href : new URL('index.html', location.href).href;
  var base = home.replace(/[^\/]*$/, '');                 // 사이트 뿌리 주소(끝에 /)
  window.PW = { base: base, home: home };

  var title = document.querySelector('.md-header__title');
  if (title) {
    title.style.cursor = 'pointer';
    title.setAttribute('role', 'link');
    title.setAttribute('tabindex', '0');
    title.setAttribute('title', '처음 쪽으로');
    var go = function () { location.href = home; };
    title.addEventListener('click', go);
    title.addEventListener('keydown', function (e) { if (e.key === 'Enter') go(); });
  }

  var inner = document.querySelector('.md-header__inner');
  var onSearchPage = !!document.getElementById('pwq-root');
  if (inner && !onSearchPage) {
    var f = document.createElement('form');
    f.className = 'pw-hq';
    f.setAttribute('role', 'search');
    f.action = base + 'search.html';
    f.method = 'get';
    f.innerHTML = '<input type="search" name="q" placeholder="제목·기관·키워드" aria-label="문서 찾기" autocomplete="off" maxlength="200">' +
                  '<button type="submit">찾기</button><button type="submit" name="ai" value="1" class="ai">AI 검색</button>';
    inner.appendChild(f);
  }

  document.addEventListener('keydown', function (e) {
    if (e.key !== '/' || e.ctrlKey || e.metaKey || e.altKey) return;
    var t = e.target, tag = t && t.tagName;
    if (tag === 'INPUT' || tag === 'TEXTAREA' || (t && t.isContentEditable)) return;
    var box = document.getElementById('pwq') || document.querySelector('.pw-hq input');
    if (box) { e.preventDefault(); box.focus(); }
  });
})();
