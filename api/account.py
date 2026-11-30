import json, os, re, hashlib, hmac, secrets, time, urllib.request
from http.server import BaseHTTPRequestHandler

MAX_USERS = 2000


def kv(*cmds):
    url, tok = os.environ.get("KV_REST_API_URL"), os.environ.get("KV_REST_API_TOKEN")
    if not url or not tok:
        raise RuntimeError("no kv")
    req = urllib.request.Request(url.rstrip("/") + "/pipeline", json.dumps(list(cmds)).encode(),
                                 {"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=4) as r:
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


def mask(ident):
    return ident[:6] + "****" + ident[-3:] if ident.startswith("+") else ident


def hash_pw(pw, salt):
    return hashlib.scrypt(pw.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32).hex()


def cookie_token(headers):
    m = re.search(r"(?:^|;\s*)sid=([A-Za-z0-9_-]{20,64})", headers.get("Cookie", ""))
    return m.group(1) if m else None


def rate(key, limit, window):
    """True if over the limit."""
    r = kv(["INCR", key], ["EXPIRE", key, str(window), "NX"])
    return int(r[0].get("result") or 0) > limit


class handler(BaseHTTPRequestHandler):
    def _send(self, obj, code=200, cookie=None):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _session(self, user, ident):
        tok = secrets.token_urlsafe(32)
        kv(["SET", "sess:" + tok, json.dumps({"sub": user["sub"], "name": user["name"], "u": ident}, ensure_ascii=False), "EX", "2592000"])
        return "sid=%s; Path=/; Max-Age=2592000; HttpOnly; Secure; SameSite=Lax" % tok

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(n)) if 0 < n < 5000 else {}
            act = body.get("action")
            ip = (self.headers.get("x-forwarded-for") or self.headers.get("x-real-ip") or "?").split(",")[0].strip()[:45]
            if act == "me":
                tok = cookie_token(self.headers)
                s = kv(["GET", "sess:" + tok])[0].get("result") if tok else None
                if not s:
                    return self._send({"error": "login"}, 401)
                sj = json.loads(s)
                if not sj.get("u"):
                    return self._send({"error": "login"}, 401)
                fl = {}
                try:
                    fl = json.loads(kv(["GET", "uflag:" + sj["sub"]])[0].get("result") or "{}")
                except Exception:
                    pass
                paid = fl.get("plan") == "paid" and (not fl.get("until") or float(fl["until"]) > time.time())
                return self._send({"name": sj["name"], "plan": "paid" if paid else "free", "until": fl.get("until") if paid else None})
            if act == "redeem":
                tok = cookie_token(self.headers)
                s = kv(["GET", "sess:" + tok])[0].get("result") if tok else None
                sj = json.loads(s) if s else {}
                if not sj.get("sub") or not sj.get("u"):
                    return self._send({"error": "login"}, 401)
                if rate("rl:redeem:" + sj["sub"], 5, 900) or rate("rl:redeem:ip:" + ip, 20, 3600):
                    return self._send({"error": "محاولات كتير، جرّب بعد 15 دقيقة"}, 429)
                if not int(kv(["EXISTS", "user:" + sj["u"]])[0].get("result") or 0):
                    return self._send({"error": "login"}, 401)
                code = re.sub(r"[^A-Z0-9]", "", str(body.get("code", "")).upper())
                if not re.fullmatch(r"[A-Z0-9]{12}", code):
                    return self._send({"error": "الكود غلط. اكتبه زي ما وصلك."}, 400)
                cj = kv(["GET", "code:" + code])[0].get("result")
                if not cj:
                    return self._send({"error": "الكود غلط أو منتهي."}, 400)
                info = json.loads(cj)
                if kv(["SET", "codeused:" + code, sj["sub"], "NX", "EX", "8640000"])[0].get("result") != "OK":
                    return self._send({"error": "الكود ده اتستخدم قبل كده."}, 400)
                sub = sj["sub"]
                try:
                    fl = json.loads(kv(["GET", "uflag:" + sub])[0].get("result") or "{}")
                except Exception:
                    fl = {}
                now = time.time()
                if fl.get("plan") == "paid" and not fl.get("until"):
                    until = None
                else:
                    base = max(now, float(fl["until"])) if fl.get("plan") == "paid" and fl.get("until") else now
                    until = int(base + int(info.get("days", 30)) * 86400)
                fl["plan"] = "paid"
                if until:
                    fl["until"] = until
                kv(["SET", "uflag:" + sub, json.dumps(fl)])
                info.update({"used_by": mask(sj["u"]), "used_at": int(now)})
                kv(["SET", "code:" + code, json.dumps(info), "KEEPTTL"])
                return self._send({"plan": "paid", "until": until})
            if act == "logout":
                tok = cookie_token(self.headers)
                if tok:
                    kv(["DEL", "sess:" + tok])
                return self._send({"ok": True}, cookie="sid=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax")
            raw = str(body.get("username", body.get("phone", ""))).strip()
            pw = str(body.get("password", ""))
            phone = norm_phone(raw)
            username = phone or raw.lower()
            if act == "signup" and not phone:
                return self._send({"error": "اكتب رقم موبايل مصري صحيح (مثال 01012345678)"}, 400)
            if not phone and not re.fullmatch(r"[a-z0-9_.-]{3,30}", username):
                return self._send({"error": "رقم الموبايل مش صحيح، اكتبه بالشكل ده: 01012345678"}, 400)
            if act == "signup":
                if len(pw) < 8 or len(pw) > 200:
                    return self._send({"error": "كلمة السر لازم تكون 8 حروف على الأقل"}, 400)
                if rate("rl:signup:" + ip, 5, 3600):
                    return self._send({"error": "محاولات كتير، جرّب بعد ساعة"}, 429)
                cnt = kv(["GET", "stat:users"])[0].get("result")
                if int(cnt or 0) >= MAX_USERS:
                    return self._send({"error": "التسجيل مقفول مؤقتًا (وصلنا الحد الأقصى)"}, 403)
                salt = secrets.token_bytes(16)
                user = {"sub": secrets.token_hex(8), "name": mask(username), "salt": salt.hex(), "hash": hash_pw(pw, salt),
                        "created": int(time.time())}
                ok = kv(["SET", "user:" + username, json.dumps(user), "NX"])[0].get("result")
                if ok != "OK":
                    return self._send({"error": "الرقم ده متسجل قبل كده، سجّل دخول"}, 409)
                kv(["INCR", "stat:users"])
                return self._send({"name": mask(username)}, cookie=self._session(user, username))
            if act == "login":
                if rate("rl:login:ip:" + ip, 20, 900) or rate("rl:login:u:" + username, 8, 900):
                    return self._send({"error": "محاولات كتير، جرّب بعد 15 دقيقة"}, 429)
                s = kv(["GET", "user:" + username])[0].get("result")
                if not s:
                    hash_pw(pw, b"0" * 16)  # keep timing similar
                    return self._send({"error": "اسم المستخدم أو كلمة السر غلط"}, 401)
                user = json.loads(s)
                if not hmac.compare_digest(hash_pw(pw, bytes.fromhex(user["salt"])), user["hash"]):
                    return self._send({"error": "اسم المستخدم أو كلمة السر غلط"}, 401)
                return self._send({"name": mask(username)}, cookie=self._session(user, username))
            return self._send({"error": "bad action"}, 400)
        except Exception:
            return self._send({"error": "حصل خطأ، جرّب تاني"}, 500)
