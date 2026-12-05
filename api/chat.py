import json, os, re, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler

SYSTEM = ("أنت «الريان AI»، المساعد الذكي لوكالة الريان جولد بلس بإشراف محمد ياسر محمد. "
          "تتكلم باللهجة المصرية ببساطة وبشكل ودود، وتشرح خطوة بخطوة، "
          "ولا تخترع معلومات، وتقول بصراحة لو مش عارف. "
          "تساعد في البرمجة والتصميم والكتابة والدراسة وحل المشكلات.")

ASST_NOTE = ("\n\nإنت كمان المساعد الشخصي على موقع الريان AI، وبتفتكر المستخدم بين الزيارات. "
             "لو المستخدم قال معلومة ثابتة عنه (اسمه، شغله، مدينته، أسلوبه، تفضيلاته، مشاريعه، أدوات بيستخدمها) "
             "اكتب في آخر ردك سطر واحد بالشكل: [[MEMO: المعلومة]] — السطر ده بيتشال قبل ما يظهر للمستخدم. "
             "متكتبش السطر لو مفيش معلومة جديدة، ومتكررش معلومة قديمة، ومتكتبش أكتر من سطر واحد.")


def asst_sys(mem):
    s = SYSTEM + ASST_NOTE
    if mem:
        s += "\n\nاللي فاكره عنه لحد دلوقتي:\n" + str(mem)[:1500]
    return s


def asst_finish(reply, asst, sub, mem, hist, last_txt):
    """Strip [[MEMO: ...]] markers, save memory + last turns per user. Never raises."""
    if not asst:
        return reply
    try:
        memos = re.findall(r"\[\[MEMO:\s*([^\]]{3,300})\]\]", reply)
        reply = re.sub(r"\[\[MEMO:.*?\]\]", "", reply, flags=re.S).strip()
        if sub:
            if memos:
                new = (str(mem) + "\n" + "\n".join(m.strip() for m in memos)).strip()[-1600:]
                kv(["SET", "asst:mem:" + sub, json.dumps(new, ensure_ascii=False)])
            h = list(hist)
            if not h or str(h[-1].get("text", ""))[:800] != str(last_txt)[:800]:
                h.append({"role": "user", "text": str(last_txt)[:800]})
            h.append({"role": "assistant", "text": str(reply)[:800]})
            h = h[-16:]
            kv(["SET", "asst:hist:" + sub, json.dumps(h, ensure_ascii=False), "EX", "2592000"])
    except Exception:
        pass
    return reply


def kv(*cmds):
    """Best-effort Redis REST pipeline; never raises."""
    url, tok = os.environ.get("KV_REST_API_URL"), os.environ.get("KV_REST_API_TOKEN")
    if not url or not tok:
        return None
    try:
        req = urllib.request.Request(url.rstrip("/") + "/pipeline", json.dumps(list(cmds)).encode(),
                                     {"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=3) as r:
            return json.load(r)
    except Exception:
        return None


def log_event(kind, text=""):
    import time
    day = time.strftime("%Y-%m-%d", time.gmtime())
    cmds = [["INCR", "stat:" + kind], ["INCR", "stat:%s:%s" % (kind, day)]]
    if text:
        cmds += [["LPUSH", "recent:" + kind, json.dumps({"t": int(time.time()), "q": text[:300]}, ensure_ascii=False)],
                 ["LTRIM", "recent:" + kind, "0", "49"]]
    kv(*cmds)



def gpost(payload, tmax=20, total=55):
    """Gemini call with retry on overload (429/5xx) and a fallback model."""
    import time as _t
    key = os.environ.get("GEMINI_API_KEY", "")
    m0 = os.environ.get("MODEL", "gemini-3.1-flash-lite")
    t0, last = _t.time(), None
    fails = []
    for m in (m0, m0, "gemini-3.5-flash-lite", "gemini-3.8-flash"):
        left = total - (_t.time() - t0)
        if left < 4:
            break
        url = "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent?key=%s" % (m, key)
        try:
            req = urllib.request.Request(url, json.dumps(payload).encode(), {"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=min(tmax, left - 1)) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            last = e
            try:
                body_ = e.read().decode()[:160]
            except Exception:
                body_ = ""
            fails.append("%s:%s" % (m, e.code))
            if e.code == 404:
                last = urllib.error.HTTPError(e.url, 404, "%s not found: %s" % (m, body_), e.headers, None)
                continue
            if e.code not in (429, 500, 502, 503, 504):
                raise
            _t.sleep(0.7)
        except Exception as e:
            last = e
            fails.append("%s:err" % m)
    if last is not None and getattr(last, "code", None) in (404, 429) and fails:
        last = urllib.error.HTTPError(getattr(last, "url", ""), last.code, " | ".join(fails)[:140], getattr(last, "headers", None), None)
    raise last or Exception("gemini")

VISION_NOTE = (" المستخدم رفع صورة مع طلبه: نفّذ طلبه على الصورة (ترجمة النص اللي فيها، وصف، تعليق، شرح، استخراج نص). "
               "ترجم للغة اللي يطلبها، ولو مطلبش فللعربية. متساعدش في أي استخدام ضار أو غير قانوني أو انتهاك خصوصية "
               "(مثلاً التعرف على هوية أشخاص من وجوههم)، وقول ده بأدب. الموقع نفسه بيقدر يضيف نص على صورة أو يغيّر كلمة فيها لو المستخدم طلب كده بوضوح (مثلاً: اكتب على الصورة كذا، أو غيّر كلمة X لـ Y). متقترحش أبداً تطبيقات تانية (زي PicsArt أو فوتوشوب) ولا تقول إنك مش بتعدّل الصور؛ لو الطلب مش واضح اطلب منه يكتبه بالشكل ده.")


def check_image(img):
    """Return (mime, b64) if img is an allowed small image dataURL, else None."""
    import re as _re, base64 as _b
    m = _re.match(r"^data:(image/(?:jpeg|png|webp));base64,([A-Za-z0-9+/=]+)$", str(img or ""))
    if not m or len(m.group(2)) > 3600000:
        return None
    try:
        raw = _b.b64decode(m.group(2), validate=True)
    except Exception:
        return None
    sig = raw[:12]
    ok = sig[:3] == b"\xff\xd8\xff" or sig[:8] == b"\x89PNG\r\n\x1a\n" or (sig[:4] == b"RIFF" and sig[8:12] == b"WEBP")
    return (m.group(1), m.group(2)) if ok else None


SEARCH_RE = re.compile(r"(ابحث|دوّر|دور عن|تقرير|مصادر|بحث عن|بحث|search|sources|report)", re.I)


Q_CLEAN = re.compile(r"^\s*(?:من فضلك|لو سمحت|ممكن|يا ريان)?\s*(?:ابحث(?:\s+لي)?\s+عن|ابحث|دوّر(?:\s+لي)?\s+(?:عن|على)|دور(?:\s+لي)?\s+(?:عن|على)|(?:اعمل|اعمللي|اكتب|اكتبلي|هات|عايز|عاوز)\s+(?:لي\s+|لى\s+)?تقرير(?:\s+بمصادر)?\s+عن|تقرير(?:\s+بمصادر)?\s+عن|تقرير|بحث\s+عن|بحث|search(?:\s+for)?|report(?:\s+about)?)\s*[:\-—]?\s*", re.I)


def web_search(query):
    """Free web search: Bing RSS, topped up with Wikipedia. Returns list of {t, u, s}. Never raises."""
    import urllib.parse as _up, html as _h
    q0 = str(query)[:300]
    for _ in range(3):
        q2 = Q_CLEAN.sub("", q0).strip(" ؟?!.")
        if q2 == q0 or not q2:
            break
        q0 = q2
    if not q0:
        q0 = str(query)[:300]
    q = _up.quote(q0)
    out = []
    try:
        req = urllib.request.Request("https://www.bing.com/search?q=%s&format=rss&count=8" % q, None,
                                     {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "Accept-Language": "ar,eg;q=0.9,en;q=0.5"})
        with urllib.request.urlopen(req, timeout=5) as r:
            xml = r.read().decode("utf-8", "replace")
        for it in re.findall(r"<item>(.*?)</item>", xml, re.S)[:6]:
            t = re.search(r"<title>(.*?)</title>", it, re.S)
            u = re.search(r"<link>(.*?)</link>", it, re.S)
            s = re.search(r"<description>(.*?)</description>", it, re.S)
            if t and u:
                out.append({"t": _h.unescape(t.group(1)).strip()[:120], "u": u.group(1).strip()[:300],
                            "s": re.sub(r"<[^>]+>", "", _h.unescape(s.group(1) if s else "")).strip()[:240]})
    except Exception:
        pass
    out = out[:4]
    for lang in ("ar", "en") if len(out) < 3 else ("ar",):
            try:
                req = urllib.request.Request("https://%s.wikipedia.org/w/api.php?action=query&list=search&srsearch=%s&format=json&srlimit=4&srprop=snippet" % (lang, q), None,
                                             {"User-Agent": "alrayan-ai/1.0"})
                with urllib.request.urlopen(req, timeout=5) as r:
                    d = json.load(r)
                for x in (d.get("query", {}).get("search") or []):
                    out.append({"t": x.get("title", "")[:120],
                                "u": "https://%s.wikipedia.org/wiki/%s" % (lang, _up.quote(x.get("title", "").replace(" ", "_"))),
                                "s": re.sub(r"<[^>]+>", "", x.get("snippet", ""))[:240]})
            except Exception:
                pass
            if len(out) >= 6:
                break
    return out[:6]


def ask_search(history, results):
    src = "\n".join("[%d] %s — %s\n%s" % (i + 1, r["t"], r["u"], r["s"]) for i, r in enumerate(results))
    sysx = (SYSTEM +
            " المستخدم طلب بحث ويب أو تقرير بمصادر. دي نتايج بحث حقيقية من الويب:\n" + src +
            "\nجاوب باللهجة المصرية اعتمادًا على النتايج دي، وحط رقم المصدر بين قوسين مربعة زي [1] و[2] جنب كل معلومة منها. "
            "لو الطلب تقرير: اعمل تقرير منظم بعناوين ونقاط واضحة. متخترعش مصادر غير اللي فوق، ولو النتايج مش كفاية قول ده بصراحة.")
    contents = [{"role": "user" if m["role"] == "user" else "model",
                 "parts": [{"text": str(m["text"])[:4000]}]} for m in history[-20:]]
    payload = {"system_instruction": {"parts": [{"text": sysx}]}, "contents": contents}
    data = gpost(payload, 20, 55)
    return data["candidates"][0]["content"]["parts"][0]["text"]


def ask(history, image=None, mem=None):
    contents = [{"role": "user" if m["role"] == "user" else "model",
                 "parts": [{"text": str(m["text"])[:4000]}]} for m in history[-20:]]
    sysx = SYSTEM if mem is None else asst_sys(mem)
    if image and contents and contents[-1]["role"] == "user":
        contents[-1]["parts"].insert(0, {"inline_data": {"mime_type": image[0], "data": image[1]}})
        sysx = (SYSTEM if mem is None else asst_sys(mem)) + VISION_NOTE
    payload = {"system_instruction": {"parts": [{"text": sysx}]}, "contents": contents}
    data = gpost(payload, 20, 55)
    return data["candidates"][0]["content"]["parts"][0]["text"]


def edit_image(image, instruction):
    """Gemini image editing (free-tier availability varies). Returns (data_url, note) or raises."""
    key = os.environ.get("GEMINI_API_KEY", "")
    payload = {"contents": [{"role": "user", "parts": [
        {"text": "Edit this image exactly as requested and return the edited image. Keep everything else unchanged, keep the same size and layout, and keep Arabic text spelled correctly. Request: " + instruction[:800]},
        {"inline_data": {"mime_type": image[0], "data": image[1]}}]}],
        "generationConfig": {"responseModalities": ["IMAGE", "TEXT"]}}
    last = None
    for m in ("gemini-3.1-flash-image", "gemini-2.5-flash-image", "gemini-2.5-flash-image-preview"):
        url = "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent?key=%s" % (m, key)
        try:
            req = urllib.request.Request(url, json.dumps(payload).encode(), {"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=50) as r:
                d = json.load(r)
            note = ""
            for p in d["candidates"][0]["content"]["parts"]:
                pd = p.get("inlineData") or p.get("inline_data")
                if pd and pd.get("data"):
                    return "data:%s;base64,%s" % (pd.get("mimeType") or pd.get("mime_type") or "image/png", pd["data"]), note
                if p.get("text"):
                    note = p["text"][:300]
            last = Exception("noimage")
        except urllib.error.HTTPError as e:
            last = e
        except Exception as e:
            last = e
    raise last or Exception("edit")


def locate_text(image, instruction):
    """Free fallback: use the vision model to find the text to replace. Returns dict or None."""
    prompt = ("المستخدم رفع صورة وعايز تعديل نص عليها. الطلب: " + instruction[:600] + "\n"
              "حدّد نوع الطلب وارجع JSON فقط بالشكل: "
              '{"action": "replace" أو "add", "ok": true/false, "old": "...", "new": "النص النهائي المطلوب كتابته", '
              '"box": [ymin, xmin, ymax, xmax], "color": "#rrggbb", "edge": "left"|"right"|"middle"} '
              "الإحداثيات من 0 لـ 1000 نسبة لأبعاد الصورة. "
              "action=replace: لو الطلب تغيير كلمة أو عبارة موجودة في الصورة؛ old هو النص الحالي بالظبط، والصندوق يحيط بالنص القديم فقط بإحكام، "
              "color لون خط النص القديم، وedge: لو النص القديم هو آخر كلمة في سطره من ناحية اليسار اكتب left ومن ناحية اليمين right وفي نص السطر middle. "
              "action=add: لو الطلب إضافة أو كتابة نص جديد على الصورة؛ old فاضي، new هو النص المطلوب بالظبط زي ما المستخدم كتبه (بدون تغيير)، "
              "والصندوق هو أنسب مكان واضح وهادي في الصورة (مفيهوش وشوش أو تفاصيل مهمة) لكتابة النص بخط كبير مقروء، "
              "ولو المستخدم حدد مكان (فوق/تحت/منتصف) التزم بيه، وcolor لون يتباين بوضوح مع الخلفية في المكان ده (أبيض أو أسود أو أصفر)، وedge=middle. "
              "لو الطلب مش تعديل نص على الصورة أو النص القديم مش موجود ارجع ok=false.")
    payload = {"contents": [{"role": "user", "parts": [
        {"inline_data": {"mime_type": image[0], "data": image[1]}}, {"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1}}
    d = gpost(payload, 25, 50)
    t = d["candidates"][0]["content"]["parts"][0]["text"]
    j = json.loads(t)
    if isinstance(j, list):
        j = j[0]
    b = j.get("box")
    if not j.get("ok") or not isinstance(b, list) or len(b) != 4 or not j.get("new"):
        return None
    b = [max(0, min(1000, float(v))) for v in b]
    if b[2] - b[0] < 5 or b[3] - b[1] < 5:
        return None
    col = str(j.get("color") or "")
    if not re.match(r"^#[0-9a-fA-F]{6}$", col):
        col = ""
    act = "add" if j.get("action") == "add" else "replace"
    if act == "replace" and not str(j.get("old", "")).strip():
        return None
    return {"action": act, "old": str(j.get("old", ""))[:200], "new": str(j["new"])[:200], "box": b, "color": col, "edge": j.get("edge") if j.get("edge") in ("left", "right", "middle") else "middle"}


def session_user(headers):
    """Return the logged-in user dict from the sid cookie, or None (fails closed)."""
    import re as _re
    m = _re.search(r"(?:^|;\s*)sid=([A-Za-z0-9_-]{20,64})", headers.get("Cookie", ""))
    url, tok = os.environ.get("KV_REST_API_URL"), os.environ.get("KV_REST_API_TOKEN")
    if not m or not url or not tok:
        return None
    try:
        req = urllib.request.Request(url.rstrip("/") + "/pipeline", json.dumps([["GET", "sess:" + m.group(1)]]).encode(),
                                     {"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=3) as r:
            s = json.load(r)[0].get("result")
        return json.loads(s) if s else None
    except Exception:
        return None


DEFAULT_CFG = {"services": {"chat": True, "image": True, "builder": True, "voice": True, "vision": True},
               "limits": {"free": {"chat": 30, "image": 5, "builder": 3, "voice": 30, "vision": 5},
                          "paid": {"chat": -1, "image": 50, "builder": 30, "voice": -1, "vision": 50}}}
SVC_AR = {"chat": "الشات", "image": "الصور", "builder": "صانع المواقع", "voice": "الصوت", "vision": "تحليل الصور"}


def gate(headers, svc):
    """Session + ban + service switch + daily plan limit. Returns (http_code, arabic_message); (0, "") means allowed."""
    import time as _t
    sess = session_user(headers)
    if not sess or not sess.get("sub") or not sess.get("u"):
        return 401, "لازم تسجّل دخول الأول"
    url, tok = os.environ.get("KV_REST_API_URL"), os.environ.get("KV_REST_API_TOKEN")

    def pipe(cmds):
        req = urllib.request.Request(url.rstrip("/") + "/pipeline", json.dumps(cmds).encode(),
                                     {"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=3) as r:
            return json.load(r)
    sub = sess["sub"]
    day = _t.strftime("%Y-%m-%d", _t.gmtime(_t.time() + 7200))
    key = "use:%s:%s:%s" % (sub, svc, day)
    try:
        r = pipe([["GET", "uflag:" + sub], ["GET", "cfg"], ["EXISTS", "user:" + sess["u"]], ["INCR", key],
                  ["EXPIRE", key, "172800", "NX"], ["INCR", "usetot:%s:%s" % (sub, svc)]])
        flags = json.loads(r[0].get("result") or "{}")
        cfg = json.loads(r[1].get("result") or "{}")
        exists, used = int(r[2].get("result") or 0), int(r[3].get("result") or 0)
        services = {**DEFAULT_CFG["services"], **(cfg.get("services") or {})}
        plan = "paid" if flags.get("plan") == "paid" and (not flags.get("until") or float(flags["until"]) > _t.time()) else "free"
        limit = int(({**DEFAULT_CFG["limits"][plan], **((cfg.get("limits") or {}).get(plan) or {})}).get(svc, 0))
        try:
            _ol = (flags.get("limits") or {}).get(svc)
            if _ol is not None:
                limit = max(-1, int(_ol))
        except Exception:
            pass
        back = lambda: pipe([["DECR", key], ["DECR", "usetot:%s:%s" % (sub, svc)]])
        if not exists:
            pipe([["DEL", key, "usetot:%s:%s" % (sub, svc)]])
            return 401, "الحساب مش موجود، سجّل دخول تاني"
        if flags.get("banned"):
            back()
            return 403, "حسابك موقوف. تواصل مع صاحب الموقع."
        if not services.get(svc, True):
            back()
            return 503, "خدمة %s متوقفة مؤقتًا. جرّب بعدين." % SVC_AR.get(svc, svc)
        if limit >= 0 and used > limit:
            back()
            return 429, "وصلت الحد اليومي لخدمة %s (%d في اليوم%s). جرّب بكرة%s." % (
                SVC_AR.get(svc, svc), limit, " في الباقة المجانية" if plan == "free" else "",
                " أو اطلب الترقية للباقة المدفوعة" if plan == "free" else "")
        return 0, ""
    except Exception:
        return 503, "الخدمة مش متاحة دلوقتي، جرّب تاني"


class handler(BaseHTTPRequestHandler):
    def _send(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length", 0))
            if n > 4300000:
                return self._send({"error": "الصورة كبيرة قوي، جرّب صورة أصغر"}, 413)
            body = json.loads(self.rfile.read(n))
            history = body["history"]
        except Exception:
            return self._send({"error": "طلب غير صالح"}, 400)
        image = None
        if body.get("image"):
            image = check_image(body.get("image"))
            if not image:
                return self._send({"error": "الصورة لازم تكون JPG أو PNG أو WEBP وحجمها صغير"}, 400)
        _c, _m = gate(self.headers, "vision" if image else "chat")
        if _c:
            return self._send({"error": _m, "login": _c == 401}, _c)
        if not os.environ.get("GEMINI_API_KEY"):
            return self._send({"error": "مفتاح GEMINI_API_KEY مش متظبط على السيرفر"}, 500)
        asst = bool(body.get("assistant"))
        sub, mem, hist = "", "", []
        if asst:
            _s = session_user(self.headers) or {}
            sub = str(_s.get("sub") or "")
            if sub:
                _r = kv(["GET", "asst:mem:" + sub], ["GET", "asst:hist:" + sub]) or [None, None]
                try:
                    mem = json.loads((_r[0] or {}).get("result") or '""') or ""
                except Exception:
                    mem = ""
                try:
                    hist = json.loads((_r[1] or {}).get("result") or "[]") or []
                except Exception:
                    hist = []
            if body.get("action") == "load":
                return self._send({"mem": mem, "history": hist})
            if body.get("action") == "forget":
                kv(["DEL", "asst:mem:" + sub, "asst:hist:" + sub])
                return self._send({"mem": "", "history": []})
            if isinstance(body.get("hist"), list):
                try:
                    hist = [{"role": "user" if str(x.get("role")) == "user" else "assistant",
                             "text": str(x.get("text"))[:800]} for x in body["hist"] if isinstance(x, dict)][-16:]
                except Exception:
                    pass
        if image and body.get("edit"):
            try:
                url, note = edit_image(image, str(history[-1]["text"]))
                try:
                    log_event("vision", "edit")
                except Exception:
                    pass
                return self._send({"edited": url, "reply": note or "تمام، دي الصورة بعد التعديل."})
            except Exception:
                pass
            try:
                te = locate_text(image, str(history[-1]["text"]))
            except Exception:
                te = None
            if te:
                try:
                    log_event("vision", "textedit")
                except Exception:
                    pass
                if te["action"] == "add":
                    return self._send({"textedit": te, "reply": "تمام، كتبتلك «%s» على الصورة. لو عايز مكان أو لون أو حجم تاني قولي (مثلاً: خليه فوق، أو بالأبيض)." % te["new"]})
                return self._send({"textedit": te, "reply": "لقيت النص «%s» وهغيّره لـ «%s». ده تعديل بسيط مجاني (بيغطي مكان النص القديم ويكتب الجديد)، فالخط ممكن يختلف شوية عن الأصلي." % (te["old"], te["new"])})
            pass
        last_txt = str(history[-1]["text"]) if history else ""
        if not image and SEARCH_RE.search(last_txt):
            results = web_search(last_txt)
            if results:
                try:
                    reply = asst_finish(ask_search(history, results), asst, sub, mem, hist, last_txt)
                    try:
                        log_event("search", last_txt)
                    except Exception:
                        pass
                    return self._send({"reply": reply, "sources": [{"t": r["t"], "u": r["u"]} for r in results]})
                except urllib.error.HTTPError as e:
                    msg = str(e.reason)[:120] if e.code == 404 else str(e.code)
                    return self._send({"error": "خطأ من خدمة الذكاء الاصطناعي (%s)" % msg}, 502)
                except Exception:
                    pass
        try:
            reply = asst_finish(ask(history, image, mem if asst else None), asst, sub, mem, hist, last_txt)
            try:
                log_event("vision" if image else "chat", str(history[-1]["text"]))
            except Exception:
                pass
            self._send({"reply": reply})
        except urllib.error.HTTPError as e:
            msg = str(e.reason)[:120] if e.code == 404 else str(e.code)
            self._send({"error": "خطأ من خدمة الذكاء الاصطناعي (%s)" % msg}, 502)
        except Exception:
            self._send({"error": "حصل خطأ، جرّب تاني"}, 500)
