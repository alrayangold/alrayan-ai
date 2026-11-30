import json, os, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler

SYSTEM = ("أنت «الريان AI»، المساعد الذكي لوكالة الريان جولد بلس بإشراف محمد ياسر محمد. "
          "تتكلم باللهجة المصرية ببساطة وبشكل ودود، وتشرح خطوة بخطوة، "
          "ولا تخترع معلومات، وتقول بصراحة لو مش عارف. "
          "تساعد في البرمجة والتصميم والكتابة والدراسة وحل المشكلات.")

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


def ask(history):
    key = os.environ.get("GEMINI_API_KEY", "")
    model = os.environ.get("MODEL", "gemini-2.0-flash")
    url = "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent?key=%s" % (model, key)
    contents = [{"role": "user" if m["role"] == "user" else "model",
                 "parts": [{"text": str(m["text"])[:4000]}]} for m in history[-20:]]
    payload = {"system_instruction": {"parts": [{"text": SYSTEM}]}, "contents": contents}
    req = urllib.request.Request(url, json.dumps(payload).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=50) as r:
        data = json.load(r)
    return data["candidates"][0]["content"]["parts"][0]["text"]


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
            history = json.loads(self.rfile.read(n))["history"]
            reply = ask(history)
            try:
                log_event("chat", str(history[-1]["text"]))
            except Exception:
                pass
            self._send({"reply": reply})
        except urllib.error.HTTPError as e:
            self._send({"error": "خطأ من خدمة الذكاء الاصطناعي (%s)" % e.code}, 502)
        except Exception:
            self._send({"error": "حصل خطأ، جرّب تاني"}, 500)
