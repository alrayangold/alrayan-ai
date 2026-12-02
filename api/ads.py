import json, os, re, secrets, time, urllib.request, random
from http.server import BaseHTTPRequestHandler

DEF = {"seconds": 15, "reward": 1, "user_cap": 5, "ip_cap": 15}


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


def adcfg():
    try:
        c = json.loads(kv(["GET", "adcfg"])[0].get("result") or "{}")
    except Exception:
        c = {}
    return {k: int(c.get(k, v)) for k, v in DEF.items()}


def active_ads(now):
    try:
        raw = kv(["HGETALL", "ads"])[0].get("result") or []
    except Exception:
        return []
    out = []
    for i in range(0, len(raw), 2):
        try:
            a = json.loads(raw[i + 1])
        except Exception:
            continue
        if a.get("on") and (not a.get("start") or a["start"] <= now) and (not a.get("end") or a["end"] >= now):
            out.append(a)
    return sorted(out, key=lambda a: a.get("order", 0))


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
        now = int(time.time())
        out = [{"title": a.get("title", ""), "text": a.get("text", ""), "img": a.get("img", ""),
                "video": a.get("video", ""), "link": a.get("link", ""), "phone": a.get("phone", "")} for a in active_ads(now)]
        try:
            c = json.loads(kv(["GET", "topcfg"])[0].get("result") or "{}")
            a2 = c.get("ann") or {}
            ann = {"text": str(a2.get("text", "")).strip()[:120], "on": bool(a2.get("on"))}
        except Exception:
            ann = {"text": "", "on": False}
        self._send({"ads": out, "ann": ann})

    def do_POST(self):
        s = session(self.headers)
        if not s:
            return self._send({"error": "لازم تسجّل دخول الأول", "login": True}, 401)
        sub = s["sub"]
        ip = (self.headers.get("X-Real-Ip") or self.headers.get("X-Forwarded-For", "x").split(",")[0]).strip()[:45]
        now = int(time.time())
        day = time.strftime("%Y-%m-%d", time.gmtime(now + 7200))
        try:
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(n)) if 0 < n < 2000 else {}
            act = body.get("action")
            cfg = adcfg()
            kuser, kip = "adr:%s:%s" % (sub, day), "adip:%s:%s" % (ip, day)
            if act == "get":
                r = kv(["GET", kuser])
                left = max(0, cfg["user_cap"] - int(r[0].get("result") or 0))
                ads = active_ads(now)
                if not ads or left <= 0:
                    return self._send({"ad": None, "left": left, "reason": "cap" if ads else "none"})
                a = random.choice(ads)
                return self._send({"ad": {"id": a["id"], "title": a.get("title", ""), "text": a.get("text", ""), "img": a.get("img", ""), "link": a.get("link", "")},
                                   "seconds": cfg["seconds"], "reward": cfg["reward"], "left": left})
            if act == "start":
                aid = str(body.get("ad", ""))
                a = next((x for x in active_ads(now) if x["id"] == aid), None)
                if not a:
                    return self._send({"error": "الإعلان انتهى، جرّب تاني"}, 410)
                r = kv(["GET", kuser], ["INCR", kip], ["EXPIRE", kip, "172800", "NX"])
                if int(r[0].get("result") or 0) >= cfg["user_cap"]:
                    kv(["DECR", kip])
                    return self._send({"error": "وصلت الحد اليومي للإعلانات، جرّب بكرة"}, 429)
                if int(r[1]["result"]) > cfg["ip_cap"]:
                    kv(["DECR", kip])
                    return self._send({"error": "إعلانات كتير من نفس الشبكة النهارده، جرّب بكرة"}, 429)
                tok = secrets.token_urlsafe(24)
                kv(["SET", "adtok:" + tok, json.dumps({"sub": sub, "t": now, "s": cfg["seconds"], "r": cfg["reward"]}), "EX", "900"])
                return self._send({"token": tok, "seconds": cfg["seconds"]})
            if act == "claim":
                tok = str(body.get("token", ""))
                if not re.fullmatch(r"[A-Za-z0-9_-]{20,64}", tok):
                    return self._send({"error": "bad token"}, 400)
                raw = kv(["GETDEL", "adtok:" + tok])[0].get("result")
                if not raw:
                    return self._send({"error": "الجلسة انتهت أو اتستخدمت قبل كده"}, 400)
                t = json.loads(raw)
                if t.get("sub") != sub:
                    return self._send({"error": "غير مسموح"}, 403)
                if now - int(t["t"]) < int(t["s"]):
                    return self._send({"error": "لسه الوقت مخلصش. اتفرج على الإعلان لحد الآخر."}, 400)
                r = kv(["INCR", kuser], ["EXPIRE", kuser, "172800", "NX"])
                if int(r[0]["result"]) > cfg["user_cap"]:
                    kv(["DECR", kuser])
                    return self._send({"error": "وصلت الحد اليومي للإعلانات"}, 429)
                kb = "bonus:%s:image:%s" % (sub, day)
                b = kv(["INCRBY", kb, str(int(t["r"]))], ["EXPIRE", kb, "172800"])
                return self._send({"ok": True, "reward": int(t["r"]), "bonus": int(b[0]["result"])})
            return self._send({"error": "bad action"}, 400)
        except Exception:
            return self._send({"error": "حصل خطأ، جرّب تاني"}, 500)
