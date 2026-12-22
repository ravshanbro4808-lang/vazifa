"""Haeron Academy boti: chat qismi + mini app serveri. Ishga tushirish: python -m app.bot"""
import os, uuid, asyncio, logging
from aiohttp import web
from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import Message, CallbackQuery, MenuButtonWebApp, WebAppInfo, InlineKeyboardMarkup, InlineKeyboardButton
import db
from server import TOKEN, WEBAPP_URL, OWNERS, make_app, open_kb, tell, give_cert, staff_scope, apply_qpts, can_see

rt = Router()
import remind
LABEL = {"pay": "💳 To’lamaganlarga", "hw": "📚 Vazifa bajarmaganlarga", "test": "📝 Haftalik test topshirmaganlarga", "month": "🗓 Oy oxiri testi topshirmaganlarga"}
IK = lambda rows: InlineKeyboardMarkup(inline_keyboard=rows)
BTN = lambda t, d: InlineKeyboardButton(text=t, callback_data=d)

class Login(StatesGroup):
    login = State(); password = State()

class Rv(StatesGroup):
    comment = State(); score = State()

def user_of(tg):
    if tg.id in OWNERS:
        return db.active(db.owner_of(tg.id, tg.first_name))
    return db.active(db.by_tg(tg.id))

ROLE = {"owner": "Ega", "admin": "Admin", "curator": "O’qituvchi (kurator)", "student": "O’quvchi"}

@rt.message(CommandStart())
async def start(m: Message, state: FSMContext):
    await state.clear()
    u = user_of(m.from_user)
    if not u:
        return await m.answer("👋 Haeron Academy botiga xush kelibsiz!\n\nAdmin bergan login va parol bilan kirish uchun /login ni bosing.", reply_markup=open_kb())
    kb = open_kb()
    if u["role"] != "student" and any(remind.allowed(u, k) for k in remind.KINDS):
        kb = InlineKeyboardMarkup(inline_keyboard=kb.inline_keyboard + [[BTN("🔔 Eslatma yuborish", "rm:menu")]])
    await m.answer(f"👋 Salom, {u['name']}! Rolingiz: {ROLE[u['role']]}.\nPastdagi tugma yoki chap burchakdagi «Ilovani ochish» orqali kiring.", reply_markup=kb)

@rt.message(Command("login"))
async def login(m: Message, state: FSMContext):
    await state.set_state(Login.login)
    await m.answer("Loginingizni yozing:")

@rt.message(Login.login)
async def login_l(m: Message, state: FSMContext):
    await state.update_data(l=(m.text or "").strip().lower())
    await state.set_state(Login.password)
    await m.answer("Endi parolni yozing (xabar keyin o’chiriladi):")

@rt.message(Login.password)
async def login_p(m: Message, state: FSMContext):
    d = await state.get_data(); await state.clear()
    try: await m.delete()
    except Exception: pass
    try: u = db.sign_in(m.from_user.id, d.get("l") or "", m.text or "")
    except ValueError as e: return await m.answer(f"❌ {e}. Qayta urinish: /login")
    await m.answer(f"✅ Xush kelibsiz, {u['name']}!", reply_markup=open_kb())

@rt.message(Command("baho"))
async def baho(m: Message):
    u = user_of(m.from_user)
    if not u or u["role"] != "student":
        return await m.answer("Bu buyruq o’quvchilar uchun.")
    s = db.stats(u["id"])
    mo = "—" if s["month"] is None else f"{s['month']}%"
    await m.answer(f"📊 Natijalaringiz:\n📚 Vazifa: {s['hw']}%\n📝 Haftalik test: {s['test']}%\n🗓 Oy oxiri testi: {mo}\n✅ Davomat: {s['att']}%", reply_markup=open_kb())

@rt.message(Command("navbat"))
async def navbat(m: Message):
    from server import send_for_review
    u = user_of(m.from_user)
    if not u or not db.has(u, "review"):
        return await m.answer("Bu buyruqqa ruxsatingiz yo’q.")
    w, a = ("1=1", ()) if u["role"] == "owner" else ("curator=?", (u["id"],))
    rows = db.q(f"SELECT id FROM subs WHERE status='pending' AND {w} ORDER BY created LIMIT 10", a)
    if not rows:
        return await m.answer("🎉 Tekshirilmagan ish yo’q.")
    for r in rows:
        await send_for_review(m.bot, r["id"])


# ---- Eslatma yuborish (chatda): tur → guruh → vazifa/oy → yuborish ----
def _kinds(u):
    return [k for k in remind.KINDS if u and u["role"] != "student" and remind.allowed(u, k)]

async def _menu(u, edit=None, m=None):
    ks = _kinds(u)
    if not ks:
        return await (edit.answer("Bu buyruqqa ruxsatingiz yo’q", show_alert=True) if edit else m.answer("Bu buyruqqa ruxsatingiz yo’q."))
    kb = IK([[BTN(LABEL[k], f"rm:k:{k}")] for k in ks])
    txt = "🔔 Kimlarga eslatma yuboramiz?"
    if edit: await edit.message.edit_text(txt, reply_markup=kb); await edit.answer()
    else: await m.answer(txt, reply_markup=kb)

@rt.message(Command("eslatma"))
async def eslatma(m: Message):
    await _menu(user_of(m.from_user), m=m)

@rt.callback_query(F.data.startswith("rm:"))
async def rm(c: CallbackQuery):
    u = user_of(c.from_user); p = c.data.split(":")
    if p[1] == "menu": return await _menu(u, edit=c)
    kind = p[2] if len(p) > 2 else ""
    if kind not in remind.KINDS or not u or u["role"] == "student" or not remind.allowed(u, kind):
        return await c.answer("Ruxsat yo’q", show_alert=True)
    if p[1] == "k":
        gs = remind.groups_for(u)
        if not gs: return await c.answer("Sizda o’quvchi yo’q", show_alert=True)
        rows = [[BTN(f"{g['course']} · {g['code']}", f"rm:g:{kind}:{g['id']}")] for g in gs[:40]] + [[BTN("← Orqaga", "rm:menu")]]
        await c.message.edit_text(f"{LABEL[kind]}: guruhni tanlang", reply_markup=IK(rows)); return await c.answer()
    grp = int(p[3])
    if p[1] == "g":
        its = remind.items(kind, grp)
        if not its: return await c.answer("Bu guruhda tanlash uchun hech narsa yo’q", show_alert=True)
        rows = [[BTN("✅ Hammasi", f"rm:s:{kind}:{grp}:all")]] + [[BTN(x["title"][:40], f"rm:s:{kind}:{grp}:{x['id']}")] for x in its[:12]] + [[BTN("← Orqaga", f"rm:k:{kind}")]]
        await c.message.edit_text(f"{LABEL[kind]}: qaysi biri bo’yicha?", reply_markup=IK(rows)); return await c.answer()
    if p[1] == "s":
        ids = None if p[4] == "all" else [p[4]]
        P = remind.pending(u, kind, grp, ids)
        if not P: return await c.answer("Hamma bajargan 🎉", show_alert=True)
        rows = [[BTN(f"📨 {len(P)} ta o’quvchiga yuborish", f"rm:y:{kind}:{grp}:{p[4]}")], [BTN("← Orqaga", f"rm:g:{kind}:{grp}")]]
        names = "\n".join("• " + x["name"] for x in P[:25]) + (f"\n… va yana {len(P) - 25} ta" if len(P) > 25 else "")
        await c.message.edit_text(f"{LABEL[kind]}:\n{names}", reply_markup=IK(rows)); return await c.answer()
    if p[1] == "y":
        n = await remind.send(c.bot, u, kind, grp, None if p[4] == "all" else [p[4]])
        await c.message.edit_text(f"✅ Eslatma {n} ta o’quvchiga yuborildi." if n else "Hamma bajargan 🎉"); return await c.answer()

# ---- Chatda tekshirish: ✅ izohsiz, ❌ izoh bilan ----
async def finish(bot, u, sid, ok, comment="", score=None, photo=""):
    s = db.review(sid, u, ok, comment, score, photo)
    txt = f"✅ Qabul qilindi: {s['title']}" + (f"\n🏅 Ball: {score}" if score is not None else "") if ok else f"❌ Xato: {s['title']}\n💬 {comment.strip() or 'Rasmga qarang'}"
    await tell(bot, s["student"], txt[:1000], photo=f"{db.DATA}/uploads/{photo}" if photo else None)
    if ok and s["kind"] == "test": await give_cert(bot, s["task"], s["student"])

@rt.callback_query(F.data.startswith("rv:"))
async def rv(c: CallbackQuery, state: FSMContext):
    _, act, sid = c.data.split(":"); sid = int(sid)
    if act == "skip":
        u = user_of(c.from_user); d = await state.get_data()
        try: await finish(c.bot, u, sid, True)
        except (ValueError, PermissionError) as e: return await c.answer(str(e), show_alert=True)
        await state.clear(); await c.message.edit_reply_markup(reply_markup=None); await c.message.answer("✅ Bahosiz qabul qilindi.")
        return await c.answer()
    u = user_of(c.from_user)
    s = db.one("SELECT s.*,t.kind,t.max_score FROM subs s JOIN tasks t ON t.id=s.task WHERE s.id=?", (sid,))
    if not u or not s or not db.has(u, "review") or not (u["role"] == "owner" or s["curator"] == u["id"]):
        return await c.answer("Ruxsat yo’q", show_alert=True)
    if s["status"] != "pending":
        return await c.answer("Bu ish allaqachon tekshirilgan", show_alert=True)
    await state.update_data(sid=sid)
    if act == "no":
        await state.set_state(Rv.comment)
        await c.message.answer("✍️ Xato nimada? Izoh yozing, rasm yuboring yoki rasm tagiga izoh yozib yuboring:")
    elif s["kind"] == "test":
        await state.set_state(Rv.score)
        await c.message.answer(f"🏅 Ballni yozing (0–{s['max_score']}):")
    elif act == "ok" and db.has(u, "grade"):  # vazifa: baho ixtiyoriy
        await state.set_state(Rv.score)
        await c.message.answer(f"🏅 Baho yozing (0–{s['max_score'] or 100}) yoki bahosiz qabul qiling:",
                               reply_markup=IK([[BTN("✅ Bahosiz qabul qilish", f"rv:skip:{sid}")]]))
    else:
        await finish(c.bot, u, sid, True)
        await c.message.edit_reply_markup(reply_markup=None)
        await c.message.answer("✅ Belgilandi.")
    await c.answer()

@rt.message(Rv.comment)
async def rv_comment(m: Message, state: FSMContext):
    d = await state.get_data(); u = user_of(m.from_user)
    photo = ""
    if m.photo:
        photo = uuid.uuid4().hex + ".jpg"
        await m.bot.download(m.photo[-1], destination=f"{db.DATA}/uploads/{photo}")
    try: await finish(m.bot, u, d["sid"], False, m.text or m.caption or "", photo=photo)
    except (ValueError, PermissionError) as e: return await m.answer(f"⚠️ {e}")
    await state.clear(); await m.answer("❌ Xato o’quvchiga yuborildi.")

@rt.message(Rv.score)
async def rv_score(m: Message, state: FSMContext):
    d = await state.get_data(); u = user_of(m.from_user)
    try: await finish(m.bot, u, d["sid"], True, "", int((m.text or "").strip()))
    except (ValueError, PermissionError) as e: return await m.answer(f"⚠️ {e}")
    await state.clear(); await m.answer("✅ Ball saqlandi.")

# ---- Yozma ishlar: qo’lda tekshiriladigan savollar (chatda) ----
class Yz(StatesGroup):
    pts = State()

def _manual_rows(u):
    w, a = staff_scope(u, 0)
    return db.q(f"""SELECT an.task,an.student,t.title,u.name,gr.code FROM answers an
        JOIN tasks t ON t.id=an.task JOIN users u ON u.id=an.student AND u.grp=t.grp LEFT JOIN groups gr ON gr.id=u.grp
        WHERE an.pending=1 AND {w} ORDER BY an.created LIMIT 30""", a)

def _show(a):
    if a is None or a == "" or a == []: return "— javob yo’q —"
    return " ".join(map(str, a)) if isinstance(a, list) else str(a)

@rt.message(Command("yozma"))
async def yozma(m: Message, state: FSMContext):
    await state.clear()
    u = user_of(m.from_user)
    if not u or u["role"] == "student" or not db.has(u, "grade"):
        return await m.answer("Bu buyruqqa ruxsatingiz yo’q.")
    rows = _manual_rows(u)
    if not rows:
        return await m.answer("🎉 Tekshiriladigan yozma ish yo’q.")
    await m.answer("✍️ Yozma ishlar: tekshirish uchun tanlang", reply_markup=IK([[BTN(f"{r['name']} · {r['title']}"[:60], f"yz:{r['task']}:{r['student']}")] for r in rows]))

async def _ask(m, state):
    d = await state.get_data(); i = d["todo"][d["pos"]]
    q, a, mx = d["qs"][i], d["ans"][i], d["mx"][i]
    right = d["right"][i]
    await m.answer(f"✍️ {d['pos'] + 1}/{len(d['todo'])} · {q or 'Savol'}\n\n👤 O’quvchi javobi:\n{a}" + (f"\n\n✅ To’g’ri javob: {right}" if right else "") + f"\n\n🏅 Ball yozing (0–{mx}):")

@rt.callback_query(F.data.startswith("yz:"))
async def yz_open(c: CallbackQuery, state: FSMContext):
    import json
    u = user_of(c.from_user)
    _, tid, sid = c.data.split(":"); tid, sid = int(tid), int(sid)
    t = db.one("SELECT * FROM tasks WHERE id=? AND quiz IS NOT NULL", (tid,))
    a = t and db.one("SELECT * FROM answers WHERE task=? AND student=? AND pending=1", (tid, sid))
    if not u or u["role"] == "student" or not db.has(u, "grade") or not t or not a or not can_see(u, sid):
        return await c.answer("Ruxsat yo’q yoki allaqachon tekshirilgan", show_alert=True)
    ans = json.loads(a["data"] or "[]"); qs = json.loads(t["quiz"])
    _, rows, _ = db.grade_quiz(t["quiz"], ans)
    todo = [i for i, r in enumerate(rows) if r["manual"]]
    await state.set_state(Yz.pts)
    await state.update_data(task=tid, sid=sid, pos=0, todo=todo, pts=[0 if r["manual"] else r["pts"] for r in rows],
                            qs=[q.get("q", "") or q.get("text", "") for q in qs], mx=[r["max"] for r in rows],
                            ans=[_show(ans[i] if i < len(ans) else None) for i in range(len(qs))],
                            right=[db.right_text(q) if q.get("key") or q["fmt"] == "order" else "" for q in qs])
    await c.message.answer(f"📝 «{t['title']}»: {len(todo)} ta savolni siz baholaysiz.")
    await _ask(c.message, state); await c.answer()

@rt.message(Yz.pts)
async def yz_pts(m: Message, state: FSMContext):
    d = await state.get_data(); u = user_of(m.from_user)
    try: v = float((m.text or "").replace(",", ".").strip())
    except ValueError: return await m.answer("Ballni raqam bilan yozing.")
    i = d["todo"][d["pos"]]
    if not 0 <= v <= d["mx"][i]: return await m.answer(f"Ball 0 dan {d['mx'][i]} gacha bo’lsin.")
    d["pts"][i] = v; d["pos"] += 1
    await state.update_data(pts=d["pts"], pos=d["pos"])
    if d["pos"] < len(d["todo"]): return await _ask(m, state)
    t = db.one("SELECT * FROM tasks WHERE id=?", (d["task"],))
    try: total = await apply_qpts(m.bot, t, d["sid"], d["pts"])
    except ValueError as e:
        await state.clear(); return await m.answer(f"⚠️ {e}. Qaytadan: /yozma")
    await state.clear(); await m.answer(f"✅ Saqlandi: {total}/{t['max_score']} ball. Keyingisi: /yozma")

async def main():
    logging.basicConfig(level=logging.INFO)
    bot = Bot(TOKEN)
    dp = Dispatcher(storage=MemoryStorage()); dp.include_router(rt)
    if WEBAPP_URL:  # chap burchakdagi «Ilovani ochish» tugmasi
        await bot.set_chat_menu_button(menu_button=MenuButtonWebApp(text="Ilovani ochish", web_app=WebAppInfo(url=WEBAPP_URL)))
    runner = web.AppRunner(make_app(bot)); await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", int(os.environ.get("PORT", 8080))).start()
    await bot.delete_webhook(drop_pending_updates=False)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
