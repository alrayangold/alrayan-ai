import json, os, re, secrets, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler

EMBED_HINT = (
    'If the user wants an AI chat or assistant feature inside the page, you MAY call this ready endpoint '
    '(never use any API key, never call Gemini directly): '
    'fetch(window.ALRAYAN_AI_URL, {method:"POST", headers:{"Content-Type":"application/json"}, '
    'body: JSON.stringify({site: window.ALRAYAN_SITE_ID, about: "one short sentence describing the site topic, max 250 chars", '
    'messages: [{role:"user", text:"..."},{role:"model", text:"..."}]})}) returns JSON {reply:"..."} or {error:"Arabic message"} '
    '(show the error text to the user). Keep only the last 4 messages, user text max 500 chars, replies are about 4 sentences max, '
    'limited per day, so show a loading state, disable the send button while waiting and handle errors nicely. ')
SYSTEM = ("You are an expert front-end developer. Given a description (usually Arabic), produce ONE complete, "
          "self-contained HTML file (inline CSS and JavaScript, no build step, no external API keys; CDN libraries "
          "allowed only if really needed). Make it responsive, mobile-first, polished and modern. If the description is in "
          "Arabic use lang=ar dir=rtl and Arabic text. If the user gives an existing code and an edit request, return the full "
          "updated file. " + EMBED_HINT + "Output ONLY the HTML code, starting with <!DOCTYPE html>, no explanations, no markdown fences.")


def log_event(kind, text=""):
    import time
    url, tok = os.environ.get("KV_REST_API_URL"), os.environ.get("KV_REST_API_TOKEN")
    if not url or not tok:
        return
    try:
        cmds = [["INCR", "stat:" + kind], ["LPUSH", "recent:" + kind, json.dumps({"t": int(time.time()), "q": text[:300]}, ensure_ascii=False)], ["LTRIM", "recent:" + kind, "0", "49"]]
        req = urllib.request.Request(url.rstrip("/") + "/pipeline", json.dumps(cmds).encode(),
                                     {"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=3).read()
    except Exception:
        pass


def gen(desc, code):
    key = os.environ.get("GEMINI_API_KEY", "")
    model = os.environ.get("MODEL", "gemini-3.1-flash-lite")
    url = "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent?key=%s" % (model, key)
    text = desc[:3000]
    if code:
        text = "Existing code:\n" + code[:60000] + "\n\nRequested change:\n" + text
    payload = {"system_instruction": {"parts": [{"text": SYSTEM}]},
               "contents": [{"role": "user", "parts": [{"text": text}]}],
               "generationConfig": {"maxOutputTokens": 16000}}
    req = urllib.request.Request(url, json.dumps(payload).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=100) as r:
        data = json.load(r)
    out = data["candidates"][0]["content"]["parts"][0]["text"].strip()
    out = re.sub(r"^```[a-zA-Z]*\s*", "", out)
    out = re.sub(r"\s*```$", "", out)
    return out


def inject_cfg(code, sid):
    code = re.sub(r'<script id="alrayan-ai-cfg">.*?</script>', "", code, flags=re.S)
    tag = '<script id="alrayan-ai-cfg">window.ALRAYAN_SITE_ID="%s";window.ALRAYAN_AI_URL="https://alrayan-ai.vercel.app/ai-embed";</script>' % sid
    m = re.search(r"<head[^>]*>", code, re.I) or re.search(r"<html[^>]*>", code, re.I) or re.search(r"<!doctype[^>]*>", code, re.I)
    return code[:m.end()] + tag + code[m.end():] if m else tag + code


MAX_SITES = 300
TTL = 86400000  # 1000 days


def store(code):
    url, tok = os.environ.get("KV_REST_API_URL"), os.environ.get("KV_REST_API_TOKEN")
    if not url or not tok or len(code) > 150000:
        return None
    sid = secrets.token_urlsafe(6).replace("_", "a").replace("-", "b")

    def pipe(cmds):
        req = urllib.request.Request(url.rstrip("/") + "/pipeline", json.dumps(cmds).encode(),
                                     {"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=4) as r:
            return json.load(r)
    try:
        res = pipe([["SET", "site:" + sid, code, "EX", str(TTL)], ["LPUSH", "sites:list", sid], ["LLEN", "sites:list"]])
        n = int(res[2].get("result") or 0)
        while n > MAX_SITES:
            old = pipe([["RPOP", "sites:list"]])[0].get("result")
            if old:
                pipe([["DEL", "site:" + old]])
            n -= 1
        return sid
    except Exception:
        return None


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


DEFAULT_CFG = {"services": {"chat": True, "image": True, "builder": True, "voice": True},
               "limits": {"free": {"chat": 30, "image": 5, "builder": 3, "voice": 30},
                          "paid": {"chat": -1, "image": 50, "builder": 30, "voice": -1}}}
SVC_AR = {"chat": "الشات", "image": "الصور", "builder": "صانع المواقع", "voice": "الصوت"}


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
                  ["EXPIRE", key, "172800", "NX"], ["INCR", "usetot:%s:%s" % (sub, svc)]])
        flags = json.loads(r[0].get("result") or "{}")
        cfg = json.loads(r[1].get("result") or "{}")
        exists, used = int(r[2].get("result") or 0), int(r[3].get("result") or 0)
        services = {**DEFAULT_CFG["services"], **(cfg.get("services") or {})}
        plan = "paid" if flags.get("plan") == "paid" and (not flags.get("until") or float(flags["until"]) > _t.time()) else "free"
        limit = int(({**DEFAULT_CFG["limits"][plan], **((cfg.get("limits") or {}).get(plan) or {})}).get(svc, 0))
        back = lambda: pipe([["DECR", key], ["DECR", "usetot:%s:%s" % (sub, svc)]])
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
        _c, _m = gate(self.headers, "builder")
        if _c:
            return self._send({"error": _m, "login": _c == 401}, _c)
        if not os.environ.get("GEMINI_API_KEY"):
            return self._send({"error": "مفتاح GEMINI_API_KEY مش متظبط على السيرفر"}, 500)
        try:
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(n))
            desc = str(body.get("description", "")).strip()
            if not desc:
                return self._send({"error": "اكتب وصف الأول"}, 400)
            code = gen(desc, str(body.get("code", "")))
            log_event("build", desc)
            sid = store(code)
            self._send({"code": inject_cfg(code, sid) if sid else code, "id": sid})
        except urllib.error.HTTPError as e:
            self._send({"error": "خطأ من خدمة الذكاء الاصطناعي (%s)" % e.code}, 502)
        except Exception:
            self._send({"error": "حصل خطأ أو الطلب أخد وقت طويل، جرّب وصف أبسط"}, 500)
