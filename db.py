"""Baza (SQLite). Fayl DATA_DIR ichida saqlanadi, GitHub kodiga kirmaydi:
kodni yangilaganingizda ma’lumotlar o’chmaydi. Jadvallar faqat YARATILADI, hech qachon o’chirilmaydi."""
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
CREATE TABLE IF NOT EXISTS groups(id INTEGER PRIMARY KEY, course TEXT NOT NULL, code TEXT NOT NULL UNIQUE, fmt TEXT DEFAULT 'offline');
CREATE TABLE IF NOT EXISTS perms(user_id INTEGER, perm TEXT, PRIMARY KEY(user_id,perm));
CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY, grp INTEGER NOT NULL, kind TEXT DEFAULT 'hw', title TEXT NOT NULL,
  body TEXT, due TEXT, max_score INTEGER, pass_score INTEGER, created_by INTEGER, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS subs(id INTEGER PRIMARY KEY, task INTEGER NOT NULL, student INTEGER NOT NULL, curator INTEGER,
  file TEXT, status TEXT DEFAULT 'pending', comment TEXT, score INTEGER, created TEXT DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(task,student));
"""
_db = sqlite3.connect(f"{DATA}/academy.db", check_same_thread=False, isolation_level=None)
_db.row_factory = sqlite3.Row
_lock = threading.Lock()
_db.executescript(SCHEMA)
try:  # eski bazalar uchun xavfsiz yangilash (ma’lumot o’chmaydi)
    _db.execute("ALTER TABLE groups ADD COLUMN fmt TEXT DEFAULT 'offline'")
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
    "tasks_add": ("Vazifa qo’shish", "Guruh va kurs bo’yicha uy vazifasi yaratadi"),
    "review": ("Vazifalarni tekshirish", "Faqat o’ziga biriktirilgan o’quvchilarni tekshiradi"),
    "grade": ("Baho (ball) qo’yish", "Test va vazifalarga ball qo’yadi"),
    "tests_manage": ("Haftalik test yaratish", "Test, eng yuqori ball va o’tish balini belgilaydi"),
    "students_manage": ("Guruh va o’quvchi qo’shish", "Guruh ochadi, login va parol yaratadi"),
    "assign": ("O’quvchilarni kuratorga taqsimlash", "Kim kimning vazifasini tekshirishini belgilaydi"),
    "analytics": ("Tahlilni ko’rish", "Barcha guruhlar bo’yicha foiz va natijalar"),
}
DEFAULTS = {"curator": ["review"], "admin": ["tasks_add", "review", "students_manage", "assign", "analytics"]}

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

# ---- Parol ----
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

def create_student(name, grp):
    login, pw = new_login(name), str(secrets.randbelow(900000) + 100000)
    run("INSERT INTO used_logins VALUES(?)", (login,))
    uid = run("INSERT INTO users(role,name,login,pw,grp) VALUES('student',?,?,?,?)", (name, login, hpw(pw), grp))
    return uid, login, pw

def get_or_make_owner(tg_id, name):
    u = one("SELECT * FROM users WHERE tg_id=?", (tg_id,))
    if not u:
        run("INSERT INTO users(tg_id,role,name) VALUES(?, 'owner', ?)", (tg_id, name or "Ega"))
        u = one("SELECT * FROM users WHERE tg_id=?", (tg_id,))
    elif u["role"] != "owner":
        run("UPDATE users SET role='owner' WHERE id=?", (u["id"],))
        u["role"] = "owner"
    return u

# ---- Foiz va tekshirish ----
def pct(sid):
    u = one("SELECT grp FROM users WHERE id=?", (sid,))
    n = one("SELECT COUNT(*) c FROM tasks WHERE grp=? AND kind='hw'", (u["grp"],))["c"] if u and u["grp"] else 0
    ok = one("SELECT COUNT(*) c FROM subs s JOIN tasks t ON t.id=s.task WHERE s.student=? AND s.status='ok' AND t.kind='hw'", (sid,))["c"]
    return round(100 * ok / n) if n else 0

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
