import json, os, urllib.request, urllib.parse, urllib.error
from http.server import BaseHTTPRequestHandler

def kv(*cmds):
    """Best-effort Redis REST pipeline; never raises."""
    url, tok = os.environ.get("KV_REST_API_URL"), os.environ.get("KV_REST_API_TOKEN")
    if not url or not tok:
        return None
    try:
        req = urllib.request.Request(url.rstrip("/") + "/pipeline", json.dumps(list(cmds)).encode(),
                                     {"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=3) as r:
            return json.load(r)
    except Exception:
        return None


def log_event(kind, text=""):
    import time
    day = time.strftime("%Y-%m-%d", time.gmtime())
    cmds = [["INCR", "stat:" + kind], ["INCR", "stat:%s:%s" % (kind, day)]]
    if text:
        cmds += [["LPUSH", "recent:" + kind, json.dumps({"t": int(time.time()), "q": text[:300]}, ensure_ascii=False)],
                 ["LTRIM", "recent:" + kind, "0", "49"]]
    kv(*cmds)


def to_english(prompt):
    key = os.environ.get("GEMINI_API_KEY", "")
    model = os.environ.get("MODEL", "gemini-3.1-flash-lite")
    url = "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent?key=%s" % (model, key)
    ask = ("Rewrite this image idea as one short, vivid English image-generation prompt. "
           "Output only the prompt, nothing else:\n" + prompt)
    payload = {"contents": [{"role": "user", "parts": [{"text": ask}]}]}
    req = urllib.request.Request(url, json.dumps(payload).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=8) as r:
        data = json.load(r)
    return data["candidates"][0]["content"]["parts"][0]["text"].strip()[:500]


def session_user(headers):
    """Return the logged-in user dict from the sid cookie, or None (fails closed)."""
    import re as _re
    m = _re.search(r"(?:^|;\s*)sid=([A-Za-z0-9_-]{20,64})", headers.get("Cookie", ""))
    url, tok = os.environ.get("KV_REST_API_URL"), os.environ.get("KV_REST_API_TOKEN")
    if not m or not url or not tok:
        return None
    try:
        req = urllib.request.Request(url.rstrip("/") + "/pipeline", json.dumps([["GET", "sess:" + m.group(1)]]).encode(),
                                     {"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=3) as r:
            s = json.load(r)[0].get("result")
        return json.loads(s) if s else None
    except Exception:
        return None


DEFAULT_CFG = {"services": {"chat": True, "image": True, "builder": True, "voice": True, "pedit": True, "vedit": True},
               "limits": {"free": {"chat": 30, "image": 5, "builder": 3, "voice": 30, "pedit": 10, "vedit": 3},
                          "paid": {"chat": -1, "image": 50, "builder": 30, "voice": -1, "pedit": 100, "vedit": 30}}}
SVC_AR = {"chat": "الشات", "image": "الصور", "builder": "صانع المواقع", "voice": "الصوت", "pedit": "تعديل الصور", "vedit": "تعديل الفيديو"}


def gate(headers, svc):
    """Session + ban + service switch + daily plan limit. Returns (http_code, arabic_message); (0, "") means allowed."""
    import time as _t
    sess = session_user(headers)
    if not sess or not sess.get("sub") or not sess.get("u"):
        return 401, "لازم تسجّل دخول الأول"
    url, tok = os.environ.get("KV_REST_API_URL"), os.environ.get("KV_REST_API_TOKEN")

    def pipe(cmds):
        req = urllib.request.Request(url.rstrip("/") + "/pipeline", json.dumps(cmds).encode(),
                                     {"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=3) as r:
            return json.load(r)
    sub = sess["sub"]
    day = _t.strftime("%Y-%m-%d", _t.gmtime(_t.time() + 7200))
    key = "use:%s:%s:%s" % (sub, svc, day)
    try:
        r = pipe([["GET", "uflag:" + sub], ["GET", "cfg"], ["EXISTS", "user:" + sess["u"]], ["INCR", key],
                  ["EXPIRE", key, "172800", "NX"], ["INCR", "usetot:%s:%s" % (sub, svc)],
                  ["GET", "bonus:%s:%s:%s" % (sub, svc, day)]])
        flags = json.loads(r[0].get("result") or "{}")
        cfg = json.loads(r[1].get("result") or "{}")
        exists, used = int(r[2].get("result") or 0), int(r[3].get("result") or 0)
        services = {**DEFAULT_CFG["services"], **(cfg.get("services") or {})}
        plan = "paid" if flags.get("plan") == "paid" and (not flags.get("until") or float(flags["until"]) > _t.time()) else "free"
        limit = int(({**DEFAULT_CFG["limits"][plan], **((cfg.get("limits") or {}).get(plan) or {})}).get(svc, 0))
        back = lambda: pipe([["DECR", key], ["DECR", "usetot:%s:%s" % (sub, svc)]])
        try:
            bonus = int(r[6].get("result") or 0)
        except Exception:
            bonus = 0
        if limit >= 0:
            limit += bonus
        if not exists:
            pipe([["DEL", key, "usetot:%s:%s" % (sub, svc)]])
            return 401, "الحساب مش موجود، سجّل دخول تاني"
        if flags.get("banned"):
            back()
            return 403, "حسابك موقوف. تواصل مع صاحب الموقع."
        if not services.get(svc, True):
            back()
            return 503, "خدمة %s متوقفة مؤقتًا. جرّب بعدين." % SVC_AR.get(svc, svc)
        if limit >= 0 and used > limit:
            back()
            return 429, "وصلت الحد اليومي لخدمة %s (%d في اليوم%s). جرّب بكرة%s." % (
                SVC_AR.get(svc, svc), limit, " في الباقة المجانية" if plan == "free" else "",
                " أو اطلب الترقية للباقة المدفوعة" if plan == "free" else "")
        return 0, ""
    except Exception:
        return 503, "الخدمة مش متاحة دلوقتي، جرّب تاني"


def gen_gemini_image(prompt_en):
    """Generate one image via Gemini flash-image; returns (raw_bytes, mime). Raises on failure."""
    import base64
    key = os.environ.get("GEMINI_API_KEY", "")
    payload = {"contents": [{"role": "user", "parts": [{"text": "Generate an image: " + prompt_en}]}],
               "generationConfig": {"responseModalities": ["IMAGE", "TEXT"]}}
    last = None
    for m in ("gemini-3.1-flash-image", "gemini-3.1-flash-image-preview", "gemini-3-flash-image", "gemini-2.5-flash-image"):
        url = "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent?key=%s" % (m, key)
        try:
            req = urllib.request.Request(url, json.dumps(payload).encode(), {"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=45) as r:
                d = json.load(r)
            for p in d["candidates"][0]["content"]["parts"]:
                pd = p.get("inlineData") or p.get("inline_data")
                if pd and pd.get("data"):
                    return base64.b64decode(pd["data"]), (pd.get("mimeType") or pd.get("mime_type") or "image/png")
            last = Exception("noimage")
        except urllib.error.HTTPError as e:
            try:
                last = Exception("%s:%s:%s" % (m, e.code, e.read().decode()[:120]))
            except Exception:
                last = Exception("%s:%s" % (m, e.code))
        except Exception as e:
            last = e
    raise last or Exception("gen")


def blob_put(pathname, raw, ctype):
    """Server-side Vercel Blob upload (public store). Returns public URL or None."""
    tok = os.environ.get("BLOB_READ_WRITE_TOKEN", "")
    if not tok:
        return None
    store = tok.split("_")[3] if tok.count("_") >= 4 else os.environ.get("BLOB_STORE_ID", "")
    try:
        req = urllib.request.Request(
            "https://vercel.com/api/blob/?pathname=" + urllib.parse.quote(pathname, safe=""),
            data=raw, method="PUT",
            headers={"authorization": "Bearer " + tok, "x-api-version": "13",
                     "x-vercel-blob-store-id": store, "x-api-blob-request-id": store + ":img",
                     "x-api-blob-request-attempt": "0", "x-vercel-blob-access": "public",
                     "x-content-type": ctype, "x-content-length": str(len(raw))})
        with urllib.request.urlopen(req, timeout=25) as r:
            d = json.load(r)
        return d.get("url")
    except Exception:
        return None


def gen_pollinations(prompt_en, sub, seed=None):
    """Generate via Pollinations gen API (account key, env POLLINATIONS_KEY) and host on Blob. Returns URL or raises."""
    key = os.environ.get("POLLINATIONS_KEY", "")
    if not key:
        raise Exception("no pollinations key")
    if seed is None:
        seed = int.from_bytes(os.urandom(3), "big")
    u = "https://gen.pollinations.ai/image/%s?model=black-forest-labs/flux.1-schnell&width=768&height=768&seed=%d" % (
        urllib.parse.quote(prompt_en), seed)
    req = urllib.request.Request(u, headers={"Authorization": "Bearer " + key})
    with urllib.request.urlopen(req, timeout=45) as r:
        raw = r.read()
    if len(raw) < 5000:
        raise Exception("pollinations bad response")
    url = blob_put("img/%s/%s.jpg" % (sub, os.urandom(6).hex()), raw, "image/jpeg")
    if not url:
        import base64
        url = "data:image/jpeg;base64," + base64.b64encode(raw).decode()
    return url


def gen_and_host(prompt_en, sub, seed=None):
    """Generate one image and host it on Blob. Returns URL or raises."""
    try:
        raw, mime = gen_gemini_image(prompt_en)
    except Exception:
        return gen_pollinations(prompt_en, sub, seed)
    ext = "png" if "png" in mime else ("webp" if "webp" in mime else "jpg")
    url = blob_put("img/%s/%s.%s" % (sub, os.urandom(6).hex(), ext), raw, mime)
    if not url:
        import base64
        url = "data:%s;base64,%s" % (mime, base64.b64encode(raw).decode())
    return url


class handler(BaseHTTPRequestHandler):
    def _send(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(n)) if 0 < n < 5000 else {}
        except Exception:
            body = {}
        use = body.get("use")
        if use in ("pedit", "vedit"):
            _c, _m = gate(self.headers, use)
            if _c:
                return self._send({"error": _m, "login": _c == 401}, _c)
            log_event(use)
            return self._send({"ok": True})
        _c, _m = gate(self.headers, "image")
        if _c:
            return self._send({"error": _m, "login": _c == 401}, _c)
        try:
            prompt = str(body["prompt"])[:1000].strip()
            try:
                seed = int(body.get("seed")) % 1000000
            except Exception:
                seed = None
            if not prompt:
                return self._send({"error": "اكتب وصف الصورة"}, 400)
            try:
                en = to_english(prompt)
            except Exception:
                en = prompt
            n = int(body.get("n") or 1)
            if n > 1:
                n = min(n, 4)
                import re as _re
                sess = session_user(self.headers)
                sub = (sess or {}).get("sub") or "anon"
                sub = _re.sub(r"[^0-9a-f]", "", str(sub))[:16] or "anon"
                imgs = []
                errs = []
                from concurrent.futures import ThreadPoolExecutor
                with ThreadPoolExecutor(max_workers=n) as ex:
                    futs = [ex.submit(gen_and_host, en, sub) for _ in range(n)]
                    for f in futs:
                        try:
                            imgs.append(f.result(timeout=55))
                        except Exception as ex2:
                            errs.append(repr(ex2)[:160])
                if imgs:
                    log_event("image", prompt + " x%d" % len(imgs))
                    return self._send({"images": imgs, "prompt": en})
                urls = ["https://image.pollinations.ai/prompt/%s?width=768&height=768&nologo=true&model=turbo&seed=%d" % (
                    urllib.parse.quote(en), int.from_bytes(os.urandom(3), "big")) for _ in range(n)]
                log_event("image", prompt + " pollinations x%d" % n)
                return self._send({"urls": urls, "prompt": en, "errs": errs[:2]})
            import re as _re
            _sess = session_user(self.headers)
            _sub = (_sess or {}).get("sub") or "anon"
            _sub = _re.sub(r"[^0-9a-f]", "", str(_sub))[:16] or "anon"
            try:
                url = gen_and_host(en, _sub, seed)
                log_event("image", prompt + " hosted")
                return self._send({"url": url, "prompt": en, "hosted": True})
            except Exception:
                pass
            seed = int.from_bytes(os.urandom(3), "big")
            url = "https://image.pollinations.ai/prompt/%s?width=768&height=768&nologo=true&seed=%d" % (
                urllib.parse.quote(en), seed)
            log_event("image", prompt)
            self._send({"url": url, "prompt": en})
        except Exception:
            self._send({"error": "حصل خطأ، جرّب تاني"}, 500)
