import json, os, hmac, urllib.request
from http.server import BaseHTTPRequestHandler


def kv(*cmds):
    url, tok = os.environ.get("KV_REST_API_URL"), os.environ.get("KV_REST_API_TOKEN")
    if not url or not tok:
        return None
    try:
        req = urllib.request.Request(url.rstrip("/") + "/pipeline", json.dumps(list(cmds)).encode(),
                                     {"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=4) as r:
            return json.load(r)
    except Exception:
        return None


def ping_gemini():
    key = os.environ.get("GEMINI_API_KEY", "")
    if not key:
        return "no key"
    model = os.environ.get("MODEL", "gemini-3.1-flash-lite")
    try:
        url = "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent?key=%s" % (model, key)
        payload = {"contents": [{"role": "user", "parts": [{"text": "ping"}]}]}
        req = urllib.request.Request(url, json.dumps(payload).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=8):
            return "ok"
    except Exception as e:
        return "error %s" % getattr(e, "code", "")


class handler(BaseHTTPRequestHandler):
    def _send(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):
        admin = os.environ.get("ADMIN_PASSWORD", "")
        if not admin:
            return self._send({"error": "admin not configured"}, 503)
        try:
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(n))
            pw = str(body.get("password", ""))
            user = str(body.get("username", ""))
        except Exception:
            return self._send({"error": "bad request"}, 400)
        fails = kv(["GET", "admin:fail"])
        try:
            if fails and int(fails[0].get("result") or 0) >= 10:
                return self._send({"error": "too many attempts, try again in 15 minutes"}, 429)
        except Exception:
            pass
        ok_pw = hmac.compare_digest(pw.encode(), admin.encode())
        ok_user = hmac.compare_digest(user.encode(), os.environ.get("ADMIN_USER", "mm").encode())
        if not (ok_pw and ok_user):
            kv(["INCR", "admin:fail"], ["EXPIRE", "admin:fail", "900"])
            return self._send({"error": "wrong username or password"}, 401)
        import time
        days = [time.strftime("%Y-%m-%d", time.gmtime(time.time() - 86400 * i)) for i in range(7)]
        cmds = [["GET", "stat:" + k] for k in ("chat", "image", "voice")]
        cmds += [["GET", "stat:chat:" + d] for d in days]
        cmds += [["LRANGE", "recent:chat", "0", "19"], ["LRANGE", "recent:image", "0", "19"]]
        res = kv(*cmds)
        out = {"storage": res is not None, "gemini": ping_gemini(),
               "model": os.environ.get("MODEL", "gemini-3.1-flash-lite")}
        if res:
            g = lambda i: res[i].get("result")
            out["totals"] = {"chat": int(g(0) or 0), "image": int(g(1) or 0), "voice": int(g(2) or 0)}
            out["days"] = [{"day": d, "chat": int(g(3 + i) or 0)} for i, d in enumerate(days)]
            out["recent_chat"] = [json.loads(x) for x in (g(10) or [])]
            out["recent_image"] = [json.loads(x) for x in (g(11) or [])]
        self._send(out)
