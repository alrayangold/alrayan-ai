import base64, json, os, re, secrets, time, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, quote

MAX_PER_USER = 30            # oldest is removed automatically
MAX_BYTES = 400000           # per image
GLOBAL_BYTES = 900 * 1024 * 1024
API = "https://vercel.com/api/blob/"


def kv(*cmds):
    url, tok = os.environ.get("KV_REST_API_URL"), os.environ.get("KV_REST_API_TOKEN")
    req = urllib.request.Request(url.rstrip("/") + "/pipeline", json.dumps(list(cmds)).encode(),
                                 {"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.load(r)


def session(headers):
    m = re.search(r"(?:^|;\s*)sid=([A-Za-z0-9_-]{20,64})", headers.get("Cookie", ""))
    if not m:
        return None
    try:
        s = kv(["GET", "sess:" + m.group(1)])[0].get("result")
        j = json.loads(s) if s else None
        if not j or not j.get("sub") or not j.get("u"):
            return None
        if not int(kv(["EXISTS", "user:" + j["u"]])[0].get("result") or 0):
            return None
        return j
    except Exception:
        return None


def _creds(url=""):
    """Pick the Blob store credentials: private MEDIA store for new uploads and private
    blob URLs, the old public store for legacy public blob URLs."""
    mtok = os.environ.get("MEDIA_READ_WRITE_TOKEN", "")
    if mtok and (".private.blob." in url or not url):
        return mtok, os.environ.get("MEDIA_STORE_ID", ""), "private"
    tok = os.environ.get("BLOB_READ_WRITE_TOKEN", "")
    store = tok.split("_")[3] if tok.count("_") >= 4 else os.environ.get("BLOB_STORE_ID", "")
    return tok, store, "public"


def blob_put(path, data):
    tok, store, access = _creds()
    path = path.rsplit("/", 1)[0] + "/" + secrets.token_hex(8) + ".jpg"
    req = urllib.request.Request(API + "?pathname=" + quote(path, safe=""), data, {
        "authorization": "Bearer " + tok, "x-api-version": "13",
        "x-vercel-blob-store-id": store, "x-api-blob-request-id": store + ":imgs",
        "x-api-blob-request-attempt": "0", "x-vercel-blob-access": access,
        "x-content-type": "image/jpeg", "x-content-length": str(len(data))}, method="PUT")
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def blob_get(url):
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + _creds(url)[0]})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


def blob_delete(urls):
    for u in (urls or []):
        req = urllib.request.Request(API + "delete", json.dumps({"urls": [u]}).encode(), {
            "Authorization": "Bearer " + _creds(u)[0], "x-api-version": "12",
            "Content-Type": "application/json"}, method="POST")
        try:
            urllib.request.urlopen(req, timeout=15).read()
        except Exception:
            pass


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
        s = session(self.headers)
        iid = (parse_qs(urlparse(self.path).query).get("id") or [""])[0]
        if not s or not re.fullmatch(r"[0-9a-f]{16}", iid):
            return self._send({"error": "not found"}, 404)
        try:
            meta = kv(["HGET", "imgs:" + s["sub"], iid])[0].get("result")
            if not meta:
                return self._send({"error": "not found"}, 404)
            data = blob_get(json.loads(meta)["url"])
        except Exception:
            return self._send({"error": "unavailable"}, 502)
        self.send_response(200)
        self.send_header("Content-Type", "image/jpeg")
        self.send_header("Cache-Control", "private, max-age=86400")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        s = session(self.headers)
        if not s:
            return self._send({"error": "لازم تسجّل دخول الأول", "login": True}, 401)
        if not (os.environ.get("MEDIA_READ_WRITE_TOKEN") or os.environ.get("BLOB_READ_WRITE_TOKEN")):
            return self._send({"error": "تخزين الصور مش متفعّل"}, 503)
        sub = s["sub"]
        try:
            n = int(self.headers.get("Content-Length", 0))
            if n > 700000:
                return self._send({"error": "الصورة كبيرة"}, 413)
            body = json.loads(self.rfile.read(n))
            act = body.get("action")
            if act == "save":
                data = base64.b64decode(str(body.get("data", "")), validate=True)
                if len(data) > MAX_BYTES or len(data) < 500 or data[:3] != b"\xff\xd8\xff":
                    return self._send({"error": "صيغة الصورة غير مناسبة"}, 400)
                r = kv(["INCR", "rl:imgsave:" + sub], ["EXPIRE", "rl:imgsave:" + sub, "3600", "NX"], ["GET", "stat:imgbytes"])
                if int(r[0]["result"]) > 40:
                    return self._send({"error": "حفظ كتير في وقت قصير، جرّب بعد شوية"}, 429)
                if int(r[2].get("result") or 0) + len(data) > GLOBAL_BYTES:
                    return self._send({"error": "مساحة تخزين الصور اتملت، الصورة اتعرضت بس مش محفوظة"}, 507)
                res = blob_put("u/%s/img.jpg" % sub, data)
                iid = secrets.token_hex(8)
                meta = {"url": res["url"], "t": int(time.time()), "q": str(body.get("prompt", ""))[:200], "n": len(data)}
                kv(["HSET", "imgs:" + sub, iid, json.dumps(meta, ensure_ascii=False)], ["INCRBY", "stat:imgbytes", str(len(data))])
                allm = kv(["HGETALL", "imgs:" + sub])[0].get("result") or []
                items = sorted(((allm[i], json.loads(allm[i + 1])) for i in range(0, len(allm), 2)), key=lambda x: x[1]["t"])
                old = items[:-MAX_PER_USER] if len(items) > MAX_PER_USER else []
                if old:
                    blob_delete([m["url"] for _, m in old])
                    kv(["HDEL", "imgs:" + sub] + [k for k, _ in old], ["DECRBY", "stat:imgbytes", str(sum(m.get("n", 0) for _, m in old))])
                return self._send({"id": iid})
            if act == "list":
                allm = kv(["HGETALL", "imgs:" + sub])[0].get("result") or []
                items = []
                for i in range(0, len(allm) - 1, 2):
                    try:
                        mj = json.loads(allm[i + 1])
                        items.append({"id": allm[i], "url": "/api/imgs?id=" + allm[i], "t": mj.get("t", 0), "q": mj.get("q", "")})
                    except Exception:
                        pass
                items.sort(key=lambda x: x["t"], reverse=True)
                return self._send({"items": items})
            if act == "delete":
                iid = str(body.get("id", ""))
                if not re.fullmatch(r"[0-9a-f]{16}", iid):
                    return self._send({"error": "bad id"}, 400)
                m = kv(["HGET", "imgs:" + sub, iid])[0].get("result")
                if m:
                    mj = json.loads(m)
                    blob_delete([mj["url"]])
                    kv(["HDEL", "imgs:" + sub, iid], ["DECRBY", "stat:imgbytes", str(mj.get("n", 0))])
                return self._send({"ok": True})
            return self._send({"error": "bad action"}, 400)
        except urllib.error.HTTPError as e:
            return self._send({"error": "تخزين الصور رفض الطلب (%s)" % e.code}, 502)
        except Exception:
            return self._send({"error": "حصل خطأ في حفظ الصورة"}, 500)
