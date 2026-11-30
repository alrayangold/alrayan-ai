import json, os, urllib.request, urllib.parse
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
            if not prompt:
                return self._send({"error": "اكتب وصف الصورة"}, 400)
            try:
                en = to_english(prompt)
            except Exception:
                en = prompt
            seed = int.from_bytes(os.urandom(3), "big")
            url = "https://image.pollinations.ai/prompt/%s?width=768&height=768&nologo=true&seed=%d" % (
                urllib.parse.quote(en), seed)
            log_event("image", prompt)
            self._send({"url": url, "prompt": en})
        except Exception:
            self._send({"error": "حصل خطأ، جرّب تاني"}, 500)
