"""To'lovlar: kartalar, oylik belgilar, o'quvchi yuborgan cheklar."""
import os, re, uuid
from aiohttp import web
import db
from server import R, need, staff, scope, can_see, notify, ok, err, OWNERS

db._db.executescript("""
CREATE TABLE IF NOT EXISTS cards(id INTEGER PRIMARY KEY, number TEXT, holder TEXT);
CREATE TABLE IF NOT EXISTS payments(student INTEGER, ym TEXT, paid INTEGER, PRIMARY KEY(student,ym));
CREATE TABLE IF NOT EXISTS payreq(id INTEGER PRIMARY KEY, student INTEGER, ym TEXT, payer TEXT, sname TEXT, file TEXT, status TEXT DEFAULT 'pending', created TEXT DEFAULT CURRENT_TIMESTAMP);
""")
for c in ("payreq ADD COLUMN card TEXT", "payreq ADD COLUMN by TEXT", "payments ADD COLUMN by TEXT"):
    try: db._db.execute("ALTER TABLE " + c)
    except Exception: pass
YM = re.compile(r"20\d\d-(0[1-9]|1[0-2])")
MARK = "INSERT INTO payments(student,ym,paid,by) VALUES(?,?,?,?) ON CONFLICT(student,ym) DO UPDATE SET paid=excluded.paid, by=excluded.by"

def cards(): return db.q("SELECT * FROM cards ORDER BY id")

@R.get("/api/pay")
async def view(r):
    u = need(r)
    if u["role"] == "student":
        return ok({"cards": cards(), "reqs": db.q("SELECT * FROM payreq WHERE student=? ORDER BY id DESC", (u["id"],)),
                   "paid": [x["ym"] for x in db.q("SELECT ym FROM payments WHERE student=? AND paid=1", (u["id"],))]})
    w, a = scope(u)
    grp, ym = r.query.get("grp") or 0, r.query.get("ym", "")
    return ok({"cards": cards(),
        "students": db.q(f"SELECT u.id,u.name,p.paid FROM users u LEFT JOIN payments p ON p.student=u.id AND p.ym=? WHERE u.role='student' AND u.grp=? AND {w} ORDER BY u.name", (ym, grp) + a),
        "reqs": db.q(f"SELECT q.* FROM payreq q JOIN users u ON u.id=q.student WHERE q.status='pending' AND {w} ORDER BY q.id", a)})

@R.get("/api/pay/done")
async def done(r):
    u = staff(r)
    w, a = scope(u)
    # tasdiqlangan cheklar va qo'lda «to'ladi» belgilanganlar
    rows = db.q(f"""SELECT q.id,q.ym,q.payer,u.name AS sname,q.card,q.by,q.created,q.student FROM payreq q
        JOIN users u ON u.id=q.student JOIN payments p ON p.student=q.student AND p.ym=q.ym AND p.paid=1
        WHERE q.status='ok' AND {w}
        UNION ALL SELECT 0,p.ym,'',u.name,'',p.by,'',p.student FROM payments p JOIN users u ON u.id=p.student
        WHERE p.paid=1 AND {w} AND NOT EXISTS(SELECT 1 FROM payreq q WHERE q.student=p.student AND q.ym=p.ym AND q.status='ok')
        ORDER BY 7 DESC, 2 DESC""", a + a)
    pend = db.q("SELECT * FROM payreq WHERE status='pending' ORDER BY id") if u["role"] == "owner" else []
    return ok({"rows": rows, "pending": pend})

@R.post("/api/pay/card")
async def card(r):
    need(r, owner=True); d = await r.json()
    if d.get("del"):
        db.run("DELETE FROM cards WHERE id=?", (d["del"],)); return ok()
    n, h = re.sub(r"\D", "", str(d.get("number", ""))), str(d.get("holder", "")).strip()
    if len(n) != 16 or not h: return err("16 xonali karta raqami va egasining ismini yozing")
    db.run("INSERT INTO cards(number,holder) VALUES(?,?)", (n, h)); return ok()

@R.post("/api/pay/mark")
async def mark(r):
    u, d = need(r, owner=True), await r.json()
    sid, ym = int(d.get("student") or 0), str(d.get("ym", ""))
    if not can_see(u, sid) or not YM.fullmatch(ym): return err("Ruxsat yo’q", 403)
    db.run(MARK, (sid, ym, 1 if d.get("paid") else 0, u["name"])); return ok()

@R.post("/api/pay/request")
async def request_(r):
    u, f = need(r, student=True), await r.post()
    ym, payer, name, fl = str(f.get("ym", "")), str(f.get("payer", "")).strip()[:80], str(f.get("sname", "")).strip()[:80], f.get("file")
    if not YM.fullmatch(ym) or not payer or not name or not hasattr(fl, "file"):
        return err("Oy, to’lovchi, o’quvchi ismi va skrinshotni kiriting")
    c = db.one("SELECT * FROM cards WHERE id=?", (str(f.get("card", "")),))
    if not c: return err("Pul tushirilgan kartani tanlang")
    raw = fl.file.read()
    if len(raw) > 8_000_000 or not raw.startswith((b"\xff\xd8", b"\x89PNG")): return err("8 MB gacha JPG yoki PNG rasm yuboring")
    if db.one("SELECT 1 FROM payreq WHERE student=? AND ym=? AND status='pending'", (u["id"], ym)): return err("Bu oy uchun so’rov tekshirilmoqda")
    fn = uuid.uuid4().hex + ".jpg"
    with open(f"{db.DATA}/uploads/{fn}", "wb") as fh: fh.write(raw)
    db.run("INSERT INTO payreq(student,ym,payer,sname,file,card) VALUES(?,?,?,?,?,?)", (u["id"], ym, payer, name, fn, f"•••• {c['number'][-4:]} · {c['holder']}"))
    for tg in OWNERS:
        await notify(r.app["bot"], tg, f"💳 To’lov so’rovi ({ym})\nKarta: •••• {c['number'][-4:]}\nO’quvchi: {u['name']}\nTo’lovchi: {payer}\nIlovada «To’langanlar» bo’limida tekshiring.")
    await notify(r.app["bot"], u["tg_id"], "📨 To’lov yuborildi. Tasdiqlanishi kutilmoqda.")
    return ok()

@R.post("/api/pay/decide")
async def decide(r):
    u, d = need(r, owner=True), await r.json()
    q = db.one("SELECT * FROM payreq WHERE id=? AND status='pending'", (d.get("id"),))
    if not q: return err("So’rov topilmadi")
    paid = lambda s, m: db.one("SELECT 1 FROM payments WHERE student=? AND ym=? AND paid=1", (s, m))
    sid, ym, yes = q["student"], q["ym"], bool(d.get("ok"))
    if yes:
        if int(d.get("student") or 0) != sid or str(d.get("ym", "")) != ym:
            return err("Chek tanlangan o’quvchi va oyga mos emas")
        if not db.one("SELECT 1 FROM users WHERE id=? AND role='student'", (sid,)) or not YM.fullmatch(ym):
            return err("Avval kim uchun va qaysi oy uchunligini belgilang")
        if paid(sid, ym): return err("Bu o’quvchining shu oyi allaqachon to’langan")
    db.run("UPDATE payreq SET status=?, by=?, student=?, ym=? WHERE id=?", ("ok" if yes else "no", u["name"], sid, ym, q["id"]))
    if yes or not paid(sid, ym): db.run(MARK, (sid, ym, 1 if yes else 0, u["name"]))
    text = f"✅ {ym} oyi to’lovi tasdiqlandi." if yes else f"❌ {ym} oyi to’lovi rad etildi. Chekni tekshirib, qayta yuboring."
    for i in {q["student"], sid}:
        st = db.one("SELECT tg_id FROM users WHERE id=?", (i,))
        await notify(r.app["bot"], st and st["tg_id"], text)
    return ok()

@R.get("/api/pay/file/{id}")
async def pfile(r):
    u = need(r)
    q = db.one("SELECT * FROM payreq WHERE id=?", (int(r.match_info["id"]),))
    if not q or not (u["id"] == q["student"] or (u["role"] != "student" and can_see(u, q["student"]))): raise web.HTTPForbidden()
    return web.FileResponse(f"{db.DATA}/uploads/{q['file']}")
