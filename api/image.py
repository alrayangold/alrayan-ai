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
        try:
            n = int(self.headers.get("Content-Length", 0))
            prompt = str(json.loads(self.rfile.read(n))["prompt"])[:1000].strip()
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
