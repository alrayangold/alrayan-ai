import json, os, re, hashlib, hmac, secrets, time, base64, binascii, urllib.request, urllib.parse
from http.server import BaseHTTPRequestHandler

MAX_USERS = 2000
EMAIL_RE = re.compile(r"[a-z0-9._%+\-]{1,64}@[a-z0-9.\-]{1,200}\.[a-z]{2,24}")
PEND_TTL = 1800
MQ_MAX = 200
BRAND = "وكالة الريان جولد بلس"


def mask_email(e):
    n, d = e.split("@", 1)
    return n[:2] + "***@" + d


def chash(code, salt_hex):
    return hashlib.sha256((salt_hex + ":" + code).encode()).hexdigest()


DEFAULT_TPL = {"subject": "كود التحقق من " + BRAND,
             "body": "أهلاً بيك،\nده كود التحقق من " + BRAND + ":\n\n{CODE}\n\nالكود صالح 30 دقيقة.\nالكود ده سري، متديهوش لأي حد.\nلو إنت مسجلتش في " + BRAND + "، تجاهل الرسالة.\n\n" + BRAND}

DEFAULT_REM_TPL = {"subject": "⏰ باقتك في نت كونكت بتخلص {LEFT}",
                   "body": "أهلاً بيك {NAME}،\n\nباقتك ({PKG}) في نت كونكت هتخلص {LEFT} — يوم {DATE} الساعة {TIME} بتوقيت مصر.\n\nجدّد دلوقتي عشان خدمتك متقفلش، والمدة الجديدة بتتضاف على الباقي من باقتك:\nhttps://alrayan-ai.vercel.app/topup\n\nتابع اشتراكك من لوحتك:\nhttps://alrayan-ai.vercel.app/dashboard\n\n" + BRAND}


def get_tpl():
    try:
        tpl = json.loads(kv(["GET", "mailtpl"])[0].get("result") or "{}")
    except Exception:
        tpl = {}
    return (str(tpl.get("subject") or "").strip() or DEFAULT_TPL["subject"],
            str(tpl.get("body") or "").strip() or DEFAULT_TPL["body"])


def gmail_send(to, subject, text):
    """Send via Gmail API using the OAuth refresh token. Raises on any failure."""
    import base64
    from email.mime.text import MIMEText
    from email.header import Header
    from email.utils import formataddr
    cid, sec, rt = os.environ.get("GMAIL_CLIENT_ID"), os.environ.get("GMAIL_CLIENT_SECRET"), os.environ.get("GMAIL_REFRESH_TOKEN")
    frm = os.environ.get("GMAIL_FROM")
    if not (cid and sec and rt and frm):
        raise RuntimeError("gmail not configured")
    tok = json.load(urllib.request.urlopen(urllib.request.Request(
        "https://oauth2.googleapis.com/token",
        urllib.parse.urlencode({"client_id": cid, "client_secret": sec, "refresh_token": rt, "grant_type": "refresh_token"}).encode()),
        timeout=5))["access_token"]
    m = MIMEText(text, "plain", "utf-8")
    m["To"] = to
    m["From"] = formataddr((str(Header("وكالة الريان جولد بلس", "utf-8")), frm))
    m["Reply-To"] = frm
    m["Subject"] = str(Header(subject, "utf-8"))
    raw = base64.urlsafe_b64encode(m.as_bytes()).decode()
    urllib.request.urlopen(urllib.request.Request(
        "https://gmail.googleapis.com/gmail/v1/users/me/messages/send", json.dumps({"raw": raw}).encode(),
        {"Authorization": "Bearer " + tok, "Content-Type": "application/json"}), timeout=6).read()


def deliver_code(to, code):
    """Instant send when BREVO_API_KEY + MAIL_FROM are configured; on any failure, queue for the Gmail relay watcher.
    Returns 'sent' or 'queued'."""
    try:
        subject, body = get_tpl()
        gmail_send(to, subject.replace("{CODE}", code), body.replace("{CODE}", code))
        return "sent"
    except Exception:
        pass
    key, frm = os.environ.get("BREVO_API_KEY"), os.environ.get("MAIL_FROM")
    if key and frm:
        try:
            subject, body = get_tpl()
            payload = {"sender": {"email": frm, "name": BRAND}, "to": [{"email": to}],
                       "replyTo": {"email": frm, "name": BRAND},
                       "subject": subject.replace("{CODE}", code), "textContent": body.replace("{CODE}", code)}
            req = urllib.request.Request("https://api.brevo.com/v3/smtp/email", json.dumps(payload).encode(),
                                         {"api-key": key, "Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=6).read()
            return "sent"
        except Exception:
            pass
    item = json.dumps({"i": secrets.token_hex(6), "to": to, "code": code, "t": int(time.time())})
    kv(["LPUSH", "mailq", item], ["LTRIM", "mailq", "0", str(MQ_MAX - 1)])
    return "queued"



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



def run_reminders(now):
    """Expiry reminders: 48h before (flag rem:) and 6h before (flag rem6:). Returns a summary dict."""
    cursor, users = "0", []
    for _ in range(8):
        r = kv(["SCAN", cursor, "MATCH", "user:*", "COUNT", "500"])[0].get("result")
        if not r:
            break
        cursor, keys = str(r[0]), (r[1] or [])
        if keys:
            for k, v in zip(keys, (kv(["MGET"] + keys)[0].get("result") or [])):
                if v:
                    try:
                        u = json.loads(v)
                        u["_uname"] = str(k)[5:]
                        users.append(u)
                    except Exception:
                        pass
        if cursor == "0":
            break
    subs = [u["sub"] for u in users if u.get("sub") and u.get("email")]
    fls = {}
    for i in range(0, len(subs), 200):
        batch = subs[i:i + 200]
        for k, v in zip(batch, (kv(["MGET"] + ["uflag:" + x for x in batch])[0].get("result") or [])):
            if v:
                try:
                    fls[k] = json.loads(v)
                except Exception:
                    pass
    try:
        tpl = json.loads(kv(["GET", "remtpl"])[0].get("result") or "{}")
    except Exception:
        tpl = {}
    tsbj = str(tpl.get("subject") or DEFAULT_REM_TPL["subject"])
    tbdy = str(tpl.get("body") or DEFAULT_REM_TPL["body"])
    sent = failed = skipped = in_window = 0
    for u in users:
        fl = fls.get(u.get("sub"))
        if not fl or fl.get("plan") != "paid" or not fl.get("until"):
            continue
        uts = float(fl["until"])
        left_s = uts - now
        if left_s <= 0:
            continue
        if left_s <= 21600:
            flag, left, ttl = "rem6:" + str(u["sub"]) + ":" + str(int(uts)), "بعد 6 ساعات", "172800"
        elif left_s <= 172800:
            dl = max(1, int((left_s + 86399) // 86400))
            flag, left, ttl = "rem:" + str(u["sub"]) + ":" + str(int(uts)), ("بكرة" if dl == 1 else "بعد يومين"), "691200"
        else:
            continue
        in_window += 1
        if kv(["SET", flag, "1", "NX", "EX", ttl])[0].get("result") != "OK":
            skipped += 1
            continue
        pkg = str(fl.get("pkg_name") or "باقتك المدفوعة")
        nm_ = str(u.get("name_raw") or u.get("_uname") or u.get("name") or "")
        rep = {"{NAME}": nm_, "{المميز}": nm_, "{الاسم}": nm_, "{PKG}": pkg, "{LEFT}": left,
               "{DATE}": time.strftime("%d/%m/%Y", time.gmtime(uts + 7200)), "{TIME}": time.strftime("%H:%M", time.gmtime(uts + 7200))}
        subj, body_ = tsbj, tbdy
        for k_, v_ in rep.items():
            subj = subj.replace(k_, v_)
            body_ = body_.replace(k_, v_)
        try:
            gmail_send(u["email"], subj, body_)
            sent += 1
        except Exception:
            failed += 1
            kv(["DEL", flag])
    return {"ok": True, "checked": len(users), "in_window": in_window, "sent": sent, "failed": failed, "already_sent": skipped}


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

    def do_GET(self):
        """Mail relay queue for the verification-code watcher. count is public; pull/ack need MAILQ_SECRET."""
        try:
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            m = (q.get("mq") or [""])[0]
            if m == "count":
                return self._send({"pending": int(kv(["LLEN", "mailq"])[0].get("result") or 0)})
            if (q.get("remind") or [""])[0] == "1":
                if rate("rl:remind", 6, 3600):
                    return self._send({"error": "rate"}, 429)
                return self._send(run_reminders(time.time()))
            sec = os.environ.get("MAILQ_SECRET") or ""
            if m not in ("pull", "ack") or len(sec) < 16 or not hmac.compare_digest((q.get("k") or [""])[0], sec):
                return self._send({"error": "no"}, 403)
            raw = kv(["LRANGE", "mailq", "0", str(MQ_MAX - 1)])[0].get("result") or []
            now = time.time()
            if m == "pull":
                out = []
                for x in raw:
                    d = json.loads(x)
                    if now - d.get("t", 0) > PEND_TTL:
                        kv(["LREM", "mailq", "1", x])
                    else:
                        out.append(d)
                tpl = {}
                try:
                    tpl = json.loads(kv(["GET", "mailtpl"])[0].get("result") or "{}")
                except Exception:
                    tpl = {}
                return self._send({"items": out[:20], "tpl": {"subject": str(tpl.get("subject") or ""), "body": str(tpl.get("body") or "")}})
            ids = set(((q.get("ids") or [""])[0]).split(","))
            n = 0
            for x in raw:
                if json.loads(x).get("i") in ids:
                    kv(["LREM", "mailq", "1", x])
                    n += 1
            return self._send({"acked": n})
        except Exception:
            return self._send({"error": "error"}, 500)

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(n)) if 0 < n <= 700000 else {}
            act = body.get("action")
            try:
                if kv(["SET", "rem:last", "1", "NX", "EX", "1800"])[0].get("result") == "OK":
                    run_reminders(time.time())
            except Exception:
                pass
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
                return self._send({"name": sj["name"], "plan": "paid" if paid else "free", "until": fl.get("until") if paid else None, "phone": sj["u"] if str(sj.get("u", "")).startswith("+") else None,
                           "pkg": fl.get("pkg_name") if paid else None, "since": fl.get("pkg_since") if paid else None})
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
                d_ = int(info.get("days", 30))
                fl["pkg_name"] = "كود تفعيل (" + ("يوم واحد" if d_ == 1 else ("يومين" if d_ == 2 else ("%d أيام" % d_ if d_ <= 10 else "%d يوم" % d_))) + ")"
                fl["pkg_since"] = int(now)
                kv(["SET", "uflag:" + sub, json.dumps(fl)])
                info.update({"used_by": mask(sj["u"]), "used_at": int(now)})
                kv(["SET", "code:" + code, json.dumps(info), "KEEPTTL"])
                return self._send({"plan": "paid", "until": until})
            if act == "logout":
                tok = cookie_token(self.headers)
                if tok:
                    kv(["DEL", "sess:" + tok])
                return self._send({"ok": True}, cookie="sid=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax")
            if act in ("pkgs", "submit", "trial", "status", "track"):
                res = topup_handle(act, body, ip, self.headers)
                if isinstance(res, tuple):
                    return self._send(res[0], res[1])
                return self._send(res)
            raw = str(body.get("username", body.get("phone", ""))).strip()
            pw = str(body.get("password", ""))
            phone = norm_phone(raw)
            username = phone or raw.lower()
            if act == "signup" and not phone:
                return self._send({"error": "اكتب رقم موبايل مصري صحيح (مثال 01012345678)"}, 400)
            if not phone and not re.fullmatch(r"[a-z0-9_.-]{3,30}", username):
                return self._send({"error": "رقم الموبايل مش صحيح، اكتبه بالشكل ده: 01012345678"}, 400)
            if act == "signup":
                email = str(body.get("email", "")).strip().lower()
                if not EMAIL_RE.fullmatch(email):
                    return self._send({"error": "اكتب إيميل صحيح علشان يوصلك كود التحقق"}, 400)
                if len(pw) < 8 or len(pw) > 200:
                    return self._send({"error": "كلمة السر لازم تكون 8 حروف على الأقل"}, 400)
                if rate("rl:signup:" + ip, 20, 3600) or rate("rl:signup:em:" + email, 10, 3600):
                    return self._send({"error": "محاولات كتير، جرّب بعد ساعة"}, 429)
                cnt = kv(["GET", "stat:users"])[0].get("result")
                if int(cnt or 0) >= MAX_USERS:
                    return self._send({"error": "التسجيل مقفول مؤقتًا (وصلنا الحد الأقصى)"}, 403)
                if int(kv(["EXISTS", "user:" + username])[0].get("result") or 0):
                    return self._send({"error": "الرقم ده متسجل قبل كده، سجّل دخول"}, 409)
                if rate("rl:mq:day", 300, 86400):
                    return self._send({"error": "التسجيل مزدحم دلوقتي، جرّب بعد شوية"}, 429)
                salt = secrets.token_bytes(16)
                code = "%06d" % secrets.randbelow(10 ** 6)
                cs = secrets.token_hex(8)
                pend = {"u": username, "email": email, "salt": salt.hex(), "hash": hash_pw(pw, salt),
                        "cs": cs, "ch": chash(code, cs), "tries": 0, "t": int(time.time())}
                kv(["SET", "pend:" + username, json.dumps(pend), "EX", str(PEND_TTL)])
                mode_ = deliver_code(email, code)
                return self._send({"pending": True, "email": mask_email(email), "mode": mode_})
            if act == "resend":
                s = kv(["GET", "pend:" + username])[0].get("result")
                if not s:
                    return self._send({"error": "انتهت المهلة، ابدأ التسجيل من الأول"}, 400)
                if rate("rl:resend:" + username, 3, 3600):
                    return self._send({"error": "طلبت كود كتير، جرّب بعد ساعة"}, 429)
                pend = json.loads(s)
                code = "%06d" % secrets.randbelow(10 ** 6)
                pend["ch"], pend["tries"] = chash(code, pend["cs"]), 0
                kv(["SET", "pend:" + username, json.dumps(pend), "EX", str(PEND_TTL)])
                return self._send({"pending": True, "email": mask_email(pend["email"]), "mode": deliver_code(pend["email"], code)})
            if act == "verify":
                s = kv(["GET", "pend:" + username])[0].get("result")
                if not s:
                    return self._send({"error": "انتهت المهلة أو مفيش تسجيل معلّق، ابدأ من الأول"}, 400)
                pend = json.loads(s)
                if pend.get("tries", 0) >= 5:
                    kv(["DEL", "pend:" + username])
                    return self._send({"error": "غلطت كتير، ابدأ التسجيل من الأول"}, 429)
                code = re.sub(r"\D", "", str(body.get("code", "")))
                if not hmac.compare_digest(chash(code, pend["cs"]), pend["ch"]):
                    pend["tries"] = pend.get("tries", 0) + 1
                    kv(["SET", "pend:" + username, json.dumps(pend), "KEEPTTL"])
                    return self._send({"error": "الكود غلط، راجعه وحاول تاني"}, 400)
                user = {"sub": secrets.token_hex(8), "name": mask(username), "name_raw": username, "salt": pend["salt"], "hash": pend["hash"],
                        "email": pend["email"], "created": int(time.time())}
                ok = kv(["SET", "user:" + username, json.dumps(user), "NX"])[0].get("result")
                if ok != "OK":
                    return self._send({"error": "الرقم ده متسجل قبل كده، سجّل دخول"}, 409)
                kv(["INCR", "stat:users"], ["DEL", "pend:" + username])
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
TOPUP_MAX_IMG_B64 = 500000
TOPUP_MAX_PENDING_PER_PHONE = 3
TOPUP_SVCS = ("chat", "image", "builder", "voice", "pedit", "vedit", "vision")
TOPUP_DEFAULT_WALLET = "01092897494"


def topup_wallet():
    try:
        c = json.loads(kv(["GET", "topcfg"])[0].get("result") or "{}")
        w = str(c.get("wallet", "")).strip()
        if re.fullmatch(r"01[0125]\d{8}", w):
            return w
    except Exception:
        pass
    return TOPUP_DEFAULT_WALLET


def topup_msgs():
    try:
        c = json.loads(kv(["GET", "topcfg"])[0].get("result") or "{}")
        return [str(m).strip()[:80] for m in (c.get("msgs") or []) if str(m).strip()][:12]
    except Exception:
        return []


def topup_buyers():
    try:
        c = json.loads(kv(["GET", "topcfg"])[0].get("result") or "{}")
        out = []
        for b in (c.get("buyers") or [])[:20]:
            if isinstance(b, dict) and str(b.get("name", "")).strip():
                out.append({"name": str(b.get("name", "")).strip()[:40], "pkg": str(b.get("pkg", "")).strip()[:60]})
        return out
    except Exception:
        return []


def topup_ann():
    try:
        c = json.loads(kv(["GET", "topcfg"])[0].get("result") or "{}")
        a = c.get("ann") or {}
        return {"text": str(a.get("text", "")).strip()[:120], "on": bool(a.get("on"))}
    except Exception:
        return {"text": "", "on": False}


def topup_trial_days():
    try:
        c = json.loads(kv(["GET", "topcfg"])[0].get("result") or "{}")
        return max(1, min(30, int(c.get("trial_days", 2))))
    except Exception:
        return 2


def topup_trial_on():
    try:
        c = json.loads(kv(["GET", "topcfg"])[0].get("result") or "{}")
        return bool(c.get("trial_on", True))
    except Exception:
        return True


def topup_pkgs(only_on=True):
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


def topup_valid_img(img):
    """Binary length if img is a valid small jpeg/png/webp data URL, else 0."""
    m = re.match(r"^data:image/(jpeg|png|webp);base64,([A-Za-z0-9+/=\s]+)$", img)
    if not m or len(m.group(2)) > TOPUP_MAX_IMG_B64:
        return 0
    try:
        head = base64.b64decode(m.group(2)[:120])
    except binascii.Error:
        return 0
    ok = head[:3] == b"\xff\xd8\xff" or head[:8] == b"\x89PNG\r\n\x1a\n" or (head[:4] == b"RIFF" and head[8:12] == b"WEBP")
    return int(len(m.group(2)) * 3 / 4) if ok else 0


def topup_handle(act, body, ip, headers):
    if act == "pkgs":
        pkgs = [{"id": p["id"], "name": p.get("name", ""), "price": p.get("price", 0),
                 "days": p.get("days", 0), "desc": p.get("desc", ""),
                 "limits": p.get("limits") or {}} for p in topup_pkgs()]
        return {"pkgs": pkgs, "wallet": topup_wallet(), "trial_on": topup_trial_on(),
                "msgs": topup_msgs(), "trial_days": topup_trial_days(), "buyers": topup_buyers(), "ann": topup_ann()}

    if act == "track":
        phone = norm_phone(body.get("phone", ""))
        if not phone:
            return {"error": "اكتب رقم موبايل مصري صحيح"}
        if rate("rl:track:" + ip, 30, 3600):
            return {"error": "محاولات كتير، جرّب بعد ساعة"}, 429
        sphone = ""
        tok = cookie_token(headers)
        if tok:
            try:
                s_ = kv(["GET", "sess:" + tok])[0].get("result")
                sphone = json.loads(s_).get("u", "") if s_ else ""
            except Exception:
                sphone = ""
        oid = str(body.get("id", "")).strip().lower()
        if sphone != phone:
            if not re.fullmatch(r"[0-9a-f]{12}", oid):
                return {"error": "عشان حماية بياناتك: سجّل دخول بنفس الرقم، أو اكتب رقم الطلب (12 حرف/رقم) اللي ظهرلك مع الطلب."}, 403
            v = kv(["GET", "top:" + oid])[0].get("result")
            if not v or json.loads(v).get("phone") != phone:
                return {"error": "رقم الطلب مش صحيح للرقم ده. تأكد منه أو سجّل دخول بنفس الرقم."}, 403
            ids = [oid]
        else:
            ids = kv(["LRANGE", "top:ph:" + phone, "0", "4"])[0].get("result") or []
        out = []
        if ids:
            vals = kv(["MGET"] + ["top:" + i for i in ids])[0].get("result") or []
            for i, v in zip(ids, vals):
                if not v:
                    continue
                r = json.loads(v)
                out.append({"id": i, "pname": r.get("pname", ""), "price": r.get("price", 0), "kind": r.get("kind", "topup"),
                            "ts": r.get("ts", 0), "status": r.get("status", "pending"), "reason": r.get("reason", "")})
        out.sort(key=lambda r: -r["ts"])
        return {"reqs": out}

    if act == "status":
        ids = [str(i) for i in (body.get("ids") or []) if re.fullmatch(r"[0-9a-f]{12}", str(i))][:20]
        sphone = ""
        tok = cookie_token(headers)
        if tok:
            try:
                s = kv(["GET", "sess:" + tok])[0].get("result")
                sphone = json.loads(s).get("u", "") if s else ""
            except Exception:
                sphone = ""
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
                            "ts": r.get("ts", 0), "status": r.get("status", "pending"), "reason": r.get("reason", ""),
                            "code": r.get("code", "") if r.get("status") == "accepted" else ""})
        out.sort(key=lambda r: -r["ts"])
        return {"reqs": out}

    phone = norm_phone(body.get("phone", ""))
    if not phone:
        return {"error": "اكتب رقم موبايل مصري صحيح (مثال 01012345678)"}, 400
    if rate("rl:top:ip:" + ip, 10, 3600) or rate("rl:top:ph:" + phone, 4, 3600):
        return {"error": "محاولات كتير، جرّب بعد ساعة"}, 429

    if act == "trial":
        if not topup_trial_on():
            return {"error": "التجربة المجانية متوقفة دلوقتي"}, 403
        pend_key = "toppend:%s:trial" % phone
        if kv(["SET", pend_key, "1", "NX", "EX", "604800"])[0].get("result") != "OK":
            return {"error": "عندك طلب تجربة معلّق بالرقم ده، استنى المراجعة"}, 409
        ids = kv(["LRANGE", "top:ph:" + phone, "0", "19"])[0].get("result") or []
        if ids:
            vals = kv(["MGET"] + ["top:" + i for i in ids])[0].get("result") or []
            for v in vals:
                if v:
                    r = json.loads(v)
                    if r.get("kind") == "trial" and r.get("status") == "accepted":
                        kv(["DEL", pend_key])
                        return {"error": "التجربة المجانية اتفعّلت قبل كده للرقم ده"}, 409
        td = topup_trial_days()
        dname = "يوم واحد" if td == 1 else ("يومين" if td == 2 else ("%d أيام" % td if td <= 10 else "%d يوم" % td))
        rid = secrets.token_hex(6)
        rec = {"id": rid, "phone": phone, "pkg": "trial", "kind": "trial",
               "pname": "تجربة مجانية " + dname, "price": 0, "days": td, "limits": {},
               "img": "", "ts": int(time.time()), "status": "pending", "reason": ""}
        kv(["SET", "top:" + rid, json.dumps(rec, ensure_ascii=False)],
           ["LPUSH", "top:list", rid], ["LTRIM", "top:list", "0", "299"],
           ["LPUSH", "top:ph:" + phone, rid], ["LTRIM", "top:ph:" + phone, "0", "19"])
        return {"ok": True, "id": rid}

    # act == "submit"
    pid = str(body.get("pkg", ""))
    if not re.fullmatch(r"[0-9a-f]{8}", pid):
        return {"error": "اختار باقة صحيحة"}, 400
    pkg = next((p for p in topup_pkgs() if p["id"] == pid), None)
    if not pkg:
        return {"error": "الباقة دي مش متاحة دلوقتي"}, 400
    img = str(body.get("img", ""))
    if not topup_valid_img(img):
        return {"error": "ارفع سكرين شوت واضحة للتحويل (صورة JPG أو PNG أقل من 400KB تقريبًا)"}, 400
    pend_key = "toppend:%s:%s" % (phone, pid)
    if kv(["SET", pend_key, "1", "NX", "EX", "604800"])[0].get("result") != "OK":
        return {"error": "عندك طلب معلّق لنفس الباقة بالرقم ده، استنى المراجعة"}, 409
    ids = kv(["LRANGE", "top:ph:" + phone, "0", "19"])[0].get("result") or []
    if ids:
        vals = kv(["MGET"] + ["top:" + i for i in ids])[0].get("result") or []
        npend = sum(1 for v in vals if v and json.loads(v).get("status") == "pending")
        if npend >= TOPUP_MAX_PENDING_PER_PHONE:
            kv(["DEL", pend_key])
            return {"error": "عندك طلبات معلّقة كتير، استنى مراجعتها الأول"}, 429
    rid = secrets.token_hex(6)
    rec = {"id": rid, "phone": phone, "pkg": pid, "kind": "topup", "pname": str(pkg.get("name", ""))[:80],
           "price": int(pkg.get("price", 0)), "days": int(pkg.get("days", 0)),
           "limits": {k: int(v) for k, v in (pkg.get("limits") or {}).items() if k in TOPUP_SVCS},
           "img": img, "ts": int(time.time()), "status": "pending", "reason": ""}
    kv(["SET", "top:" + rid, json.dumps(rec, ensure_ascii=False)],
       ["LPUSH", "top:list", rid], ["LTRIM", "top:list", "0", "299"],
       ["LPUSH", "top:ph:" + phone, rid], ["LTRIM", "top:ph:" + phone, "0", "19"])
    return {"ok": True, "id": rid}
