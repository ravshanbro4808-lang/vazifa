"""Mini app uchun API (aiohttp). Telegram initData imzosi tekshiriladi."""
import base64, os, hmac, hashlib, json, time, uuid, asyncio, logging
from urllib.parse import parse_qsl
import aiohttp
from aiohttp import web
from aiogram.types import FSInputFile, InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo
import db, cert

def env(k, d=""):
    """Qiymat atrofidagi qo’shtirnoq va bo’sh joylarni olib tashlaydi."""
    return os.environ.get(k, d).strip().strip('"').strip("'").strip()

TOKEN = env("BOT_TOKEN")
WEBAPP_URL = env("WEBAPP_URL").rstrip("/")
OWNERS = {int(x) for x in env("ADMIN_IDS").replace(" ", "").split(",") if x}
NAME = "Haeron Academy"  # nom qat’iy: eski ACADEMY_NAME o’zgaruvchisi ta’sir qilmaydi
HERE = os.path.dirname(os.path.abspath(__file__))
R = web.RouteTableDef()

def tg_user(req):
    p = dict(parse_qsl(req.headers.get("X-Init-Data", ""), keep_blank_values=True))
    h = p.pop("hash", None)
    if not h:
        raise web.HTTPUnauthorized(text="Telegram ichida oching")
    s = "\n".join(f"{k}={v}" for k, v in sorted(p.items()))
    k = hmac.new(b"WebAppData", TOKEN.encode(), hashlib.sha256).digest()
    if not hmac.compare_digest(hmac.new(k, s.encode(), hashlib.sha256).hexdigest(), h):
        raise web.HTTPUnauthorized(text="Imzo noto’g’ri")
    if time.time() - int(p.get("auth_date", 0)) > 86400 * 3:
        raise web.HTTPUnauthorized(text="Seans eskirgan, ilovani qayta oching")
    return json.loads(p["user"])

def web_sig(u, exp):
    return hmac.new(TOKEN.encode(), f"web.{u['id']}.{exp}.{u['pw']}".encode(), hashlib.sha256).hexdigest()

def web_user(req):
    """Brauzerdagi sayt: botdagi login/parol bilan kirgan foydalanuvchi."""
    try:
        uid, exp, sig = req.cookies.get("web", "").split(".")
        u = db.one("SELECT * FROM users WHERE id=?", (int(uid),))
        if u and u["pw"] and int(exp) > time.time() and hmac.compare_digest(sig, web_sig(u, exp)):
            return {**u, "logged_out": 0}
    except ValueError:
        pass
    return None

def raw_me(req):
    if not req.headers.get("X-Init-Data"):
        return web_user(req)
    t = tg_user(req)
    if t["id"] in OWNERS:
        return db.owner_of(t["id"], t.get("first_name"))
    return db.by_tg(t["id"])

def me(req):
    return db.active(raw_me(req))

def need(req, perm=None, owner=False, student=False):
    u = me(req)
    if not u:
        raise web.HTTPUnauthorized(text="Avval tizimga kiring")
    if student and u["role"] != "student":
        raise web.HTTPForbidden(text="Faqat o’quvchilar uchun")
    if owner and u["role"] != "owner":
        raise web.HTTPForbidden(text="Faqat ega uchun")
    if perm and not db.has(u, perm):
        raise web.HTTPForbidden(text="Bu amalga ruxsatingiz yo’q")
    return u

def staff(req, *perms):
    """Xodim bo’lishi va (berilgan bo’lsa) ruxsatlardan kamida bittasi bo’lishi shart."""
    u = me(req)
    if not u:
        raise web.HTTPUnauthorized(text="Avval tizimga kiring")
    if u["role"] == "student":
        raise web.HTTPForbidden(text="Bu bo’lim xodimlar uchun")
    if perms and not any(db.has(u, p) for p in perms):
        raise web.HTTPForbidden(text="Bu amalga ruxsatingiz yo’q")
    return u

def sees_all(u):
    return u["role"] == "owner" or any(db.has(u, p) for p in ("analytics", "assign", "students_manage"))

def scope(u, col="u.curator"):
    return ("1=1", ()) if sees_all(u) else (f"{col}=?", (u["id"],))

def can_see(u, sid):
    s = db.one("SELECT curator FROM users WHERE id=? AND role='student'", (sid,))
    return bool(s) and (sees_all(u) or s["curator"] == u["id"])

def gi(r, k="grp"):
    """So’rovdagi raqamni xavfsiz o’qiydi («undefined», bo’sh qiymat → 0)."""
    try: return int(r.query.get(k) or 0)
    except (TypeError, ValueError): return 0

def ok(d=None):
    return web.json_response(d if d is not None else {"ok": True})

def err(msg, code=400):
    return web.json_response({"error": msg}, status=code)

def url(x):
    x = str(x or "").strip()
    return x if not x or x.lower().startswith(("http://", "https://")) else "https://" + x

def save_upload(fl):
    ext = os.path.splitext(getattr(fl, "filename", "") or "")[1].lower()
    ext = ext if len(ext) <= 6 and ext[1:].isalnum() else ""
    name = uuid.uuid4().hex + ext
    with open(f"{db.DATA}/uploads/{name}", "wb") as fh:
        fh.write(fl.file.read())
    return name

def open_kb():
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="📝 Ilovani ochish", web_app=WebAppInfo(url=WEBAPP_URL))]])

async def notify(bot, tg, text, kb=None, photo=None):
    if not tg:
        return
    try:
        if photo:
            await bot.send_photo(tg, FSInputFile(photo), caption=text, reply_markup=kb)
        else:
            await bot.send_message(tg, text, reply_markup=kb or open_kb())
    except Exception:
        pass

async def tell(bot, uid, text, kb=None, photo=None):
    """Foydalanuvchi kirgan hamma akkauntlarga xabar."""
    for tg in db.tgs(uid):
        await notify(bot, tg, text, kb, photo)

def review_kb(sid):
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ To’g’ri", callback_data=f"rv:ok:{sid}"),
        InlineKeyboardButton(text="❌ Xato", callback_data=f"rv:no:{sid}")]])

async def send_for_review(bot, sid):
    s = db.one("SELECT s.*,t.title,t.kind,u.name,u.curator cur FROM subs s JOIN tasks t ON t.id=s.task JOIN users u ON u.id=s.student WHERE s.id=?", (sid,))
    cap = f"📥 {s['name']}: {s['title']}" + (" (TEST)" if s["kind"] == "test" else "")
    path = f"{db.DATA}/uploads/{s['file']}"
    if s["cur"]:
        await tell(bot, s["cur"], cap, review_kb(sid), path)
    else:
        for o in OWNERS:
            await notify(bot, o, cap + "\n⚠️ Kurator biriktirilmagan", review_kb(sid), path)

# ---------- Sertifikat ----------
def cert_info(tid, sid):
    """Test va o’quvchi ma’lumoti; o’tgan bo’lsa yakuniy ballni qaytaradi, aks holda None."""
    t = db.one("""SELECT t.*,u.id AS sid,u.name,u.tg_id,g.code,COALESCE(m.score,s.score) AS sc FROM tasks t JOIN users u ON u.id=? AND u.grp=t.grp
        LEFT JOIN groups g ON g.id=t.grp LEFT JOIN marks m ON m.task=t.id AND m.student=u.id LEFT JOIN subs s ON s.task=t.id AND s.student=u.id
        WHERE t.id=? AND t.kind='test'""", (sid, tid))
    if not t or t["sc"] is None or t["sc"] < (t["pass_score"] or 0): return None
    if db.one("SELECT 1 FROM answers WHERE task=? AND student=? AND pending=1", (tid, sid)): return None
    return t

def cert_png(t):
    os.makedirs(f"{db.DATA}/certs", exist_ok=True)
    path = f"{db.DATA}/certs/{t['id']}_{t['sid']}_{t['sc']}_v3.png"
    if not os.path.exists(path):
        with open(path, "wb") as fh:
            fh.write(cert.make(t["name"] or "O’quvchi", t["title"], "Oy oxiri testi" if t["general"] else "Haftalik test", t["sc"], t["max_score"], t["code"] or ""))
    return path

async def give_cert(bot, tid, sid, force=False):
    """Testdan o’tgan o’quvchiga sertifikatni chatga yuboradi (bir xil ball uchun bir marta)."""
    try:
        t = cert_info(tid, sid)
        if not t: return False
        old = db.one("SELECT score FROM certs WHERE task=? AND student=?", (tid, sid))
        if old and old["score"] == t["sc"] and not force: return True
        path = await asyncio.to_thread(cert_png, t)
        db.run("INSERT INTO certs(task,student,score) VALUES(?,?,?) ON CONFLICT(task,student) DO UPDATE SET score=excluded.score", (tid, sid, t["sc"]))
        await tell(bot, sid, f"🏅 Tabriklaymiz! «{t['title']}» bo’yicha {t['sc']}/{t['max_score']} ball. Sertifikatingiz tayyor.", photo=path)
        return True
    except Exception:
        logging.exception("sertifikat")
        return False

@R.get("/api/cert/{tid}")
async def api_cert(r):
    u = need(r); tid = int(r.match_info["tid"])
    sid = u["id"] if u["role"] == "student" else int(r.query.get("s") or 0)
    if u["role"] != "student" and not can_see(u, sid): raise web.HTTPForbidden()
    t = cert_info(tid, sid)
    if not t: return err("Sertifikat faqat testdan o’tganda beriladi", 404)
    return web.FileResponse(await asyncio.to_thread(cert_png, t))

@R.post("/api/cert/{tid}")
async def api_cert_send(r):
    u = need(r, student=True)
    if not await give_cert(r.app["bot"], int(r.match_info["tid"]), u["id"], force=True): return err("Sertifikat faqat testdan o’tganda beriladi")
    return ok()

# ---------- Umumiy ----------
@R.get("/health")
async def health(r): return ok()

@R.get("/")
async def index(r): return web.FileResponse(os.path.join(HERE, "index.html"), headers={"Cache-Control": "no-store, max-age=0"})

@R.get("/f/{name}")
async def public_file(r):
    n = os.path.basename(r.match_info["name"])  # vazifa/test materiallari (nomi taxmin qilib bo’lmaydi)
    if not db.one("SELECT 1 FROM tasks WHERE file=?", (n,)): raise web.HTTPNotFound()
    return web.FileResponse(f"{db.DATA}/uploads/{n}")

@R.get("/api/me")
async def api_me(r):
    u = raw_me(r)
    if u and u["role"] == "owner" and not u["pw"]: return ok({"user": None, "setup": True, "academy": NAME})
    u = db.active(u)
    if not u: return ok({"user": None, "academy": NAME})
    g = db.one("SELECT * FROM groups WHERE id=?", (u["grp"],)) if u["grp"] else None
    return ok({"user": {"id": u["id"], "name": db.clean_name(u["name"], "Foydalanuvchi"), "role": u["role"], "login": u["login"], "group": g,
                        "perms": db.perms_of(u)}, "labels": db.PERMS, "academy": NAME})

@R.post("/api/login")
async def api_login(r):
    d = await r.json()
    if not r.headers.get("X-Init-Data"):  # sayt orqali kirish
        # IP + login: bitta odamning xatosi qolganlarni bloklamaydi
        key = (client_ip(r), str(d.get("login", "")).strip().lower())
        n, t0 = FAILS.get(key, (0, time.time()))
        if time.time() - t0 > 300: n, t0 = 0, time.time()
        if n >= 10: return err("Ko’p urinish. 5 daqiqadan keyin qayta kiring", 429)
        u = db.one("SELECT * FROM users WHERE login=?", (str(d.get("login", "")).strip().lower(),))
        if not u or not u["pw"] or not db.vpw(str(d.get("password", "")), u["pw"]):
            FAILS[key] = (n + 1, t0); return err("Login yoki parol noto’g’ri", 401)
        exp = int(time.time()) + 86400 * 7
        res = ok()
        res.set_cookie("web", f"{u['id']}.{exp}.{web_sig(u, exp)}", max_age=86400 * 7, httponly=True, samesite="Strict", secure=WEBAPP_URL.startswith("https"))
        return res
    t = tg_user(r)
    try: db.sign_in(t["id"], str(d.get("login", "")), str(d.get("password", "")))
    except ValueError as e: return err(str(e), 401)
    return ok()

@R.post("/api/setup")
async def api_setup(r):
    u, d = raw_me(r), await r.json()
    if not u or u["role"] != "owner" or u["pw"]: return err("Ruxsat yo’q", 403)
    try: db.set_cred(u, str(d.get("login", "")), str(d.get("password", "")))
    except ValueError as e: return err(str(e))
    if r.headers.get("X-Init-Data"): db.add_sess(tg_user(r)["id"], u["id"])
    return ok()

@R.post("/api/logout")
async def api_logout(r):
    u = need(r)
    if not r.headers.get("X-Init-Data"):  # saytdan chiqish botdagi seansga tegmaydi
        res = ok(); res.del_cookie("web"); return res
    db.run("DELETE FROM sess WHERE tg_id=?", (tg_user(r)["id"],))  # faqat shu akkaunt chiqadi
    return ok()

@R.post("/api/reset")
async def api_reset(r):
    need(r, owner=True); d = await r.json()
    t = db.one("SELECT * FROM users WHERE id=? AND role!='owner'", (d.get("user"),))
    if not t: return err("Foydalanuvchi topilmadi")
    try: db.set_cred(t, str(d.get("login", "")), str(d.get("password", "")))
    except ValueError as e: return err(str(e))
    return ok()

# ---------- O’quvchi ----------
@R.get("/api/tasks")
async def api_tasks(r):
    u = need(r, student=True)
    rows = db.q("""SELECT t.*, s.status, s.comment, s.cphoto, s.score, m.score AS mscore, (a.task IS NOT NULL) AS answered, a.pending AS qpending
        FROM tasks t LEFT JOIN subs s ON s.task=t.id AND s.student=? LEFT JOIN marks m ON m.task=t.id AND m.student=?
        LEFT JOIN answers a ON a.task=t.id AND a.student=? WHERE t.grp=? ORDER BY t.id DESC""", (u["id"], u["id"], u["id"], u["grp"]))
    rows = [x for x in rows if db.is_open(x)]
    for x in rows:
        x["quiz"] = db.pub_quiz(x["quiz"])  # to’g’ri javoblar o’quvchiga yuborilmaydi
        if x["answered"]:
            x["status"] = "ok"
    return ok({"tasks": rows})

@R.post("/api/submit")
async def api_submit(r):
    u = need(r, student=True)
    f = await r.post()
    t = db.one("SELECT * FROM tasks WHERE id=? AND grp=?", (int(f.get("task_id", 0)), u["grp"]))
    ph = f.get("photo")
    if not t or ph is None or not hasattr(ph, "file"):
        return err("Vazifa yoki rasm topilmadi")
    if not db.is_open(t):
        return err("Topshirish vaqti ochiq emas")
    if t["quiz"]:
        return err("Bu testni ilova ichida yeching")
    old = db.one("SELECT * FROM subs WHERE task=? AND student=?", (t["id"], u["id"]))
    if old and old["status"] != "bad":
        return err("Bu vazifa allaqachon topshirilgan", 409)
    name = uuid.uuid4().hex + ".jpg"
    with open(f"{db.DATA}/uploads/{name}", "wb") as fh:
        fh.write(ph.file.read())
    if old:
        db.run("UPDATE subs SET file=?,status='pending',comment='',cphoto='',score=NULL,curator=?,created=CURRENT_TIMESTAMP WHERE id=?", (name, u["curator"], old["id"]))
        sid = old["id"]
    else:
        sid = db.run("INSERT INTO subs(task,student,curator,file) VALUES(?,?,?,?)", (t["id"], u["id"], u["curator"], name))
    await send_for_review(r.app["bot"], sid)
    return ok({"id": sid})

@R.get("/api/grades")
async def api_grades(r):
    u = need(r, student=True)
    rows = db.effective(u["id"])
    return ok({"stats": db.stats(u["id"], rows), "items": rows})

@R.post("/api/credentials")
async def api_cred(r):
    u, d = need(r), await r.json()
    if not db.vpw(str(d.get("old", "")), u["pw"]):
        return err("Joriy parol noto’g’ri", 401)
    try: db.set_cred(u, str(d.get("login", "")), str(d.get("password", "")))
    except ValueError as e: return err(str(e))
    res = ok()
    if r.headers.get("X-Init-Data"): db.add_sess(tg_user(r)["id"], u["id"])
    else:  # saytda parol almashtirgan odam chiqib ketmasin
        fresh, exp = db.one("SELECT * FROM users WHERE id=?", (u["id"],)), int(time.time()) + 86400 * 7
        res.set_cookie("web", f"{u['id']}.{exp}.{web_sig(fresh, exp)}", max_age=86400 * 7, httponly=True, samesite="Strict", secure=WEBAPP_URL.startswith("https"))
    return res

@R.get("/api/file/{name}")
async def api_file(r):
    u = need(r)
    n = os.path.basename(r.match_info["name"])
    s = db.one("SELECT * FROM subs WHERE file=? OR cphoto=?", (n, n))
    allowed = s and (u["id"] == s["student"] or (u["role"] != "student" and (
        can_see(u, s["student"]) or (db.has(u, "review") and s["curator"] == u["id"]))))
    if not allowed: raise web.HTTPForbidden()
    return web.FileResponse(f"{db.DATA}/uploads/{n}")

# ---------- Tekshirish ----------
def staff_scope(u, g=0):
    """Tekshiruvchi ko’radigan o’quvchilar: ega hammasini, boshqalar o’ziga biriktirilganlarni."""
    w, a = ("1=1", ()) if u["role"] == "owner" else ("u.curator=?", (u["id"],))
    if g: w, a = w + " AND u.grp=?", a + (g,)
    return w, a

@R.get("/api/queue")
async def api_queue(r):
    u = need(r, "review")
    w, a = staff_scope(u, gi(r))
    rows = db.q(f"""SELECT s.id,s.task,s.file,s.status,s.comment,s.cphoto,s.score,s.created,t.title,t.kind,COALESCE(t.general,0) AS general,t.max_score,
        u.id AS student,u.name,gr.code FROM subs s JOIN tasks t ON t.id=s.task JOIN users u ON u.id=s.student
        LEFT JOIN groups gr ON gr.id=u.grp WHERE s.status='pending' AND {w} ORDER BY s.created""", a)
    # kalitsiz yozma javobli testlar: ball qo’yilishini kutadi
    manual = db.q(f"""SELECT an.task,an.student,t.title,t.max_score,COALESCE(t.general,0) AS general,u.name,gr.code FROM answers an
        JOIN tasks t ON t.id=an.task JOIN users u ON u.id=an.student AND u.grp=t.grp LEFT JOIN groups gr ON gr.id=u.grp
        WHERE an.pending=1 AND {w} ORDER BY an.created""", a) if db.has(u, "grade") or db.has(u, "review") else []
    return ok({"items": rows, "manual": manual})

@R.get("/api/written")
async def api_written(r):
    """Yozma javobli testlar: tekshirilmagan va tekshirilgan."""
    u = staff(r, "review", "grade")
    w, a = staff_scope(u)
    rows = db.q(f"""SELECT an.task,an.student,an.pending,an.created,t.title,t.max_score,t.quiz,COALESCE(t.general,0) AS general,m.score,u.name,gr.code FROM answers an
        JOIN tasks t ON t.id=an.task JOIN users u ON u.id=an.student AND u.grp=t.grp LEFT JOIN groups gr ON gr.id=u.grp
        LEFT JOIN marks m ON m.task=an.task AND m.student=an.student WHERE t.kind='test' AND {w} ORDER BY an.created DESC""", a)
    wait, done = [], []
    for x in rows:
        qs = json.loads(x.pop("quiz") or "[]")
        manual = any(q.get("fmt") == "fix" or q.get("fmt") == "write" and not (q.get("say") and q.get("key")) for q in qs)
        if x.pop("pending"): wait.append(x)
        elif manual: done.append(x)
    return ok({"wait": wait, "done": done[:300]})

@R.get("/api/checked")
async def api_checked(r):
    """Tekshirilgan ishlar: rasm bilan tekshirilgan vazifa/testlar + o’qituvchi belgilagan/ball qo’ygan vazifa va testlar."""
    # ko’rish: ega va umumiy ruxsatli adminlar hammasini, kurator o’ziga biriktirilgan o’quvchilarnikini ko’radi
    u = staff(r, "review", "mark", "grade")
    w, a = scope(u)
    g = gi(r)
    if g: w, a = w + " AND u.grp=?", a + (g,)
    sid = gi(r, "sid")
    if sid: w, a = w + " AND u.id=?", a + (sid,)
    subs = db.q(f"""SELECT 'sub' AS src,s.id,s.task,s.student,s.file,s.status,s.comment,s.cphoto,s.score,COALESCE(s.checked,s.created) AS ts,s.curator AS cur,
        t.title,t.kind,COALESCE(t.general,0) AS general,t.max_score,t.pass_score,u.name,gr.code,0 AS quiz
        FROM subs s JOIN tasks t ON t.id=s.task JOIN users u ON u.id=s.student LEFT JOIN groups gr ON gr.id=u.grp
        WHERE s.status!='pending' AND {w} ORDER BY ts DESC LIMIT 150""", a)
    marks = db.q(f"""SELECT 'mark' AS src,0 AS id,m.task,m.student,NULL AS file,CASE WHEN m.done=0 THEN 'bad' ELSE 'ok' END AS status,'' AS comment,
        m.score,COALESCE(m.upd,'') AS ts,t.title,t.kind,COALESCE(t.general,0) AS general,t.max_score,t.pass_score,u.name,gr.code,
        (t.quiz IS NOT NULL) AS quiz,COALESCE(an.pending,0) AS pending
        FROM marks m JOIN tasks t ON t.id=m.task JOIN users u ON u.id=m.student AND u.grp=t.grp LEFT JOIN groups gr ON gr.id=u.grp
        LEFT JOIN answers an ON an.task=m.task AND an.student=m.student
        WHERE (m.done IS NOT NULL OR m.score IS NOT NULL)
        AND NOT EXISTS(SELECT 1 FROM subs s WHERE s.task=m.task AND s.student=m.student AND s.status!='pending') AND {w}
        ORDER BY ts DESC, m.task DESC LIMIT 150""", a)
    # ball kutayotgan yozma testlar hali tekshirilmagan: ular «Tekshirish»da turadi
    marks = [x for x in marks if not (x["pending"] and x["score"] is None)]
    items = sorted(subs + marks, key=lambda x: (x["ts"] or "", x["task"]), reverse=True)[:150]
    rv = db.has(u, "review")
    for x in items:
        x["quiz"] = bool(x["quiz"]); x.pop("pending", None)
        cur = x.pop("cur", None)  # qayta tekshirish: ega yoki shu ishning kuratori
        x["can"] = x["src"] == "sub" and rv and (u["role"] == "owner" or cur == u["id"])
    return ok({"items": items})

@R.post("/api/review")
async def api_review(r):
    u, d = need(r, "review"), await r.json()
    photo = ""
    try:
        if not d.get("ok") and d.get("photo"):
            raw = base64.b64decode(str(d["photo"]).split(",")[-1], validate=True)
            if not raw.startswith(b"\xff\xd8"): return err("Rasm o’qilmadi")
            photo = uuid.uuid4().hex + ".jpg"
            with open(f"{db.DATA}/uploads/{photo}", "wb") as fh: fh.write(raw)
        s = db.review(int(d["id"]), u, bool(d["ok"]), d.get("comment", ""), d.get("score"), photo)
    except PermissionError as e: return err(str(e), 403)
    except (ValueError, KeyError, TypeError) as e: return err(str(e))
    again = "♻️ Qayta tekshirildi. " if s["status"] != "pending" else ""
    txt = again + (f"✅ Qabul qilindi: {s['title']}" + (f"\n🏅 Baho: {d['score']}/{s['max_score'] or 100}" if d.get("score") is not None else "") if d["ok"] else f"❌ Xato: {s['title']}\n💬 {d.get('comment','').strip() or 'Rasmga qarang'}")
    await tell(r.app["bot"], s["student"], txt[:1000], photo=f"{db.DATA}/uploads/{photo}" if photo else None)
    if d["ok"] and s["kind"] == "test": await give_cert(r.app["bot"], s["task"], s["student"])
    return ok()

# ---------- O’quvchilar (kurs → guruh → o’quvchi) ----------
@R.get("/api/students")
async def api_students(r):
    u = staff(r, "review", "analytics", "mark", "attendance", "assign", "students_manage", "grade")
    w, a = scope(u)
    g = gi(r)
    rows = db.q(f"SELECT u.id,u.name,u.grp,u.curator FROM users u WHERE u.role='student' AND u.grp=? AND {w} ORDER BY u.name", (g,) + a)
    for x in rows: x["stats"] = db.stats(x["id"])
    return ok({"students": rows})

@R.get("/api/student/{sid}")
async def api_student_detail(r):
    u = staff(r, "review", "analytics", "mark", "attendance", "assign", "students_manage", "grade")
    sid = int(r.match_info["sid"])
    if not can_see(u, sid): raise web.HTTPForbidden(text="Bu o’quvchi sizga biriktirilmagan")
    s = db.one("SELECT u.id,u.name,u.login,g.course,g.code,c.name curator_name FROM users u LEFT JOIN groups g ON g.id=u.grp LEFT JOIN users c ON c.id=u.curator WHERE u.id=?", (sid,))
    rows = db.effective(sid)
    return ok({"student": s, "stats": db.stats(sid, rows), "items": rows})

# ---------- Vazifa va testlar (xodim) ----------
@R.get("/api/tasklist")
async def api_tasklist(r):
    staff(r, "tasks_add", "tests_manage", "mark", "grade", "review")
    kind = "test" if r.query.get("kind") == "test" else "hw"
    gen, grp = int(kind == "test" and r.query.get("gen") == "1"), gi(r)
    cond, args = "t.kind=? AND COALESCE(t.general,0)=?", [kind, gen]
    if grp or not gen:  # umumiy testlarni guruh tanlamasdan ham ko’rish mumkin
        cond += " AND t.grp=?"; args.append(grp)
    rows = db.q(f"""SELECT t.*, g.code,
      (SELECT COUNT(*) FROM users u LEFT JOIN marks m ON m.task=t.id AND m.student=u.id LEFT JOIN subs s ON s.task=t.id AND s.student=u.id
        WHERE u.role='student' AND u.grp=t.grp AND (CASE WHEN m.done IS NOT NULL THEN m.done WHEN s.status='ok' THEN 1 ELSE 0 END)=1) AS done_n,
      (SELECT COUNT(*) FROM users u WHERE u.role='student' AND u.grp=t.grp) AS total
      FROM tasks t LEFT JOIN groups g ON g.id=t.grp WHERE {cond} ORDER BY t.id DESC LIMIT 300""", args)
    return ok({"tasks": rows})

@R.get("/api/taskmarks/{tid}")
async def api_taskmarks(r):
    u = staff(r, "mark", "grade", "review", "tasks_add", "tests_manage")
    t = db.one("SELECT * FROM tasks WHERE id=?", (int(r.match_info["tid"]),))
    if not t: raise web.HTTPNotFound()
    w, a = scope(u)
    rows = db.q(f"""SELECT u.id,u.name,
      CASE WHEN m.done IS NOT NULL THEN m.done WHEN s.status='ok' THEN 1 WHEN s.status='bad' THEN 0 ELSE NULL END AS v,
      COALESCE(m.score,s.score) AS score, s.status AS st,
      (SELECT an.pending FROM answers an WHERE an.task=? AND an.student=u.id) AS qp
      FROM users u LEFT JOIN marks m ON m.task=? AND m.student=u.id LEFT JOIN subs s ON s.task=? AND s.student=u.id
      WHERE u.role='student' AND u.grp=? AND {w} ORDER BY u.name""", (t["id"], t["id"], t["id"], t["grp"]) + a)
    return ok({"task": t, "rows": rows})

@R.post("/api/mark")
async def api_mark(r):
    u, d = staff(r, "mark"), await r.json()
    t = db.one("SELECT * FROM tasks WHERE id=?", (d.get("task"),))
    if not t: return err("Vazifa topilmadi")
    val = d.get("done")
    for sid in [int(x) for x in d.get("students", [])]:
        s = db.one("SELECT grp FROM users WHERE id=? AND role='student'", (sid,))
        if not s or s["grp"] != t["grp"] or not can_see(u, sid):
            return err("Bu o’quvchi sizga biriktirilmagan", 403)
        if val is None:
            db.run("UPDATE marks SET done=NULL, upd=CURRENT_TIMESTAMP WHERE task=? AND student=?", (t["id"], sid))
        else:
            db.run("INSERT INTO marks(task,student,done,upd) VALUES(?,?,?,CURRENT_TIMESTAMP) ON CONFLICT(task,student) DO UPDATE SET done=excluded.done, upd=CURRENT_TIMESTAMP", (t["id"], sid, 1 if val else 0))
    return ok()

@R.post("/api/score")
async def api_score(r):
    u, d = staff(r, "grade"), await r.json()
    t = db.one("SELECT * FROM tasks WHERE id=? AND kind='test'", (d.get("task"),))
    sid = d.get("student")
    if not t or not can_see(u, sid): return err("Test yoki o’quvchi topilmadi", 403)
    try: sc = int(d["score"])
    except Exception: return err("Ball raqam bo’lsin")
    if not 0 <= sc <= (t["max_score"] or 100): return err(f"Ball 0 dan {t['max_score']} gacha bo’lsin")
    db.run("INSERT INTO marks(task,student,done,score,upd) VALUES(?,?,1,?,CURRENT_TIMESTAMP) ON CONFLICT(task,student) DO UPDATE SET score=excluded.score, done=1, upd=CURRENT_TIMESTAMP", (t["id"], sid, sc))
    db.run("UPDATE answers SET pending=0, qpts=NULL WHERE task=? AND student=?", (t["id"], sid))
    await give_cert(r.app["bot"], t["id"], int(sid))
    return ok()

@R.post("/api/task")
async def api_task(r):
    f = await r.post()
    kind = "test" if f.get("kind") == "test" else "hw"
    u = need(r, "tests_manage" if kind == "test" else "tasks_add")
    title, grp = str(f.get("title", "")).strip(), int(f.get("grp") or 0)
    gen = kind == "test" and str(f.get("general", "")) == "1"
    if not title: return err("Sarlavhani kiriting")
    targets = pick_groups(str(f.get("groups") or "").split(",")) if gen else [grp] if db.one("SELECT 1 FROM groups WHERE id=?", (grp,)) else []
    if not targets: return err("Kamida bitta guruhni belgilang" if gen else "Guruhni tanlang")
    mx = ps = None
    if kind == "test":
        try: mx, ps = int(f["max_score"]), int(f["pass_score"])
        except Exception: return err("Eng yuqori ball va o’tish balini kiriting")
        if mx < 1 or not 1 <= ps <= mx: return err("Jami ball va o’tish bali majburiy: o’tish bali 1 dan jami ballgacha bo’lsin")
    fl = f.get("file")
    hf = fl is not None and hasattr(fl, "file") and getattr(fl, "filename", "")
    g = lambda k: str(f.get(k, "") or "").strip()
    if kind == "test" and f.get("mode") == "link" and not g("link"): return err("Havolani kiriting")
    if kind == "test" and f.get("mode") == "file" and not hf: return err("Faylni tanlang")
    if g("starts") and g("ends") and g("ends") <= g("starts"): return err("Tugash vaqti boshlanishdan keyin bo’lsin")
    fn = save_upload(fl) if hf else None
    link, quiz = url(g("link")), None
    m = re.search(r"/t/([0-9a-f]{8})/?$", link) if kind == "test" else None
    if m:
        lib = db.one("SELECT * FROM library WHERE code=?", (m.group(1),))
        if not lib: return err("Bu havoladagi test topilmadi")
        ps, mx, quiz = round(ps * lib["mx"] / mx), lib["mx"], lib["qs"]
    head = "🗓 Yangi oy oxiri testi: " if gen else "📝 Yangi haftalik test: " if kind == "test" else "📚 Yangi vazifa: "
    for grp in targets:
        db.run("""INSERT INTO tasks(grp,kind,title,body,due,max_score,pass_score,created_by,link,page,items,file,note,starts,ends,general,quiz)
          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (grp, kind, title, g("body"), g("due"), mx, ps, u["id"], link, g("page"), g("items"), fn, g("note"), g("starts"), g("ends"), int(gen), quiz))
    await announce(r.app["bot"])
    return ok()

def pick_groups(ids):
    """Oy oxiri testi uchun tanlangan guruhlar (faqat mavjudlari)."""
    out = []
    for x in ids if isinstance(ids, list) else []:
        try:
            x = int(x)
        except (TypeError, ValueError):
            continue
        if x not in out and db.one("SELECT 1 FROM groups WHERE id=?", (x,)):
            out.append(x)
    return out

# ---------- Bot ichidagi testlar ----------
@R.post("/api/quiz")
async def api_quiz(r):
    u, d = need(r, "tests_manage"), await r.json()
    try:
        title, grp, gen = str(d.get("title", "")).strip(), int(d.get("grp") or 0), bool(d.get("general"))
        if not title: return err("Test nomini kiriting")
        targets = pick_groups(d.get("groups") or []) if gen else [grp] if db.one("SELECT 1 FROM groups WHERE id=?", (grp,)) else []
        if not targets: return err("Kamida bitta guruhni belgilang" if gen else "Guruhni tanlang")
        mx, ps = int(d["max_score"]), int(d["pass_score"])
        if mx < 1 or not 1 <= ps <= mx: return err("Jami ball va o’tish bali majburiy: o’tish bali 1 dan jami ballgacha bo’lsin")
        qs = db.clean_quiz(d.get("qs"), mx)
    except ValueError as e: return err(str(e))
    except (KeyError, TypeError): return err("Ballarni to’g’ri kiriting")
    st_, en = str(d.get("starts") or ""), str(d.get("ends") or "")
    if st_ and en and en <= st_: return err("Tugash vaqti boshlanishdan keyin bo’lsin")
    for grp in targets:
        db.run("INSERT INTO tasks(grp,kind,title,due,max_score,pass_score,created_by,note,quiz,starts,ends,general) VALUES(?,'test',?,?,?,?,?,?,?,?,?,?)",
               (grp, title, str(d.get("due") or "").strip(), mx, ps, u["id"], str(d.get("note") or "").strip(), json.dumps(qs, ensure_ascii=False), st_, en, int(gen)))
    await announce(r.app["bot"])
    return ok()

def _shape(qs):
    return [(q["fmt"], len(q.get("opts") or q.get("words") or q.get("pairs") or []), len(db.GAP.findall(q.get("text", ""))), sum(len(c["it"]) for c in q.get("cats", []))) for q in qs]

@R.get("/api/quizedit/{tid}")
async def api_quizedit_get(r):
    staff(r, "tests_manage")
    t = db.one("SELECT * FROM tasks WHERE id=? AND kind='test' AND quiz IS NOT NULL", (int(r.match_info["tid"]),))
    if not t: return err("Bu testda bot ichidagi savollar yo’q")
    return ok({"id": t["id"], "title": t["title"], "max": t["max_score"], "pass": t["pass_score"], "qs": db.unclean_quiz(t["quiz"])})

@R.post("/api/quizedit")
async def api_quizedit(r):
    u, d = staff(r, "tests_manage"), await r.json()
    t = db.one("SELECT * FROM tasks WHERE id=? AND kind='test' AND quiz IS NOT NULL", (d.get("id"),))
    if not t: return err("Test topilmadi")
    try:
        mx, ps = int(d["max_score"]), int(d["pass_score"])
        if mx < 1 or not 1 <= ps <= mx: return err("Jami ball va o’tish bali majburiy: o’tish bali 1 dan jami ballgacha bo’lsin")
        qs = db.clean_quiz(d.get("qs"), mx)
    except ValueError as e: return err(str(e))
    except (KeyError, TypeError): return err("Ballarni to’g’ri kiriting")
    same = _shape(qs) == _shape(json.loads(t["quiz"]))
    regrade = bool(d.get("regrade"))
    if regrade and u["role"] != "owner" and not db.has(u, "grade"): return err("Ballni qayta hisoblashga ruxsat yo’q", 403)
    if regrade and not same: return err("Savol turi yoki variantlar soni o’zgargan: eski javoblarni qayta hisoblab bo’lmaydi. Belgini olib tashlang.")
    if not regrade and db.one("SELECT 1 FROM marks WHERE task=? AND score>?", (t["id"], mx)):
        return err("Ba’zi o’quvchilarning balli yangi eng yuqori balldan katta")
    raw = json.dumps(qs, ensure_ascii=False)
    db.run("UPDATE tasks SET quiz=?, max_score=?, pass_score=? WHERE id=?", (raw, mx, ps, t["id"]))
    if not same:
        db.run("DELETE FROM answers WHERE task=?", (t["id"],))
    elif regrade:
        for a in db.q("SELECT student,data FROM answers WHERE task=?", (t["id"],)):
            got, _, manual = db.grade_quiz(raw, json.loads(a["data"] or "[]"))
            if manual: continue  # yozma javobli ishlar o’qituvchi qo’ygan ballda qoladi
            db.run("UPDATE marks SET score=?, upd=CURRENT_TIMESTAMP WHERE task=? AND student=?", (got, t["id"], a["student"]))
            db.run("UPDATE answers SET auto=?, qpts=NULL, pending=0 WHERE task=? AND student=?", (got, t["id"], a["student"]))
    else:
        db.run("UPDATE answers SET qpts=NULL WHERE task=?", (t["id"],))
    return ok()

AUDIO = (".mp3", ".m4a", ".ogg", ".oga", ".wav", ".webm", ".aac", ".opus", ".mp4")

@R.post("/api/audio")
async def api_audio(r):
    need(r, "tests_manage")
    fl = (await r.post()).get("file")
    if fl is None or not hasattr(fl, "file"): return err("Audio faylni tanlang")
    ext = os.path.splitext(getattr(fl, "filename", "") or "")[1].lower()
    if ext not in AUDIO: return err("Faqat audio fayl (mp3, m4a, ogg, wav)")
    return ok({"name": save_upload(fl)})

@R.get("/a/{name}")
async def public_audio(r):
    n = os.path.basename(r.match_info["name"])  # nomi tasodifiy, taxmin qilib bo’lmaydi
    if os.path.splitext(n)[1].lower() not in AUDIO or not os.path.exists(f"{db.DATA}/uploads/{n}"): raise web.HTTPNotFound()
    return web.FileResponse(f"{db.DATA}/uploads/{n}")

# ---------- Eshitish mashqi: matnni server o’qib beradi (Telegram ichida telefon ovozi ishlamaydi) ----------
TTS_HOSTS = ("https://translate.google.com/translate_tts?client=tw-ob",
             "https://translate.googleapis.com/translate_tts?client=gtx")

def tts_parts(text, n=180):
    parts, cur = [], ""
    for w in text.split():
        for i in range(0, len(w), n):
            x = w[i:i + n]
            if cur and len(cur) + len(x) + 1 > n:
                parts.append(cur); cur = x
            else:
                cur = (cur + " " + x).strip()
    return parts + [cur] if cur else parts

async def tts_fetch(s, text, lang):
    for host in TTS_HOSTS:
        try:
            async with s.get(host, params={"ie": "UTF-8", "tl": lang, "q": text}) as res:
                b = await res.read()
                if res.status == 200 and len(b) > 500 and res.content_type.startswith("audio"):
                    return b
                logging.warning("TTS %s: %s", res.status, host)
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logging.warning("TTS xato: %r", e)
    raise web.HTTPBadGateway(text="Ovoz tayyorlanmadi")

@R.get("/tts/{key}")
async def public_tts(r):
    k = r.match_info["key"]
    base = f"{db.DATA}/tts/{k}"
    if len(k) != 40 or set(k) - set("0123456789abcdef") or not os.path.exists(base + ".txt"):
        raise web.HTTPNotFound()
    if not os.path.exists(base + ".mp3"):
        with open(base + ".txt", encoding="utf-8") as f:
            text = f.read().split("|")[0].strip()  # bir nechta to’g’ri yozilishdan birinchisi
        lang = "ko" if any("가" <= c <= "힣" for c in text) else "en"
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10), headers={"User-Agent": "Mozilla/5.0"}) as s:
            data = b"".join([await tts_fetch(s, p, lang) for p in tts_parts(text)])
        tmp = f"{base}.{uuid.uuid4().hex}.tmp"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, base + ".mp3")
    return web.FileResponse(base + ".mp3")

async def finish_quiz(bot, t, u, ans):
    """Test javoblarini baholab saqlaydi (qo’lda ham, vaqt tugaganda ham shu yerdan o’tadi)."""
    got, _, manual = db.grade_quiz(t["quiz"], ans)
    db.run("INSERT INTO answers(task,student,data,auto,pending) VALUES(?,?,?,?,?)", (t["id"], u["id"], json.dumps(ans, ensure_ascii=False), got, 1 if manual else 0))
    # yozma (kalitsiz) savollar bo’lsa ball o’qituvchi baholagach qo’yiladi
    db.run("INSERT INTO marks(task,student,done,score,upd) VALUES(?,?,1,?,CURRENT_TIMESTAMP) ON CONFLICT(task,student) DO UPDATE SET done=1, score=excluded.score, upd=CURRENT_TIMESTAMP", (t["id"], u["id"], None if manual else got))
    what = "Oy oxiri testi" if t["general"] else "Haftalik test"
    res_ = "o’qituvchi tekshirishini kutmoqda" if manual else f"{got}/{t['max_score']} ball, " + ("o’tdi ✅" if got >= (t["pass_score"] or 0) else "o’tmadi ❌")
    await tell(bot, u["id"], f"📝 {what} «{t['title']}»: {res_}")
    for tg in (u["curator"] and db.tgs(u["curator"])) or OWNERS:
        await notify(bot, tg, f"📥 {u['name']}, {what.lower()} «{t['title']}»: {res_}")
    if not manual: await give_cert(bot, t["id"], u["id"])
    return got, manual

@R.post("/api/quiz/submit")
async def api_quiz_submit(r):
    import timer
    u, d = need(r, student=True), await r.json()
    t = db.one("SELECT * FROM tasks WHERE id=? AND grp=? AND quiz IS NOT NULL", (d.get("task"), u["grp"]))
    if not t: return err("Test topilmadi")
    if db.one("SELECT 1 FROM answers WHERE task=? AND student=?", (t["id"], u["id"])): return err("Bu test allaqachon topshirilgan", 409)
    if timer.is_timed(t):  # vaqtli test: javoblar faqat server qabul qilganlari
        ans = timer.final_answers(t, u["id"])
        if ans is None: return err("Test hali tugamagan: savollarni ketma-ket yeching", 409)
    else:
        if not db.is_open(t): return err("Test topilmadi yoki vaqti tugagan")
        ans = db.clean_ans(d.get("answers"))
    got, manual = await finish_quiz(r.app["bot"], t, u, ans)
    return ok({"score": None if manual else got, "pending": manual, "cert": bool(not manual and cert_info(t["id"], u["id"]))})

@R.get("/api/myreview/{tid}")
async def api_myreview(r):
    u = need(r, student=True); tid = int(r.match_info["tid"])
    t = db.one("SELECT * FROM tasks WHERE id=? AND grp=? AND quiz IS NOT NULL", (tid, u["grp"]))
    a = t and db.one("SELECT * FROM answers WHERE task=? AND student=?", (tid, u["id"]))
    if not a: return err("Avval testni topshiring", 404)
    _, rows, _ = db.grade_quiz(t["quiz"], json.loads(a["data"] or "[]"))
    return ok({"items": [{"q": q.get("q", ""), "right": db.right_text(q), "exp": q.get("exp", ""), **x} for q, x in zip(json.loads(t["quiz"]), rows)]})

@R.get("/api/quizans/{tid}/{sid}")
async def api_quizans(r):
    u = staff(r, "mark", "grade", "review", "tests_manage")
    t = db.one("SELECT * FROM tasks WHERE id=? AND quiz IS NOT NULL", (int(r.match_info["tid"]),))
    sid = int(r.match_info["sid"])
    a = t and db.one("SELECT * FROM answers WHERE task=? AND student=?", (t["id"], sid))
    st = db.one("SELECT name,grp FROM users WHERE id=? AND role='student'", (sid,))
    if not t or not a or not st or st["grp"] != t["grp"] or not can_see(u, sid): raise web.HTTPNotFound()
    ans = json.loads(a["data"] or "[]")
    _, rows, _ = db.grade_quiz(t["quiz"], ans)
    qs = json.loads(t["quiz"])
    return ok({"name": st["name"], "max": t["max_score"], "auto": a["auto"], "pending": a["pending"],
               "items": [{"q": q, "a": ans[i] if i < len(ans) else None, "r": rows[i]} for i, q in enumerate(qs)],
               "qpts": json.loads(a["qpts"]) if a["qpts"] else None})

try: db._db.execute("ALTER TABLE answers ADD COLUMN qpts TEXT")  # o’qituvchi savolma-savol qo’ygan ballar
except Exception: pass

async def apply_qpts(bot, t, sid, pts):
    """Savolma-savol ball qo’yish (ilovada ham, chatda ham shu yerdan o’tadi). Xato bo’lsa ValueError."""
    qs = json.loads(t["quiz"])
    if not isinstance(pts, list) or len(pts) != len(qs): raise ValueError("Har bir savolga ball qo’ying")
    try: pts = [float(x) for x in pts]
    except Exception: raise ValueError("Ball raqam bo’lsin")
    if any(not 0 <= x <= q["pts"] + 1e-9 for x, q in zip(pts, qs)): raise ValueError("Savol balli belgilangan balldan oshmasin")
    mx = t["max_score"] or 100
    total = round(sum(pts))
    if total > mx: raise ValueError(f"Umumiy ball {mx} dan oshmasin")
    db.run("INSERT INTO marks(task,student,done,score,upd) VALUES(?,?,1,?,CURRENT_TIMESTAMP) ON CONFLICT(task,student) DO UPDATE SET score=excluded.score, done=1, upd=CURRENT_TIMESTAMP", (t["id"], sid, total))
    db.run("UPDATE answers SET pending=0, qpts=? WHERE task=? AND student=?", (json.dumps(pts), t["id"], sid))
    await give_cert(bot, t["id"], sid)
    await tell(bot, sid, f"✅ «{t['title']}» tekshirildi: {total}/{mx} ball, " + ("o’tdi ✅" if total >= (t["pass_score"] or 0) else "o’tmadi ❌"))
    return total

@R.post("/api/qscore")
async def api_qscore(r):
    u, d = staff(r, "grade", "review"), await r.json()
    t = db.one("SELECT * FROM tasks WHERE id=? AND kind='test' AND quiz IS NOT NULL", (d.get("task"),))
    sid = int(d.get("sid") or d.get("student") or 0)
    st = db.one("SELECT grp FROM users WHERE id=? AND role='student'", (sid,))
    if not t or not st or st["grp"] != t["grp"] or not can_see(u, sid): return err("Test yoki o’quvchi topilmadi", 403)
    if not db.one("SELECT 1 FROM answers WHERE task=? AND student=?", (t["id"], sid)): return err("Javob topilmadi")
    try: total = await apply_qpts(r.app["bot"], t, sid, d.get("points"))
    except ValueError as e: return err(str(e))
    return ok({"score": total})

# ---------- Davomat ----------
@R.get("/api/lessons")
async def api_lessons(r):
    staff(r, "attendance")
    rows = db.q("""SELECT l.*, (SELECT COUNT(*) FROM attend a WHERE a.lesson=l.id AND a.present=1) yes,
      (SELECT COUNT(*) FROM attend a WHERE a.lesson=l.id AND a.present=0) no FROM lessons l WHERE l.grp=? ORDER BY l.day DESC, l.id DESC LIMIT 40""", (gi(r),))
    return ok({"lessons": rows})

@R.post("/api/lesson")
async def api_lesson(r):
    u, d = staff(r, "attendance"), await r.json()
    if not db.one("SELECT 1 FROM groups WHERE id=?", (d.get("grp"),)): return err("Guruhni tanlang")
    day = str(d.get("day") or time.strftime("%Y-%m-%d"))
    topic = str(d.get("topic", "")).strip()
    if not topic: return err("Mavzuni yozing")
    return ok({"id": db.run("INSERT INTO lessons(grp,day,tm,topic,link,created_by) VALUES(?,?,?,?,?,?)",
                            (d["grp"], day, str(d.get("tm") or "").strip()[:5], topic, url(d.get("link")), u["id"]))})

@R.get("/api/lesson/{lid}")
async def api_lesson_get(r):
    u = staff(r, "attendance")
    l = db.one("SELECT * FROM lessons WHERE id=?", (int(r.match_info["lid"]),))
    if not l: raise web.HTTPNotFound()
    w, a = scope(u)
    rows = db.q(f"""SELECT u.id,u.name,a.present AS v FROM users u LEFT JOIN attend a ON a.lesson=? AND a.student=u.id
      WHERE u.role='student' AND u.grp=? AND {w} ORDER BY u.name""", (l["id"], l["grp"]) + a)
    return ok({"lesson": l, "rows": rows})

@R.post("/api/attend")
async def api_attend(r):
    u, d = staff(r, "attendance"), await r.json()
    l = db.one("SELECT * FROM lessons WHERE id=?", (d.get("lesson"),))
    if not l: return err("Dars topilmadi")
    val = d.get("present")
    for sid in [int(x) for x in d.get("students", [])]:
        s = db.one("SELECT grp FROM users WHERE id=? AND role='student'", (sid,))
        if not s or s["grp"] != l["grp"] or not can_see(u, sid):
            return err("Bu o’quvchi sizga biriktirilmagan", 403)
        if val is None:
            db.run("DELETE FROM attend WHERE lesson=? AND student=?", (l["id"], sid))
        else:
            db.run("INSERT INTO attend VALUES(?,?,?) ON CONFLICT(lesson,student) DO UPDATE SET present=excluded.present", (l["id"], sid, 1 if val else 0))
    return ok()

# ---------- Boshqaruv ----------
@R.get("/api/meta")
async def api_meta(r):
    staff(r)
    return ok({"courses": db.q("SELECT id,lang,name,CASE WHEN lang='' THEN name ELSE lang||' · '||name END AS label,(SELECT COUNT(*) FROM groups g WHERE g.course_id=courses.id) AS gn FROM courses ORDER BY lang,name"),
               "groups": db.q("SELECT id,course,code,fmt,course_id,(SELECT COUNT(*) FROM users u WHERE u.role='student' AND u.grp=groups.id) AS n FROM groups ORDER BY course,code"),
               "staff": db.q("SELECT id,name,role,tg_id,login FROM users WHERE role IN ('admin','curator') ORDER BY name"),
               "students": db.q("SELECT id,name,grp,curator,login FROM users WHERE role='student' ORDER BY name")})

@R.post("/api/course")
async def api_course(r):
    need(r, "students_manage"); d = await r.json()
    l, n = str(d.get("lang", "")).strip(), str(d.get("name", "")).strip()
    if not n: return err("Kurs nomini kiriting")
    if db.one("SELECT 1 FROM courses WHERE lang=? AND name=?", (l, n)): return err("Bu kurs allaqachon bor")
    db.run("INSERT INTO courses(lang,name) VALUES(?,?)", (l, n)); return ok()

@R.post("/api/group")
async def api_group(r):
    need(r, "students_manage"); d = await r.json()
    c = db.one("SELECT * FROM courses WHERE id=?", (d.get("course_id"),))
    k = str(d.get("code", "")).strip()
    if not c or not k: return err("Kursni tanlang va guruh kodini kiriting")
    if db.one("SELECT 1 FROM groups WHERE code=?", (k,)): return err("Bu guruh kodi bor")
    db.run("INSERT INTO groups(course,code,fmt,course_id) VALUES(?,?,?,?)", ((f"{c['lang']} · {c['name']}" if c["lang"] else c["name"]), k, "online" if d.get("fmt") == "online" else "offline", c["id"]))
    return ok()

@R.post("/api/student")
async def api_student(r):
    need(r, "students_manage"); d = await r.json()
    n = str(d.get("name", "")).strip()
    if not n or not db.one("SELECT 1 FROM groups WHERE id=?", (d.get("grp"),)): return err("Ism va guruhni tanlang")
    try: _, l = db.create_student(n, int(d["grp"]), str(d.get("password", "")), str(d.get("login", "")).strip() or None)
    except ValueError as e: return err(str(e))
    return ok({"login": l})

def rmfile(n):
    try: os.remove(f"{db.DATA}/uploads/{os.path.basename(n)}")
    except Exception: pass

def del_task(i):
    for s in db.q("SELECT file FROM subs WHERE task=?", (i,)):
        if s["file"]: rmfile(s["file"])
    t = db.one("SELECT file FROM tasks WHERE id=?", (i,))
    if t and t["file"] and not db.one("SELECT 1 FROM tasks WHERE file=? AND id!=?", (t["file"], i)): rmfile(t["file"])
    for tb in ("subs", "marks", "answers", "certs"): db.run(f"DELETE FROM {tb} WHERE task=?", (i,))
    db.run("DELETE FROM tasks WHERE id=?", (i,))

@R.post("/api/delete")
async def api_delete(r):
    d = await r.json(); k, i = d.get("kind"), d.get("id")
    if k == "task":
        t = db.one("SELECT * FROM tasks WHERE id=?", (i,))
        if not t: return err("Topilmadi", 404)
        need(r, "tests_manage" if t["kind"] == "test" else "tasks_add")
        del_task(i); return ok()
    need(r, "students_manage")
    if k == "course":
        if db.one("SELECT 1 FROM groups WHERE course_id=?", (i,)): return err("Avval shu kursdagi guruhlarni o’chiring")
        db.run("DELETE FROM courses WHERE id=?", (i,))
    elif k == "group":
        if db.one("SELECT 1 FROM users WHERE role='student' AND grp=?", (i,)): return err("Guruhda o’quvchilar bor. Avval ularni o’chiring")
        for t in db.q("SELECT id FROM tasks WHERE grp=?", (i,)): del_task(t["id"])
        for l in db.q("SELECT id FROM lessons WHERE grp=?", (i,)): db.run("DELETE FROM attend WHERE lesson=?", (l["id"],))
        db.run("DELETE FROM lessons WHERE grp=?", (i,)); db.run("DELETE FROM groups WHERE id=?", (i,))
    elif k == "student":
        if not db.one("SELECT 1 FROM users WHERE id=? AND role='student'", (i,)): return err("Topilmadi", 404)
        for s in db.q("SELECT file FROM subs WHERE student=?", (i,)):
            if s["file"]: rmfile(s["file"])
        for tb in ("subs", "marks", "attend", "answers", "certs"): db.run(f"DELETE FROM {tb} WHERE student=?", (i,))
        db.run("DELETE FROM sess WHERE user_id=?", (i,))
        db.run("DELETE FROM users WHERE id=?", (i,))  # login used_logins'da qoladi: qayta berilmaydi
    else: return err("Noto’g’ri so’rov")
    return ok()

@R.post("/api/resetpw")
async def api_resetpw(r):
    need(r, "pw_reset"); d = await r.json(); pw = str(d.get("password", ""))
    if not db.pw_ok(pw): return err(db.PW_MSG)
    if not db.one("SELECT 1 FROM users WHERE id=? AND role='student'", (d.get("student"),)): return err("O’quvchi topilmadi")
    db.set_pw(d["student"], pw); return ok()

def ints(x):
    out = []
    for i in x if isinstance(x, list) else []:
        try: out.append(int(i))
        except (TypeError, ValueError): pass
    return list(dict.fromkeys(out))[:3000]

async def move_students(bot, ids, cur):
    """O’quvchilarni kuratorga biriktiradi. Ularning tekshirilmagan ishlari ham shu kuratorga o’tadi va unga yuboriladi."""
    moved, pend = 0, []
    for sid in ids:
        s = db.one("SELECT id,curator FROM users WHERE id=? AND role='student'", (sid,))
        if not s or s["curator"] == cur: continue
        db.run("UPDATE users SET curator=? WHERE id=?", (cur, sid))
        db.run("UPDATE subs SET curator=? WHERE student=?", (cur, sid))
        moved += 1
        pend += [x["id"] for x in db.q("SELECT id FROM subs WHERE student=? AND status='pending' ORDER BY created", (sid,))]
    if cur and moved:
        await tell(bot, cur, f"👥 Sizga {moved} ta o’quvchi biriktirildi." + (f"\n📥 Tekshirilmagan ishlar: {len(pend)} ta." if pend else ""))
        for p in pend[:10]: await send_for_review(bot, p)
        if len(pend) > 10: await tell(bot, cur, f"… yana {len(pend) - 10} ta ish ilovada «Tekshirish» bo’limida kutmoqda.")
    return moved

@R.post("/api/assign")
async def api_assign(r):
    """Bitta yoki bir nechta o’quvchini kuratorga biriktiradi (curator=null — biriktirishni olib tashlaydi)."""
    need(r, "assign"); d = await r.json()
    cur = d.get("curator") or None
    if cur and not db.one("SELECT 1 FROM users WHERE id=? AND role IN ('admin','curator')", (cur,)): return err("Kurator topilmadi")
    ids = ints(d.get("students") if "students" in d else [d.get("student")])
    if not ids: return err("O’quvchini tanlang")
    return ok({"moved": await move_students(r.app["bot"], ids, cur)})

@R.post("/api/assign_auto")
async def api_assign_auto(r):
    """Tanlangan kuratorlar o’rtasida o’quvchilarni teng taqsimlaydi."""
    need(r, "assign"); d = await r.json()
    cs = [c for c in (db.one("SELECT id FROM users WHERE id=? AND role IN ('admin','curator')", (i,)) for i in ints(d.get("curators"))) if c]
    if len(cs) < 2: return err("Kamida 2 ta kurator tanlang")
    grp = int(d.get("grp") or 0)
    allst = db.q("SELECT id,curator,grp FROM users WHERE role='student' ORDER BY name")
    scope_ = [s for s in allst if not grp or s["grp"] == grp]
    targets = [s for s in scope_ if not s["curator"]] if d.get("only_free", True) else scope_
    if not targets: return err("Taqsimlanadigan o’quvchi yo’q")
    tid = {s["id"] for s in targets}
    load = {c["id"]: sum(1 for s in allst if s["curator"] == c["id"] and s["id"] not in tid) for c in cs}
    plan = {c["id"]: [] for c in cs}
    for s in targets:
        k = min(load, key=lambda x: load[x])  # eng kam o’quvchisi bor kurator
        plan[k].append(s["id"]); load[k] += 1
    for k, ids in plan.items(): await move_students(r.app["bot"], ids, k)
    return ok({"assigned": {sid: k for k, ids in plan.items() for sid in ids}, "counts": {k: len(v) for k, v in plan.items()}})

@R.get("/api/staff")
async def api_staff(r):
    need(r, owner=True)
    rows = db.q("SELECT id,name,role,tg_id,login FROM users WHERE role IN ('admin','curator') ORDER BY name")
    for x in rows: x["perms"] = db.perms_of(x)
    return ok({"staff": rows})

@R.post("/api/staff")
async def api_staff_add(r):
    need(r, owner=True); d = await r.json()
    role = d.get("role") if d.get("role") in ("admin", "curator") else "curator"
    try: tg = int(d["tg_id"])
    except Exception: return err("Telegram ID raqam bo’lsin")
    ex = db.one("SELECT * FROM users WHERE tg_id=?", (tg,))
    if ex and ex["role"] == "student": return err("Bu akkaunt o’quvchi sifatida ulangan")
    login, pw = str(d.get("login", "")).strip().lower(), str(d.get("password", ""))
    if not (ex and ex["pw"]):  # yangi xodimga login va parol shart
        try:
            if not login or not db.pw_ok(pw): return err("Login va parolni yozing. " + db.PW_MSG)
            db.check_login(login)
        except ValueError as e: return err(str(e))
    if ex:
        db.run("UPDATE users SET role=?,name=? WHERE id=?", (role, db.clean_name(d.get("name")) or ex["name"], ex["id"]))
    else:
        uid = db.run("INSERT INTO users(tg_id,role,name) VALUES(?,?,?)", (tg, role, db.clean_name(d.get("name"), "Xodim")))
        db.set_perms(uid, db.DEFAULTS[role])
    try: db.set_cred(db.one("SELECT * FROM users WHERE tg_id=?", (tg,)), login, pw)
    except ValueError as e: return err(str(e))
    if pw or not ex: db.add_sess(tg, db.one("SELECT id FROM users WHERE tg_id=?", (tg,))["id"])
    return ok()

@R.post("/api/perms")
async def api_perms(r):
    need(r, owner=True); d = await r.json()
    t = db.one("SELECT * FROM users WHERE id=? AND role IN ('admin','curator')", (d.get("user"),))
    if not t: return err("Xodim topilmadi")
    db.set_perms(t["id"], [p for p in d.get("perms", []) if p in db.PERMS]); return ok()

async def announce(bot):
    """Xabar faqat boshlanish vaqti kelganda, bir marta yuboriladi."""
    for t in db.q("SELECT * FROM tasks WHERE announced=0"):
        if not db.is_open(t):
            continue
        db.run("UPDATE tasks SET announced=1 WHERE id=?", (t["id"],))
        what = "Vazifa" if t["kind"] == "hw" else "Oy oxiri testi" if t["general"] else "Haftalik test"
        head = f"🔔 {what} boshlandi: " if t["starts"] else f"📌 Yangi {what.lower()}: "
        kb = None
        if t["kind"] == "test" and WEBAPP_URL:
            kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="✍️ Testni ishlash", web_app=WebAppInfo(url=f"{WEBAPP_URL}?test={t['id']}&g={int(t['general'] or 0)}"))]])
        for st in db.q("SELECT id FROM users WHERE role='student' AND grp=?", (t["grp"],)):
            await tell(bot, st["id"], head + t["title"], kb)

async def ticker(app):
    import timer
    async def loop():
        while True:
            try: await announce(app["bot"])
            except Exception: logging.exception("announce")
            try: await timer.sweep(app["bot"])
            except Exception: logging.exception("timer sweep")
            await asyncio.sleep(20)
    task = asyncio.create_task(loop())
    yield
    task.cancel()

# ---------- Muddati o’tgan testlar ----------
def now_tk():
    return time.strftime("%Y-%m-%dT%H:%M", time.gmtime(time.time() + 5 * 3600))

def old_test(tid):
    t = db.one("SELECT * FROM tasks WHERE id=? AND kind='test' AND COALESCE(ends,'')!='' AND ends<=?", (tid, now_tk()))
    if not t: raise web.HTTPNotFound(text="Test topilmadi")
    return t

@R.get("/api/expired")
async def api_expired(r):
    staff(r, "tests_manage")
    return ok({"tests": db.q("SELECT t.id,t.title,t.ends,COALESCE(t.general,0) AS general,g.code,date(t.created,'+5 hours') AS day FROM tasks t JOIN groups g ON g.id=t.grp WHERE t.kind='test' AND COALESCE(t.ends,'')!='' AND t.ends<=? ORDER BY t.ends DESC", (now_tk(),))})

@R.get("/api/expired/{tid}")
async def api_expired_one(r):
    u = staff(r, "tests_manage")
    t = old_test(int(r.match_info["tid"]))
    w, a = scope(u)
    rows = db.q(f"""SELECT u.id,u.name,COALESCE(m.score,s.score) AS score,s.file,(an.task IS NOT NULL) AS quiz FROM users u
      LEFT JOIN marks m ON m.task=? AND m.student=u.id LEFT JOIN subs s ON s.task=? AND s.student=u.id
      LEFT JOIN answers an ON an.task=? AND an.student=u.id WHERE u.role='student' AND u.grp=? AND {w} ORDER BY u.name""", (t["id"], t["id"], t["id"], t["grp"]) + a)
    return ok({"id": t["id"], "title": t["title"], "max": t["max_score"], "pass": t["pass_score"], "rows": rows})

@R.post("/api/expired/again")
async def api_again(r):
    u, d = staff(r, "tests_manage"), await r.json()
    t = old_test(int(d.get("id") or 0))
    st, en = str(d.get("starts") or ""), str(d.get("ends") or "")
    if not en or en <= now_tk() or (st and en <= st): return err("Tugash vaqti hozirdan va boshlanishdan keyin bo’lsin")
    if d.get("reset"):  # hamma boshidan ishlaydi: eski natijalar o’chadi
        if u["role"] != "owner": return err("Natijalarni faqat ega o’chira oladi", 403)
        for tb in ("subs", "marks", "answers", "certs"): db.run(f"DELETE FROM {tb} WHERE task=?", (t["id"],))
    db.run("UPDATE tasks SET starts=?, ends=?, announced=0 WHERE id=?", (st, en, t["id"]))
    await announce(r.app["bot"])
    return ok()

# ---------- Test yaratish sayti (/studio) ----------
import re, secrets
db._db.execute("CREATE TABLE IF NOT EXISTS library(id INTEGER PRIMARY KEY, code TEXT UNIQUE, title TEXT, mx INTEGER, pass INTEGER, qs TEXT, created_by INTEGER, created TEXT DEFAULT CURRENT_TIMESTAMP)")
FAILS = {}

def client_ip(r):
    key = os.environ.get("PROXY_KEY")  # alohida sayt orqali kelganda o'quvchining haqiqiy manzili
    if key and hmac.compare_digest(r.headers.get("X-Proxy-Key", "").encode(), key.encode()):
        return r.headers.get("X-Client-IP", "")
    return r.headers.get("X-Forwarded-For", r.remote or "").split(",")[-1].strip()

def sign(u, exp):
    return hmac.new(TOKEN.encode(), f"{u['id']}.{exp}.{u['pw']}".encode(), hashlib.sha256).hexdigest()

def teacher(r):
    try:
        uid, exp, sig = r.headers.get("X-Studio", "").split(".")
        u = db.one("SELECT * FROM users WHERE id=?", (int(uid),))
        if u and u["pw"] and u["role"] != "student" and int(exp) > time.time() and hmac.compare_digest(sig, sign(u, exp)) and db.has(u, "tests_manage"):
            return u
    except ValueError:
        pass
    u = web_user(r)  # saytda allaqachon kirgan xodim qayta parol yozmaydi
    if u and u["role"] != "student" and db.has(u, "tests_manage"):
        return u
    raise web.HTTPUnauthorized(text="Qaytadan kiring")

@R.get("/studio")
async def studio(r): return themed("studio.html", own=True)

def themed(name, extra="", own=False):
    """Sayt ko'rinishi: o'sha sahifa + klassik dizayn (sayt.css). Botdagi ilova o'zgarmaydi."""
    read = lambda f: open(os.path.join(HERE, f), encoding="utf-8").read()
    head, end, tail = read(name).rpartition("</body>")
    return web.Response(text=head + ("" if own else read("sayt.css")) + extra + end + tail, content_type="text/html", headers={"Cache-Control": "no-store, max-age=0"})

STAFF_LINK = """<script>fetch("/api/me").then(r=>r.json()).then(d=>{const u=d.user;if(u&&u.role!="student"&&(u.role=="owner"||JSON.stringify(u.perms).includes("tests_manage")))document.body.insertAdjacentHTML("afterbegin",'<a class="to-studio" href="/studio">Test yaratish</a>')})</script>"""

@R.get("/sayt")
async def sayt(r): return themed("index.html", STAFF_LINK)

@R.get("/t/{code}")
async def studio_link(r):
    raise web.HTTPFound("/studio#" + re.sub(r"[^a-z0-9]", "", r.match_info["code"]))

@R.post("/api/studio/login")
async def studio_login(r):
    d = await r.json()
    key = (client_ip(r), str(d.get("login", "")).strip().lower())
    n, t0 = FAILS.get(key, (0, time.time()))
    if time.time() - t0 > 300: n, t0 = 0, time.time()
    if n >= 10: return err("Ko’p urinish. 5 daqiqadan keyin qayta kiring", 429)
    u = db.one("SELECT * FROM users WHERE login=?", (str(d.get("login", "")).strip().lower(),))
    if not u or not u["pw"] or not db.vpw(str(d.get("password", "")), u["pw"]) or u["role"] == "student" or not db.has(u, "tests_manage"):
        FAILS[key] = (n + 1, t0); return err("Login yoki parol noto’g’ri, yoki test yaratishga ruxsat yo’q", 401)
    exp = int(time.time()) + 86400 * 7
    return ok({"token": f"{u['id']}.{exp}.{sign(u, exp)}"})

@R.get("/api/studio")
async def studio_list(r):
    teacher(r)
    rows = db.q("SELECT id,code,title,mx,pass,qs,date(created,'+5 hours') AS day FROM library ORDER BY id DESC")
    for x in rows: x["qs"] = db.unclean_quiz(x["qs"])
    return ok({"tests": rows, "groups": db.q("SELECT id,code,course FROM groups ORDER BY course,code")})

AI_KEY = os.environ.get("ANTHROPIC_API_KEY", "")

async def ai_explain(q):
    """To’g’ri javob izohini sun’iy intellekt yozadi (ANTHROPIC_API_KEY bo’lsa)."""
    if not AI_KEY: return ""
    from aiohttp import ClientSession, ClientTimeout
    ctx = (q.get("passage") + "\n" if q.get("passage") else "") + (q.get("say") + "\n" if q.get("say") else "")
    prompt = ("Ingliz/koreys tili o’quvchisi uchun test savoli. O’zbek tilida, 1–2 qisqa gapda, nima uchun javob aynan shunday ekanini tushuntiring. "
              "Faqat izohning o’zini yozing.\n\n" + ctx + f"Savol: {q.get('q', '')}\nGap/matn: {q.get('text', '')}\nTo’g’ri javob: {db.right_text(q)}")
    try:
        async with ClientSession(timeout=ClientTimeout(total=25)) as s:
            async with s.post("https://api.anthropic.com/v1/messages", headers={"x-api-key": AI_KEY, "anthropic-version": "2023-06-01"},
                              json={"model": os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5-5"), "max_tokens": 300, "messages": [{"role": "user", "content": prompt}]}) as x:
                d = await x.json()
        return "".join(b.get("text", "") for b in d.get("content", []))[:600].strip()
    except Exception:
        return ""

@R.post("/api/studio/explain")
async def studio_explain(r):
    teacher(r); d = await r.json()
    if not AI_KEY: return err("Sun’iy intellekt ulanmagan: Railway Variables’ga ANTHROPIC_API_KEY qo’shing")
    try: q = db.clean_quiz([{**d["q"], "pts": 1, "exp": ""}], 1)[0]
    except ValueError as e: return err("Avval savolni to’ldiring: " + str(e).split(": ", 1)[-1])
    except (KeyError, TypeError): return err("Savolni to’ldiring")
    t = await ai_explain(q)
    return ok({"exp": t}) if t else err("Izoh yozilmadi, keyinroq urinib ko’ring")

@R.post("/api/studio/save")
async def studio_save(r):
    u, d = teacher(r), await r.json()
    try:
        title = str(d.get("title", "")).strip()
        if not title: return err("Test nomini yozing")
        if not d.get("qs"): return err("Kamida bitta savol qo’shing")
        try: mx, ps = int(d["total"]), int(d["pass"])
        except (KeyError, TypeError, ValueError): return err("Jami ball va o’tish balini yozing")
        n = len(d["qs"])
        if mx < n: return err(f"Jami ball savollar sonidan ({n}) kam bo’lmasin")
        if not 1 <= ps <= mx: return err(f"O’tish bali 1 dan {mx} gacha bo’lsin")
        for i, x in enumerate(d["qs"]): x["pts"] = mx // n + (i < mx % n)
        qs = db.clean_quiz(d["qs"], mx)
        if AI_KEY:  # izohi yozilmagan savollarga sun’iy intellekt izoh yozadi
            miss = [q for q in qs if not q.get("exp")]
            for q, ex in zip(miss, await asyncio.gather(*[ai_explain(q) for q in miss[:20]])):
                if ex: q["exp"] = ex
        qs = json.dumps(qs, ensure_ascii=False)
    except ValueError as e: return err(str(e))
    except (KeyError, TypeError): return err("Savollarni to’liq to’ldiring")
    if d.get("id"):
        db.run("UPDATE library SET title=?,mx=?,pass=?,qs=? WHERE id=?", (title, mx, ps, qs, d["id"]))
    else:
        db.run("INSERT INTO library(code,title,mx,pass,qs,created_by) VALUES(?,?,?,?,?,?)", (secrets.token_hex(4), title, mx, ps, qs, u["id"]))
    return ok()

@R.post("/api/studio/attach")
async def studio_attach(r):
    u, d = teacher(r), await r.json()
    t = db.one("SELECT * FROM library WHERE id=?", (d.get("id"),))
    groups = pick_groups(d.get("groups"))
    st_, en = str(d.get("starts") or ""), str(d.get("ends") or "")
    if not t or not groups: return err("Testni va kamida bitta guruhni tanlang")
    if en and (en <= now_tk() or (st_ and en <= st_)): return err("Tugash vaqti hozirdan va boshlanishdan keyin bo’lsin")
    for g in groups:
        db.run("INSERT INTO tasks(grp,kind,title,max_score,pass_score,created_by,quiz,starts,ends,general) VALUES(?,'test',?,?,?,?,?,?,?,?)",
               (g, t["title"], t["mx"], t["pass"], u["id"], t["qs"], st_, en, int(bool(d.get("general")))))
    await announce(r.app["bot"])
    return ok()

@R.post("/api/studio/audio")
async def studio_audio(r):
    teacher(r)
    fl = (await r.post()).get("file")
    if fl is None or not hasattr(fl, "file") or os.path.splitext(fl.filename or "")[1].lower() not in AUDIO: return err("Audio faylni tanlang")
    return ok({"name": save_upload(fl)})

@R.post("/api/studio/delete")
async def studio_delete(r):
    teacher(r); d = await r.json()
    db.run("DELETE FROM library WHERE id=?", (d.get("id"),)); return ok()

def make_app(bot):
    import pay, remind, timer  # to'lov, eslatma, test vaqti yo'llari
    app_ticker = ticker
    app = web.Application(client_max_size=25 * 1024 * 1024)
    app["bot"] = bot
    app.cleanup_ctx.append(app_ticker)
    app.add_routes(R)
    return app
