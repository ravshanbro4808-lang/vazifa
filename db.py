"""Baza (SQLite). Fayl DATA_DIR ichida saqlanadi, GitHub kodiga kirmaydi:
kodni yangilaganingizda ma’lumotlar o’chmaydi. Jadvallar faqat YARATILADI/KENGAYTIRILADI, hech qachon o’chirilmaydi."""
import os, sqlite3, threading, hashlib, secrets

def env(k, d=""):
    """Qiymat atrofidagi qo’shtirnoq va bo’sh joylarni olib tashlaydi."""
    return os.environ.get(k, d).strip().strip('"').strip("'").strip()

DATA = env("DATA_DIR", "data")
os.makedirs(f"{DATA}/uploads", exist_ok=True)

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, tg_id INTEGER UNIQUE, role TEXT NOT NULL,
  name TEXT, login TEXT UNIQUE, pw TEXT, grp INTEGER, curator INTEGER, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS used_logins(login TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS courses(id INTEGER PRIMARY KEY, lang TEXT NOT NULL, name TEXT NOT NULL, UNIQUE(lang,name));
CREATE TABLE IF NOT EXISTS groups(id INTEGER PRIMARY KEY, course TEXT NOT NULL, code TEXT NOT NULL UNIQUE, fmt TEXT DEFAULT 'offline', course_id INTEGER);
CREATE TABLE IF NOT EXISTS perms(user_id INTEGER, perm TEXT, PRIMARY KEY(user_id,perm));
CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY, grp INTEGER NOT NULL, kind TEXT DEFAULT 'hw', title TEXT NOT NULL,
  body TEXT, due TEXT, max_score INTEGER, pass_score INTEGER, created_by INTEGER, created TEXT DEFAULT CURRENT_TIMESTAMP,
  link TEXT, page TEXT, items TEXT, file TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS subs(id INTEGER PRIMARY KEY, task INTEGER NOT NULL, student INTEGER NOT NULL, curator INTEGER,
  file TEXT, status TEXT DEFAULT 'pending', comment TEXT, score INTEGER, created TEXT DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(task,student));
CREATE TABLE IF NOT EXISTS marks(task INTEGER, student INTEGER, done INTEGER, score INTEGER, PRIMARY KEY(task,student));
CREATE TABLE IF NOT EXISTS lessons(id INTEGER PRIMARY KEY, grp INTEGER NOT NULL, day TEXT, topic TEXT, created_by INTEGER);
CREATE TABLE IF NOT EXISTS attend(lesson INTEGER, student INTEGER, present INTEGER, PRIMARY KEY(lesson,student));
"""
_db = sqlite3.connect(f"{DATA}/academy.db", check_same_thread=False, isolation_level=None)
_db.row_factory = sqlite3.Row
_lock = threading.Lock()
_db.executescript(SCHEMA)
for _t, _c in [("groups", "fmt TEXT DEFAULT 'offline'"), ("groups", "course_id INTEGER"), ("tasks", "link TEXT"),
               ("tasks", "page TEXT"), ("tasks", "items TEXT"), ("tasks", "file TEXT"), ("tasks", "note TEXT")]:
    try:  # eski bazalar uchun xavfsiz yangilash (ma’lumot o’chmaydi)
        _db.execute(f"ALTER TABLE {_t} ADD COLUMN {_c}")
    except sqlite3.OperationalError:
        pass

def q(sql, a=()):
    with _lock:
        return [dict(r) for r in _db.execute(sql, a).fetchall()]

def one(sql, a=()):
    r = q(sql, a)
    return r[0] if r else None

def run(sql, a=()):
    with _lock:
        return _db.execute(sql, a).lastrowid

# ---- Ruxsatlar (o’zbekcha). Faqat EGA (ADMIN_IDS) ularni o’zgartira oladi ----
PERMS = {
    "tasks_add": ("Vazifa qo’shish", "Guruh bo’yicha uy vazifasi yaratadi (fayl, havola, bet raqami bilan)"),
    "review": ("Vazifalarni tekshirish", "Rasm yuborgan o’quvchilarni ✓ yoki ✗ bilan tekshiradi"),
    "mark": ("Topshirdi / topshirmadi belgilash", "Vazifa va testni o’quvchi topshirdi yoki topshirmadi deb belgilaydi"),
    "grade": ("Baho (ball) qo’yish", "Haftalik testga ball qo’yadi"),
    "tests_manage": ("Haftalik test qo’shish", "Test, eng yuqori ball va o’tish balini belgilaydi"),
    "attendance": ("Davomat belgilash", "Dars ochadi va kirdi / kirmadi belgilaydi"),
    "students_manage": ("Kurs, guruh va o’quvchi qo’shish", "Kurs va guruh ochadi, o’quvchiga login va parol yaratadi"),
    "assign": ("O’quvchilarni kuratorga taqsimlash", "Kim kimning ishini tekshirishini belgilaydi"),
    "analytics": ("Barcha o’quvchilar tahlilini ko’rish", "Hamma guruhlar bo’yicha foiz va natijalar"),
}
DEFAULTS = {"curator": ["review", "mark", "attendance"],
            "admin": ["tasks_add", "review", "mark", "attendance", "students_manage", "assign", "analytics"]}

def perms_of(u):
    if u["role"] == "owner":
        return list(PERMS)
    if u["role"] == "student":
        return []
    return [r["perm"] for r in q("SELECT perm FROM perms WHERE user_id=?", (u["id"],))]

def has(u, p):
    return p in perms_of(u)

def set_perms(uid, plist):
    run("DELETE FROM perms WHERE user_id=?", (uid,))
    for p in plist:
        if p in PERMS:
            run("INSERT OR IGNORE INTO perms VALUES(?,?)", (uid, p))

# ---- Parol va login ----
PW_MSG = "Parol kamida 5 belgi bo’lsin, ichida harf ham, raqam ham bo’lsin"

def pw_ok(p):
    return len(p) >= 5 and any(c.isalpha() for c in p) and any(c.isdigit() for c in p)

def hpw(p, salt=None):
    salt = salt or secrets.token_hex(8)
    return salt + "$" + hashlib.scrypt(p.encode(), salt=salt.encode(), n=2**14, r=8, p=1).hex()

def vpw(p, h):
    return secrets.compare_digest(hpw(p, h.split("$")[0]), h)

def new_login(name):
    base = "".join(c for c in name.lower() if c.isascii() and c.isalpha())[:10] or "user"
    while True:
        l = f"{base}{secrets.randbelow(900) + 100}"
        if not one("SELECT 1 FROM used_logins WHERE login=?", (l,)):
            return l

def check_login(login):
    login = login.strip().lower()
    if not (login.isascii() and login.isalnum() and 4 <= len(login) <= 20):
        raise ValueError("Login 4–20 ta lotin harfi yoki raqamdan iborat bo’lsin")
    if one("SELECT 1 FROM used_logins WHERE login=?", (login,)):
        raise ValueError("Bu login ishlatilgan, boshqasini tanlang")
    return login

def create_student(name, grp, pw, login=None):
    if not pw_ok(pw):
        raise ValueError(PW_MSG)
    login = check_login(login) if login else new_login(name)
    run("INSERT INTO used_logins VALUES(?)", (login,))
    uid = run("INSERT INTO users(role,name,login,pw,grp) VALUES('student',?,?,?,?)", (name, login, hpw(pw), grp))
    return uid, login

def get_or_make_owner(tg_id, name):
    u = one("SELECT * FROM users WHERE tg_id=?", (tg_id,))
    if not u:
        run("INSERT INTO users(tg_id,role,name) VALUES(?, 'owner', ?)", (tg_id, name or "Ega"))
        u = one("SELECT * FROM users WHERE tg_id=?", (tg_id,))
    elif u["role"] != "owner":
        run("UPDATE users SET role='owner' WHERE id=?", (u["id"],))
        u["role"] = "owner"
    return u

# ---- Foizlar ----
def effective(sid):
    """O’quvchining barcha vazifa/testlari: o’qituvchi belgisi bo’lsa u, bo’lmasa kurator ✓ asosida."""
    u = one("SELECT grp FROM users WHERE id=?", (sid,))
    if not u or not u["grp"]:
        return []
    return q("""SELECT t.id,t.title,t.kind,t.max_score,t.pass_score,
      CASE WHEN m.done IS NOT NULL THEN m.done WHEN s.status='ok' THEN 1 ELSE 0 END AS done,
      COALESCE(m.score,s.score) AS score, s.status AS st, s.comment
      FROM tasks t LEFT JOIN marks m ON m.task=t.id AND m.student=?
      LEFT JOIN subs s ON s.task=t.id AND s.student=? WHERE t.grp=? ORDER BY t.id DESC""", (sid, sid, u["grp"]))

def stats(sid, rows=None):
    rows = effective(sid) if rows is None else rows
    p = lambda a, b: round(100 * a / b) if b else 0
    hw = [r for r in rows if r["kind"] == "hw"]
    ts = [r for r in rows if r["kind"] == "test"]
    sc = [100 * r["score"] / r["max_score"] for r in ts if r["score"] is not None and r["max_score"]]
    a = one("SELECT COUNT(*) n, COALESCE(SUM(present),0) p FROM attend WHERE student=?", (sid,))
    hd, td = sum(r["done"] for r in hw), sum(r["done"] for r in ts)
    return {"hw": p(hd, len(hw)), "hw_n": [hd, len(hw)], "test": p(td, len(ts)), "test_n": [td, len(ts)],
            "score": round(sum(sc) / len(sc)) if sc else None, "att": p(a["p"], a["n"]), "att_n": [a["p"], a["n"]]}

def pct(sid):
    return stats(sid)["hw"]

def review(sid, u, ok, comment="", score=None):
    """Ruxsat shu yerda SERVERDA tekshiriladi: kurator o’z doirasidan chiqa olmaydi."""
    s = one("SELECT s.*,t.title,t.kind,t.max_score,t.pass_score FROM subs s JOIN tasks t ON t.id=s.task WHERE s.id=?", (sid,))
    if not s:
        raise ValueError("Topshiriq topilmadi")
    if not has(u, "review") or not (u["role"] == "owner" or s["curator"] == u["id"]):
        raise PermissionError("Bu ishni tekshirishga ruxsatingiz yo’q")
    comment = (comment or "").strip()
    if not ok and not comment:
        raise ValueError("✗ bosilganda izoh yozish shart")
    if score is not None:
        if not has(u, "grade"):
            raise PermissionError("Baho qo’yishga ruxsatingiz yo’q")
        if not 0 <= score <= (s["max_score"] or 100):
            raise ValueError(f"Ball 0 dan {s['max_score'] or 100} gacha bo’lishi kerak")
    if s["kind"] == "test" and ok and score is None:
        raise ValueError("Test uchun ball kiriting")
    run("UPDATE subs SET status=?,comment=?,score=? WHERE id=?", ("ok" if ok else "bad", "" if ok else comment, score, sid))
    return s
