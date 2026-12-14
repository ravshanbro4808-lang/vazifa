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
YM = re.compile(r"20\d\d-(0[1-9]|1[0-2])")
MARK = "INSERT INTO payments VALUES(?,?,?) ON CONFLICT(student,ym) DO UPDATE SET paid=excluded.paid"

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
    u, d = staff(r, "payments"), await r.json()
    sid, ym = int(d.get("student") or 0), str(d.get("ym", ""))
    if not can_see(u, sid) or not YM.fullmatch(ym): return err("Ruxsat yo’q", 403)
    db.run(MARK, (sid, ym, 1 if d.get("paid") else 0)); return ok()

@R.post("/api/pay/request")
async def request_(r):
    u, f = need(r, student=True), await r.post()
    ym, payer, name, fl = str(f.get("ym", "")), str(f.get("payer", "")).strip()[:80], str(f.get("sname", "")).strip()[:80], f.get("file")
    if not YM.fullmatch(ym) or not payer or not name or not hasattr(fl, "file"):
        return err("Oy, to’lovchi, o’quvchi ismi va skrinshotni kiriting")
    raw = fl.file.read()
    if len(raw) > 8_000_000 or not raw.startswith((b"\xff\xd8", b"\x89PNG")): return err("8 MB gacha JPG yoki PNG rasm yuboring")
    if db.one("SELECT 1 FROM payreq WHERE student=? AND ym=? AND status='pending'", (u["id"], ym)): return err("Bu oy uchun so’rov tekshirilmoqda")
    fn = uuid.uuid4().hex + ".jpg"
    with open(f"{db.DATA}/uploads/{fn}", "wb") as fh: fh.write(raw)
    db.run("INSERT INTO payreq(student,ym,payer,sname,file) VALUES(?,?,?,?,?)", (u["id"], ym, payer, name, fn))
    tgs = set(OWNERS) | {x["tg_id"] for x in db.q("SELECT u.tg_id FROM users u JOIN perms p ON p.user_id=u.id AND p.perm='payments' WHERE u.role='admin'")}
    for tg in tgs:
        await notify(r.app["bot"], tg, f"💳 To’lov so’rovi ({ym})\nO’quvchi: {name}\nTo’lovchi: {payer}\nIlovada «To’lovlar» bo’limida tekshiring.")
    return ok()

@R.post("/api/pay/decide")
async def decide(r):
    u, d = staff(r, "payments"), await r.json()
    q = db.one("SELECT * FROM payreq WHERE id=? AND status='pending'", (d.get("id"),))
    if not q or not can_see(u, q["student"]): return err("So’rov topilmadi")
    yes = bool(d.get("ok"))
    db.run("UPDATE payreq SET status=? WHERE id=?", ("ok" if yes else "no", q["id"]))
    if yes: db.run(MARK, (q["student"], q["ym"], 1))
    st = db.one("SELECT tg_id FROM users WHERE id=?", (q["student"],))
    await notify(r.app["bot"], st and st["tg_id"], f"✅ {q['ym']} oyi to’lovi tasdiqlandi." if yes else f"❌ {q['ym']} oyi to’lovi tasdiqlanmadi. Chekni tekshirib, qayta yuboring.")
    return ok()

@R.get("/api/pay/file/{id}")
async def pfile(r):
    u = need(r)
    q = db.one("SELECT * FROM payreq WHERE id=?", (int(r.match_info["id"]),))
    if not q or not (u["id"] == q["student"] or (u["role"] != "student" and can_see(u, q["student"]))): raise web.HTTPForbidden()
    return web.FileResponse(f"{db.DATA}/uploads/{q['file']}")
