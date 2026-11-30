import json, os, re, time, urllib.request
from http.server import BaseHTTPRequestHandler

MAX_CONVS = 50
MAX_MSGS = 60


def kv(*cmds):
    url, tok = os.environ.get("KV_REST_API_URL"), os.environ.get("KV_REST_API_TOKEN")
    if not url or not tok:
        raise RuntimeError("no kv")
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
            if n > 300000:
                return self._send({"error": "too big"}, 413)
            body = json.loads(self.rfile.read(n))
            token = str(body.get("token", ""))
            if not re.fullmatch(r"[A-Za-z0-9_-]{20,64}", token):
                return self._send({"error": "auth"}, 401)
            s = kv(["GET", "sess:" + token])[0].get("result")
            if not s:
                return self._send({"error": "auth"}, 401)
            sub = json.loads(s)["sub"]
            meta, data = "hmeta:" + sub, "hdata:" + sub
            act = body.get("action")
            cid = str(body.get("id", ""))
            if act != "list" and not re.fullmatch(r"[A-Za-z0-9]{6,24}", cid):
                return self._send({"error": "bad id"}, 400)
            if act == "list":
                m = kv(["HGETALL", meta])[0].get("result") or []
                items = []
                for i in range(0, len(m) - 1, 2):
                    try:
                        j = json.loads(m[i + 1]); items.append({"id": m[i], "title": j.get("title", ""), "ts": j.get("ts", 0)})
                    except Exception:
                        pass
                items.sort(key=lambda x: -x["ts"])
                return self._send({"items": items[:MAX_CONVS]})
            if act == "get":
                d = kv(["HGET", data, cid])[0].get("result")
                return self._send({"messages": json.loads(d) if d else []})
            if act == "delete":
                kv(["HDEL", meta, cid], ["HDEL", data, cid])
                return self._send({"ok": True})
            if act == "save":
                msgs = [{"role": "user" if m.get("role") == "user" else "model", "text": str(m.get("text", ""))[:4000]}
                        for m in (body.get("messages") or [])[-MAX_MSGS:]]
                title = str(body.get("title", ""))[:60]
                kv(["HSET", meta, cid, json.dumps({"title": title, "ts": int(time.time())}, ensure_ascii=False)],
                   ["HSET", data, cid, json.dumps(msgs, ensure_ascii=False)],
                   ["EXPIRE", meta, "31536000"], ["EXPIRE", data, "31536000"])
                cnt = kv(["HLEN", meta])[0].get("result") or 0
                if int(cnt) > MAX_CONVS:
                    m = kv(["HGETALL", meta])[0].get("result") or []
                    rows = sorted(((json.loads(m[i + 1]).get("ts", 0), m[i]) for i in range(0, len(m) - 1, 2)))
                    for _, old in rows[:int(cnt) - MAX_CONVS]:
                        kv(["HDEL", meta, old], ["HDEL", data, old])
                return self._send({"ok": True})
            return self._send({"error": "bad action"}, 400)
        except Exception:
            return self._send({"error": "server"}, 500)
