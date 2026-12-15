import json, os, re, hashlib, hmac, secrets, time, base64, binascii, urllib.request, urllib.parse, urllib.error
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



ML_TTL = 1800


def deliver_link(to, link):
    """Email a one-click login link. Returns 'sent' or 'queued'."""
    subject = "دخول حسابك في " + BRAND
    body = ("أهلاً،\n\nدوس على اللينك ده لدخول حسابك. اللينك صالح مرة واحدة ولمدة 30 دقيقة:\n\n"
            + link + "\n\nلو مش إنت اللي طلبت الدخول، تجاهل الإيميل ده.\n\n" + BRAND)
    try:
        gmail_send(to, subject, body)
        return "sent"
    except Exception:
        pass
    key, frm = os.environ.get("BREVO_API_KEY"), os.environ.get("MAIL_FROM")
    if key and frm:
        try:
            payload = {"sender": {"email": frm, "name": BRAND}, "to": [{"email": to}],
                       "replyTo": {"email": frm, "name": BRAND}, "subject": subject, "textContent": body}
            req = urllib.request.Request("https://api.brevo.com/v3/smtp/email", json.dumps(payload).encode(),
                                         {"api-key": key, "Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=6).read()
            return "sent"
        except Exception:
            pass
    item = json.dumps({"i": secrets.token_hex(6), "to": to, "code": link, "t": int(time.time())})
    kv(["LPUSH", "mailq", item], ["LTRIM", "mailq", "0", str(MQ_MAX - 1)])
    return "queued"


# ================= الموظف: فحص الموقع دوريًا وإرسال تقرير =================
EMP_SITE = "https://alrayan-ai.vercel.app"
# إيقاف مؤقت لإرسال تقرير الموظف لحد ما يتأكد عنوان المستلم (قرار محمد 15/12).
# التقرير بيتولّد وبيتسجل عادي، بس مش بيتبعت ولا بيتحط في الطابور. رجّعها False لما العنوان يتأكد.
EMP_PAUSE_SEND = True
EMP_CHECKS = [("/", "الريان"), ("/learn.html", "learn"), ("/certificate.html", "شهادة"),
              ("/py.html", "python"), ("/admin.html", "لوحة"), ("/topup.html", "نت كونكت"),
              ("/account?pub=users", "users"), ("/api/account.py?pub=users", "users")]


def _probe(path, marker=None):
    t0 = time.time()
    try:
        req = urllib.request.Request(EMP_SITE + path, headers={"User-Agent": "alrayan-employee/1.0"})
        with urllib.request.urlopen(req, timeout=10) as r:
            body = r.read(400000).decode("utf-8", "replace")
            code = r.getcode()
    except urllib.error.HTTPError as e:
        return {"path": path, "ok": False, "code": e.code, "ms": int((time.time() - t0) * 1000), "why": "HTTP " + str(e.code)}
    except Exception as e:
        return {"path": path, "ok": False, "code": 0, "ms": int((time.time() - t0) * 1000), "why": "تعذر الوصول: " + str(e)[:80]}
    ms = int((time.time() - t0) * 1000)
    miss = bool(marker) and marker not in body
    return {"path": path, "ok": (code == 200 and not miss), "code": code, "ms": ms,
            "why": ("رجعت 200 بس مافيهاش العلامة المتوقعة" if miss else ""), "len": len(body)}


def _mlog(action, d):
    """Write one line to adminlog so a mail problem shows up instead of disappearing."""
    try:
        kv(["LPUSH", "adminlog", json.dumps({"t": int(time.time()), "u": "mail", "a": action,
                                             "d": json.dumps(d, ensure_ascii=False)[:180]}, ensure_ascii=False)],
           ["LTRIM", "adminlog", "0", "499"])
    except Exception:
        pass


def _mail(to, subject, text):
    """Same sender as the daily report: Gmail API, then Brevo, then the retry queue.
    Every failure is logged; the queue keeps the subject and the full text so it can be retried."""
    errs = {}
    try:
        gmail_send(to, subject, text)
        return "sent"
    except Exception as e:
        errs["gmail"] = str(e)[:100]
    key, frm = os.environ.get("BREVO_API_KEY"), os.environ.get("MAIL_FROM")
    if key and frm:
        try:
            payload = {"sender": {"email": frm, "name": BRAND}, "to": [{"email": to}],
                       "replyTo": {"email": frm, "name": BRAND}, "subject": subject, "textContent": text}
            req = urllib.request.Request("https://api.brevo.com/v3/smtp/email", json.dumps(payload).encode(),
                                         {"api-key": key, "Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=8).read()
            return "sent"
        except Exception as e:
            errs["brevo"] = str(e)[:100]
    else:
        errs["brevo"] = "not configured"
    item = json.dumps({"i": secrets.token_hex(6), "to": to, "subj": str(subject)[:150],
                       "code": text[:4000], "t": int(time.time())}, ensure_ascii=False)
    try:
        kv(["LPUSH", "mailq", item], ["LTRIM", "mailq", "0", str(MQ_MAX - 1)])
    except Exception as e:
        errs["kv"] = str(e)[:80]
    _mlog("mail_queued", {"to": to, "subj": str(subject)[:50], "err": errs})
    return "queued"


def drain_mailq(limit=3):
    """Retry mail that fell into the queue because Gmail/Brevo failed. Any mail type, not only codes.
    Returns how many items were delivered and removed from the queue."""
    try:
        raw = kv(["LRANGE", "mailq", "0", str(MQ_MAX - 1)])[0].get("result") or []
    except Exception:
        return 0
    n = 0
    for x in raw:
        if n >= limit:
            break
        try:
            d = json.loads(x)
        except Exception:
            kv(["LREM", "mailq", "1", x])
            continue
        to = str(d.get("to") or "")
        body = str(d.get("code") or "")
        subj = str(d.get("subj") or "").strip()
        if "@" not in to:
            kv(["LREM", "mailq", "1", x])
            continue
        age = time.time() - int(d.get("t") or 0)
        if not subj and age > PEND_TTL:
            # old-style item (code or link, text cut at 1500 chars, no subject): already expired
            kv(["LREM", "mailq", "1", x])
            _mlog("mail_dropped_stale", {"to": to, "age": int(age)})
            continue
        if age > 86400:
            kv(["LREM", "mailq", "1", x])
            _mlog("mail_dropped_stale", {"to": to, "age": int(age)})
            continue
        if not subj:
            # old-style item: a login code or a login link, rebuild the template
            if re.fullmatch(r"\d{4,8}", body.strip()):
                try:
                    s2, b2 = get_tpl()
                    subj = s2.replace("{CODE}", body.strip())
                    body = b2.replace("{CODE}", body.strip())
                except Exception:
                    subj = "كود الدخول - " + BRAND
            elif body.strip().lower().startswith("http"):
                subj = "دخول حسابك في " + BRAND
            else:
                subj = "رسالة من " + BRAND
        try:
            gmail_send(to, subj, body)
        except Exception:
            continue
        try:
            kv(["LREM", "mailq", "1", x])
        except Exception:
            pass
        n += 1
        _mlog("mail_drained", {"to": to, "subj": subj[:50]})
    return n


def emp_review(bad):
    """AI pass: real error or false alarm."""
    if not bad:
        return []
    sysp = ("أنت مراجع تقني لموقع ويب. عندك نتائج فحص آلي لصفحات فشلت. "
            "لكل عنصر قرر: خطأ حقيقي (real) ولا إنذار كاذب (false) - مثلاً الصفحة رجعت 200 "
            "بس نص العلامة اللي بندور عليه اتغير، أو الفشل مؤقت. "
            "رد بـ JSON فقط بالشكل: [{\"path\":\"...\",\"verdict\":\"real\"|\"false\",\"note\":\"سطر قصير\"}]")
    try:
        out = _gemini_text(sysp, json.dumps(bad, ensure_ascii=False), max_tokens=900, total=25)
        m = re.search(r"\[.*\]", out or "", re.S)
        return json.loads(m.group(0)) if m else []
    except Exception:
        return []


def emp_report(now=None):
    now = now or time.time()
    res = [_probe(p, mk) for p, mk in EMP_CHECKS]
    good = [r for r in res if r["ok"]]
    bad = [r for r in res if not r["ok"]]
    rev = {}
    for x in emp_review(bad):
        if isinstance(x, dict) and x.get("path"):
            rev[str(x["path"])] = x
    real = [r for r in bad if rev.get(r["path"], {}).get("verdict") != "false"]
    false_alarms = [r for r in bad if rev.get(r["path"], {}).get("verdict") == "false"]
    stamp = time.strftime("%Y-%m-%d %H:%M", time.gmtime(now + 7200))
    lines = ["تقرير الموظف - " + BRAND, "الوقت: " + stamp + " (توقيت القاهرة)", "",
             "فحصت " + str(len(res)) + " صفحة/خدمة على " + EMP_SITE, "",
             "اللي شغال صح (" + str(len(good)) + "):"]
    for r in good:
        lines.append("- " + r["path"] + " - تمام (200 في " + str(r["ms"]) + " مللي)")
    lines.append("")
    lines.append("الأخطاء (" + str(len(real)) + "):")
    if not real:
        lines.append("- مفيش أخطاء حقيقية النهارده.")
    for r in real:
        note = rev.get(r["path"], {}).get("note") or r.get("why") or "فشل"
        lines.append("- " + r["path"] + " - " + note + " (كود " + str(r["code"]) + "، " + str(r["ms"]) + " مللي)")
    if false_alarms:
        lines.append("")
        lines.append("إنذارات كاذبة (" + str(len(false_alarms)) + ") - مش محتاجة تصليح:")
        for r in false_alarms:
            note = rev.get(r["path"], {}).get("note") or "الصفحة شغالة والعلامة اتغيرت"
            lines.append("- " + r["path"] + " - " + note)
    lines += ["", "ده فحص آلي + مراجعة AI، مش بديل عن تجربة بإيدك.", "", BRAND]
    stats = {"pages": len(res), "ok": len(good), "bad": len(bad), "real": len(real), "false": len(false_alarms)}
    return "تقرير الموظف - " + stamp, "\n".join(lines), stats


def run_employee(now=None, force=False):
    now = now or time.time()
    try:
        cfg = json.loads(kv(["GET", "emp:cfg"])[0].get("result") or "{}")
    except Exception:
        return {"skipped": "no-config"}
    email = str(cfg.get("email") or "").strip().lower()
    if not email or not EMAIL_RE.fullmatch(email):
        return {"skipped": "no-email"}
    if cfg.get("on") is False and not force:
        return {"skipped": "off"}
    lt = time.gmtime(now + 7200)
    today = time.strftime("%Y-%m-%d", lt)
    hm = time.strftime("%H:%M", lt)
    want = str(cfg.get("time") or "09:00")
    try:
        last = kv(["GET", "emp:last"])[0].get("result")
    except Exception:
        last = None
    if not force:
        if last == today:
            return {"skipped": "done-today"}
        if hm < want:
            return {"skipped": "not-yet"}
    subject, text, stats = emp_report(now)
    if EMP_PAUSE_SEND:
        mode = "paused"
        try:
            kv(["SET", "emp:lasttext", json.dumps({"subj": subject, "text": text, "to": email, "t": int(now)}, ensure_ascii=False), "EX", "604800"])
        except Exception:
            pass
        _mlog("emp_paused", {"to": email, "subj": subject[:50]})
    else:
        mode = _mail(email, subject, text)
    kv(["SET", "emp:last", today, "EX", "172800"],
       ["SET", "emp:lastres", json.dumps({"at": int(now), "stats": stats, "mode": mode}, ensure_ascii=False), "EX", "1209600"])
    return {"ok": True, "mode": mode, "stats": stats, "subject": subject}


# ================= الدخول بالدعوة =================
INV_PER_USER = 3


def inv_on():
    try:
        return (kv(["GET", "inv:mode"])[0].get("result") or "") == "1"
    except Exception:
        return False


def inv_left(sub):
    try:
        used = int(kv(["GET", "invn:" + str(sub)])[0].get("result") or 0)
    except Exception:
        used = 0
    return max(0, INV_PER_USER - used)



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

def _kv_get(key, tries=3):
    """Read one KV key with a couple of retries; returns (value, ok). ok is False if every attempt raised."""
    for i in range(tries):
        try:
            r = kv(["GET", key])
            return str(((r[0].get("result") if r else "") or "")), True
        except Exception:
            if i + 1 < tries:
                time.sleep(0.4)
    return "", False


def _auto_log(res):
    """Record the automatic report outcome in adminlog so it shows in the admin activity log."""
    try:
        kv(["LPUSH", "adminlog", json.dumps({"t": int(time.time()), "u": "cron", "a": "dailyrep_auto",
                                             "d": json.dumps(res, ensure_ascii=False)[:180]}, ensure_ascii=False)],
           ["LTRIM", "adminlog", "0", "499"])
    except Exception:
        pass


def send_owner_report_daily():
    """Send the daily owner report once per day. Called by the daily cron; dedupe via ownerrep_last."""
    now = int(time.time())
    day = time.strftime("%Y-%m-%d", time.gmtime())
    raw, ok = _kv_get("ownerrep")
    to = raw.strip().lower()[:200]
    if not ok:
        res = {"error": "kv read failed", "day": day}
        _auto_log(res)
        return res
    if not to or "@" not in to:
        res = {"skipped": "no owner email", "day": day}
        _auto_log(res)
        return res
    last, lok = _kv_get("ownerrep_last")
    if lok and last == day:
        return {"skipped": "already sent today", "day": day}
    yday = time.strftime("%Y-%m-%d", time.gmtime(now - 86400))
    kinds = ("chat", "image", "voice")
    cmds = [["GET", "stat:%s:%s" % (k, day)] for k in kinds]
    cmds += [["GET", "stat:%s:%s" % (k, yday)] for k in kinds]
    cmds += [["GET", "stat:users"], ["GET", "stat:req"], ["LRANGE", "recent:build", "0", "49"],
             ["LRANGE", "recent:chat", "0", "9"], ["LRANGE", "adminlog", "0", "49"], ["LLEN", "mailq"]]
    res = []
    for _try in range(3):
        try:
            res = kv(*cmds) or []
            break
        except Exception as _e:
            if _try == 2:
                res = []
            else:
                time.sleep(0.6)

    def g(i):
        return res[i].get("result") if i < len(res) else None

    def num(i):
        try:
            return int(g(i) or 0)
        except Exception:
            return 0

    def jl(i):
        out = []
        for x in (g(i) or []):
            try:
                out.append(json.loads(x))
            except Exception:
                pass
        return out

    today = {k: num(i) for i, k in enumerate(kinds)}
    yest = {k: num(3 + i) for i, k in enumerate(kinds)}
    b24 = [b for b in jl(8) if int(b.get("t", 0)) >= now - 86400]
    a24 = [a for a in jl(10) if int(a.get("t", 0)) >= now - 86400]
    qs = []
    for _x in jl(9):
        _q = re.sub(r"^(\s*\[[^\]]*\])+\s*", "", str(_x.get("q", ""))).strip()
        if _q:
            qs.append(_q[:80])
        if len(qs) >= 5:
            break
    _degraded = not res
    L = ["📊 تقرير الريان AI — " + day,
         "",
         "👥 إجمالي المستخدمين: %d" % num(6),
         "💬 محادثات النهارده: %d (أمس: %d)" % (today["chat"], yest["chat"]),
         "🖼️ صور النهارده: %d (أمس: %d)" % (today["image"], yest["image"]),
         "🎙️ صوت النهارده: %d (أمس: %d)" % (today["voice"], yest["voice"]),
         "🌐 مواقع/أدوات اتبنت في 24 ساعة: %d" % len(b24),
         "📩 طلبات زوار المواقع (إجمالي): %d" % num(7),
         "🔐 عمليات أدمن في 24 ساعة: %d" % len(a24),
         "📬 رسائل معلقة في الطابور (محتاجة إعادة إرسال): %d" % num(11)]
    if qs:
        L += ["", "أكثر الأسئلة:"] + ["• " + q for q in qs]
    if _degraded:
        L += ["", "⚠️ بعض الأرقام فوق مش متاحة دلوقتي (تعذر قراءة الإحصاءات)."]
    L += ["", "— " + BRAND]
    text = "\n".join(L)
    subj = "تقرير الريان AI اليومي — " + day
    sent = False
    for attempt in range(2):
        try:
            gmail_send(to, subj, text)
            sent = True
            break
        except Exception:
            if attempt == 0:
                time.sleep(1.5)
    if not sent:
        key, frm = os.environ.get("BREVO_API_KEY"), os.environ.get("MAIL_FROM")
        if key and frm:
            try:
                payload = {"sender": {"email": frm, "name": BRAND},
                           "to": [{"email": to}], "replyTo": {"email": frm, "name": BRAND},
                           "subject": subj, "textContent": text}
                urllib.request.urlopen(urllib.request.Request(
                    "https://api.brevo.com/v3/smtp/email", json.dumps(payload).encode(),
                    {"api-key": key, "Content-Type": "application/json"}), timeout=8).read()
                sent = True
            except Exception:
                pass
    if not sent:
        res = {"error": "send failed", "day": day}
        _auto_log(res)
        return res
    try:
        kv(["SET", "ownerrep_last", day],
           ["LPUSH", "adminlog", json.dumps({"t": now, "u": "cron", "a": "dailyrep_send",
                                             "d": "to=" + to + " (auto)"}, ensure_ascii=False)],
           ["LTRIM", "adminlog", "0", "499"])
    except Exception:
        pass
    res = {"ok": True, "to": to, "day": day}
    _auto_log(res)
    return res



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
            if (q.get("pub") or [""])[0] == "users":
                try:
                    n = int(kv(["GET", "stat:users"])[0].get("result") or 0)
                except Exception:
                    n = 0
                return self._send({"users": n})
            if m == "count":
                return self._send({"pending": int(kv(["LLEN", "mailq"])[0].get("result") or 0)})
            if (q.get("remind") or [""])[0] == "1":
                if rate("rl:remind", 6, 3600):
                    return self._send({"error": "rate"}, 429)
                out = run_reminders(time.time())
                out["tasks"] = run_due_tasks(time.time())
                try:
                    out["report"] = send_owner_report_daily()
                except Exception as e:
                    out["report"] = {"error": str(e)[:120]}
                    _auto_log({"error": "exception: " + str(e)[:150]})
                return self._send(out)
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
                if kv(["SET", "taskrun:last", "1", "NX", "EX", "60"])[0].get("result") == "OK":
                    run_due_tasks(time.time())
                if kv(["SET", "emprun:last", "1", "NX", "EX", "300"])[0].get("result") == "OK":
                    run_employee(time.time())
                if kv(["SET", "mqdrain:last", "1", "NX", "EX", "600"])[0].get("result") == "OK":
                    drain_mailq()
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
            if act in ("taskadd", "tasklist", "taskdel", "taskrun", "taskdone"):
                tok = cookie_token(self.headers)
                s = kv(["GET", "sess:" + tok])[0].get("result") if tok else None
                if not s:
                    return self._send({"error": "login"}, 401)
                sj = json.loads(s)
                sub = sj.get("sub")
                if not sub:
                    return self._send({"error": "login"}, 401)
                if act == "tasklist":
                    allm = kv(["HGETALL", "tasks:" + sub])[0].get("result") or []
                    items = []
                    for i in range(0, len(allm) - 1, 2):
                        try:
                            items.append(json.loads(allm[i + 1]))
                        except Exception:
                            pass
                    items.sort(key=lambda x: x.get("created", 0), reverse=True)
                    return self._send({"items": items[:30], "now": int(time.time())})
                if act == "taskadd":
                    text = str(body.get("text", "")).strip()[:600]
                    tspec = str(body.get("time", "")).strip()[:200]
                    if not text or not tspec:
                        return self._send({"error": "اكتب المهمة والوقت الأول"}, 400)
                    cnt = int(kv(["HLEN", "tasks:" + sub])[0].get("result") or 0)
                    if cnt >= 20:
                        return self._send({"error": "وصلت الحد الأقصى (20 مهمة). امسح مهام قديمة الأول."}, 429)
                    sched, desc = parse_time_ar(tspec, time.time())
                    if not sched:
                        return self._send({"error": "مش فاهم الوقت. جرّب: «بعد ٥ دقايق» أو «الساعة ٩ بالليل» أو «بكرة الساعة ٨ الصبح» أو «كل يوم الساعة ٩» أو «كل جمعة الساعة ٨»"}, 400)
                    kind = task_kind(text)
                    tid = secrets.token_hex(6)
                    nr = next_run(sched, time.time())
                    task = {"id": tid, "text": text, "kind": kind, "sched": sched, "desc": desc,
                            "created": int(time.time()), "status": "active", "attempts": 0, "next_run": nr}
                    sid = str(body.get("sid", "")).strip()
                    if kind == "site" and re.fullmatch(r"[0-9a-f]{16}", sid):
                        task["sid"] = sid
                    kv(["HSET", "tasks:" + sub, tid, json.dumps(task, ensure_ascii=False)], ["ZADD", "tasks:due", str(nr), sub + ":" + tid])
                    return self._send({"ok": True, "task": task})
                if act == "taskdel":
                    tid = str(body.get("id", ""))
                    if not re.fullmatch(r"[0-9a-f]{12}", tid):
                        return self._send({"error": "bad id"}, 400)
                    kv(["HDEL", "tasks:" + sub, tid], ["ZREM", "tasks:due", sub + ":" + tid])
                    return self._send({"ok": True})
                if act == "taskrun":
                    tid = str(body.get("id", ""))
                    if not re.fullmatch(r"[0-9a-f]{12}", tid):
                        return self._send({"error": "bad id"}, 400)
                    if not kv(["HGET", "tasks:" + sub, tid])[0].get("result"):
                        return self._send({"error": "المهمة مش موجودة"}, 404)
                    kv(["ZADD", "tasks:due", str(int(time.time())), sub + ":" + tid])
                    run_due_tasks(time.time(), 2)
                    raw = kv(["HGET", "tasks:" + sub, tid])[0].get("result")
                    return self._send({"ok": True, "task": json.loads(raw) if raw else None})
                if act == "taskdone":
                    tid = str(body.get("id", ""))
                    raw = kv(["HGET", "tasks:" + sub, tid])[0].get("result")
                    if not raw:
                        return self._send({"error": "not found"}, 404)
                    task = json.loads(raw)
                    sched = task.get("sched") or {}
                    if sched.get("type") in ("daily", "weekly"):
                        task["status"] = "active"
                        nr = next_run(sched, time.time())
                        task["next_run"] = nr
                        kv(["ZADD", "tasks:due", str(nr), sub + ":" + tid])
                    else:
                        task["status"] = "done"
                    task["last_run"] = int(time.time())
                    task.pop("error", None)
                    kv(["HSET", "tasks:" + sub, tid, json.dumps(task, ensure_ascii=False)])
                    return self._send({"ok": True, "task": task})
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
            if act == "magic_send":
                em = str(body.get("email", body.get("username", ""))).strip().lower()
                if not EMAIL_RE.fullmatch(em):
                    return self._send({"error": "اكتب إيميل صحيح"}, 400)
                if rate("rl:ml:ip:" + ip, 12, 900) or rate("rl:ml:e:" + em, 6, 900):
                    return self._send({"error": "طلبت لينك كتير، جرّب بعد شوية"}, 429)
                if not int(kv(["EXISTS", "user:" + em])[0].get("result") or 0) and not int(kv(["EXISTS", "mlx:" + em])[0].get("result") or 0):
                    return self._send({"error": "الإيميل ده مش متضاف، كلّم الإدارة"}, 404)
                tok = secrets.token_urlsafe(32)
                kv(["SET", "ml:" + hashlib.sha256(tok.encode()).hexdigest(), em, "EX", str(ML_TTL)])
                link = "https://alrayan-ai.vercel.app/?ml=" + tok
                return self._send({"sent": True, "email": mask_email(em), "mode": deliver_link(em, link)})
            if act == "magic_login":
                tok = str(body.get("token", "")).strip()
                if not re.fullmatch(r"[A-Za-z0-9_-]{20,64}", tok):
                    return self._send({"error": "اللينك مش صحيح"}, 400)
                if rate("rl:mlogin:ip:" + ip, 40, 900):
                    return self._send({"error": "محاولات كتير، جرّب بعد شوية"}, 429)
                mkey = "ml:" + hashlib.sha256(tok.encode()).hexdigest()
                em = kv(["GET", mkey])[0].get("result")
                if not em:
                    return self._send({"error": "اللينك انتهى أو اتستخدم قبل كده، اطلب لينك جديد"}, 401)
                kv(["DEL", mkey])
                su = kv(["GET", "user:" + em])[0].get("result")
                if not su:
                    return self._send({"error": "الإيميل ده مش متضاف"}, 404)
                user = json.loads(su)
                return self._send({"name": user.get("name") or mask(em)}, cookie=self._session(user, em))
            if act == "inv_state":
                return self._send({"on": inv_on()})
            if act == "wait_join":
                if not inv_on():
                    return self._send({"error": "التسجيل مفتوح عادي، مش محتاج دعوة"}, 400)
                em = str(body.get("email", "")).strip().lower()
                if not EMAIL_RE.fullmatch(em):
                    return self._send({"error": "اكتب إيميل صحيح"}, 400)
                if rate("rl:wl:ip:" + ip, 10, 3600):
                    return self._send({"error": "محاولات كتير، جرّب بعد شوية"}, 429)
                kv(["SET", "wl:" + em, json.dumps({"email": em, "t": int(time.time())}, ensure_ascii=False), "EX", "7776000"],
                   ["INCR", "wl:count"])
                return self._send({"ok": True, "email": mask_email(em)})
            if act in ("wl_get", "wl_approve", "wl_del"):
                apw = os.environ.get("ADMIN_PASSWORD") or ""
                aus = os.environ.get("ADMIN_USER") or "mm"
                okadm = bool(apw) and hmac.compare_digest(str(body.get("password", "")).encode(), apw.encode()) \
                    and hmac.compare_digest(str(body.get("username", "")).encode(), aus.encode())
                if not okadm:
                    return self._send({"error": "unauthorized"}, 401)
                if act == "wl_del":
                    em = str(body.get("email", "")).strip().lower()
                    if not EMAIL_RE.fullmatch(em):
                        return self._send({"error": "إيميل غير صحيح"}, 400)
                    kv(["DEL", "wl:" + em])
                    return self._send({"ok": True})
                if act == "wl_approve":
                    em = str(body.get("email", "")).strip().lower()
                    if not EMAIL_RE.fullmatch(em):
                        return self._send({"error": "إيميل غير صحيح"}, 400)
                    code = secrets.token_urlsafe(12)
                    rec = {"by": "admin", "byname": "الإدارة", "email": em, "t": int(time.time()), "used": 0}
                    kv(["SET", "inv:" + code, json.dumps(rec, ensure_ascii=False), "EX", "2592000"],
                       ["INCR", "inv:created"], ["DEL", "wl:" + em])
                    link = "https://alrayan-ai.vercel.app/?inv=" + code
                    txt = ("أهلاً،\n\nوافقت الإدارة على طلبك للانضمام لموقع " + BRAND + ".\n\n"
                           "افتح اللينك ده وسجّل بنفس الإيميل اللي وصلك عليه (صالح 30 يوم ومرة واحدة):\n\n" + link +
                           "\n\n" + BRAND)
                    mode = _mail(em, "تم قبولك — دعوة للانضمام إلى " + BRAND, txt)
                    return self._send({"ok": True, "email": em, "mode": mode})
                try:
                    r = kv(["SCAN", "0", "MATCH", "wl:*", "COUNT", "200"])
                    keys = [x for x in (r[0].get("result") or [])[1::2]] if r else []
                    rows = []
                    if keys:
                        vals = kv(*[["GET", k] for k in keys[:100]])
                        for v in vals or []:
                            if v.get("result"):
                                try:
                                    rows.append(json.loads(v["result"]))
                                except Exception:
                                    pass
                    rows.sort(key=lambda x: -int(x.get("t") or 0))
                    return self._send({"waiting": rows[:100], "count": len(rows)})
                except Exception:
                    return self._send({"waiting": [], "count": 0})
            if act in ("inv_info", "inv_send"):
                tok = cookie_token(self.headers)
                srec = kv(["GET", "sess:" + tok])[0].get("result") if tok else None
                if not srec:
                    return self._send({"error": "login"}, 401)
                sj = json.loads(srec)
                on = inv_on()
                if act == "inv_info":
                    return self._send({"on": on, "left": inv_left(sj.get("sub")), "total": INV_PER_USER})
                em = str(body.get("email", "")).strip().lower()
                if not EMAIL_RE.fullmatch(em):
                    return self._send({"error": "اكتب إيميل صحيح لصاحبك"}, 400)
                if not on:
                    return self._send({"error": "الدعوات مش شغالة دلوقتي"}, 400)
                if inv_left(sj.get("sub")) <= 0:
                    return self._send({"error": "خلصت الـ3 دعوات بتوعك"}, 403)
                if rate("rl:inv:" + str(sj.get("sub")), 10, 3600):
                    return self._send({"error": "بعثت دعوات كتير، جرّب بعد شوية"}, 429)
                code = secrets.token_urlsafe(12)
                rec = {"by": sj.get("sub"), "byname": sj.get("name"), "email": em, "t": int(time.time()), "used": 0}
                kv(["SET", "inv:" + code, json.dumps(rec, ensure_ascii=False), "EX", "2592000"],
                   ["INCR", "invn:" + str(sj.get("sub"))], ["INCR", "inv:created"])
                link = "https://alrayan-ai.vercel.app/?inv=" + code
                txt = ("أهلاً،\n\n" + str(sj.get("name") or "صاحبك") + " بعتلك دعوة تدخل بيها موقع " + BRAND + ".\n\n"
                       "افتح اللينك ده وسجّل بنفس الإيميل اللي وصلك عليه (صالح 30 يوم ومرة واحدة):\n\n" + link +
                       "\n\nلو مش عارف الحكاية، تجاهل الرسالة.\n\n" + BRAND)
                mode = _mail(em, "دعوة للانضمام إلى " + BRAND, txt)
                return self._send({"ok": True, "mode": mode, "left": inv_left(sj.get("sub")), "email": mask_email(em)})
            if act in ("inv_get", "inv_set"):
                apw = os.environ.get("ADMIN_PASSWORD") or ""
                aus = os.environ.get("ADMIN_USER") or "mm"
                okadm = bool(apw) and hmac.compare_digest(str(body.get("password", "")).encode(), apw.encode()) \
                    and hmac.compare_digest(str(body.get("username", "")).encode(), aus.encode())
                if not okadm:
                    return self._send({"error": "unauthorized"}, 401)
                if act == "inv_set":
                    want = "1" if body.get("on") else "0"
                    kv(["SET", "inv:mode", want])
                    return self._send({"ok": True, "on": want == "1"})
                r = kv(["GET", "inv:mode"], ["GET", "inv:created"], ["GET", "inv:used"])
                return self._send({"on": (r[0].get("result") or "") == "1",
                                   "created": int(r[1].get("result") or 0), "used": int(r[2].get("result") or 0)})
            if act in ("emp_get", "emp_set", "emp_run"):
                apw = os.environ.get("ADMIN_PASSWORD") or ""
                aus = os.environ.get("ADMIN_USER") or "mm"
                okadm = bool(apw) and hmac.compare_digest(str(body.get("password", "")).encode(), apw.encode()) \
                    and hmac.compare_digest(str(body.get("username", "")).encode(), aus.encode())
                if not okadm:
                    return self._send({"error": "unauthorized"}, 401)
                if act == "emp_set":
                    em = str(body.get("email", "")).strip().lower()
                    if em and not EMAIL_RE.fullmatch(em):
                        return self._send({"error": "اكتب إيميل صحيح"}, 400)
                    tm = str(body.get("time", "09:00")).strip()
                    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", tm):
                        return self._send({"error": "اكتب الوقت بالشكل 09:00"}, 400)
                    cfg = {"email": em, "time": tm, "on": bool(body.get("on", True))}
                    kv(["SET", "emp:cfg", json.dumps(cfg, ensure_ascii=False)])
                    return self._send({"ok": True, "cfg": cfg})
                if act == "emp_run":
                    return self._send(run_employee(time.time(), force=True))
                try:
                    cfg = json.loads(kv(["GET", "emp:cfg"])[0].get("result") or "{}")
                except Exception:
                    cfg = {}
                last = kv(["GET", "emp:last"])
                lres = kv(["GET", "emp:lastres"])
                return self._send({"cfg": {"email": cfg.get("email", ""), "time": cfg.get("time", "09:00"), "on": cfg.get("on", True)},
                                   "last": (last[0].get("result") if last else None),
                                   "lastres": (json.loads(lres[0].get("result")) if lres and lres[0].get("result") else None)})
            raw = str(body.get("username", body.get("phone", ""))).strip()
            pw = str(body.get("password", ""))
            phone = norm_phone(raw)
            username = phone or raw.lower()
            if act == "signup" and not phone:
                return self._send({"error": "اكتب رقم موبايل مصري صحيح (مثال 01012345678)"}, 400)
            if not phone and not re.fullmatch(r"[a-z0-9_.-]{3,30}", username) and not EMAIL_RE.fullmatch(username):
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
                invcode = str(body.get("invite", "")).strip()
                if inv_on():
                    rec = None
                    if re.fullmatch(r"[A-Za-z0-9_-]{8,40}", invcode):
                        try:
                            raw = kv(["GET", "inv:" + invcode])[0].get("result")
                            rec = json.loads(raw) if raw else None
                        except Exception:
                            rec = None
                    if not rec or rec.get("used"):
                        return self._send({"error": "التسجيل بالدعوة بس دلوقتي — اطلب دعوة من صاحب الموقع"}, 403)
                    if str(rec.get("email", "")).lower() != email:
                        return self._send({"error": "الدعوة دي مش على الإيميل ده، استخدم نفس الإيميل اللي وصله اللينك"}, 400)
                salt = secrets.token_bytes(16)
                code = "%06d" % secrets.randbelow(10 ** 6)
                cs = secrets.token_hex(8)
                pend = {"u": username, "email": email, "salt": salt.hex(), "hash": hash_pw(pw, salt),
                        "cs": cs, "ch": chash(code, cs), "tries": 0, "t": int(time.time())}
                if inv_on() and invcode:
                    pend["inv"] = invcode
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
                if pend.get("inv"):
                    try:
                        raw = kv(["GET", "inv:" + pend["inv"]])[0].get("result")
                        rec = json.loads(raw) if raw else {}
                        rec.update({"used": 1, "used_by": username, "used_at": int(time.time())})
                        cmds = [["SET", "inv:" + pend["inv"], json.dumps(rec, ensure_ascii=False), "EX", "31536000"],
                                ["INCR", "inv:used"]]
                        if rec.get("by"):
                            cmds.append(["INCR", "invused:" + str(rec["by"])])
                        kv(*cmds)
                    except Exception:
                        pass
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


# ===================== مهمه — مهام مجدولة =====================
TASK_SYS = ("You are an expert front-end developer. Given a description (usually Arabic), produce ONE complete, "
            "self-contained HTML file (inline CSS and JavaScript, no build step, no external API keys; CDN libraries only if really needed). "
            "Responsive, mobile-first, premium modern design: Google Fonts fitting the topic (for Arabic: Tajawal, Cairo or Almarai), "
            "a deliberate 2-3 color palette with tasteful gradients, sticky glassy navbar, full-bleed hero, cards with soft shadows and rounded corners, "
            "icons as inline SVG only (never raw emoji), reveal-on-scroll animations. Real copy matching the description, never lorem ipsum. "
            "If the description is Arabic use lang=ar dir=rtl and Arabic text. If the user gives existing code and an edit request, return the full updated file. "
            "Output ONLY the HTML code, starting with <!DOCTYPE html>, no explanations, no markdown fences.")

_AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
_WD = {"سبت": 5, "احد": 6, "أحد": 6, "حد": 6, "اتنين": 0, "إثنين": 0, "اثنين": 0, "تلات": 1, "ثلاثاء": 1, "تلاته": 1, "ثلاثه": 1,
       "اربع": 2, "أربع": 2, "اربعاء": 2, "أربعاء": 2, "خميس": 3, "جمعه": 4, "جمعة": 4, "السبت": 5, "الاحد": 6, "الأحد": 6, "الاتنين": 0, "الإثنين": 0, "التنين": 0, "التلات": 1, "الثلاثاء": 1, "التلاته": 1,
       "الاربع": 2, "الأربع": 2, "الاربعاء": 2, "الأربعاء": 2, "الخميس": 3, "الجمعه": 4, "الجمعة": 4}
_NUMW = {"واحد": 1, "واحده": 1, "واحدة": 1, "اتنين": 2, "اثنين": 2, "ثنين": 2, "تلاته": 3, "تلاتة": 3, "ثلاثه": 3, "ثلاثة": 3,
         "اربعه": 4, "أربعه": 4, "اربعة": 4, "خمسه": 5, "خمسة": 5, "سته": 6, "ستة": 6, "سبعه": 7, "سبعة": 7,
         "تمانيه": 8, "ثمانيه": 8, "تسعه": 9, "تسعة": 9, "عشره": 10, "عشرة": 10, "خمس": 5, "تلات": 3, "اربع": 4, "أربع": 4, "سبع": 7, "تسع": 9, "ست": 6, "عشر": 10}


def _clean_ar(t):
    t = str(t or "").translate(_AR_DIGITS)
    return re.sub(r"[ً-ٰٟـ]", "", t)


def parse_time_ar(txt, now):
    """Arabic natural-language time -> (sched dict, arabic desc) or (None, None). Cairo time (UTC+2)."""
    t = _clean_ar(txt)
    if not t.strip():
        return None, None
    base = now + 7200

    def at_clock(day_shift=0):
        m = re.search(r"الساع[هة]\s+(\d{1,2})(?:[:.](\d{1,2}))?", t)
        if not m:
            return None
        h, mi = int(m.group(1)), int(m.group(2) or 0)
        if h > 24 or mi > 59:
            return None
        if h == 24:
            h = 0
        if re.search(r"مساء|بالليل|الليل|بليل|العصر|عصرا|المغرب|العشاء", t) and h < 12:
            h += 12
        elif re.search(r"الضهر|الظهر|ظهرا", t) and h < 11:
            h += 12
        g = time.gmtime(base + day_shift * 86400)
        return {"h": h, "m": mi, "ymd": (g.tm_year, g.tm_mon, g.tm_mday)}

    # بعد شوية / بعد N وحدة
    if re.search(r"بعد\s+(نص|نصف)\s+ساع", t):
        at = int(now + 1800)
        g = time.gmtime(at + 7200)
        return {"type": "once", "at": at}, "مرة واحدة بعد نص ساعة (%02d:%02d)" % (g.tm_hour, g.tm_min)
    if re.search(r"بعد\s+ربع\s+ساع", t):
        at = int(now + 900)
        g = time.gmtime(at + 7200)
        return {"type": "once", "at": at}, "مرة واحدة بعد ربع ساعة (%02d:%02d)" % (g.tm_hour, g.tm_min)
    m = re.search(r"بعد\s+(?:(\d{1,4}|[\u0621-\u064a]+)\s+)?(دقيقه|دقيقة|دقايق|دقائق|دقيقتين|ساعه|ساعة|ساعات|ساعتين|يوم|ايام|أيام|يومين|اسبوع|أسبوع|اسبوعين)", t)
    if m:
        unit = m.group(2)
        nraw = (m.group(1) or "").strip()
        n = int(nraw) if nraw.isdigit() else _NUMW.get(nraw, 0)
        if unit.endswith("تين") or unit in ("دقيقتين", "ساعتين", "يومين", "اسبوعين"):
            n = 2
        if n < 1:
            n = 1
        secs = 60 if unit.startswith("دق") else 3600 if unit.startswith("ساع") else 86400 if unit.startswith(("يوم", "ايا", "أيا")) else 604800
        at = int(now + n * secs)
        g = time.gmtime(at + 7200)
        un_ar = "دقيقة" if secs == 60 else "ساعة" if secs == 3600 else "يوم" if secs == 86400 else "أسبوع"
        return {"type": "once", "at": at}, "مرة واحدة بعد %d %s (%02d:%02d)" % (n, un_ar, g.tm_hour, g.tm_min)

    daily = bool(re.search(r"كل\s+(يوم|يوميا)", t))
    wd = None
    mw = re.search(r"كل\s+([ء-ي]+)", t)
    if mw and not daily:
        wd = _WD.get(mw.group(1))
    clock = at_clock(1 if re.search(r"بكره|بكرة|غدا|غداً", t) else 0)
    if daily:
        h, mi = (clock["h"], clock["m"]) if clock else (9, 0)
        return {"type": "daily", "h": h, "m": mi}, "كل يوم الساعة %02d:%02d" % (h, mi)
    if wd is None and re.search(r"كل\s+(اسبوع|أسبوع)", t):
        wd = time.gmtime(base).tm_wday
    if wd is not None:
        h, mi = (clock["h"], clock["m"]) if clock else (9, 0)
        nm = {5: "السبت", 6: "الأحد", 0: "الاتنين", 1: "التلات", 2: "الأربع", 3: "الخميس", 4: "الجمعة"}.get(wd, "")
        return {"type": "weekly", "wd": wd, "h": h, "m": mi}, "كل %s الساعة %02d:%02d" % (nm, h, mi)
    if clock:
        at = next_run({"type": "daily", "h": clock["h"], "m": clock["m"]}, now, force_tomorrow=bool(re.search(r"بكره|بكرة|غدا|غداً", t)))
        g = time.gmtime(at + 7200)
        return {"type": "once", "at": at}, "مرة واحدة يوم %d/%d الساعة %02d:%02d" % (g.tm_mday, g.tm_mon, g.tm_hour, g.tm_min)
    return None, None


def next_run(sched, now, force_tomorrow=False):
    """Next UTC run timestamp for a schedule, Cairo wall clock."""
    base = now + 7200
    g = time.gmtime(base)
    midnight = base - (g.tm_hour * 3600 + g.tm_min * 60 + g.tm_sec)
    if sched.get("type") == "once":
        return int(sched.get("at", now))
    h, mi = int(sched.get("h", 9)), int(sched.get("m", 0))
    if sched.get("type") == "weekly":
        wd = int(sched.get("wd", 0))
        ahead = (wd - time.gmtime(base).tm_wday) % 7
        cand = midnight + ahead * 86400 + h * 3600 + mi * 60
        if cand <= base:
            cand += 604800
        return int(cand - 7200)
    cand = midnight + (86400 if force_tomorrow else 0) + h * 3600 + mi * 60
    if cand <= base:
        cand += 86400
    return int(cand - 7200)


def task_kind(text):
    t = _clean_ar(text)
    if re.search(r"فيديو|مقطع", t):
        return "video"
    if re.search(r"موقع|تطبيق|صفحه|صفحة|لاندينج|website|web\s?app|landing", t, re.I):
        return "site"
    if re.search(r"صور[ةه]|رسم[ةه]|لوجو|شعار|logo|بوستر|خلفيه|خلفية", t, re.I):
        return "image"
    return "scenario"


def task_svc(kind):
    return {"image": "image", "video": "image", "site": "builder", "scenario": "chat"}.get(kind, "chat")


def task_quota_ok(sub, svc):
    """Check + count one use against the user's daily plan limit (same keys as the live gate)."""
    day = time.strftime("%Y-%m-%d", time.gmtime(time.time() + 7200))
    key = "use:%s:%s:%s" % (sub, svc, day)
    try:
        r = kv(["GET", "uflag:" + sub], ["GET", "cfg"], ["INCR", key], ["EXPIRE", key, "172800", "NX"],
                ["INCR", "usetot:%s:%s" % (sub, svc)])
        flags = json.loads(r[0].get("result") or "{}")
        cfg = json.loads(r[1].get("result") or "{}")
        used = int(r[2].get("result") or 0)
        dflt = {"free": {"chat": 30, "image": 5, "builder": 3, "voice": 30, "pedit": 10, "vedit": 3},
                "paid": {"chat": -1, "image": 50, "builder": 30, "voice": -1, "pedit": 100, "vedit": 30}}
        plan = "paid" if flags.get("plan") == "paid" and (not flags.get("until") or float(flags["until"]) > time.time()) else "free"
        limit = int(({**dflt[plan], **((cfg.get("limits") or {}).get(plan) or {})}).get(svc, 0))
        if limit >= 0 and used > limit:
            kv(["DECR", key], ["DECR", "usetot:%s:%s" % (sub, svc)])
            return False
        return True
    except Exception:
        return False


def _gemini(payload, tmax=20, total=50):
    key = os.environ.get("GEMINI_API_KEY", "")
    m0 = os.environ.get("MODEL", "gemini-3.1-flash-lite")
    t0, last = time.time(), None
    for m in (m0, m0, "gemini-2.5-flash-lite"):
        left = total - (time.time() - t0)
        if left < 4:
            break
        try:
            req = urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent?key=%s" % (m, key),
                                         json.dumps(payload).encode(), {"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=min(tmax, left - 1)) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            last = e
            if e.code not in (429, 500, 502, 503, 504):
                raise
            time.sleep(0.7)
        except Exception as e:
            last = e
    raise last or Exception("gemini")


def _gemini_text(sys_prompt, user_text, max_tokens=8000, total=50):
    payload = {"system_instruction": {"parts": [{"text": sys_prompt}]},
               "contents": [{"role": "user", "parts": [{"text": user_text}]}],
               "generationConfig": {"maxOutputTokens": max_tokens}}
    out = _gemini(payload, min(45, total - 3), total)["candidates"][0]["content"]["parts"][0]["text"].strip()
    return re.sub(r"\s*```$", "", re.sub(r"^```[a-zA-Z]*\s*", "", out))


def _blob_put_img(sub, data):
    tok = os.environ.get("MEDIA_READ_WRITE_TOKEN", "")
    store = os.environ.get("MEDIA_STORE_ID", "")
    access = "private"
    if not tok:
        tok = os.environ["BLOB_READ_WRITE_TOKEN"]
        store = tok.split("_")[3] if tok.count("_") >= 4 else os.environ.get("BLOB_STORE_ID", "")
        access = "public"
    path = "u/%s/%s.jpg" % (sub, secrets.token_hex(8))
    req = urllib.request.Request("https://vercel.com/api/blob/?pathname=" + urllib.parse.quote(path, safe=""), data, {
        "authorization": "Bearer " + tok, "x-api-version": "13",
        "x-vercel-blob-store-id": store, "x-api-blob-request-id": store + ":imgs",
        "x-api-blob-request-attempt": "0", "x-vercel-blob-access": access,
        "x-content-type": "image/jpeg", "x-content-length": str(len(data))}, method="PUT")
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def exec_task(sub, tid, task, now):
    """Run one scheduled task. Returns (ok, result dict or error str)."""
    kind, text = task.get("kind", "scenario"), str(task.get("text", ""))[:1000]
    svc = task_svc(kind)
    if kind != "video" and not task_quota_ok(sub, svc):
        return False, "quota"
    try:
        if kind == "video":
            return True, {"type": "video_ready"}
        if kind == "image":
            try:
                en = _gemini_text("Translate the user's Arabic image description into one short detailed English prompt for an AI image generator. Output only the English prompt.", text, 400, 20)
            except Exception:
                en = text
            seed = int.from_bytes(os.urandom(3), "big")
            purl = "https://image.pollinations.ai/prompt/%s?width=768&height=768&nologo=true&seed=%d" % (urllib.parse.quote(en[:500]), seed)
            data = b""
            for _ in range(3):
                try:
                    with urllib.request.urlopen(urllib.request.Request(purl, headers={"User-Agent": "Mozilla/5.0"}), timeout=25) as r:
                        data = r.read()
                    if len(data) > 2000:
                        break
                except Exception:
                    time.sleep(1.5)
            if len(data) < 2000:
                return False, "فشل توليد الصورة"
            res = _blob_put_img(sub, data)
            iid = secrets.token_hex(8)
            meta = {"url": res["url"], "t": int(now), "q": text[:200], "n": len(data)}
            kv(["HSET", "imgs:" + sub, iid, json.dumps(meta, ensure_ascii=False)], ["INCRBY", "stat:imgbytes", str(len(data))])
            allm = kv(["HGETALL", "imgs:" + sub])[0].get("result") or []
            items = sorted(((allm[i], json.loads(allm[i + 1])) for i in range(0, len(allm), 2)), key=lambda x: x[1].get("t", 0))
            old = items[:-60] if len(items) > 60 else []
            if old:
                kv(["HDEL", "imgs:" + sub] + [k for k, _ in old])
            log_event("image", "مهمه: " + text[:250])
            return True, {"type": "image", "id": iid, "url": "/api/imgs?id=" + iid}
        if kind == "site":
            sid = str(task.get("sid") or "")
            code_old = ""
            if sid:
                code_old = kv(["GET", "site:" + sid])[0].get("result") or ""
            desc = ("Existing code:\n" + code_old[:60000] + "\n\nRequested change:\n" + text) if code_old else text
            html = _gemini_text(TASK_SYS, desc[:61000], 16000, 55)
            if "<html" not in html.lower():
                return False, "فشل توليد الموقع"
            if not sid:
                sid = secrets.token_hex(8)
            title = re.sub(r"<[^>]+>", "", (re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S) or [None, "مهمه"])[1] or "موقع من مهمه").strip()[:60]
            kv(["SET", "site:" + sid, html, "EX", "86400000"],
               ["SET", "sm:" + sid, json.dumps({"sub": sub, "title": title, "t": int(now)}, ensure_ascii=False), "EX", "86400000"],
               ["LPUSH", "mysites:" + sub, sid], ["LPUSH", "sites:list", sid])
            log_event("builder", "مهمه: " + text[:250])
            return True, {"type": "site", "id": sid, "edit": bool(code_old)}
        # scenario
        out = _gemini_text("أنت كاتب سيناريوهات محترف. اكتب بالعربي سيناريو منظم بمشاهد واضحة وتعليق صوتي لكل مشهد، مناسب لإنتاج فيديو قصير.", text, 4000, 40)
        log_event("chat", "مهمه: " + text[:250])
        return True, {"type": "text", "text": out[:4000]}
    except Exception as e:
        return False, str(e)[:150]


def run_due_tasks(now, cap=4):
    """Execute due scheduled tasks. Called by the daily cron and opportunistically on /account activity."""
    try:
        due = kv(["ZRANGEBYSCORE", "tasks:due", "-inf", str(int(now)), "LIMIT", "0", str(cap)])[0].get("result") or []
    except Exception:
        return {"ran": 0}
    ran = 0
    for member in due:
        try:
            sub, tid = member.split(":", 1)
        except ValueError:
            kv(["ZREM", "tasks:due", member])
            continue
        try:
            raw = kv(["HGET", "tasks:" + sub, tid])[0].get("result")
            if not raw:
                kv(["ZREM", "tasks:due", member])
                continue
            task = json.loads(raw)
            if task.get("status") not in ("active",):
                kv(["ZREM", "tasks:due", member])
                continue
            ok, res = exec_task(sub, tid, task, now)
            task["last_run"] = int(now)
            sched = task.get("sched") or {}
            recurring = sched.get("type") in ("daily", "weekly")
            if ok:
                if res.get("type") == "video_ready":
                    task["status"] = "due_client"
                    kv(["ZREM", "tasks:due", member])
                elif recurring:
                    task["status"] = "active"
                    task["result"] = res
                    nr = next_run(sched, now)
                    task["next_run"] = nr
                    kv(["ZADD", "tasks:due", str(nr), member])
                else:
                    task["status"] = "done"
                    task["result"] = res
                    kv(["ZREM", "tasks:due", member])
                task["attempts"] = 0
            else:
                if res == "quota":
                    task["status"] = "active"
                    nr = next_run({"type": "daily", "h": 9, "m": 5}, now)
                    task["next_run"] = nr
                    task["error"] = "الحد اليومي خلص — هتتنفذ بكرة"
                    kv(["ZADD", "tasks:due", str(nr), member])
                else:
                    task["attempts"] = int(task.get("attempts", 0)) + 1
                    task["error"] = str(res)[:150]
                    if task["attempts"] >= 3:
                        task["status"] = "failed"
                        kv(["ZREM", "tasks:due", member])
                    else:
                        kv(["ZADD", "tasks:due", str(int(now + 900)), member])
            kv(["HSET", "tasks:" + sub, tid, json.dumps(task, ensure_ascii=False)])
            ran += 1
        except Exception:
            pass
    return {"ran": ran}
