import json, os, re, time, urllib.request, hmac, hashlib, base64
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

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


def _store_from(tok, fallback_env):
    parts = tok.split("_")
    return parts[3] if len(parts) > 4 else os.environ.get(fallback_env, "")


def _creds(url=""):
    """Private MEDIA store for new uploads and private blob URLs;
    old public store for legacy public blob URLs. The store segment Vercel
    expects in client tokens and blob URL hosts is the token's 4th part
    (bare id, e.g. 8Q3AJy1TTVGNctpw), not the dashboard store_... id."""
    mtok = os.environ.get("MEDIA_READ_WRITE_TOKEN", "")
    if mtok and (".private.blob." in url or not url):
        return mtok, _store_from(mtok, "MEDIA_STORE_ID"), "private"
    tok = os.environ.get("BLOB_READ_WRITE_TOKEN", "")
    return tok, _store_from(tok, "BLOB_STORE_ID"), "public"


def blob_client_token(pathname, max_bytes):
    tok, store, _access = _creds()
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
    for u in (urls or []):
        req = urllib.request.Request("https://vercel.com/api/blob/delete",
                                     json.dumps({"urls": [u]}).encode(),
                                     {"Authorization": "Bearer " + _creds(u)[0], "x-api-version": "12",
                                      "Content-Type": "application/json"},
                                     method="POST")
        try:
            urllib.request.urlopen(req, timeout=15).read()
        except Exception:
            pass


def blob_get(url, rng=None):
    h = {"Authorization": "Bearer " + _creds(url)[0]}
    if rng:
        h["Range"] = rng
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=50) as r:
        return r.status, r.headers, r.read()


class handler(BaseHTTPRequestHandler):
    def _send(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        q = parse_qs(urlparse(self.path).query)
        vid = (q.get("vid") or [""])[0]
        dl = (q.get("dl") or [""])[0] == "1"
        m = re.search(r"(?:^|;\s*)sid=([A-Za-z0-9_-]{20,64})", self.headers.get("Cookie", ""))
        try:
            s = kv(["GET", "sess:" + m.group(1)])[0].get("result") if m else None
        except Exception:
            s = None
        if not s or not re.fullmatch(r"[0-9a-f]{12}", vid):
            return self._send({"error": "not found"}, 404)
        sub = json.loads(s)["sub"]
        item = None
        try:
            lst = kv(["LRANGE", "vids:" + sub, "0", "-1"])[0].get("result") or []
            for o in lst:
                j = json.loads(o)
                if j.get("pathname", "").rsplit("/", 1)[-1].split(".")[0] == vid:
                    item = j
                    break
        except Exception:
            pass
        if not item:
            return self._send({"error": "not found"}, 404)
        if not item.get("priv"):
            self.send_response(302)
            self.send_header("Location", item.get("url", ""))
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        try:
            status, hdrs, data = blob_get(item.get("url", ""), self.headers.get("Range"))
        except Exception:
            return self._send({"error": "unavailable"}, 502)
        self.send_response(status)
        self.send_header("Content-Type", "video/" + (item.get("ext") or "mp4"))
        cl = hdrs.get("Content-Length")
        for h in ("Content-Range", "Accept-Ranges"):
            v = hdrs.get(h)
            if v:
                self.send_header(h, v)
        self.send_header("Content-Length", cl if cl else str(len(data)))
        if dl:
            self.send_header("Content-Disposition", 'attachment; filename="alrayan-video.%s"' % (item.get("ext") or "mp4"))
        self.send_header("Cache-Control", "private, max-age=3600")
        self.end_headers()
        self.wfile.write(data)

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
                tokv, store, access = _creds()
                if not tokv:
                    return self._send({"error": "storage off"}, 503)
                pathname = "vid/%s/%s.%s" % (sub, os.urandom(6).hex(), ext)
                return self._send({"clientToken": blob_client_token(pathname, size + 4096),
                                   "storeId": store, "pathname": pathname, "access": access})
            if act0 == "vidreg":
                pathname = str(body.get("pathname", ""))[:200]
                if not pathname.startswith("vid/" + sub + "/"):
                    return self._send({"error": "forbidden"}, 403)
                vid = pathname.rsplit("/", 1)[-1].split(".")[0]
                _t, store, access = _creds()
                priv = access == "private"
                u_cli = str(body.get("url", ""))[:400]
                if priv and ".private.blob.vercel-storage.com/" + pathname in u_cli:
                    url = u_cli
                elif priv:
                    url = "https://%s.private.blob.vercel-storage.com/%s" % (store.lower(), pathname)
                else:
                    url = u_cli
                item = json.dumps({"id": vid, "pathname": pathname,
                                   "url": url,
                                   "title": str(body.get("title", ""))[:120],
                                   "size": int(body.get("size", 0) or 0),
                                   "ext": str(body.get("ext", "mp4"))[:8],
                                   "priv": priv,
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
                return self._send({"ok": True, "cap": VID_CAP, "id": vid, "priv": priv})
            if act0 == "vlist":
                lst = kv(["LRANGE", "vids:" + sub, "0", "-1"])[0].get("result") or []
                out = []
                for o in lst:
                    try:
                        j = json.loads(o)
                    except Exception:
                        continue
                    if j.get("priv"):
                        vid = j.get("id") or j.get("pathname", "").rsplit("/", 1)[-1].split(".")[0]
                        out.append({"id": vid,
                                    "src": "/api/history?vid=" + vid,
                                    "dl": "/api/history?vid=" + vid + "&dl=1",
                                    "title": j.get("title", ""), "size": j.get("size", 0),
                                    "ext": j.get("ext", "mp4"), "ts": j.get("ts", 0), "priv": True})
                    else:
                        out.append({"url": j.get("url", ""),
                                    "downloadUrl": j.get("downloadUrl") or j.get("url", ""),
                                    "title": j.get("title", ""), "size": j.get("size", 0),
                                    "ext": j.get("ext", "mp4"), "ts": j.get("ts", 0)})
                return self._send({"items": out, "cap": VID_CAP})
            if act0 == "report":
                txt = str(body.get("text", "")).strip()[:2000]
                if not txt:
                    return self._send({"error": "empty"}, 400)
                item = json.dumps({"sub": sub, "kind": str(body.get("kind", "problem"))[:20], "text": txt,
                                   "page": str(body.get("page", ""))[:160], "ua": str(body.get("ua", ""))[:220],
                                   "ctx": str(body.get("ctx", ""))[:1500], "ts": int(time.time())}, ensure_ascii=False)
                kv(["LPUSH", "reports", item], ["LTRIM", "reports", "0", "499"])
                return self._send({"ok": True})
            if act0 == "survey":
                try:
                    score = max(1, min(5, int(body.get("score"))))
                except Exception:
                    return self._send({"error": "bad score"}, 400)
                item = json.dumps({"sub": sub, "score": score, "text": str(body.get("text", ""))[:600],
                                   "ts": int(time.time())}, ensure_ascii=False)
                kv(["LPUSH", "survey", item], ["LTRIM", "survey", "0", "999"])
                return self._send({"ok": True})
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
