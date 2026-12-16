"""Eslatmalar: to’lamaganlar, vazifa / haftalik test / oy oxiri testini topshirmaganlarga.
Chatga xabar (tugma bilan) boradi va o’quvchining «Eslatmalar» bo’limiga tushadi."""
import time
from aiohttp import web
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo
import db
from server import R, need, staff, scope, ok, err, tell, WEBAPP_URL
import pay  # payments jadvali shu yerda yaratiladi

db._db.execute("CREATE TABLE IF NOT EXISTS reminders(id INTEGER PRIMARY KEY, student INTEGER, kind TEXT, ref TEXT, text TEXT, by TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP, seen INTEGER DEFAULT 0)")

KINDS = {"hw": "Vazifa", "test": "Haftalik test", "month": "Oy oxiri testi", "pay": "To’lov"}
TAB = {"hw": "vz", "test": "ts", "month": "us", "pay": "tl"}
MN = ["", "yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul", "avgust", "sentabr", "oktabr", "noyabr", "dekabr"]

def allowed(u, kind):
    if u["role"] == "owner": return True
    if kind == "hw": return any(db.has(u, p) for p in ("tasks_add", "mark", "review"))
    if kind in ("test", "month"): return any(db.has(u, p) for p in ("tests_manage", "mark", "grade"))
    return kind == "pay" and u["role"] != "student"

def now_ym():
    t = time.gmtime(time.time() + 5 * 3600); return t.tm_year, t.tm_mon

def months():
    """Joriy yilning boshidan shu oygacha."""
    y, m = now_ym(); return [f"{y}-{i:02d}" for i in range(1, m + 1)]

def ym_name(ym): return f"{ym[:4]} {MN[int(ym[5:])]}"

def groups_for(u):
    w, a = scope(u)
    return db.q(f"SELECT DISTINCT g.id,g.code,g.course FROM groups g JOIN users u ON u.grp=g.id AND u.role='student' WHERE {w} ORDER BY g.course,g.code", a)

def items(kind, grp):
    if kind == "pay": return [{"id": x, "title": ym_name(x)} for x in months()]
    if kind == "hw": rows = db.q("SELECT id,title,starts,ends FROM tasks WHERE grp=? AND kind='hw' ORDER BY id DESC LIMIT 40", (grp,))
    else: rows = [x for x in db.q("SELECT id,title,starts,ends FROM tasks WHERE grp=? AND kind='test' AND COALESCE(general,0)=? ORDER BY id DESC LIMIT 40", (grp, 1 if kind == "month" else 0)) if db.is_open(x)]
    return [{"id": x["id"], "title": x["title"]} for x in rows]

def finished(kind, ref, sid):
    if kind == "pay": return bool(db.one("SELECT 1 FROM payments WHERE student=? AND ym=? AND paid=1", (sid, ref)))
    if db.one("SELECT 1 FROM marks WHERE task=? AND student=? AND done=1", (ref, sid)): return True
    if db.one("SELECT 1 FROM subs WHERE task=? AND student=? AND status IN ('ok','pending')", (ref, sid)): return True
    return bool(kind != "hw" and db.one("SELECT 1 FROM answers WHERE task=? AND student=?", (ref, sid)))

def pending(u, kind, grp, ids):
    """Tanlangan ishlarning kamida bittasini bajarmagan o’quvchilar (xodim ko’ra oladiganlar ichidan)."""
    have = items(kind, grp); allow = {str(x["id"]): x["title"] for x in have}
    want = [str(i) for i in (ids if isinstance(ids, list) else list(allow)) if str(i) in allow]
    w, a = scope(u)
    out = []
    for s in db.q(f"SELECT u.id,u.name FROM users u WHERE u.role='student' AND u.grp=? AND {w} ORDER BY u.name", (grp,) + a):
        miss = [{"id": i, "title": allow[i]} for i in want if not finished(kind, i if kind == "pay" else int(i), s["id"])]
        if miss: out.append({"id": s["id"], "name": s["name"], "items": miss})
    return out

def compose(kind, miss):
    names = ", ".join(f"«{x['title']}»" for x in miss[:4]) + (f" va yana {len(miss) - 4} ta" if len(miss) > 4 else "")
    if kind == "pay":
        return f"Sizga eslatma yuborildi: siz {names} uchun to’lov qilmagan ekansiz. Iltimos, to’lovni amalga oshiring."
    what = {"hw": "vazifani bajarmagan", "test": "haftalik testni topshirmagan", "month": "oy oxiri testini topshirmagan"}[kind]
    return f"Sizga eslatma yuborildi: siz {names} {what} ekansiz. Iltimos, hoziroq bajaring."

def open_kb(kind, ref, rid):
    if not WEBAPP_URL: return None
    link = f"{WEBAPP_URL}?go={TAB[kind]}&ref={ref}&rid={rid}"
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="📲 Bajarish", web_app=WebAppInfo(url=link))]])

async def send(bot, by, kind, grp, ids, students="all"):
    """Eslatmalarni yuboradi. Qaytaradi: nechta o’quvchiga ketgani."""
    P = pending(by, kind, grp, ids)
    if students != "all":
        keep = {int(x) for x in students if str(x).isdigit()}
        P = [x for x in P if x["id"] in keep]
    for x in P:
        text, ref = compose(kind, x["items"]), str(x["items"][0]["id"])
        rid = db.run("INSERT INTO reminders(student,kind,ref,text,by) VALUES(?,?,?,?,?)", (x["id"], kind, ref, text, by["name"]))
        await tell(bot, x["id"], "🔔 " + text, open_kb(kind, ref, rid))
    return len(P)

def args(r):
    kind = r.query.get("kind", "")
    if kind not in KINDS: raise web.HTTPBadRequest(text="Tur noto’g’ri")
    try: grp = int(r.query.get("grp") or 0)
    except ValueError: grp = 0
    return kind, grp

@R.get("/api/remind/items")
async def r_items(r):
    u = staff(r); kind, grp = args(r)
    if not allowed(u, kind): return err("Bu amalga ruxsatingiz yo’q", 403)
    return ok({"items": items(kind, grp), "groups": groups_for(u), "now": "%04d-%02d" % now_ym()})

@R.get("/api/remind/pending")
async def r_pending(r):
    u = staff(r); kind, grp = args(r)
    if not allowed(u, kind): return err("Bu amalga ruxsatingiz yo’q", 403)
    raw = r.query.get("ids", "all")
    return ok({"students": pending(u, kind, grp, None if raw == "all" else [x for x in raw.split(",") if x])})

@R.post("/api/remind/send")
async def r_send(r):
    u, d = staff(r), await r.json()
    kind = d.get("kind")
    if kind not in KINDS or not allowed(u, kind): return err("Bu amalga ruxsatingiz yo’q", 403)
    try: grp = int(d.get("grp") or 0)
    except (TypeError, ValueError): return err("Guruhni tanlang")
    ids = d.get("ids")
    n = await send(r.app["bot"], u, kind, grp, None if ids == "all" else ids, "all" if d.get("students") == "all" else d.get("students") or [])
    if not n: return err("Yuboriladigan o’quvchi yo’q: hamma bajargan yoki hech kim tanlanmagan")
    return ok({"sent": n})

# ---- o’quvchi tomoni ----
@R.get("/api/reminders")
async def my_list(r):
    u = need(r, student=True)
    rows = db.q("SELECT id,kind,ref,text,seen,created FROM reminders WHERE student=? ORDER BY id DESC LIMIT 60", (u["id"],))
    return ok({"items": rows, "unread": sum(1 for x in rows if not x["seen"])})

@R.post("/api/reminders/read")
async def my_read(r):
    u, d = need(r, student=True), await r.json()
    if d.get("all"): db.run("UPDATE reminders SET seen=1 WHERE student=?", (u["id"],))
    else: db.run("UPDATE reminders SET seen=1 WHERE student=? AND id=?", (u["id"], d.get("id")))
    return ok()
