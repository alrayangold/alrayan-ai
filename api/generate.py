import json, os, re, secrets, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler

EMBED_HINT = (
    'If the user wants an AI chat or assistant feature inside the page, you MAY call this ready endpoint '
    '(never use any API key, never call Gemini directly): '
    'fetch(window.ALRAYAN_AI_URL, {method:"POST", headers:{"Content-Type":"application/json"}, '
    'body: JSON.stringify({site: window.ALRAYAN_SITE_ID, about: "one short sentence describing the site topic, max 250 chars", '
    'messages: [{role:"user", text:"..."},{role:"model", text:"..."}]})}) returns JSON {reply:"..."} or {error:"Arabic message"} '
    '(show the error text to the user). Keep only the last 4 messages, user text max 500 chars, replies are about 4 sentences max, '
    'limited per day, so show a loading state, disable the send button while waiting and handle errors nicely. OWNER CONTENT: if the site has editable content (products, prices, texts, hours), load it at runtime with fetch(window.ALRAYAN_AI_URL.replace(\'/ai-embed\',\'/generate\'),{method:\'POST\',headers:{\'Content-Type\':\'application/json\'},body:JSON.stringify({action:\'pub\',id:window.ALRAYAN_SITE_ID})}) which returns {data:{...}} (the owner\'s JSON, initially {}), render from it and keep sensible defaults when empty. Also add read-aloud: a small 🔊/🔇 toggle button (default ON) next to the chat that reads every AI reply aloud using only window.speechSynthesis (free browser speech, no external calls, no API keys): pick a voice whose lang starts with ar when the reply is Arabic, cancel ongoing speech before speaking each new reply, and stop speaking immediately when the user mutes. VISITOR REQUESTS (REQUIRED in every site): add a clearly visible contact/order section with a small form (fields: name, phone or WhatsApp, request text) that POSTs JSON {action:"send", site: window.ALRAYAN_SITE_ID, name, contact, text} to window.ALRAYAN_AI_URL.replace("/ai-embed","/req"); it returns {ok:true} or {error:"Arabic message"}. Disable the button while sending, show a thank-you message on ok, or the error text otherwise. The site owner receives these in their admin panel with a phone notification. ')
SYSTEM = ("You are an expert front-end developer. Given a description (usually Arabic), produce ONE complete, "
          "self-contained HTML file (inline CSS and JavaScript, no build step, no external API keys; CDN libraries "
          "allowed only if really needed). Make it responsive, mobile-first, polished and modern. If the description is in "
          "Arabic use lang=ar dir=rtl and Arabic text. If the user gives an existing code and an edit request, return the full "
          "updated file. " + EMBED_HINT + "NEVER fake an AI chat with canned or hard-coded replies: any chat or assistant box must really call the endpoint above and show its reply or its error text. Do not add your own agency footer or watermark. "
          "Output ONLY the HTML code, starting with <!DOCTYPE html>, no explanations, no markdown fences.")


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


def gpost(payload, tmax=20, total=55):
    """Gemini call with retry on overload (429/5xx) and a fallback model."""
    import time as _t
    key = os.environ.get("GEMINI_API_KEY", "")
    m0 = os.environ.get("MODEL", "gemini-3.1-flash-lite")
    t0, last = _t.time(), None
    for m in (m0, m0, "gemini-2.5-flash-lite"):
        left = total - (_t.time() - t0)
        if left < 4:
            break
        url = "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent?key=%s" % (m, key)
        try:
            req = urllib.request.Request(url, json.dumps(payload).encode(), {"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=min(tmax, left - 1)) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            last = e
            if e.code not in (429, 500, 502, 503, 504):
                raise
            _t.sleep(0.7)
        except Exception as e:
            last = e
    raise last or Exception("gemini")

def gen(desc, code):
    text = desc[:3000]
    if code:
        text = "Existing code:\n" + code[:60000] + "\n\nRequested change:\n" + text
    payload = {"system_instruction": {"parts": [{"text": SYSTEM}]},
               "contents": [{"role": "user", "parts": [{"text": text}]}],
               "generationConfig": {"maxOutputTokens": 16000}}
    data = gpost(payload, 50, 58)
    out = data["candidates"][0]["content"]["parts"][0]["text"].strip()
    out = re.sub(r"^```[a-zA-Z]*\s*", "", out)
    out = re.sub(r"\s*```$", "", out)
    return out


def inject_cfg(code, sid):
    import html as _h
    code = re.sub(r'<script id="alrayan-ai-cfg">.*?</script>', "", code, flags=re.S)
    code = re.sub(r"<!--alrayan-brand-->.*?<!--/alrayan-brand-->", "", code, flags=re.S)
    # the model sometimes re-assigns these with placeholder values: drop its own assignments and lock ours
    code = re.sub(r"(?:window\.)?ALRAYAN_(?:SITE_ID|AI_URL)\s*=\s*(?:\"[^\"\n]*\"|'[^'\n]*')\s*;?", "", code)
    tag = ('<script id="alrayan-ai-cfg">(function(w){var c={ALRAYAN_SITE_ID:"%s",ALRAYAN_AI_URL:"https://alrayan-ai.vercel.app/ai-embed"};'
           'for(var k in c){Object.defineProperty(w,k,{value:c[k],writable:false,configurable:false});}})(window);</script>') % sid
    m = re.search(r"<head[^>]*>", code, re.I) or re.search(r"<html[^>]*>", code, re.I) or re.search(r"<!doctype[^>]*>", code, re.I)
    code = code[:m.end()] + tag + code[m.end():] if m else tag + code
    t = re.search(r"<title[^>]*>(.*?)</title>", code, re.I | re.S)
    name = _h.escape(re.sub(r"<[^>]+>", "", t.group(1)).strip()[:40]) if t else ""
    logo = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48" width="20" height="20" '
            'style="flex:0 0 auto"><defs><linearGradient id="alrayan-lg" x1="0" y1="0" x2="1" y2="1">'
            '<stop offset="0" stop-color="#f5c542"/><stop offset="1" stop-color="#2b6cb0"/></linearGradient></defs>'
            '<circle cx="24" cy="24" r="22" fill="url(#alrayan-lg)"/>'
            '<path d="M24 10 L36 22 L24 40 L12 22 Z" fill="#0f1115" opacity=".85"/>'
            '<path d="M24 14 L32 22 L24 34 L16 22 Z" fill="#f5c542"/>'
            '<rect x="22.5" y="17" width="3" height="10" rx="1.2" fill="#0f1115"/>'
            '<rect x="19" y="20.5" width="10" height="3" rx="1.2" fill="#0f1115"/>'
            '</svg>')
    badge = ('<!--alrayan-brand--><a dir="rtl" href="https://alrayan-ai.vercel.app/" target="_blank" rel="noopener" '
             'style="position:fixed!important;left:8px!important;bottom:8px!important;z-index:2147483647!important;'
             'background:rgba(15,17,21,.88)!important;color:#f5c542!important;font:600 12px/1.4 system-ui,sans-serif!important;padding:5px 10px!important;'
             'border-radius:999px!important;border:1px solid rgba(245,197,66,.5)!important;max-width:90vw!important;'
             'display:flex!important;align-items:center!important;gap:6px!important;text-decoration:none!important;'
             'opacity:1!important;visibility:visible!important">' + logo + '<span>%s%s</span></a><!--/alrayan-brand-->'
             % ((name + " &middot; ") if name else "", "تم إنشاؤه بواسطة وكالة الريان جولد بلس"))
    i = code.lower().rfind("</body>")
    return code[:i] + badge + code[i:] if i >= 0 else code + badge


MAX_SITES = 1000
TTL = 86400000  # 1000 days


def store(code, sub="", title=""):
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
        res = pipe([["SET", "site:" + sid, code, "EX", str(TTL)], ["LPUSH", "sites:list", sid], ["LLEN", "sites:list"]]
                    + ([["SET", "sm:" + sid, json.dumps({"sub": sub, "title": title[:60], "t": int(__import__("time").time())}, ensure_ascii=False), "EX", str(TTL)], ["LPUSH", "mysites:" + sub, sid]] if sub else []))
        n = int(res[2].get("result") or 0)
        while n > MAX_SITES:
            old = pipe([["RPOP", "sites:list"]])[0].get("result")
            if old:
                pipe([["DEL", "site:" + old, "sm:" + old, "sdata:" + old, "panel:" + old, "panelprev:" + old, "reqs:" + old]])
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


PANEL_SYSTEM = ("You build a small OWNER ADMIN PANEL as ONE self-contained HTML file (inline CSS and JS, no external requests, no API keys). "
    "It is for the owner of a website and is shown inside the site builder. Arabic RTL unless told otherwise, mobile-first, dark or light, clean. "
    "It manages the owner's site content stored as one JSON object. Talk ONLY through this bridge (already provided as window.ALR): "
    "await ALR.get() returns the current JSON object (initially {}); await ALR.set(obj) saves the whole object (max 20000 characters as JSON) and returns true or false. "
    "Design: clean light theme, system font, generous padding (16px), cards with 12px radius and light borders, large touch-friendly buttons (min height 44px, full width on phones), each section with a clear heading, inputs with visible borders and labels, a visible save message, and no empty list bullets (hide empty rows, show a friendly empty-state text). Must look good at 360px width. "
    "Typical content: lists of items with fields (products, prices, text sections, opening hours, contact info). Always call ALR.get() on load, render it, and call ALR.set(...) after every change; show the save result. "
    "Never use localStorage or cookies for content. If an existing panel and a requested change are given, return the full updated panel keeping all earlier sections that still make sense. "
    "Output ONLY the HTML starting with <!DOCTYPE html>, no markdown fences.")
DEFAULT_PANEL = ('<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
    '<style>*{box-sizing:border-box}body{margin:0;padding:16px;font-family:system-ui,sans-serif;background:#fff;color:#1f2430;line-height:1.6}'
    'h3{margin:0 0 6px;font-size:18px}p.h{margin:0 0 12px;color:#667;font-size:14px}'
    'textarea{width:100%;min-height:220px;border:1px solid #cfd4dc;border-radius:12px;padding:12px;font:14px/1.5 ui-monospace,monospace;direction:ltr;text-align:left}'
    'button{width:100%;margin-top:12px;padding:14px;border:0;border-radius:12px;background:#f5c542;color:#111;font-weight:bold;font-size:16px}#m{display:block;margin-top:10px;color:#2b7a3d;font-weight:bold;min-height:22px}</style></head><body>'
    '<h3>بيانات الموقع</h3><p class="h">اكتب بيانات موقعك هنا بصيغة JSON، أو اطلب من الذكاء الاصطناعي فوق يعمل لك لوحة بأقسام وأزرار.</p>'
    '<textarea id="t"></textarea><button id="s">حفظ</button><span id="m"></span>'
    '<script>ALR.get().then(d=>{document.getElementById("t").value=JSON.stringify(d,null,2)});'
    'document.getElementById("s").onclick=async()=>{try{const ok=await ALR.set(JSON.parse(document.getElementById("t").value||"{}"));'
    'document.getElementById("m").textContent=ok?"✅ اتحفظ":"❌ فشل الحفظ"}catch(e){document.getElementById("m").textContent="❌ JSON غلط"}}</script></body></html>')
PANEL_MAX = 60000
DATA_MAX = 20000
PANEL_ACTS = ("panel_get", "panel_gen", "panel_undo", "data_get", "data_set")


class handler(BaseHTTPRequestHandler):
    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _send(self, obj, code=200, cors=False):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        if cors:
            self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _kv(self, *cmds):
        url, tok = os.environ.get("KV_REST_API_URL"), os.environ.get("KV_REST_API_TOKEN")
        req = urllib.request.Request(url.rstrip("/") + "/pipeline", json.dumps(list(cmds)).encode(),
                                     {"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=4) as r:
            return json.load(r)

    def _panel(self, act, sid, body):
        """Owner-only panel + content store. Caller already verified ownership of sid."""
        if act == "data_get":
            raw = self._kv(["GET", "sdata:" + sid])[0].get("result")
            return self._send({"data": json.loads(raw) if raw else {}})
        if act == "data_set":
            d = body.get("data")
            if not isinstance(d, (dict, list)):
                return self._send({"error": "البيانات لازم تكون JSON"}, 400)
            s = json.dumps(d, ensure_ascii=False)
            if len(s) > DATA_MAX:
                return self._send({"error": "البيانات كبيرة (الحد 20 ألف حرف)"}, 400)
            self._kv(["SET", "sdata:" + sid, s, "EX", str(TTL)])
            return self._send({"ok": True})
        if act == "panel_get":
            p = self._kv(["GET", "panel:" + sid])[0].get("result")
            return self._send({"panel": p or DEFAULT_PANEL, "custom": bool(p)})
        if act == "panel_undo":
            prev = self._kv(["GET", "panelprev:" + sid])[0].get("result")
            if not prev:
                return self._send({"error": "مفيش نسخة قديمة"}, 404)
            cur = self._kv(["GET", "panel:" + sid])[0].get("result")
            self._kv(["SET", "panel:" + sid, prev, "EX", str(TTL)], *([["SET", "panelprev:" + sid, cur, "EX", str(TTL)]] if cur else []))
            return self._send({"panel": prev})
        # panel_gen: counts as a builder use
        _c, _m = gate(self.headers, "builder")
        if _c:
            return self._send({"error": _m, "login": _c == 401}, _c)
        desc = str(body.get("description", "")).strip()[:2000]
        if not desc:
            return self._send({"error": "اكتب إيه اللي عايزه في لوحة الإدارة"}, 400)
        cur = self._kv(["GET", "panel:" + sid])[0].get("result") or DEFAULT_PANEL
        dj = self._kv(["GET", "sdata:" + sid])[0].get("result") or "{}"
        text = ("Existing panel:\n" + cur[:50000] + "\n\nCurrent saved site data (JSON). The panel MUST read and write exactly these "
                "field names and keep every existing item displaying correctly; never show undefined:\n" + dj[:8000] +
                "\n\nRequested change:\n" + desc)
        payload = {"system_instruction": {"parts": [{"text": PANEL_SYSTEM}]},
                   "contents": [{"role": "user", "parts": [{"text": text}]}],
                   "generationConfig": {"maxOutputTokens": 16000}}
        out = gpost(payload, 50, 58)["candidates"][0]["content"]["parts"][0]["text"].strip()
        out = re.sub(r"^```[a-zA-Z]*\s*", "", out)
        out = re.sub(r"\s*```$", "", out)
        if not out.lower().startswith("<!doctype") or len(out) > PANEL_MAX:
            return self._send({"error": "معرفتش أعمل اللوحة، جرّب وصف تاني"}, 502)
        self._kv(["SET", "panelprev:" + sid, cur, "EX", str(TTL)], ["SET", "panel:" + sid, out, "EX", str(TTL)])
        return self._send({"panel": out})

    def _owned(self, sub, sid):
        if not re.fullmatch(r"[A-Za-z0-9]{4,20}", sid or ""):
            return False
        m = self._kv(["GET", "sm:" + sid])[0].get("result")
        try:
            return bool(m) and json.loads(m).get("sub") == sub
        except Exception:
            return False

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(n))
        except Exception:
            return self._send({"error": "طلب غلط"}, 400)
        act = body.get("action")
        if act == "pub":
            # public read of the owner-managed content of a site (owner content only, no visitor data)
            psid = str(body.get("id", ""))
            if not re.fullmatch(r"[A-Za-z0-9]{4,20}", psid):
                return self._send({"error": "bad id"}, 400, True)
            try:
                raw = self._kv(["GET", "sdata:" + psid])[0].get("result")
                return self._send({"data": json.loads(raw) if raw else {}}, 200, True)
            except Exception:
                return self._send({"error": "error"}, 500, True)
        if act in ("mine", "load", "del") + PANEL_ACTS:
            s = session_user(self.headers)
            if not s or not s.get("sub"):
                return self._send({"error": "لازم تسجّل دخول الأول", "login": True}, 401)
            sub = s["sub"]
            try:
                if act == "mine":
                    ids = self._kv(["LRANGE", "mysites:" + sub, "0", "29"])[0].get("result") or []
                    metas = self._kv(*[["GET", "sm:" + i] for i in ids]) if ids else []
                    out = []
                    for i, m in zip(ids, metas):
                        if m.get("result"):
                            j = json.loads(m["result"])
                            out.append({"id": i, "title": j.get("title", ""), "t": j.get("t", 0)})
                    return self._send({"sites": out})
                sid = str(body.get("id", ""))
                if not self._owned(sub, sid):
                    return self._send({"error": "الموقع ده مش بتاعك أو انتهى"}, 404)
                if act in PANEL_ACTS:
                    return self._panel(act, sid, body)
                if act == "load":
                    c = self._kv(["GET", "site:" + sid])[0].get("result")
                    if not c:
                        return self._send({"error": "الموقع انتهى"}, 404)
                    return self._send({"code": inject_cfg(c, sid), "id": sid})
                self._kv(["DEL", "site:" + sid, "sm:" + sid, "panel:" + sid, "panelprev:" + sid, "sdata:" + sid, "reqs:" + sid], ["LREM", "mysites:" + sub, "0", sid], ["LREM", "sites:list", "0", sid])
                return self._send({"ok": True})
            except Exception:
                return self._send({"error": "حصل خطأ، جرّب تاني"}, 500)
        _c, _m = gate(self.headers, "builder")
        if _c:
            return self._send({"error": _m, "login": _c == 401}, _c)
        if not os.environ.get("GEMINI_API_KEY"):
            return self._send({"error": "مفتاح GEMINI_API_KEY مش متظبط على السيرفر"}, 500)
        try:
            sub = session_user(self.headers)["sub"]
            desc = str(body.get("description", "")).strip()
            if not desc:
                return self._send({"error": "اكتب وصف الأول"}, 400)
            sid_edit = str(body.get("id", "") or "")
            editing = bool(sid_edit) and self._owned(sub, sid_edit)
            if not editing:
                cnt = int(self._kv(["LLEN", "mysites:" + sub])[0].get("result") or 0)
                if cnt >= 10:
                    return self._send({"error": "وصلت 10 مواقع. امسح موقع قديم من «مواقعي» الأول."}, 400)
            cin = str(body.get("code", ""))
            cin = re.sub(r'<script id="alrayan-ai-cfg">.*?</script>', "", cin, flags=re.S)
            cin = re.sub(r"<!--alrayan-brand-->.*?<!--/alrayan-brand-->", "", cin, flags=re.S)
            code = gen(desc, cin)
            log_event("build", desc)
            if editing:
                self._kv(["SET", "site:" + sid_edit, code, "EX", str(TTL)])
                sid = sid_edit
            else:
                sid = store(code, sub, desc)
            self._send({"code": inject_cfg(code, sid) if sid else code, "id": sid})
        except urllib.error.HTTPError as e:
            self._send({"error": "خطأ من خدمة الذكاء الاصطناعي (%s)" % e.code}, 502)
        except Exception:
            self._send({"error": "حصل خطأ أو الطلب أخد وقت طويل، جرّب وصف أبسط"}, 500)
