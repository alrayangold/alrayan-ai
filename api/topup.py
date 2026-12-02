import json, os, re, time, base64, binascii, secrets, urllib.request
from http.server import BaseHTTPRequestHandler

MAX_BODY = 700000
MAX_IMG_B64 = 500000
MAX_PENDING_PER_PHONE = 3
SVCS = ("chat", "image", "builder", "voice", "pedit", "vedit", "vision")
DEFAULT_WALLET = "01092897494"


def kv(*cmds):
    url, tok = os.environ.get("KV_REST_API_URL"), os.environ.get("KV_REST_API_TOKEN")
    if not url or not tok:
        raise RuntimeError("no kv")
    req = urllib.request.Request(url.rstrip("/") + "/pipeline", json.dumps(list(cmds)).encode(),
                                 {"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.load(r)


def norm_phone(raw):
    t = str(raw).translate(str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789"))
    t = re.sub(r"[\s\-\(\)\.+]", "", t)
    if t.startswith("0020"):
        t = t[2:]
    if len(t) == 11 and t.startswith("0"):
        t = "20" + t[1:]
    elif len(t) == 10 and t.startswith("1"):
        t = "20" + t
    return "+" + t if re.fullmatch(r"201[0125]\d{8}", t) else None


def rate(key, limit, window):
    """True if over the limit."""
    r = kv(["INCR", key], ["EXPIRE", key, str(window), "NX"])
    return int(r[0].get("result") or 0) > limit


def session_user(headers):
    m = re.search(r"(?:^|;\s*)sid=([A-Za-z0-9_-]{20,64})", headers.get("Cookie", ""))
    if not m:
        return None
    try:
        s = kv(["GET", "sess:" + m.group(1)])[0].get("result")
        return json.loads(s) if s else None
    except Exception:
        return None


def get_wallet():
    try:
        c = json.loads(kv(["GET", "topcfg"])[0].get("result") or "{}")
        w = str(c.get("wallet", "")).strip()
        if re.fullmatch(r"01[0125]\d{8}", w):
            return w
    except Exception:
        pass
    return DEFAULT_WALLET


def all_pkgs(only_on=True):
    try:
        raw = kv(["HGETALL", "toppkg"])[0].get("result") or []
    except Exception:
        return []
    out = []
    for i in range(0, len(raw) - 1, 2):
        try:
            p = json.loads(raw[i + 1])
            if p.get("id") and (p.get("on") or not only_on):
                out.append(p)
        except Exception:
            pass
    out.sort(key=lambda p: p.get("price", 0))
    return out


def valid_img(img):
    """Return binary length if img is a valid small jpeg/png/webp data URL, else 0."""
    m = re.match(r"^data:image/(jpeg|png|webp);base64,([A-Za-z0-9+/=\s]+)$", img)
    if not m or len(m.group(2)) > MAX_IMG_B64:
        return 0
    try:
        head = base64.b64decode(m.group(2)[:120])
    except binascii.Error:
        return 0
    ok = head[:3] == b"\xff\xd8\xff" or head[:8] == b"\x89PNG\r\n\x1a\n" or (head[:4] == b"RIFF" and head[8:12] == b"WEBP")
    if not ok:
        return 0
    return int(len(m.group(2)) * 3 / 4)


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
            if not 0 < n <= MAX_BODY:
                return self._send({"error": "حجم الطلب كبير"}, 413)
            body = json.loads(self.rfile.read(n))
            act = body.get("action")
            ip = (self.headers.get("x-forwarded-for") or self.headers.get("x-real-ip") or "?").split(",")[0].strip()[:45]

            if act == "pkgs":
                pkgs = [{"id": p["id"], "name": p.get("name", ""), "price": p.get("price", 0),
                         "days": p.get("days", 0), "desc": p.get("desc", ""),
                         "limits": p.get("limits") or {}} for p in all_pkgs()]
                return self._send({"pkgs": pkgs, "wallet": get_wallet()})

            if act == "submit":
                pid = str(body.get("pkg", ""))
                if not re.fullmatch(r"[0-9a-f]{8}", pid):
                    return self._send({"error": "اختار باقة صحيحة"}, 400)
                pkg = next((p for p in all_pkgs() if p["id"] == pid), None)
                if not pkg:
                    return self._send({"error": "الباقة دي مش متاحة دلوقتي"}, 400)
                phone = norm_phone(body.get("phone", ""))
                if not phone:
                    return self._send({"error": "اكتب رقم موبايل مصري صحيح (مثال 01012345678)"}, 400)
                if rate("rl:top:ip:" + ip, 10, 3600) or rate("rl:top:ph:" + phone, 4, 3600):
                    return self._send({"error": "محاولات كتير، جرّب بعد ساعة"}, 429)
                img = str(body.get("img", ""))
                if not valid_img(img):
                    return self._send({"error": "ارفع سكرين شوت واضحة للتحويل (صورة JPG أو PNG أقل من 400KB تقريبًا)"}, 400)
                pend_key = "toppend:%s:%s" % (phone, pid)
                if kv(["SET", pend_key, "1", "NX", "EX", "604800"])[0].get("result") != "OK":
                    return self._send({"error": "عندك طلب معلّق لنفس الباقة بالرقم ده، استنى المراجعة"}, 409)
                ids = kv(["LRANGE", "top:ph:" + phone, "0", "19"])[0].get("result") or []
                if ids:
                    vals = kv(["MGET"] + ["top:" + i for i in ids])[0].get("result") or []
                    npend = sum(1 for v in vals if v and json.loads(v).get("status") == "pending")
                    if npend >= MAX_PENDING_PER_PHONE:
                        kv(["DEL", pend_key])
                        return self._send({"error": "عندك طلبات معلّقة كتير، استنى مراجعتها الأول"}, 429)
                rid = secrets.token_hex(6)
                rec = {"id": rid, "phone": phone, "pkg": pid, "pname": str(pkg.get("name", ""))[:80],
                       "price": int(pkg.get("price", 0)), "days": int(pkg.get("days", 0)),
                       "limits": {k: int(v) for k, v in (pkg.get("limits") or {}).items() if k in SVCS},
                       "img": img, "kind": "topup", "ts": int(time.time()), "status": "pending", "reason": ""}
                kv(["SET", "top:" + rid, json.dumps(rec, ensure_ascii=False)],
                   ["LPUSH", "top:list", rid], ["LTRIM", "top:list", "0", "299"],
                   ["LPUSH", "top:ph:" + phone, rid], ["LTRIM", "top:ph:" + phone, "0", "19"])
                return self._send({"ok": True, "id": rid})

            if act == "trial":
                phone = norm_phone(body.get("phone", ""))
                if not phone:
                    return self._send({"error": "اكتب رقم موبايل مصري صحيح (مثال 01012345678)"}, 400)
                if rate("rl:top:ip:" + ip, 10, 3600) or rate("rl:top:ph:" + phone, 4, 3600):
                    return self._send({"error": "محاولات كتير، جرّب بعد ساعة"}, 429)
                pend_key = "toppend:%s:trial" % phone
                if kv(["SET", pend_key, "1", "NX", "EX", "604800"])[0].get("result") != "OK":
                    return self._send({"error": "عندك طلب تجربة معلّق بالرقم ده، استنى المراجعة"}, 409)
                ids = kv(["LRANGE", "top:ph:" + phone, "0", "19"])[0].get("result") or []
                if ids:
                    vals = kv(["MGET"] + ["top:" + i for i in ids])[0].get("result") or []
                    for v in vals:
                        if v:
                            r = json.loads(v)
                            if r.get("kind") == "trial" and r.get("status") == "accepted":
                                kv(["DEL", pend_key])
                                return self._send({"error": "التجربة المجانية اتفعّلت قبل كده للرقم ده"}, 409)
                rid = secrets.token_hex(6)
                rec = {"id": rid, "phone": phone, "pkg": "trial", "kind": "trial",
                       "pname": "تجربة مجانية يومين", "price": 0, "days": 2, "limits": {},
                       "img": "", "ts": int(time.time()), "status": "pending", "reason": ""}
                kv(["SET", "top:" + rid, json.dumps(rec, ensure_ascii=False)],
                   ["LPUSH", "top:list", rid], ["LTRIM", "top:list", "0", "299"],
                   ["LPUSH", "top:ph:" + phone, rid], ["LTRIM", "top:ph:" + phone, "0", "19"])
                return self._send({"ok": True, "id": rid})

            if act == "status":
                ids = [i for i in (body.get("ids") or []) if re.fullmatch(r"[0-9a-f]{12}", str(i))][:20]
                sess = session_user(self.headers)
                sphone = sess.get("u", "") if sess else ""
                if sphone.startswith("+"):
                    ids += kv(["LRANGE", "top:ph:" + sphone, "0", "19"])[0].get("result") or []
                ids = list(dict.fromkeys(ids))[:30]
                out = []
                if ids:
                    vals = kv(["MGET"] + ["top:" + i for i in ids])[0].get("result") or []
                    for i, v in zip(ids, vals):
                        if not v:
                            continue
                        r = json.loads(v)
                        if r.get("phone") != sphone and i not in (body.get("ids") or []):
                            continue
                        out.append({"id": i, "pname": r.get("pname", ""), "price": r.get("price", 0), "kind": r.get("kind", "topup"),
                                    "ts": r.get("ts", 0), "status": r.get("status", "pending"),
                                    "reason": r.get("reason", "")})
                out.sort(key=lambda r: -r["ts"])
                return self._send({"reqs": out})

            return self._send({"error": "bad action"}, 400)
        except Exception:
            return self._send({"error": "حصل خطأ، جرّب تاني"}, 500)
