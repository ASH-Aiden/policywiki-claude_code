"""
build_ai_index.py - AI 검색용 벡터 색인 구축 (Cloudflare Workers AI + Vectorize, 무료 티어)

- 노트(20_Notes)를 bge-m3(다국어) 임베딩으로 변환해 Vectorize 색인 `policywiki-notes` 에 upsert
- 변경분만 처리(.site/ai_index_cache.json 에 내용 해시 기록), 삭제 노트는 색인에서도 제거
- 유료 Anthropic API 불사용. Workers AI 무료 한도(일 1만 뉴런) 내에서 동작
- publish_site.py 가 배포 후 자동 호출(실패해도 사이트 배포에는 영향 없음)

필요 토큰 권한(.env 의 CLOUDFLARE_API_TOKEN): Account > Workers AI: Edit, Vectorize: Edit
사용법: python scripts/build_ai_index.py [--full]   (--full: 캐시 무시 전체 재색인)
"""
import os, re, sys, json, time, hashlib, pathlib
import requests
from common import vault, ROOT

SITE = ROOT / ".site"
CACHE = SITE / "ai_index_cache.json"
INDEX = "policywiki-notes"
EMBED_MODEL = "@cf/baai/bge-m3"          # 1024차원, 한·영·일·중 지원
DIM = 1024


def api():
    tok = os.environ.get("CLOUDFLARE_API_TOKEN", "")
    acct = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "")
    if not (tok and acct):
        return None, None
    return f"https://api.cloudflare.com/client/v4/accounts/{acct}", \
           {"Authorization": f"Bearer {tok}"}


def ensure_index(base, H) -> bool:
    r = requests.get(f"{base}/vectorize/v2/indexes/{INDEX}", headers=H, timeout=30)
    if r.status_code == 200:
        return True
    r = requests.post(f"{base}/vectorize/v2/indexes", headers=H, timeout=60,
                      json={"name": INDEX,
                            "config": {"dimensions": DIM, "metric": "cosine"},
                            "description": "PolicyWiki notes semantic index"})
    ok = r.status_code in (200, 201) or "already exists" in r.text
    if not ok:
        print(f"  ! 색인 생성 실패({r.status_code}): {r.text[:160]}")
    return ok


def note_corpus():
    """노트 → (id, 내용해시, 임베딩 텍스트, 메타데이터)."""
    out = {}
    for p in sorted((vault() / "20_Notes").glob("*.md")):
        t = p.read_text(encoding="utf-8")
        fm = re.search(r"^---\n(.*?)\n---\n", t, re.S)
        if not fm:
            continue
        def g(k):
            m = re.search(rf'^{k}:\s*"?([^"\n]*)"?\s*$', fm.group(1), re.M)
            return (m.group(1) if m else "").strip()
        ind = re.search(r"industries:\n\s+- (.+)", fm.group(1))
        body = t[fm.end():]
        body = re.sub(r"^#.*$", "", body, flags=re.M)
        body = re.sub(r">\s*원본 파일.*", "", body)
        body = re.sub(r"\[\[([^\]|]+)(\|[^\]]+)?\]\]", r"\1", body)
        body = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", body)
        body = re.sub(r"[#*`>-]{1,}", " ", body)
        body = re.sub(r"\s+", " ", body).strip()
        title = g("title") or p.stem
        text = f"{title}\n{ind.group(1).strip() if ind else ''} {g('date')}\n{body}"[:1600]
        nid = hashlib.sha1(p.stem.encode("utf-8")).hexdigest()[:32]
        src_url = g("source_url")[:250]
        out[nid] = {
            # 해시에 원문 URL 포함 — 메타데이터만 바뀌어도 재업서트되도록(2026-10-07)
            "hash": hashlib.sha256((text + "|u:" + src_url).encode()).hexdigest()[:16],
            "text": text,
            "meta": {"t": title[:200],
                     "p": "20_Notes/" + p.stem + ".html",
                     "d": g("date")[:10],
                     "i": (ind.group(1).strip() if ind else "")[:20],
                     "u": src_url,
                     "s": body[:600]},
        }
    return out


def embed(base, H, texts):
    """임베딩. 배치가 400 이면 이등분 탐색으로 문제 항목만 None 처리(해당 노트 건너뜀)."""
    r = requests.post(f"{base}/ai/run/{EMBED_MODEL}", headers=H,
                      json={"text": texts}, timeout=300)
    if r.status_code != 200:
        if len(texts) == 1:
            print(f"  ! 임베딩 불가 항목 건너뜀({r.status_code}): "
                  f"{r.text[:90]} | 텍스트: {texts[0][:60]!r}")
            return [None]
        mid = len(texts) // 2
        return embed(base, H, texts[:mid]) + embed(base, H, texts[mid:])
    j = r.json()
    data = (j.get("result") or {}).get("data") or j.get("data")
    if not data or len(data) != len(texts):
        raise RuntimeError(f"임베딩 응답 형식 이상: {str(j)[:160]}")
    return data


def upsert(base, H, items):
    lines = "\n".join(json.dumps({"id": i, "values": v, "metadata": m},
                                 ensure_ascii=False) for i, v, m in items)
    r = requests.post(f"{base}/vectorize/v2/indexes/{INDEX}/upsert",
                      headers={**H, "Content-Type": "application/x-ndjson"},
                      data=lines.encode("utf-8"), timeout=300)
    if r.status_code not in (200, 201):
        raise RuntimeError(f"upsert 실패({r.status_code}): {r.text[:160]}")


def delete_ids(base, H, ids):
    ok = True
    for i in range(0, len(ids), 100):          # 대량 삭제는 100건 단위(한도 초과 방지)
        r = requests.post(f"{base}/vectorize/v2/indexes/{INDEX}/delete_by_ids",
                          headers=H, json={"ids": ids[i:i + 100]}, timeout=120)
        if r.status_code not in (200, 201):
            print(f"  ! 색인 삭제 실패({r.status_code}): {r.text[:120]}")
            ok = False
    return ok


def run(full: bool = False):
    base, H = api()
    if not base:
        print("[AI색인] CLOUDFLARE 토큰/계정 없음 — 건너뜀")
        return
    if not ensure_index(base, H):
        print("[AI색인] 색인 준비 실패(토큰 권한: Workers AI·Vectorize Edit 필요) — 건너뜀")
        return
    corpus = note_corpus()
    cache = {}
    if CACHE.exists() and not full:
        cache = json.loads(CACHE.read_text(encoding="utf-8"))
    changed = [k for k, v in corpus.items() if cache.get(k) != v["hash"]]
    removed = [k for k in cache if k not in corpus]
    print(f"[AI색인] 노트 {len(corpus)}건 — 신규/변경 {len(changed)}, 삭제 {len(removed)}")
    done = 0
    for i in range(0, len(changed), 80):
        batch = changed[i:i + 80]
        vecs = embed(base, H, [corpus[k]["text"] for k in batch])
        ok = [(k, vecs[j], corpus[k]["meta"])
              for j, k in enumerate(batch) if vecs[j] is not None]
        if ok:
            upsert(base, H, ok)
        done += len(ok)
        for j, k in enumerate(batch):
            if vecs[j] is not None:
                cache[k] = corpus[k]["hash"]
        CACHE.write_text(json.dumps(cache), encoding="utf-8")   # 중간 저장(재시작 내성)
        print(f"  … {done}/{len(changed)} 임베딩·업서트")
        time.sleep(0.5)
    if removed:
        if delete_ids(base, H, removed):
            for k in removed:
                cache.pop(k, None)
            CACHE.write_text(json.dumps(cache), encoding="utf-8")
    print(f"[AI색인] 완료 — 변경 {done}건 반영")


if __name__ == "__main__":
    run(full="--full" in sys.argv)
