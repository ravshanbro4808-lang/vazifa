"""Mini app uchun API (aiohttp). Telegram initData imzosi tekshiriladi."""
import os, hmac, hashlib, json, time, uuid
from urllib.parse import parse_qsl
from aiohttp import web
from aiogram.types import FSInputFile, InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo
import db

def env(k, d=""):
    """Qiymat atrofidagi qo’shtirnoq va bo’sh joylarni olib tashlaydi."""
    return os.environ.get(k, d).strip().strip('"').strip("'").strip()

TOKEN = env("BOT_TOKEN")
WEBAPP_URL = env("WEBAPP_URL").rstrip("/")
OWNERS = {int(x) for x in env("ADMIN_IDS").replace(" ", "").split(",") if x}
NAME = env("ACADEMY_NAME", "Hambit Academy")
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

def me(req):
    t = tg_user(req)
    if t["id"] in OWNERS:
        return db.get_or_make_owner(t["id"], t.get("first_name"))
    return db.one("SELECT * FROM users WHERE tg_id=?", (t["id"],))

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

def ok(d=None):
    return web.json_response(d if d is not None else {"ok": True})

def err(msg, code=400):
    return web.json_response({"error": msg}, status=code)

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

def review_kb(sid):
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ To’g’ri", callback_data=f"rv:ok:{sid}"),
        InlineKeyboardButton(text="❌ Xato", callback_data=f"rv:no:{sid}")]])

async def send_for_review(bot, sid):
    s = db.one("SELECT s.*,t.title,t.kind,u.name,u.curator cur FROM subs s JOIN tasks t ON t.id=s.task JOIN users u ON u.id=s.student WHERE s.id=?", (sid,))
    cap = f"📥 {s['name']}: {s['title']}" + (" (TEST)" if s["kind"] == "test" else "")
    path = f"{db.DATA}/uploads/{s['file']}"
    if s["cur"]:
        c = db.one("SELECT tg_id FROM users WHERE id=?", (s["cur"],))
        await notify(bot, c and c["tg_id"], cap, review_kb(sid), path)
    else:
        for o in OWNERS:
            await notify(bot, o, cap + "\n⚠️ Kurator biriktirilmagan", review_kb(sid), path)

# ---------- Umumiy ----------
@R.get("/health")
async def health(r): return ok()

@R.get("/")
async def index(r): return web.FileResponse(os.path.join(HERE, "index.html"))

@R.get("/api/me")
async def api_me(r):
    u = me(r)
    if not u: return ok({"user": None, "academy": NAME})
    g = db.one("SELECT * FROM groups WHERE id=?", (u["grp"],)) if u["grp"] else None
    return ok({"user": {"id": u["id"], "name": u["name"], "role": u["role"], "login": u["login"], "group": g,
                        "perms": db.perms_of(u)}, "labels": db.PERMS, "academy": NAME})

@R.post("/api/login")
async def api_login(r):
    t, d = tg_user(r), await r.json()
    u = db.one("SELECT * FROM users WHERE login=? AND role='student'", (str(d.get("login", "")).strip().lower(),))
    if not u or not u["pw"] or not db.vpw(str(d.get("password", "")), u["pw"]):
        return err("Login yoki parol noto’g’ri", 401)
    other = db.one("SELECT * FROM users WHERE tg_id=?", (t["id"],))
    if other and other["id"] != u["id"] and other["role"] != "student":
        return err("Bu Telegram akkaunt xodim sifatida band")
    db.run("UPDATE users SET tg_id=NULL WHERE tg_id=? AND id!=?", (t["id"], u["id"]))
    db.run("UPDATE users SET tg_id=? WHERE id=?", (t["id"], u["id"]))
    return ok()

# ---------- O’quvchi ----------
@R.get("/api/tasks")
async def api_tasks(r):
    u = need(r, student=True)
    rows = db.q("""SELECT t.*, s.status, s.comment, s.score FROM tasks t
        LEFT JOIN subs s ON s.task=t.id AND s.student=? WHERE t.grp=? ORDER BY t.due, t.id DESC""", (u["id"], u["grp"]))
    return ok({"tasks": rows})

@R.post("/api/submit")
async def api_submit(r):
    u = need(r, student=True)
    f = await r.post()
    t = db.one("SELECT * FROM tasks WHERE id=? AND grp=?", (int(f.get("task_id", 0)), u["grp"]))
    ph = f.get("photo")
    if not t or ph is None or not hasattr(ph, "file"):
        return err("Vazifa yoki rasm topilmadi")
    old = db.one("SELECT * FROM subs WHERE task=? AND student=?", (t["id"], u["id"]))
    if old and old["status"] != "bad":
        return err("Bu vazifa allaqachon topshirilgan", 409)
    name = uuid.uuid4().hex + ".jpg"
    with open(f"{db.DATA}/uploads/{name}", "wb") as fh:
        fh.write(ph.file.read())
    if old:
        db.run("UPDATE subs SET file=?,status='pending',comment='',score=NULL,curator=?,created=CURRENT_TIMESTAMP WHERE id=?", (name, u["curator"], old["id"]))
        sid = old["id"]
    else:
        sid = db.run("INSERT INTO subs(task,student,curator,file) VALUES(?,?,?,?)", (t["id"], u["id"], u["curator"], name))
    await send_for_review(r.app["bot"], sid)
    return ok({"id": sid})

@R.get("/api/grades")
async def api_grades(r):
    u = need(r, student=True)
    rows = db.q("""SELECT t.title,t.kind,t.max_score,t.pass_score,s.status,s.comment,s.score FROM subs s
        JOIN tasks t ON t.id=s.task WHERE s.student=? ORDER BY s.created DESC""", (u["id"],))
    return ok({"pct": db.pct(u["id"]), "items": rows})

@R.post("/api/credentials")
async def api_cred(r):
    u, d = need(r, student=True), await r.json()
    if not db.vpw(str(d.get("old", "")), u["pw"]):
        return err("Joriy parol noto’g’ri", 401)
    nl, npw = str(d.get("login", "")).strip().lower(), str(d.get("password", ""))
    if nl and nl != u["login"]:
        if not nl.isalnum() or not 4 <= len(nl) <= 20:
            return err("Login 4–20 ta harf yoki raqamdan iborat bo’lsin")
        if db.one("SELECT 1 FROM used_logins WHERE login=?", (nl,)):
            return err("Bu login ishlatilgan, boshqasini tanlang")
        db.run("INSERT INTO used_logins VALUES(?)", (nl,))
        db.run("UPDATE users SET login=? WHERE id=?", (nl, u["id"]))
    if npw:
        if len(npw) < 6: return err("Parol kamida 6 belgi bo’lsin")
        db.run("UPDATE users SET pw=? WHERE id=?", (db.hpw(npw), u["id"]))
    return ok()

@R.get("/api/file/{name}")
async def api_file(r):
    u = need(r)
    n = os.path.basename(r.match_info["name"])
    s = db.one("SELECT * FROM subs WHERE file=?", (n,))
    allowed = s and (u["id"] == s["student"] or u["role"] == "owner" or
                     (db.has(u, "review") and s["curator"] == u["id"]) or db.has(u, "analytics"))
    if not allowed: raise web.HTTPForbidden()
    return web.FileResponse(f"{db.DATA}/uploads/{n}")

# ---------- Kurator ----------
@R.get("/api/queue")
async def api_queue(r):
    u = need(r, "review")
    w, a = ("1=1", ()) if u["role"] == "owner" else ("s.curator=?", (u["id"],))
    rows = db.q(f"""SELECT s.id,s.file,s.status,s.comment,s.score,t.title,t.kind,t.max_score,u.name FROM subs s
        JOIN tasks t ON t.id=s.task JOIN users u ON u.id=s.student WHERE s.status='pending' AND {w} ORDER BY s.created""", a)
    return ok({"items": rows})

@R.post("/api/review")
async def api_review(r):
    u, d = need(r, "review"), await r.json()
    try:
        s = db.review(int(d["id"]), u, bool(d["ok"]), d.get("comment", ""), d.get("score"))
    except PermissionError as e: return err(str(e), 403)
    except (ValueError, KeyError, TypeError) as e: return err(str(e))
    st = db.one("SELECT tg_id FROM users WHERE id=?", (s["student"],))
    txt = f"✅ Qabul qilindi: {s['title']}" if d["ok"] else f"❌ Xato: {s['title']}\n💬 {d.get('comment','').strip()}"
    await notify(r.app["bot"], st and st["tg_id"], txt)
    return ok()

@R.get("/api/students")
async def api_students(r):
    u = need(r)
    if u["role"] == "student": raise web.HTTPForbidden()
    all_ = u["role"] == "owner" or db.has(u, "analytics")
    if not all_ and not db.has(u, "review"): raise web.HTTPForbidden()
    rows = db.q("""SELECT u.id,u.name,u.grp,u.curator,g.course,g.code,c.name curator_name FROM users u
        LEFT JOIN groups g ON g.id=u.grp LEFT JOIN users c ON c.id=u.curator
        WHERE u.role='student' AND (?=1 OR u.curator=?) ORDER BY g.code,u.name""", (1 if all_ else 0, u["id"]))
    for x in rows:
        x["pct"] = db.pct(x["id"])
        x["done"] = db.one("SELECT COUNT(*) c FROM subs s JOIN tasks t ON t.id=s.task WHERE s.student=? AND s.status='ok' AND t.kind='hw'", (x["id"],))["c"]
    return ok({"students": rows})

# ---------- Boshqaruv ----------
@R.get("/api/meta")
async def api_meta(r):
    u = need(r)
    if u["role"] == "student": raise web.HTTPForbidden()
    return ok({"groups": db.q("SELECT * FROM groups ORDER BY code"),
               "staff": db.q("SELECT id,name,role,tg_id FROM users WHERE role IN ('admin','curator') ORDER BY name"),
               "students": db.q("SELECT id,name,grp,curator FROM users WHERE role='student' ORDER BY name")})

@R.post("/api/group")
async def api_group(r):
    need(r, "students_manage"); d = await r.json()
    c, k = str(d.get("course", "")).strip(), str(d.get("code", "")).strip()
    if not c or not k: return err("Kurs va guruh kodini kiriting")
    if db.one("SELECT 1 FROM groups WHERE code=?", (k,)): return err("Bu guruh kodi bor")
    db.run("INSERT INTO groups(course,code,fmt) VALUES(?,?,?)", (c, k, "online" if d.get("fmt") == "online" else "offline")); return ok()

@R.post("/api/student")
async def api_student(r):
    need(r, "students_manage"); d = await r.json()
    n = str(d.get("name", "")).strip()
    if not n or not db.one("SELECT 1 FROM groups WHERE id=?", (d.get("grp"),)): return err("Ism va guruhni tanlang")
    _, l, p = db.create_student(n, int(d["grp"]))
    return ok({"login": l, "password": p})

@R.post("/api/assign")
async def api_assign(r):
    need(r, "assign"); d = await r.json()
    c = db.one("SELECT * FROM users WHERE id=? AND role IN ('admin','curator')", (d.get("curator"),)) if d.get("curator") else None
    if d.get("curator") and not c: return err("Kurator topilmadi")
    db.run("UPDATE users SET curator=? WHERE id=? AND role='student'", (d.get("curator"), d.get("student")))
    return ok()

@R.post("/api/task")
async def api_task(r):
    d = await r.json()
    kind = "test" if d.get("kind") == "test" else "hw"
    u = need(r, "tests_manage" if kind == "test" else "tasks_add")
    title = str(d.get("title", "")).strip()
    if not title or not db.one("SELECT 1 FROM groups WHERE id=?", (d.get("grp"),)): return err("Sarlavha va guruhni kiriting")
    mx, ps = None, None
    if kind == "test":
        try: mx, ps = int(d["max_score"]), int(d["pass_score"])
        except Exception: return err("Eng yuqori ball va o’tish balini kiriting")
        if mx < 1 or not 0 <= ps <= mx: return err("O’tish bali 0 dan eng yuqori ballgacha bo’lsin")
    db.run("INSERT INTO tasks(grp,kind,title,body,due,max_score,pass_score,created_by) VALUES(?,?,?,?,?,?,?,?)",
           (d["grp"], kind, title, d.get("body", ""), d.get("due", ""), mx, ps, u["id"]))
    for st in db.q("SELECT tg_id FROM users WHERE role='student' AND grp=? AND tg_id IS NOT NULL", (d["grp"],)):
        await notify(r.app["bot"], st["tg_id"], ("📝 Yangi haftalik test: " if kind == "test" else "📚 Yangi vazifa: ") + title)
    return ok()

@R.get("/api/staff")
async def api_staff(r):
    need(r, owner=True)
    rows = db.q("SELECT id,name,role,tg_id FROM users WHERE role IN ('admin','curator') ORDER BY name")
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
    if ex:
        db.run("UPDATE users SET role=?,name=? WHERE id=?", (role, d.get("name") or ex["name"], ex["id"])); uid = ex["id"]
    else:
        uid = db.run("INSERT INTO users(tg_id,role,name) VALUES(?,?,?)", (tg, role, str(d.get("name", "")).strip() or "Xodim"))
        db.set_perms(uid, db.DEFAULTS[role])
    return ok()

@R.post("/api/perms")
async def api_perms(r):
    need(r, owner=True); d = await r.json()
    t = db.one("SELECT * FROM users WHERE id=? AND role IN ('admin','curator')", (d.get("user"),))
    if not t: return err("Xodim topilmadi")
    db.set_perms(t["id"], [p for p in d.get("perms", []) if p in db.PERMS]); return ok()

def make_app(bot):
    app = web.Application(client_max_size=15 * 1024 * 1024)
    app["bot"] = bot
    app.add_routes(R)
    return app
