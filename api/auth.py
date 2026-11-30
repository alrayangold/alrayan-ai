import json, os, secrets, time, urllib.request, urllib.parse
from http.server import BaseHTTPRequestHandler

CLIENT_ID = "994904173570-tk9i1g4conf9mphvggo80c5fpi2j5jo0.apps.googleusercontent.com"


def kv(*cmds):
    url, tok = os.environ.get("KV_REST_API_URL"), os.environ.get("KV_REST_API_TOKEN")
    if not url or not tok:
        return None
    req = urllib.request.Request(url.rstrip("/") + "/pipeline", json.dumps(list(cmds)).encode(),
                                 {"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=4) as r:
        return json.load(r)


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
        try:
            n = int(self.headers.get("Content-Length", 0))
            cred = str(json.loads(self.rfile.read(n)).get("credential", ""))
            if not cred or len(cred) > 4000:
                return self._send({"error": "bad request"}, 400)
            with urllib.request.urlopen("https://oauth2.googleapis.com/tokeninfo?id_token=" + urllib.parse.quote(cred), timeout=6) as r:
                info = json.load(r)
        except Exception:
            return self._send({"error": "تسجيل الدخول فشل، جرّب تاني"}, 401)
        ok = (info.get("aud") == CLIENT_ID and info.get("iss") in ("accounts.google.com", "https://accounts.google.com")
              and str(info.get("email_verified")).lower() == "true" and int(info.get("exp", 0)) > time.time())
        if not ok or not info.get("sub"):
            return self._send({"error": "تسجيل الدخول مش صالح"}, 401)
        user = {"sub": info["sub"], "email": info.get("email", ""), "name": info.get("name") or info.get("email", ""),
                "picture": info.get("picture", "")}
        token = secrets.token_urlsafe(32)
        try:
            kv(["SET", "sess:" + token, json.dumps(user, ensure_ascii=False), "EX", "2592000"],
               ["INCR", "stat:login"])
        except Exception:
            return self._send({"error": "التخزين مش شغال"}, 503)
        self._send({"token": token, "name": user["name"], "email": user["email"], "picture": user["picture"]})
