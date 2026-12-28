"""لوحة أكواد الاشتراك — تخزين سيرفر (Upstash KV) + تغيير الباسورد على مستوى الموقع.

POST /api/hacker  {"action": "auth"|"issue"|"pass"|"list"|"del", ...}
GET  /api/hacker  → {"ok": true, "kv": true|false}
"""
import json, os, hmac, hashlib, time, urllib.request
from http.server import BaseHTTPRequestHandler

SALT = "alr-hacker-gold-2026"
CFG = "hacker:cfg"
DEFAULT_PW = "Osamavcx"
MAX_MIN = 525600 * 5  # خمس سنين


def kv(*cmds):
    url, tok = os.environ.get("KV_REST_API_URL"), os.environ.get("KV_REST_API_TOKEN")
    if not url or not tok:
        return None
    try:
        req = urllib.request.Request(url.rstrip("/") + "/pipeline", json.dumps(list(cmds)).encode(),
                                     {"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=6) as r:
            return json.load(r)
    except Exception:
        return None


def pw_hash(p):
    return hashlib.sha256((SALT + "|" + str(p)).encode()).hexdigest()


def load():
    r = kv(["GET", CFG])
    try:
        raw = r[0].get("result")
        if raw:
            d = json.loads(raw)
            if isinstance(d, dict) and d.get("pw"):
                if not isinstance(d.get("codes"), dict):
                    d["codes"] = {}
                return d
    except Exception:
        pass
    return {"pw": pw_hash(DEFAULT_PW), "codes": {}}


def save(d):
    kv(["SET", CFG, json.dumps(d, ensure_ascii=False)])


def eg_offset(ts):
    """توقيت مصر: +2 شتاء، +3 صيف (من آخر جمعة أبريل لآخر خميس أكتوبر) — تجميلي فقط."""
    t = time.gmtime(ts + 7200)
    y = t.tm_year
    # آخر خميس في أكتوبر (نهاية التوقيت الصيفي)
    import calendar
    oct_last = max(d for d in range(25, 32) if time.gmtime(calendar.timegm((y, 10, d, 0, 0, 0, 0, 0, 0))).tm_wday == 3)
    apr_last = max(d for d in range(24, 31) if time.gmtime(calendar.timegm((y, 4, d, 0, 0, 0, 0, 0, 0))).tm_wday == 4)
    start = calendar.timegm((y, 4, apr_last, 0, 0, 0, 0, 0, 0))
    end = calendar.timegm((y, 10, oct_last + 1, 0, 0, 0, 0, 0, 0))
    return 3 if (start <= ts < end) else 2


def make_code(minutes):
    until = int(time.time()) + int(minutes) * 60
    st = time.strftime("%Y%m%d%H%M", time.gmtime(until + eg_offset(until) * 3600))
    chk = hashlib.sha256((SALT + "|" + st).encode()).hexdigest().upper()[:4]
    return "ALR-" + st + "-" + chk, until


def prune(d):
    now = int(time.time())
    codes = d.get("codes") or {}
    d["codes"] = {k: v for k, v in codes.items() if int(v) > now - 86400}
    return d


class handler(BaseHTTPRequestHandler):
    def _send(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store, max-age=0")
        self.send_header("X-Robots-Tag", "noindex")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _ip(self):
        return (self.headers.get("x-forwarded-for") or self.headers.get("x-real-ip") or "?").split(",")[0].strip()[:40]

    def do_GET(self):
        d = load()
        self._send({"ok": True, "kv": bool(os.environ.get("KV_REST_API_URL")), "codes": len(d.get("codes") or {})})

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            return self._send({"ok": False, "why": "bad"}, 400)

        act = str(body.get("action") or "auth")
        ip = self._ip()
        fail_key = "hacker:fail:" + ip
        d = load()

        def too_many():
            r = kv(["GET", fail_key])
            try:
                return int(r[0].get("result") or 0) >= 12
            except Exception:
                return False

        def bump():
            kv(["INCR", fail_key], ["EXPIRE", fail_key, "900"])

        if act == "auth":
            v = str(body.get("value") or "").strip()
            if not v:
                return self._send({"ok": False, "why": "empty"})
            if too_many():
                return self._send({"ok": False, "why": "busy"}, 429)
            if hmac.compare_digest(pw_hash(v).encode(), str(d["pw"]).encode()):
                return self._send({"ok": True, "owner": True})
            raw = v.upper()
            until = (d.get("codes") or {}).get(raw)
            if until is not None:
                until = int(until)
                if until * 1000 <= int(time.time() * 1000):
                    return self._send({"ok": False, "why": "expired", "until": until * 1000})
                return self._send({"ok": True, "owner": False, "until": until * 1000})
            bump()
            looks_code = raw.startswith("ALR-")
            return self._send({"ok": False, "why": "tampered" if looks_code else "wrong"})

        # كل اللي تحت للمالك
        pw = str(body.get("password") or "")
        if not hmac.compare_digest(pw_hash(pw).encode(), str(d["pw"]).encode()):
            bump()
            return self._send({"ok": False, "why": "auth"}, 401)

        if act == "issue":
            try:
                minutes = int(body.get("minutes") or 0)
            except Exception:
                minutes = 0
            if minutes <= 0 or minutes > MAX_MIN:
                return self._send({"ok": False, "why": "minutes"}, 400)
            code, until = make_code(minutes)
            d = prune(d)
            d["codes"][code] = until
            save(d)
            return self._send({"ok": True, "code": code, "until": until * 1000, "minutes": minutes})

        if act == "pass":
            nxt = str(body.get("next") or "")
            if len(nxt) < 4 or len(nxt) > 64:
                return self._send({"ok": False, "why": "short"}, 400)
            d["pw"] = pw_hash(nxt)
            save(d)
            return self._send({"ok": True})

        if act == "list":
            now = int(time.time())
            items = sorted(([k, int(v)] for k, v in (d.get("codes") or {}).items() if int(v) > now), key=lambda x: x[1])
            return self._send({"ok": True, "codes": [{"code": k, "until": v * 1000} for k, v in items]})

        if act == "del":
            code = str(body.get("code") or "").strip().upper()
            if code in (d.get("codes") or {}):
                d["codes"].pop(code, None)
                save(d)
            return self._send({"ok": True})

        return self._send({"ok": False, "why": "unknown"}, 400)
