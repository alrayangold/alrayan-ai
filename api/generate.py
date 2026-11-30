import json, os, re, secrets, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler

SYSTEM = ("You are an expert front-end developer. Given a description (usually Arabic), produce ONE complete, "
          "self-contained HTML file (inline CSS and JavaScript, no build step, no external API keys; CDN libraries "
          "allowed only if really needed). Make it responsive, mobile-first, polished and modern. If the description is in "
          "Arabic use lang=ar dir=rtl and Arabic text. If the user gives an existing code and an edit request, return the full "
          "updated file. Output ONLY the HTML code, starting with <!DOCTYPE html>, no explanations, no markdown fences.")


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


class handler(BaseHTTPRequestHandler):
    def _send(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):
        if not session_user(self.headers):
            return self._send({"error": "لازم تسجّل دخول الأول", "login": True}, 401)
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
            self._send({"code": code, "id": store(code)})
        except urllib.error.HTTPError as e:
            self._send({"error": "خطأ من خدمة الذكاء الاصطناعي (%s)" % e.code}, 502)
        except Exception:
            self._send({"error": "حصل خطأ أو الطلب أخد وقت طويل، جرّب وصف أبسط"}, 500)
