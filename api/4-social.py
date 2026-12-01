import json, os, hmac, time, re, secrets, urllib.request
from http.server import BaseHTTPRequestHandler

PLATFORMS = ["youtube", "instagram", "facebook", "tiktok", "x"]


def kv(*cmds):
    url, tok = os.environ.get("KV_REST_API_URL"), os.environ.get("KV_REST_API_TOKEN")
    if not url or not tok:
        return None
    try:
        req = urllib.request.Request(url.rstrip("/") + "/pipeline", json.dumps(list(cmds)).encode(),
                                     {"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=8) as r:
            return json.load(r)
    except Exception:
        return None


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
            if n > 60000:
                return self._send({"error": "too large"}, 413)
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
        act = body.get("action", "list")
        try:
            if act == "list":
                raw = (kv(["HGETALL", "social:posts"]) or [{}])[0].get("result") or []
                posts = []
                for i in range(0, len(raw), 2):
                    try:
                        posts.append(json.loads(raw[i + 1]))
                    except Exception:
                        pass
                posts.sort(key=lambda p: (p.get("when") or 9999999999, p.get("created", 0)))
                return self._send({"posts": posts})
            if act == "save":
                p = body.get("post") or {}
                pid = str(p.get("id") or "")
                if not re.fullmatch(r"[0-9a-f]{8}", pid):
                    if int((kv(["HLEN", "social:posts"]) or [{}])[0].get("result") or 0) >= 300:
                        return self._send({"error": "max 300 posts"}, 400)
                    pid = secrets.token_hex(4)
                video = str(p.get("video", "")).strip()[:500]
                if video and not video.startswith("https://"):
                    return self._send({"error": "video link must start with https://"}, 400)
                plats = [x for x in (p.get("platforms") or []) if x in PLATFORMS]
                done = {k: bool(v) for k, v in (p.get("done") or {}).items() if k in PLATFORMS}
                rec = {"id": pid, "title": str(p.get("title", "")).strip()[:100], "text": str(p.get("text", "")).strip()[:5000],
                       "tags": str(p.get("tags", "")).strip()[:500], "video": video, "platforms": plats, "done": done,
                       "when": int(p["when"]) if p.get("when") else None, "created": int(p.get("created") or time.time())}
                if not rec["title"] and not rec["text"]:
                    return self._send({"error": "write a title or text"}, 400)
                kv(["HSET", "social:posts", pid, json.dumps(rec, ensure_ascii=False)])
                return self._send({"ok": True, "id": pid})
            if act == "del":
                pid = str(body.get("id", ""))
                if re.fullmatch(r"[0-9a-f]{8}", pid):
                    kv(["HDEL", "social:posts", pid])
                return self._send({"ok": True})
        except Exception:
            return self._send({"error": "server error"}, 500)
        return self._send({"error": "unknown action"}, 400)
