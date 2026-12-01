import json, os, re, time, base64, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlsplit

TTL = 86400000  # 1000 days, like the sites themselves
MAX_REQS = 50
VAPID_PUB = "BLQd8yn5mhJTsAnTvsm_3Vz6pSZ7oilKFtXoBTEYKOCvSD6ao7emOvnBeTJRez4SnTROOMgczFtKQVUoRObmssU"
VAPID_SUB = "https://alrayan-ai.vercel.app/"


def _kv(*cmds):
    url, tok = os.environ.get("KV_REST_API_URL"), os.environ.get("KV_REST_API_TOKEN")
    if not url or not tok:
        raise RuntimeError("no kv")
    req = urllib.request.Request(url.rstrip("/") + "/pipeline", json.dumps(list(cmds)).encode(),
                                 {"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=4) as r:
        return json.load(r)


def _b64d(s):
    s += "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode(s.encode())


def _b64e(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def session_user(headers):
    m = re.search(r"(?:^|;\s*)sid=([A-Za-z0-9_-]{20,64})", headers.get("Cookie", ""))
    if not m:
        return None
    try:
        s = _kv(["GET", "sess:" + m.group(1)])[0].get("result")
        return json.loads(s) if s else None
    except Exception:
        return None


def send_push(sub, payload):
    """One Web Push message (RFC 8291 aes128gcm + RFC 8292 VAPID). Returns http status or 'err'."""
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    ep = str(sub.get("endpoint", ""))
    keys = sub.get("keys") or {}
    try:
        ua_pub, auth = _b64d(str(keys.get("p256dh", ""))), _b64d(str(keys.get("auth", "")))
    except Exception:
        return "bad"
    if not ep.startswith("https://") or len(ua_pub) != 65 or not 12 <= len(auth) <= 32:
        return "bad"
    priv = os.environ.get("VAPID_PRIV", "")
    if not priv:
        return "nokey"
    try:
        vk = ec.derive_private_key(int.from_bytes(_b64d(priv), "big"), ec.SECP256R1())
        sp = urlsplit(ep)
        now = int(time.time())
        h = _b64e(b'{"typ":"JWT","alg":"ES256"}')
        c = _b64e(json.dumps({"aud": "%s://%s" % (sp.scheme, sp.netloc), "exp": now + 43200,
                              "sub": VAPID_SUB}, separators=(",", ":")).encode())
        si = h + "." + c
        r, s = decode_dss_signature(vk.sign(si.encode(), ec.ECDSA(hashes.SHA256())))
        jwt = si + "." + _b64e(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
        uak = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_pub)
        esk = ec.generate_private_key(ec.SECP256R1())
        es_pub = esk.public_key().public_bytes(serialization.Encoding.X962,
                                               serialization.PublicFormat.UncompressedPoint)
        secret = esk.exchange(ec.ECDH(), uak)
        ikm = HKDF(algorithm=hashes.SHA256(), length=32, salt=auth,
                   info=b"WebPush: info\x00" + ua_pub + es_pub).derive(secret)
        salt = os.urandom(16)
        cek = HKDF(algorithm=hashes.SHA256(), length=16, salt=salt,
                   info=b"Content-Encoding: aes128gcm\x00").derive(ikm)
        nonce = HKDF(algorithm=hashes.SHA256(), length=12, salt=salt,
                     info=b"Content-Encoding: nonce\x00").derive(ikm)
        ct = AESGCM(cek).encrypt(nonce, json.dumps(payload, ensure_ascii=False).encode() + b"\x02", b"")
        body = salt + (4096).to_bytes(4, "big") + bytes([len(es_pub)]) + es_pub + ct
        req = urllib.request.Request(ep, body, {
            "Authorization": "vapid t=%s, k=%s" % (jwt, VAPID_PUB),
            "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream", "TTL": "86400"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            return resp.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return "err"


def notify_owner(sid, title, body, url):
    """Push to every subscription of the site's owner. Returns (sent, gone)."""
    sent = gone = 0
    try:
        m = _kv(["GET", "sm:" + sid])[0].get("result")
        if not m:
            return 0, 0
        sub = json.loads(m).get("sub")
        if not sub:
            return 0, 0
        subs = _kv(["LRANGE", "pushsubs:" + sub, "0", "9"])[0].get("result") or []
        keep = []
        for sj in subs:
            try:
                so = json.loads(sj)
            except Exception:
                continue
            rc = send_push(so, {"title": title, "body": body, "url": url})
            if rc in (404, 410):
                gone += 1
                continue
            if rc == 201:
                sent += 1
            keep.append(sj)
        if len(keep) != len(subs):
            _kv(["DEL", "pushsubs:" + sub] + ([["RPUSH", "pushsubs:" + sub] + keep] if keep else []))
        return sent, gone
    except Exception:
        return sent, gone


class handler(BaseHTTPRequestHandler):
    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Max-Age", "86400")

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _send(self, obj, code=200, cors=False):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        if cors:
            self._cors()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _owner(self, sid):
        s = session_user(self.headers)
        if not s or not s.get("sub"):
            return None, ({"error": "لازم تسجّل دخول الأول", "login": True}, 401)
        if not re.fullmatch(r"[A-Za-z0-9]{4,20}", sid or ""):
            return None, ({"error": "الموقع ده مش بتاعك أو انتهى"}, 404)
        try:
            m = _kv(["GET", "sm:" + sid])[0].get("result")
        except Exception:
            return None, ({"error": "حصل خطأ، جرّب تاني"}, 500)
        if not m or json.loads(m).get("sub") != s["sub"]:
            return None, ({"error": "الموقع ده مش بتاعك أو انتهى"}, 404)
        return s, None

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length", 0))
            if n > 10000:
                return self._send({"error": "الطلب كبير"}, 413, True)
            body = json.loads(self.rfile.read(n))
        except Exception:
            return self._send({"error": "طلب غلط"}, 400, True)
        act = body.get("action")
        sid = str(body.get("id", body.get("site", "")))

        if act == "send":
            # public: a visitor on a generated site sends a request/message to the owner
            name = str(body.get("name", "")).strip()[:60]
            contact = str(body.get("contact", "")).strip()[:120]
            text = str(body.get("text", "")).strip()[:600]
            if not re.fullmatch(r"[A-Za-z0-9]{4,20}", sid) or not text or not name:
                return self._send({"error": "اكتب اسمك وطلبك الأول"}, 400, True)
            ip = (self.headers.get("X-Real-Ip") or self.headers.get("X-Forwarded-For", "x").split(",")[0]).strip()[:45]
            day = time.strftime("%Y-%m-%d", time.gmtime(time.time() + 7200))
            kip, ksite = "req:ip:%s:%d" % (ip, int(time.time() // 3600)), "req:site:%s:%s" % (sid, day)
            try:
                r = _kv(["EXISTS", "site:" + sid], ["INCR", kip], ["EXPIRE", kip, "7200", "NX"],
                        ["INCR", ksite], ["EXPIRE", ksite, "172800", "NX"])
                if not int(r[0].get("result") or 0):
                    return self._send({"error": "الموقع ده مش موجود"}, 404, True)
                if int(r[1]["result"]) > 30:
                    return self._send({"error": "محاولات كتير، جرّب بعد ساعة"}, 429, True)
                if int(r[3]["result"]) > 100:
                    return self._send({"error": "الموقع ده وصل الحد اليومي للطلبات"}, 429, True)
                item = json.dumps({"t": int(time.time()), "name": name, "contact": contact, "text": text},
                                  ensure_ascii=False)
                _kv(["LPUSH", "reqs:" + sid, item], ["LTRIM", "reqs:" + sid, "0", str(MAX_REQS - 1)],
                    ["EXPIRE", "reqs:" + sid, str(TTL)], ["INCR", "stat:req"])
                title = "🔔 طلب جديد من " + name[:30]
                sent, gone = notify_owner(sid, title, text[:120], "/manage?id=" + sid + "#reqs")
                return self._send({"ok": True, "pushed": sent}, 200, True)
            except Exception:
                return self._send({"error": "حصل خطأ، جرّب تاني"}, 500, True)

        if act in ("list", "del", "push_sub", "push_unsub", "push_test"):
            s, err = self._owner(sid)
            if err:
                obj, code = err
                return self._send(obj, code)
            sub = s["sub"]
            try:
                if act == "list":
                    raw = _kv(["LRANGE", "reqs:" + sid, "0", str(MAX_REQS - 1)])[0].get("result") or []
                    out = []
                    for i, x in enumerate(raw):
                        try:
                            d = json.loads(x)
                            d["i"] = i
                            out.append(d)
                        except Exception:
                            pass
                    return self._send({"requests": out})
                if act == "del":
                    i = body.get("i")
                    if not isinstance(i, int) or i < 0 or i >= MAX_REQS:
                        return self._send({"error": "طلب غلط"}, 400)
                    cur = _kv(["LINDEX", "reqs:" + sid, str(i)])[0].get("result")
                    if cur:
                        _kv(["LREM", "reqs:" + sid, "1", cur])
                    return self._send({"ok": True})
                if act == "push_sub":
                    so = body.get("subscription")
                    ep = str((so or {}).get("endpoint", ""))
                    ks = (so or {}).get("keys") or {}
                    if not ep.startswith("https://") or len(ep) > 600 or not ks.get("p256dh") or not ks.get("auth"):
                        return self._send({"error": "الاشتراك غلط"}, 400)
                    if not os.environ.get("VAPID_PRIV"):
                        return self._send({"error": "الإشعارات مش متظبطة على السيرفر دلوقتي"}, 503)
                    subs = _kv(["LRANGE", "pushsubs:" + sub, "0", "9"])[0].get("result") or []
                    keep = []
                    for x in subs:
                        try:
                            if json.loads(x).get("endpoint") != ep:
                                keep.append(x)
                        except Exception:
                            pass
                    entry = json.dumps({"endpoint": ep, "keys": {"p256dh": str(ks["p256dh"])[:200],
                                                                 "auth": str(ks["auth"])[:60]}}, ensure_ascii=False)
                    _kv(["DEL", "pushsubs:" + sub], ["RPUSH", "pushsubs:" + sub] + (keep + [entry])[-5:],
                        ["EXPIRE", "pushsubs:" + sub, str(TTL)])
                    return self._send({"ok": True})
                if act == "push_unsub":
                    ep = str(body.get("endpoint", ""))
                    subs = _kv(["LRANGE", "pushsubs:" + sub, "0", "9"])[0].get("result") or []
                    keep = [x for x in subs if json.loads(x).get("endpoint") != ep]
                    _kv(["DEL", "pushsubs:" + sub] + ([["RPUSH", "pushsubs:" + sub] + keep] if keep else []))
                    return self._send({"ok": True})
                # push_test: send a test notification to this owner's subscriptions
                subs = _kv(["LRANGE", "pushsubs:" + sub, "0", "9"])[0].get("result") or []
                if not subs:
                    return self._send({"error": "مفيش إشعارات مفعّلة، دوس «تفعيل» الأول"}, 404)
                res = []
                for x in subs:
                    try:
                        res.append(send_push(json.loads(x), {"title": "🔔 تجربة الإشعارات",
                                                             "body": "كده الإشعارات شغالة، هيوصلك كل طلب جديد على موقعك.",
                                                             "url": "/manage?id=" + sid}))
                    except Exception:
                        res.append("err")
                ok = res.count(201)
                return self._send({"ok": ok > 0, "sent": ok, "failed": len(res) - ok})
            except Exception:
                return self._send({"error": "حصل خطأ، جرّب تاني"}, 500)
        return self._send({"error": "bad action"}, 400)
