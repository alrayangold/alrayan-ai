import json, os, re, time, urllib.request, hmac, hashlib, base64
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


VID_CAP = 5


def _blob_env():
    tok = os.environ.get("BLOB_READ_WRITE_TOKEN", "")
    store = ""
    if tok:
        parts = tok.split("_")
        if len(parts) > 3:
            store = parts[3]
    return tok, store or os.environ.get("BLOB_STORE_ID", "")


def blob_client_token(pathname, max_bytes):
    tok, store = _blob_env()
    payload = base64.b64encode(json.dumps({
        "pathname": pathname,
        "validUntil": int(time.time() * 1000) + 3600000,
        "allowedContentTypes": ["video/mp4", "video/webm"],
        "maximumSizeInBytes": max_bytes,
        "allowOverwrite": False,
        "addRandomSuffix": False,
    }, separators=(",", ":")).encode()).decode()
    sig = hmac.new(tok.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return "vercel_blob_client_%s_%s" % (store, base64.b64encode((sig + "." + payload).encode()).decode())


def blob_delete(urls):
    tok, store = _blob_env()
    req = urllib.request.Request("https://vercel.com/api/blob/delete",
                                 json.dumps({"urls": urls}).encode(),
                                 {"Authorization": "Bearer " + tok, "x-api-version": "13",
                                  "x-vercel-blob-store-id": store, "Content-Type": "application/json"},
                                 method="POST")
    with urllib.request.urlopen(req, timeout=8) as r:
        r.read()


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
            m = re.search(r"(?:^|;\s*)sid=([A-Za-z0-9_-]{20,64})", self.headers.get("Cookie", ""))
            s = kv(["GET", "sess:" + m.group(1)])[0].get("result") if m else None
            if not s:
                return self._send({"error": "auth"}, 401)
            sub = json.loads(s)["sub"]
            act0 = body.get("action")
            if act0 == "vidtok":
                ext = str(body.get("ext", "mp4"))
                if ext not in ("mp4", "webm"):
                    return self._send({"error": "bad ext"}, 400)
                try:
                    size = int(body.get("size", 0))
                except Exception:
                    size = 0
                if size <= 0 or size > 83886080:
                    return self._send({"error": "bad size"}, 400)
                tokv, store = _blob_env()
                if not tokv:
                    return self._send({"error": "storage off"}, 503)
                pathname = "vid/%s/%s.%s" % (sub, os.urandom(6).hex(), ext)
                return self._send({"clientToken": blob_client_token(pathname, size + 4096),
                                   "storeId": store, "pathname": pathname})
            if act0 == "vidreg":
                pathname = str(body.get("pathname", ""))[:200]
                if not pathname.startswith("vid/" + sub + "/"):
                    return self._send({"error": "forbidden"}, 403)
                item = json.dumps({"pathname": pathname,
                                   "url": str(body.get("url", ""))[:400],
                                   "downloadUrl": str(body.get("downloadUrl", ""))[:400],
                                   "title": str(body.get("title", ""))[:120],
                                   "size": int(body.get("size", 0) or 0),
                                   "ext": str(body.get("ext", "mp4"))[:8],
                                   "ts": int(time.time())}, ensure_ascii=False)
                kv(["LPUSH", "vids:" + sub, item])
                lst = kv(["LRANGE", "vids:" + sub, "0", "-1"])[0].get("result") or []
                if len(lst) > VID_CAP:
                    urls = []
                    for o in lst[VID_CAP:]:
                        try:
                            u = json.loads(o).get("url")
                            if u:
                                urls.append(u)
                        except Exception:
                            pass
                    if urls:
                        try:
                            blob_delete(urls)
                        except Exception:
                            pass
                    kv(["LTRIM", "vids:" + sub, "0", str(VID_CAP - 1)])
                return self._send({"ok": True, "cap": VID_CAP})
            if act0 == "vlist":
                lst = kv(["LRANGE", "vids:" + sub, "0", "-1"])[0].get("result") or []
                out = []
                for o in lst:
                    try:
                        out.append(json.loads(o))
                    except Exception:
                        pass
                return self._send({"items": out, "cap": VID_CAP})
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
