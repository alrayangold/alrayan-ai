/* استوديو الفيديو — الريان AI
   صفحة مستقلة بالكامل: بتستخدم نفس خدمات الموقع (/vplan و /image و /speak)
   من غير ما تلمس الشات أو أي صفحة تانية. */
(function () {
  "use strict";

  // ===== إعدادات الستايلات =====
  var STYLES = {
    tech: {
      label: "تقني", vp: "realistic", accent: "#4dd0ff", accent2: "#0b1020",
      pre: "فيديو تقني حديث ومبسط، بأسلوب العامية المصرية، عن: ",
      img: ", modern technology aesthetic, glowing blue and cyan accents, sleek devices, futuristic clean look, vertical 9:16, no text"
    },
    deen: {
      label: "ديني", vp: "realistic", accent: "#f5c542", accent2: "#1a1200",
      pre: "فيديو ديني محترم بأسلوب عربي فصيح بسيط ومهذب، من غير موسيقى ولا مبالغة، عن: ",
      img: ", warm spiritual atmosphere, soft golden light, calm mosque silhouette, peaceful sky, respectful, vertical 9:16, no text"
    },
    story: {
      label: "قصة", vp: "cartoon", accent: "#f5c542", accent2: "#0b1020",
      pre: "احكِ بأسلوب قصصي مشوق بالعامية المصرية عن: ",
      img: ", cinematic storytelling, dramatic warm lighting, rich detail, expressive characters, vertical 9:16, no text"
    },
    ad: {
      label: "إعلان", vp: "realistic", accent: "#22c55e", accent2: "#04220f",
      pre: "فيديو إعلاني حماسي قصير بأسلوب العامية المصرية عن: ",
      img: ", bold advertising look, high contrast, vibrant colors, product hero shot, vertical 9:16, no text"
    }
  };
  var AGENCY = "وكالة الريان جولد بلس";
  var BRAND = "الريان AI";
  var SITE = "alrayan-ai.vercel.app";

  var state = {
    style: "tech", voice: "ar-EG-ShakirNeural", scenes: 5, busy: false,
    blob: null, info: null, title: "", lastErr: ""
  };
  window.__studio = state;

  var $ = function (id) { return document.getElementById(id); };
  var sleep = function (ms) { return new Promise(function (r) { setTimeout(r, ms); }); };

  // ===== واجهة: الاختيارات =====
  function chipGroup(boxId, key, cast) {
    var box = $(boxId);
    if (!box) return;
    box.addEventListener("click", function (e) {
      var b = e.target.closest(".chip");
      if (!b) return;
      Array.prototype.forEach.call(box.querySelectorAll(".chip"), function (x) { x.classList.remove("on"); });
      b.classList.add("on");
      state[key] = cast ? cast(b.dataset) : b.dataset.s;
    });
  }
  chipGroup("styles", "style");
  chipGroup("voices", "voice");
  chipGroup("counts", "scenes", function (d) { return parseInt(d.n, 10) || 5; });

  var exm = $("exm");
  if (exm) exm.addEventListener("click", function (e) {
    var b = e.target.closest("button[data-ex]");
    if (!b) return;
    $("idea").value = b.dataset.ex;
    $("idea").focus();
  });

  // ===== خطوات =====
  var STEP_IDS = ["s-plan", "s-img", "s-voice", "s-render"];
  function step(i, mode) {
    STEP_IDS.forEach(function (id, k) {
      var el = $(id);
      if (!el) return;
      el.className = "step" + (k < i ? " done" : k === i ? (mode === "err" ? " err" : " act") : "");
      var dot = el.querySelector(".dot");
      if (dot) dot.textContent = k < i ? "✓" : k === i && mode === "err" ? "!" : ["١", "٢", "٣", "٤"][k];
    });
    var pr = $("prog");
    if (pr) pr.style.width = Math.round((i / STEP_IDS.length) * 100) + "%";
  }
  function prog(pct) { var pr = $("prog"); if (pr) pr.style.width = Math.max(0, Math.min(100, pct)) + "%"; }
  function msg(kind, html) {
    var m = $("msg");
    if (!m) return;
    m.className = "msg on " + kind;
    m.innerHTML = html;
  }
  function clearMsg() { var m = $("msg"); if (m) { m.className = "msg"; m.innerHTML = ""; } }

  // ===== أدوات =====
  function post(url, body) {
    return fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), credentials: "same-origin" })
      .then(function (r) {
        return r.text().then(function (t) {
          var d = {};
          try { d = JSON.parse(t); } catch (e) {}
          return { ok: r.ok, status: r.status, d: d };
        });
      });
  }
  function b64toAB(b) {
    var bin = atob(b), u = new Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i);
    return u.buffer;
  }
  function wrapLines(ctx, text, maxW) {
    var words = String(text || "").split(/\s+/), lines = [], cur = "";
    for (var i = 0; i < words.length; i++) {
      var w = words[i], t = cur ? cur + " " + w : w;
      if (ctx.measureText(t).width > maxW && cur) { lines.push(cur); cur = w; } else cur = t;
    }
    if (cur) lines.push(cur);
    return lines;
  }
  function chunkText(txt, max) {
    max = max || 110;
    var parts = String(txt || "").split(/(?<=[.!؟?…،؛])\s*/).map(function (x) { return x.trim(); }).filter(Boolean);
    var out = [], cur = "";
    parts.forEach(function (p) {
      if ((cur + " " + p).trim().length > max && cur) { out.push(cur); cur = p; }
      else cur = (cur ? cur + " " : "") + p;
    });
    if (cur) out.push(cur);
    var res = [];
    out.forEach(function (c) { for (var i = 0; i < c.length; i += max) res.push(c.slice(i, i + max)); });
    return res.length ? res : [String(txt || "").slice(0, max)];
  }

  // ===== إصلاح مدة الـWebM (نفس الحل المستخدم في الموقع) =====
  async function fixWebmDuration(blob, durationMs) {
    try {
      var buf = new Uint8Array(await blob.arrayBuffer());
      var readVint = function (p, stripMarker) {
        var b = buf[p], len = 1, mask = 0x80;
        while (len <= 8 && !(b & mask)) { mask >>= 1; len++; }
        if (len > 8) return null;
        var val = stripMarker ? (b & (mask - 1)) : b;
        for (var i = 1; i < len; i++) val = val * 256 + buf[p + i];
        return { len: len, val: val };
      };
      var readId = function (p) { return readVint(p, false); };
      var readSize = function (p) { return readVint(p, true); };
      var pos = 0;
      var e0 = readId(pos); if (!e0 || e0.val !== 0x1A45DFA3) return blob;
      var s0 = readSize(pos + e0.len); pos += e0.len + s0.len + s0.val;
      var e1 = readId(pos); if (!e1 || e1.val !== 0x18538067) return blob;
      var segSizePos = pos + e1.len;
      var segSize = readSize(segSizePos);
      var p = segSizePos + segSize.len;
      var segEnd = segSize.val >= Math.pow(2, 7 * segSize.len) - 1 ? buf.length : p + segSize.val;
      var infoSizePos = -1, infoSizeLen = 0, infoStart = -1, infoEnd = -1;
      while (p + 4 < segEnd) {
        var id = readId(p); if (!id) break;
        var sz = readSize(p + id.len); if (!sz) break;
        if (id.val === 0x1549A966) { infoSizePos = p + id.len; infoSizeLen = sz.len; infoStart = p + id.len + sz.len; infoEnd = infoStart + sz.val; break; }
        if (sz.val >= Math.pow(2, 7 * sz.len) - 1) break;
        p = p + id.len + sz.len + sz.val;
      }
      if (infoStart < 0) return blob;
      var q = infoStart, durPos = -1;
      while (q + 3 < infoEnd) {
        var id2 = readId(q); if (!id2) break;
        var sz2 = readSize(q + id2.len); if (!sz2) break;
        if (id2.val === 0x4489) { durPos = q; break; }
        q = q + id2.len + sz2.len + sz2.val;
      }
      var f64 = new Uint8Array(8);
      new DataView(f64.buffer).setFloat64(0, durationMs, false);
      if (durPos >= 0) {
        var szd = readSize(durPos + 3);
        if (szd && szd.val === 8) { buf.set(f64, durPos + 3 + szd.len); return new Blob([buf], { type: blob.type }); }
        return blob;
      }
      var durEl = new Uint8Array(11);
      durEl[0] = 0x44; durEl[1] = 0x89; durEl[2] = 0x88; durEl.set(f64, 3);
      var oldSize = infoEnd - infoStart, newSize = oldSize + 11;
      var maxVal = Math.pow(2, 7 * infoSizeLen) - 2;
      var head, inserted;
      if (newSize <= maxVal) {
        head = buf.slice(0, infoSizePos);
        var vb = new Uint8Array(infoSizeLen);
        for (var i2 = infoSizeLen - 1, v = newSize; i2 >= 0; i2--) { vb[i2] = v & 0xFF; v >>= 8; }
        vb[0] |= (1 << (8 - infoSizeLen));
        inserted = vb;
      } else {
        head = buf.slice(0, infoSizePos);
        var nl = infoSizeLen + 1, vb2 = new Uint8Array(nl);
        for (var i3 = nl - 1, v2 = newSize; i3 >= 0; i3--) { vb2[i3] = v2 & 0xFF; v2 >>= 8; }
        vb2[0] |= (1 << (8 - nl));
        inserted = vb2;
      }
      var out = new Uint8Array(head.length + inserted.length + (infoEnd - infoStart) + durEl.length + (buf.length - infoEnd));
      var o = 0;
      out.set(head, o); o += head.length;
      out.set(inserted, o); o += inserted.length;
      out.set(buf.slice(infoStart, infoEnd), o); o += infoEnd - infoStart;
      out.set(durEl, o); o += durEl.length;
      out.set(buf.slice(infoEnd), o);
      return new Blob([out], { type: blob.type });
    } catch (e) { return blob; }
  }

  // ===== الصور =====
  var imgQuotaHit = false;

  async function fetchImgBlob(url, budgetMs) {
    var t0 = Date.now(), att = 0;
    while (Date.now() - t0 < budgetMs) {
      try {
        var r = await fetch(url, { mode: "cors", credentials: "omit" });
        if (r.ok) {
          var b = await r.blob();
          if (b && b.size > 1000) return b;
        }
      } catch (e) {}
      att++;
      await sleep(Math.min(12000, 2500 * att));
    }
    return null;
  }

  function imgCands(u) {
    if (!u) return [];
    if (u.indexOf("pollinations.ai") < 0) return [u];
    return [u + "&model=turbo", u, u + "&model=flux", u + "&seed=" + Math.floor(Math.random() * 999999)];
  }

  async function sceneImage(prompt, idx) {
    for (var a = 0; a < 3; a++) {
      var r = await post("/image", { prompt: prompt, seed: 1000 + idx * 37 + a });
      var err = (r.d && r.d.error) ? String(r.d.error) : "";
      if (err) {
        if (err.indexOf("الحد اليومي") >= 0 || err.indexOf("رصيد") >= 0) { imgQuotaHit = true; return null; }
        if (r.status === 401) return null;
        await sleep(1500 * (a + 1));
        continue;
      }
      var u = (r.d && (r.d.url || (r.d.images && r.d.images[0]) || (r.d.urls && r.d.urls[0]))) || "";
      if (!u) { await sleep(1500); continue; }
      var cs = imgCands(u);
      for (var k = 0; k < cs.length; k++) {
        var bl = await fetchImgBlob(cs[k], 45000);
        if (bl) {
          try { return await createImageBitmap(bl); } catch (e) {}
        }
      }
    }
    return null;
  }

  // ===== الصوت =====
  var voiceQuotaHit = false;

  async function speak(text, voice, tries) {
    tries = tries || 4;
    for (var att = 0; att < tries; att++) {
      if (att) await sleep(att === 1 ? 1500 : 5000);
      try {
        var r = await post("/speak", { text: String(text).slice(0, 220), voice: voice, rate: "-10%" });
        var d = r.d || {};
        if (d.wav) return b64toAB(d.wav);
        var err = String(d.error || ("HTTP " + r.status));
        if (err.indexOf("الحد اليومي") >= 0 || err.indexOf("رصيد") >= 0) { voiceQuotaHit = true; state.lastErr = err; return null; }
        state.lastErr = err.slice(0, 90);
      } catch (e) { state.lastErr = String(e && e.message || e).slice(0, 90); }
    }
    return null;
  }

  // ===== رسم المشاهد =====
  var W = 720, H = 1280;

  function rr(ctx, x, y, w, h, r) {
    ctx.beginPath();
    if (ctx.roundRect) ctx.roundRect(x, y, w, h, r);
    else {
      ctx.moveTo(x + r, y); ctx.lineTo(x + w - r, y); ctx.quadraticCurveTo(x + w, y, x + w, y + r);
      ctx.lineTo(x + w, y + h - r); ctx.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
      ctx.lineTo(x + r, y + h); ctx.quadraticCurveTo(x, y + h, x, y + h - r);
      ctx.lineTo(x, y + r); ctx.quadraticCurveTo(x, y, x + r, y); ctx.closePath();
    }
  }

  function drawCover(ctx, img, zoom, dx, dy, cw, ch) {
    cw = cw || W; ch = ch || H;
    var iw = img.width || cw, ih = img.height || ch;
    var sc = Math.max(cw / iw, ch / ih) * (zoom || 1);
    var w = iw * sc, h = ih * sc;
    ctx.drawImage(img, (cw - w) / 2 + (dx || 0), (ch - h) / 2 + (dy || 0), w, h);
  }

  function gradientBg(ctx, accent) {
    var g = ctx.createLinearGradient(0, 0, W, H);
    g.addColorStop(0, "#0b1020");
    g.addColorStop(0.45, "#16233f");
    g.addColorStop(1, "#0a0f1c");
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
    var r = ctx.createRadialGradient(W * 0.72, H * 0.22, 40, W * 0.72, H * 0.22, 620);
    r.addColorStop(0, hexA(accent, 0.34));
    r.addColorStop(1, "rgba(0,0,0,0)");
    ctx.fillStyle = r; ctx.fillRect(0, 0, W, H);
  }

  function hexA(hex, a) {
    var h = String(hex || "#f5c542").replace("#", "");
    if (h.length === 3) h = h[0] + h[0] + h[1] + h[1] + h[2] + h[2];
    var n = parseInt(h, 16);
    return "rgba(" + ((n >> 16) & 255) + "," + ((n >> 8) & 255) + "," + (n & 255) + "," + a + ")";
  }

  // شريط البراند في الكورنر
  function drawBrand(ctx, accent) {
    ctx.save();
    ctx.textAlign = "center"; ctx.direction = "rtl";
    ctx.font = "bold 22px system-ui, sans-serif";
    var t = AGENCY, w = ctx.measureText(t).width + 40;
    ctx.fillStyle = "rgba(9,15,45,.78)";
    rr(ctx, W - w - 22, 26, w, 46, 23); ctx.fill();
    ctx.strokeStyle = hexA(accent, .65); ctx.lineWidth = 2; ctx.stroke();
    ctx.fillStyle = accent;
    ctx.fillText(t, W - w / 2 - 22, 57);
    ctx.font = "bold 26px system-ui, sans-serif";
    ctx.fillStyle = "rgba(255,255,255,.92)";
    ctx.textAlign = "right";
    ctx.fillText(BRAND, W - 26, 112);
    ctx.restore();
  }

  function fitCaption(ctx, text) {
    var sizes = [38, 34, 31, 28, 25], maxW = W - 128, best = null;
    for (var i = 0; i < sizes.length; i++) {
      ctx.font = "bold " + sizes[i] + "px system-ui, sans-serif";
      var ls = wrapLines(ctx, text, maxW);
      if (!best) best = { lines: ls, size: sizes[i] };
      if (ls.length <= 4) { best = { lines: ls, size: sizes[i] }; break; }
    }
    if (best.lines.length > 5) best.lines = best.lines.slice(0, 5);
    return best;
  }

  function drawCaption(ctx, fit, accent) {
    if (!fit || !fit.lines || !fit.lines.length) return;
    ctx.save();
    ctx.textAlign = "center"; ctx.direction = "rtl";
    var size = fit.size, lines = fit.lines;
    var lh = Math.round(size * 1.42), padY = Math.round(size * 0.62);
    var boxH = lines.length * lh + padY * 2;
    var boxX = 34, boxW = W - 68, boxY = Math.max(Math.round(H * 0.46), H - boxH - 76);
    ctx.fillStyle = "rgba(7,12,30,.88)";
    rr(ctx, boxX, boxY, boxW, boxH, 26); ctx.fill();
    ctx.strokeStyle = hexA(accent, .45); ctx.lineWidth = 2.5; ctx.stroke();
    ctx.fillStyle = accent;
    ctx.font = "bold " + size + "px system-ui, sans-serif";
    lines.forEach(function (ln, i) { ctx.fillText(ln, W / 2, boxY + padY + size + i * lh); });
    window.__capdbg = { n: lines.length, size: size, boxY: boxY, boxH: boxH, bottom: boxY + boxH };
    ctx.restore();
  }

  function drawProgressBar(ctx, k, accent) {
    ctx.fillStyle = "rgba(255,255,255,.10)";
    ctx.fillRect(0, H - 8, W, 8);
    ctx.fillStyle = accent;
    ctx.fillRect(W - W * k, H - 8, W * k, 8);
  }

  function drawTitleCard(ctx, img, title, accent) {
    if (img) {
      ctx.save();
      try { ctx.filter = "blur(14px) brightness(.55)"; } catch (e) {}
      drawCover(ctx, img, 1.12);
      ctx.restore();
      ctx.fillStyle = "rgba(7,12,30,.55)"; ctx.fillRect(0, 0, W, H);
    } else gradientBg(ctx, accent);
    ctx.save();
    ctx.textAlign = "center"; ctx.direction = "rtl";
    ctx.fillStyle = accent;
    ctx.font = "bold 30px system-ui, sans-serif";
    ctx.fillText("الريان AI", W / 2, H * 0.34);
    ctx.fillStyle = "#ffffff";
    ctx.font = "bold 54px system-ui, sans-serif";
    var lines = wrapLines(ctx, title, W - 140).slice(0, 3);
    lines.forEach(function (ln, i) { ctx.fillText(ln, W / 2, H * 0.44 + i * 72); });
    ctx.fillStyle = "rgba(245,197,66,.92)";
    ctx.font = "bold 27px system-ui, sans-serif";
    ctx.fillText("مقدم من " + AGENCY, W / 2, H * 0.44 + lines.length * 72 + 56);
    ctx.restore();
  }

  function drawEndCard(ctx, accent) {
    gradientBg(ctx, accent);
    ctx.save();
    ctx.textAlign = "center"; ctx.direction = "rtl";
    ctx.fillStyle = "#ffffff";
    ctx.font = "bold 66px system-ui, sans-serif";
    ctx.fillText(BRAND, W / 2, H * 0.42);
    ctx.fillStyle = accent;
    ctx.font = "bold 30px system-ui, sans-serif";
    ctx.fillText(SITE, W / 2, H * 0.42 + 62);
    ctx.fillStyle = "rgba(255,255,255,.88)";
    ctx.font = "bold 26px system-ui, sans-serif";
    ctx.fillText("مقدم من " + AGENCY, W / 2, H * 0.42 + 126);
    ctx.fillStyle = "rgba(255,255,255,.62)";
    ctx.font = "bold 22px system-ui, sans-serif";
    ctx.fillText("والتقني محمد ياسر محمد", W / 2, H * 0.42 + 168);
    ctx.restore();
  }

  // ===== التشغيل الأساسي =====
  var VAC = null;
  function initVAC() {
    try {
      if (!VAC) VAC = new (window.AudioContext || window.webkitAudioContext)();
      if (VAC.state === "suspended") VAC.resume();
    } catch (e) {}
  }

  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }

  async function build() {
    if (state.busy) return;
    var idea = ($("idea").value || "").trim();
    if (!idea) { msg("warn", "اكتب فكرة الفيديو الأول، وبعدين اضغط 🎬."); $("idea").focus(); return; }
    initVAC();
    state.busy = true; state.blob = null; state.info = null; state.done = false;
    imgQuotaHit = false; voiceQuotaHit = false; state.lastErr = "";
    var startBtn = $("start");
    startBtn.disabled = true; startBtn.textContent = "⏳ شغال...";
    $("res").classList.remove("on");
    clearMsg();
    $("steps").classList.add("on");
    var st = STYLES[state.style] || STYLES.tech;
    var t0 = Date.now();
    try {
      // ---------- ١ السيناريو ----------
      step(0); prog(6);
      var p = await post("/vplan", { topic: st.pre + idea, scenes: state.scenes, style: st.vp });
      if (p.status === 401 || (p.d && p.d.login)) {
        step(0, "err");
        msg("warn", "الاستوديو محتاج تسجيل دخول. <a href=\"/\">ادخل من هنا</a> وبعدين ارجع للاستوديو.");
        throw new Error("login");
      }
      if (!p.d || !p.d.scenes || !p.d.scenes.length) {
        step(0, "err");
        msg("err", "مقدرتش أجهز السيناريو: " + esc((p.d && p.d.error) || "جرّب تاني بعد شوية"));
        throw new Error("plan");
      }
      var scenes = p.d.scenes.slice(0, state.scenes);
      state.title = p.d.title || idea;
      prog(22);

      // ---------- ٢ الصور و ٣ الصوت في نفس الوقت ----------
      step(1);
      var imgDone = 0, voiceDone = 0;
      var imgJob = Promise.all(scenes.map(function (s, i) {
        return sceneImage(String(s.image || idea) + st.img, i).then(function (bmp) {
          imgDone++; prog(22 + Math.round(14 * imgDone / scenes.length));
          return bmp;
        });
      }));
      step(2);
      var voiceJob = (async function () {
        var out = [];
        for (var i = 0; i < scenes.length; i++) {
          var chunks = chunkText(scenes[i].narration, 110);
          var bufs = [];
          for (var c = 0; c < chunks.length; c++) {
            var ab = await speak(chunks[c], state.voice, 4);
            if (ab) { try { bufs.push(await VAC.decodeAudioData(ab)); } catch (e) {} }
          }
          out.push(bufs);
          voiceDone++; prog(36 + Math.round(14 * voiceDone / scenes.length));
        }
        return out;
      })();

      var imgs = await imgJob;
      var voices = await voiceJob;
      prog(52);

      if (imgQuotaHit) msg("info", "رصيد الصور اليومي خلص — هعمل الفيديو بخلفيات متحركة بدل الصور. الصوت والكابشن زي ما هما.");
      else if (!imgs.some(Boolean)) msg("info", "خدمة الصور مضغوطة دلوقتي — هكمّل بخلفيات متحركة بدل الصور.");

      // ---------- تجهيز المقاطع ----------
      var gap = Math.floor(VAC.sampleRate * 0.32);
      function concat(bufs) {
        if (!bufs.length) return null;
        if (bufs.length === 1) return bufs[0];
        var len = bufs.reduce(function (a, b) { return a + b.length; }, 0) + gap * (bufs.length - 1);
        var out = VAC.createBuffer(1, len, VAC.sampleRate), ch = out.getChannelData(0), off = 0;
        bufs.forEach(function (b) { ch.set(b.getChannelData(0), off); off += b.length + gap; });
        return out;
      }

      var items = [];
      scenes.forEach(function (s, i) {
        var ab = concat(voices[i] || []);
        var dur = ab ? Math.min(26, ab.duration + 0.55) : Math.max(3.6, Math.min(9, String(s.narration || "").length / 13));
        items.push({ text: s.narration || "", bmp: imgs[i] || null, abuf: ab, dur: dur });
      });
      var withAudio = items.filter(function (x) { return x.abuf; }).length;
      if (!withAudio) msg("warn", "الصوت مطلعش دلوقتي (خدمة الصوت مشغولة أو الرصيد خلص). هعمل الفيديو من غير صوت — جرّب تاني بعد شوية.");

      // ---------- ٤ التجميع ----------
      step(3); prog(56);
      var cv = document.createElement("canvas");
      cv.width = W; cv.height = H;
      var ctx = cv.getContext("2d", { alpha: false });

      // تخطيط الكابشن مرة واحدة (مش كل فريم)
      var caps = items.map(function (it) { return fitCaption(ctx, it.text); });

      // خلفية البداية (مموّهة مرة واحدة)
      var firstImg = items.find(function (x) { return x.bmp; });
      var titleBg = null;
      if (firstImg) {
        titleBg = document.createElement("canvas");
        titleBg.width = 180; titleBg.height = 320;
        var tctx = titleBg.getContext("2d");
        drawCover(tctx, firstImg.bmp, 1.12, 0, 0, 180, 320);
        tctx.fillStyle = "rgba(6,10,24,.55)"; tctx.fillRect(0, 0, 180, 320);
      }

      // الجدول الزمني
      var segs = [{ kind: "title", start: 0, dur: 2.4 }];
      var cur = 2.4;
      items.forEach(function (it, i) { segs.push({ kind: "scene", i: i, start: cur, dur: it.dur }); cur += it.dur; });
      segs.push({ kind: "end", start: cur, dur: 2.8 });
      var total = cur + 2.8;

      var vdest = null;
      if (withAudio && VAC.state !== "running") { try { await VAC.resume(); } catch (e) {} }
      if (withAudio && VAC.state === "running") vdest = VAC.createMediaStreamDestination();

      var vtracks = cv.captureStream(30).getVideoTracks();
      var stream = new MediaStream(vtracks.concat(vdest ? vdest.stream.getAudioTracks() : []));
      var types = withAudio
        ? ["video/webm;codecs=vp9,opus", "video/webm;codecs=vp8,opus", "video/webm;codecs=vp8", "video/webm",
           "video/mp4;codecs=avc1.640028,mp4a.40.2", "video/mp4;codecs=avc1", "video/mp4"]
        : ["video/webm;codecs=vp9", "video/webm;codecs=vp8", "video/webm", "video/mp4;codecs=avc1", "video/mp4"];
      var mime = "";
      if (window.MediaRecorder) {
        for (var ti = 0; ti < types.length; ti++) {
          if (MediaRecorder.isTypeSupported(types[ti])) { mime = types[ti]; break; }
        }
      }
      if (!mime) {
        step(3, "err");
        msg("err", "المتصفح ده مش بيدعم تسجيل الفيديو. افتح الموقع من Google Chrome.");
        throw new Error("mime");
      }

      // أول فريم قبل التسجيل
      drawAt(0);
      var chunks = [];
      var rec = new MediaRecorder(stream, { mimeType: mime, videoBitsPerSecond: 2600000 });
      rec.ondataavailable = function (e) { if (e.data && e.data.size) chunks.push(e.data); };
      var stopped = new Promise(function (res) { rec.onstop = res; });
      var recT0 = performance.now();
      rec.start(500);

      // الصوت كله متظبط على نفس الساعة: صفر انزياح
      var audioStart = VAC.currentTime + 0.25;
      if (vdest) {
        segs.forEach(function (sg) {
          if (sg.kind !== "scene") return;
          var it = items[sg.i];
          if (!it.abuf) return;
          try {
            var src = VAC.createBufferSource();
            src.buffer = it.abuf;
            src.connect(vdest);
            src.start(audioStart + sg.start);
          } catch (e) {}
        });
      }

      // حلقة الرسم متزامنة مع ساعة الصوت
      await new Promise(function (res) {
        function loop() {
          var t = VAC.currentTime - audioStart;
          if (t < 0) t = 0;
          drawAt(t);
          prog(56 + Math.round(40 * Math.min(1, t / total)));
          if (t < total) requestAnimationFrame(loop); else res();
        }
        requestAnimationFrame(loop);
      });
      var realMs = performance.now() - recT0;

      await sleep(200);
      rec.stop();
      await stopped;
      try { vtracks.forEach(function (t) { t.stop(); }); } catch (e) {}

      var ext = mime.indexOf("mp4") >= 0 ? "mp4" : "webm";
      var blob = new Blob(chunks, { type: mime.split(";")[0] });
      if (ext === "webm") blob = await fixWebmDuration(blob, realMs);
      if (!blob.size) { step(3, "err"); msg("err", "التسجيل طلع فاضي — جرّب تاني."); throw new Error("empty"); }

      // ---------- النتيجة ----------
      step(4); prog(100);
      var url = URL.createObjectURL(blob);
      state.blob = blob;
      state.info = {
        title: state.title, style: state.style, voice: state.voice, scenes: items.length,
        audio: withAudio, images: imgs.filter(Boolean).length, size: blob.size, type: blob.type,
        seconds: Math.round((Date.now() - t0) / 1000), planSec: Math.round(total),
        imgQuota: imgQuotaHit, voiceQuota: voiceQuotaHit
      };
      state.done = true;
      $("out").src = url;
      var dl = $("dl");
      dl.href = url;
      dl.download = "alrayan-" + (state.style || "video") + "." + ext;
      dl.textContent = "⬇️ نزّل الفيديو (" + ext + ")";
      $("resnote").textContent = "المدة حوالي " + Math.round(total) + " ثانية · " + items.length + " مشاهد · حجم " +
        (blob.size / 1048576).toFixed(1) + " ميجا" + (withAudio < items.length ? " · بعض المشاهد من غير صوت" : "") +
        " · الفيديو على جهازك بس، نزّله قبل ما تقفل الصفحة.";
      $("res").classList.add("on");
      $("res").scrollIntoView({ behavior: "smooth", block: "start" });

      function drawAt(t) {
        var sg = segs[0];
        for (var i = 0; i < segs.length; i++) { if (t >= segs[i].start) sg = segs[i]; else break; }
        var k = Math.min(1, Math.max(0, (t - sg.start) / sg.dur));
        if (sg.kind === "title") {
          if (titleBg) { ctx.drawImage(titleBg, 0, 0, W, H); }
          else gradientBg(ctx, st.accent);
          ctx.save();
          ctx.textAlign = "center"; ctx.direction = "rtl";
          ctx.fillStyle = st.accent;
          ctx.font = "bold 30px system-ui, sans-serif";
          ctx.fillText(BRAND, W / 2, H * 0.34);
          ctx.fillStyle = "#ffffff";
          ctx.font = "bold 54px system-ui, sans-serif";
          var tl = wrapLines(ctx, state.title, W - 140).slice(0, 3);
          tl.forEach(function (ln, i2) { ctx.fillText(ln, W / 2, H * 0.44 + i2 * 74); });
          ctx.fillStyle = "rgba(245,197,66,.95)";
          ctx.font = "bold 27px system-ui, sans-serif";
          ctx.fillText("مقدم من " + AGENCY, W / 2, H * 0.44 + tl.length * 74 + 62);
          ctx.restore();
        } else if (sg.kind === "scene") {
          var it = items[sg.i], src = it.bmp;
          if (!src) { var nb = items.find(function (x) { return x.bmp; }); src = nb ? nb.bmp : null; }
          var zdir = (sg.i % 2 === 0) ? 1 : -1;
          if (src) {
            var z = zdir > 0 ? 1 + 0.16 * k : 1.16 - 0.16 * k;
            drawCover(ctx, src, z, zdir * (k - 0.5) * 34, zdir * (k - 0.5) * 10);
            ctx.fillStyle = "rgba(6,10,24,.20)"; ctx.fillRect(0, 0, W, H);
          } else gradientBg(ctx, st.accent);
          var fade = Math.min(1, (t - sg.start) / 0.35, Math.max(0, (sg.start + sg.dur - t) / 0.35));
          ctx.globalAlpha = Math.max(0.12, fade);
          drawCaption(ctx, caps[sg.i], st.accent);
          ctx.globalAlpha = 1;
        } else {
          drawEndCard(ctx, st.accent);
        }
        drawBrand(ctx, st.accent);
        drawProgressBar(ctx, t / total, st.accent);
      }
    } catch (e) {
      if (String(e && e.message) !== "login" && String(e && e.message) !== "plan") {
        if (!state.lastErr) msg("err", "حصل خطأ: " + esc(String(e && e.message || e)));
      }
    } finally {
      state.busy = false;
      startBtn.disabled = false;
      startBtn.textContent = "🎬 اعملي الفيديو";
    }
  }

  // ===== ربط الأزرار =====
  document.addEventListener("pointerdown", initVAC, { passive: true });
  $("start").addEventListener("click", build);
  $("again").addEventListener("click", function () {
    $("res").classList.remove("on");
    $("steps").classList.remove("on");
    clearMsg();
    $("idea").focus();
    window.scrollTo({ top: 0, behavior: "smooth" });
  });
  var sh = $("share");
  if (sh) sh.addEventListener("click", async function () {
    if (!state.blob) return;
    try {
      var ext = state.blob.type.indexOf("mp4") >= 0 ? "mp4" : "webm";
      var f = new File([state.blob], "alrayan-video." + ext, { type: state.blob.type });
      if (navigator.canShare && navigator.canShare({ files: [f] })) await navigator.share({ files: [f], title: state.title });
      else msg("info", "المتصفح ده مش بيدعم المشاركة المباشرة — نزّل الفيديو وابعته من معرض الصور.");
    } catch (e) {}
  });
  window.addEventListener("beforeunload", function (e) {
    if (state.busy) { e.preventDefault(); e.returnValue = ""; }
  });
})();
