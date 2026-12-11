"""Haeron Academy boti: chat qismi + mini app serveri. Ishga tushirish: python -m app.bot"""
import os, uuid, asyncio, logging
from aiohttp import web
from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import Message, CallbackQuery, MenuButtonWebApp, WebAppInfo
import db
from server import TOKEN, WEBAPP_URL, OWNERS, make_app, open_kb, notify, give_cert

rt = Router()

class Login(StatesGroup):
    login = State(); password = State()

class Rv(StatesGroup):
    comment = State(); score = State()

def user_of(tg):
    if tg.id in OWNERS:
        return db.active(db.get_or_make_owner(tg.id, tg.first_name))
    return db.active(db.one("SELECT * FROM users WHERE tg_id=?", (tg.id,)))

ROLE = {"owner": "Ega", "admin": "Admin", "curator": "O’qituvchi (kurator)", "student": "O’quvchi"}

@rt.message(CommandStart())
async def start(m: Message, state: FSMContext):
    await state.clear()
    u = user_of(m.from_user)
    if not u:
        return await m.answer("👋 Haeron Academy botiga xush kelibsiz!\n\nAdmin bergan login va parol bilan kirish uchun /login ni bosing.", reply_markup=open_kb())
    await m.answer(f"👋 Salom, {u['name']}! Rolingiz: {ROLE[u['role']]}.\nPastdagi tugma yoki chap burchakdagi «Ilovani ochish» orqali kiring.", reply_markup=open_kb())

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

# ---- Chatda tekshirish: ✅ izohsiz, ❌ izoh bilan ----
async def finish(bot, u, sid, ok, comment="", score=None, photo=""):
    s = db.review(sid, u, ok, comment, score, photo)
    st = db.one("SELECT tg_id FROM users WHERE id=?", (s["student"],))
    txt = f"✅ Qabul qilindi: {s['title']}" + (f"\n🏅 Ball: {score}" if score is not None else "") if ok else f"❌ Xato: {s['title']}\n💬 {comment.strip() or 'Rasmga qarang'}"
    await notify(bot, st and st["tg_id"], txt[:1000], photo=f"{db.DATA}/uploads/{photo}" if photo else None)
    if ok and s["kind"] == "test": await give_cert(bot, s["task"], s["student"])

@rt.callback_query(F.data.startswith("rv:"))
async def rv(c: CallbackQuery, state: FSMContext):
    _, act, sid = c.data.split(":"); sid = int(sid)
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
