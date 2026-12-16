"""Vaqtli testlar: har savolga alohida vaqt (kun, soat, daqiqa, soniya). Savollar birma-bir ochiladi.
Vaqt ichida javob berilmasa, savol yopiladi va javob qabul qilinmaydi."""
import json, time
from aiohttp import web
import db
from server import R, need, ok, err, finish_quiz

GRACE = 2.0  # tarmoq kechikishi uchun soniya
db._db.execute("CREATE TABLE IF NOT EXISTS qprog(task INTEGER, student INTEGER, idx INTEGER DEFAULT 0, qstart REAL, ans TEXT DEFAULT '[]', PRIMARY KEY(task,student))")

def secs(t):
    return [int(q.get("sec") or 0) for q in json.loads(t["quiz"])]

def is_timed(t):
    return bool(t.get("quiz")) and any(secs(t))

def _advance(t, row, now):
    """Vaqti o’tib ketgan savollarni javobsiz yopadi. Qaytaradi: (idx, qstart, ans)."""
    S = secs(t); n = len(S)
    idx, qs, ans = row["idx"], row["qstart"], json.loads(row["ans"] or "[]")
    while idx < n and S[idx] and now > qs + S[idx] + GRACE:
        ans.append(None); qs += S[idx]; idx += 1
    return idx, qs, ans

def _load(t, sid, create=False):
    row = db.one("SELECT * FROM qprog WHERE task=? AND student=?", (t["id"], sid))
    if not row and create:
        db.run("INSERT INTO qprog(task,student,idx,qstart,ans) VALUES(?,?,0,?,'[]')", (t["id"], sid, time.time()))
        row = db.one("SELECT * FROM qprog WHERE task=? AND student=?", (t["id"], sid))
    return row

def _save(t, sid, idx, qs, ans):
    db.run("UPDATE qprog SET idx=?, qstart=?, ans=? WHERE task=? AND student=?", (idx, qs, json.dumps(ans, ensure_ascii=False), t["id"], sid))

def _state(t, idx, qs, now):
    S = secs(t); n = len(S)
    left = max(0, int(round(qs + S[idx] - now))) if idx < n and S[idx] else None
    return {"idx": idx, "n": n, "done": idx >= n, "left": left, "sec": S[idx] if idx < n else 0}

def final_answers(t, sid):
    """Hamma savol yopilgan bo’lsa javoblar ro’yxati, aks holda None."""
    row = _load(t, sid)
    if not row: return None
    idx, qs, ans = _advance(t, row, time.time())
    if idx < len(secs(t)): return None
    return ans

@R.post("/api/quiz/step")
async def step(r):
    """idx=-1: boshlash yoki davom etish. idx>=0: shu savolga javob (answer) yuborish."""
    u, d = need(r, student=True), await r.json()
    t = db.one("SELECT * FROM tasks WHERE id=? AND grp=? AND quiz IS NOT NULL", (d.get("task"), u["grp"]))
    if not t or not is_timed(t): return err("Vaqtli test topilmadi")
    if db.one("SELECT 1 FROM answers WHERE task=? AND student=?", (t["id"], u["id"])): return err("Bu test allaqachon topshirilgan", 409)
    now = time.time()
    row = _load(t, u["id"])
    if not row:
        if not db.is_open(t): return err("Test vaqti tugagan")
        row = _load(t, u["id"], create=True); now = time.time()
    idx, qs, ans = _advance(t, row, now)
    try: want = int(d.get("idx", -1))
    except (TypeError, ValueError): want = -1
    S = secs(t)
    if want >= 0 and want == idx < len(S):
        ok_in_time = not S[idx] or now <= qs + S[idx] + GRACE
        a = db.clean_ans([d.get("answer")])[0] if ok_in_time else None
        ans.append(a); idx += 1; qs = now  # keyingi savol shu zahoti boshlanadi
    _save(t, u["id"], idx, qs, ans)
    return ok(_state(t, idx, qs, now))

async def sweep(bot):
    """O’quvchi ilovani yopib ketgan bo’lsa ham, vaqt tugagach test o’zi topshiriladi."""
    for row in db.q("SELECT p.* FROM qprog p LEFT JOIN answers a ON a.task=p.task AND a.student=p.student WHERE a.task IS NULL"):
        t = db.one("SELECT * FROM tasks WHERE id=?", (row["task"],))
        u = db.one("SELECT * FROM users WHERE id=?", (row["student"],))
        if not t or not u or not t.get("quiz"): continue
        idx, qs, ans = _advance(t, row, time.time())
        if idx >= len(secs(t)):
            ans = ans + [None] * (len(secs(t)) - len(ans))
            await finish_quiz(bot, t, u, ans)
        else:
            _save(t, u["id"], idx, qs, ans)
