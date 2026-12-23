"""Baza (SQLite). Fayl DATA_DIR ichida saqlanadi, GitHub kodiga kirmaydi:
kodni yangilaganingizda ma’lumotlar o’chmaydi. Jadvallar faqat YARATILADI/KENGAYTIRILADI, hech qachon o’chirilmaydi."""
import os, sqlite3, threading, hashlib, secrets, json, re, random, time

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
  link TEXT, page TEXT, items TEXT, file TEXT, note TEXT, quiz TEXT);
CREATE TABLE IF NOT EXISTS subs(id INTEGER PRIMARY KEY, task INTEGER NOT NULL, student INTEGER NOT NULL, curator INTEGER,
  file TEXT, status TEXT DEFAULT 'pending', comment TEXT, score INTEGER, created TEXT DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(task,student));
CREATE TABLE IF NOT EXISTS marks(task INTEGER, student INTEGER, done INTEGER, score INTEGER, PRIMARY KEY(task,student));
CREATE TABLE IF NOT EXISTS lessons(id INTEGER PRIMARY KEY, grp INTEGER NOT NULL, day TEXT, topic TEXT, created_by INTEGER, tm TEXT, link TEXT);
CREATE TABLE IF NOT EXISTS attend(lesson INTEGER, student INTEGER, present INTEGER, PRIMARY KEY(lesson,student));
CREATE TABLE IF NOT EXISTS certs(task INTEGER, student INTEGER, score INTEGER, created TEXT DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(task,student));
CREATE TABLE IF NOT EXISTS answers(task INTEGER, student INTEGER, data TEXT, auto INTEGER, pending INTEGER DEFAULT 0, created TEXT DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(task,student));
"""
_db = sqlite3.connect(f"{DATA}/academy.db", check_same_thread=False, isolation_level=None)
_db.row_factory = sqlite3.Row
_lock = threading.Lock()
_db.executescript(SCHEMA)
for _t, _c in [("groups", "fmt TEXT DEFAULT 'offline'"), ("groups", "course_id INTEGER"), ("tasks", "link TEXT"),
               ("tasks", "page TEXT"), ("tasks", "items TEXT"), ("tasks", "file TEXT"), ("tasks", "note TEXT"), ("tasks", "quiz TEXT"), ("lessons", "tm TEXT"), ("lessons", "link TEXT"), ("tasks", "starts TEXT"), ("tasks", "ends TEXT"), ("tasks", "general INTEGER DEFAULT 0"), ("subs", "checked TEXT"), ("marks", "upd TEXT")]:
    try:  # eski bazalar uchun xavfsiz yangilash (ma’lumot o’chmaydi)
        _db.execute(f"ALTER TABLE {_t} ADD COLUMN {_c}")
    except sqlite3.OperationalError:
        pass

# eski ishlarni o’quvchining hozirgi kuratoriga o’tkazish
_db.execute("UPDATE subs SET curator=(SELECT curator FROM users WHERE users.id=subs.student)")

try:
    _db.execute("ALTER TABLE tasks ADD COLUMN announced INTEGER DEFAULT 0")
    _db.execute("UPDATE tasks SET announced=1 WHERE COALESCE(starts,'')<=strftime('%Y-%m-%dT%H:%M','now','+5 hours')")
except sqlite3.OperationalError:
    pass

def is_open(t):
    """Vaqt Toshkent bo’yicha (UTC+5)."""
    now = time.strftime("%Y-%m-%dT%H:%M", time.gmtime(time.time() + 5 * 3600))
    return (not t.get("starts") or t["starts"] <= now) and (not t.get("ends") or now < t["ends"])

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
    "pw_reset": ("Parolni tiklash", "O’quvchining login-parolini yangilaydi. Faqat ishongan adminga bering"),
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

try:
    _db.execute("ALTER TABLE users ADD COLUMN logged_out INTEGER DEFAULT 0"); _db.commit()
except sqlite3.OperationalError:
    pass

try:
    _db.execute("ALTER TABLE subs ADD COLUMN cphoto TEXT DEFAULT ''"); _db.commit()
except sqlite3.OperationalError:
    pass

def active(u):
    """Paroli bor va chiqib ketmagan foydalanuvchi."""
    return u if u and u["pw"] and not u["logged_out"] else None

# ---- Seanslar: bitta login bilan bir vaqtda bir nechta Telegram akkaunt kira oladi ----
_yangi = not _db.execute("SELECT 1 FROM sqlite_master WHERE name='sess'").fetchone()
_db.execute("CREATE TABLE IF NOT EXISTS sess(tg_id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL)")
if _yangi:  # bir marta: hozir kirib turganlar chiqib ketmaydi
    _db.execute("INSERT OR IGNORE INTO sess SELECT tg_id,id FROM users WHERE tg_id IS NOT NULL AND pw IS NOT NULL AND COALESCE(logged_out,0)=0")
    _db.execute("UPDATE users SET tg_id=NULL WHERE role='student'")
    _db.execute("UPDATE users SET logged_out=0")

def add_sess(tg_id, uid):
    run("INSERT OR REPLACE INTO sess(tg_id,user_id) VALUES(?,?)", (tg_id, uid))

def by_tg(tg_id):
    """Shu Telegram akkauntdan kim kirgan."""
    return one("SELECT u.* FROM users u JOIN sess s ON s.user_id=u.id WHERE s.tg_id=?", (tg_id,))

def owner_of(tg_id, name):
    u = get_or_make_owner(tg_id, name)
    u["logged_out"] = 0 if one("SELECT 1 FROM sess WHERE tg_id=? AND user_id=?", (tg_id, u["id"])) else 1
    return u

def tgs(uid):
    """Xabar boradigan akkauntlar: kirib turganlarning hammasi (xodimda ro’yxatdagi ID ham)."""
    return [r["tg_id"] for r in q("SELECT tg_id FROM sess WHERE user_id=? UNION SELECT tg_id FROM users WHERE id=? AND role!='student' AND tg_id IS NOT NULL", (uid, uid))]

_fails = {}  # parolni taxmin qilishdan himoya

def sign_in(tg_id, login, pw):
    n, t0 = _fails.get(tg_id, (0, time.time()))
    if time.time() - t0 > 300: n, t0 = 0, time.time()
    if n >= 10:
        raise ValueError("Ko’p urinish. 5 daqiqadan keyin qayta kiring")
    u = one("SELECT * FROM users WHERE login=?", (login.strip().lower(),))
    if not u or not u["pw"] or not vpw(pw, u["pw"]):
        _fails[tg_id] = (n + 1, t0)
        raise ValueError("Login yoki parol noto’g’ri")
    _fails.pop(tg_id, None)
    add_sess(tg_id, u["id"])
    return u

def set_cred(u, login, pw):
    """Login/parolni qo’yadi yoki almashtiradi. Bo’sh qiymat o’zgarmaydi."""
    login = (login or "").strip().lower()
    new = login if login and login != u["login"] else None
    if not u["pw"] and not (pw and (new or u["login"])):
        raise ValueError("Login va parolni yozing")
    if pw and not pw_ok(pw):
        raise ValueError(PW_MSG)
    if new:
        check_login(new)
        run("INSERT INTO used_logins VALUES(?)", (new,))
        run("UPDATE users SET login=? WHERE id=?", (new, u["id"]))
    if pw:
        set_pw(u["id"], pw)

def set_pw(uid, pw):
    """Parol almashsa, eski parol bilan kirganlarning hammasi chiqariladi."""
    run("UPDATE users SET pw=? WHERE id=?", (hpw(pw), uid))
    run("DELETE FROM sess WHERE user_id=?", (uid,))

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
    name = clean_name(name, "O’quvchi")
    login = check_login(login) if login else new_login(name)
    run("INSERT INTO used_logins VALUES(?)", (login,))
    uid = run("INSERT INTO users(role,name,login,pw,grp) VALUES('student',?,?,?,?)", (name, login, hpw(pw), grp))
    return uid, login

def clean_name(s, fallback=""):
    """Ismni tozalaydi: yopishgan belgilar (Zalgo), emoji, ko’rinmas va shriftda yo’q harflar olib tashlanadi.
    Qoladi: lotin, kirill, koreys harflari, raqam, bo’sh joy, apostrof, nuqta, defis."""
    import unicodedata
    s = unicodedata.normalize("NFKC", str(s or ""))
    ok = lambda c: c in " '’‘ʻʼ.-" or (unicodedata.category(c)[0] in "LN" and (ord(c) <= 0x24F or 0x400 <= ord(c) <= 0x4FF or 0xAC00 <= ord(c) <= 0xD7A3))
    return " ".join("".join(c for c in s if ok(c)).split())[:40] or fallback

def get_or_make_owner(tg_id, name):
    u = one("SELECT * FROM users WHERE tg_id=?", (tg_id,))
    if not u:
        run("INSERT INTO users(tg_id,role,name) VALUES(?, 'owner', ?)", (tg_id, clean_name(name, "Ega")))
        u = one("SELECT * FROM users WHERE tg_id=?", (tg_id,))
    elif clean_name(u["name"]) != (u["name"] or ""):  # eski buzilgan ismni tuzatish
        u["name"] = clean_name(u["name"], "Ega"); run("UPDATE users SET name=? WHERE id=?", (u["name"], u["id"]))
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
    return q("""SELECT t.id,t.title,t.kind,COALESCE(t.general,0) AS general,t.max_score,t.pass_score,
      CASE WHEN m.done IS NOT NULL THEN m.done WHEN s.status='ok' THEN 1 ELSE 0 END AS done,
      COALESCE(m.score,s.score) AS score, s.status AS st, s.comment, s.file, (t.quiz IS NOT NULL) AS quiz,
      (SELECT pending FROM answers an WHERE an.task=t.id AND an.student=?) AS qp,
      COALESCE(s.checked,m.upd,s.created) AS ts
      FROM tasks t LEFT JOIN marks m ON m.task=t.id AND m.student=?
      LEFT JOIN subs s ON s.task=t.id AND s.student=? WHERE t.grp=? ORDER BY t.id DESC""", (sid, sid, sid, u["grp"]))

def stats(sid, rows=None):
    """Foizlar. Oy oxiri testi (umumiy test) haftalik testdan ham, davomatdan ham ALOHIDA hisoblanadi."""
    rows = effective(sid) if rows is None else rows
    p = lambda a, b: round(100 * a / b) if b else 0
    avg = lambda L: (lambda sc: round(sum(sc) / len(sc)) if sc else None)(
        [100 * r["score"] / r["max_score"] for r in L if r["score"] is not None and r["max_score"]])
    hw = [r for r in rows if r["kind"] == "hw"]
    ts = [r for r in rows if r["kind"] == "test" and not r["general"]]  # haftalik testlar
    mo = [r for r in rows if r["kind"] == "test" and r["general"]]      # oy oxiri testlari
    a = one("SELECT COUNT(*) n, COALESCE(SUM(present),0) p FROM attend WHERE student=?", (sid,))
    hd, td, md = (sum(r["done"] for r in L) for L in (hw, ts, mo))
    return {"hw": p(hd, len(hw)), "hw_n": [hd, len(hw)], "test": p(td, len(ts)), "test_n": [td, len(ts)],
            "score": avg(ts), "month": avg(mo), "month_n": [md, len(mo)], "month_rate": p(md, len(mo)),
            "att": p(a["p"], a["n"]), "att_n": [a["p"], a["n"]]}

def pct(sid):
    return stats(sid)["hw"]

def review(sid, u, ok, comment="", score=None, photo=""):
    """Ruxsat shu yerda SERVERDA tekshiriladi: kurator o’z doirasidan chiqa olmaydi."""
    s = one("SELECT s.*,t.title,t.kind,t.max_score,t.pass_score FROM subs s JOIN tasks t ON t.id=s.task WHERE s.id=?", (sid,))
    if not s:
        raise ValueError("Topshiriq topilmadi")
    if not has(u, "review") or not (u["role"] == "owner" or s["curator"] == u["id"]):
        raise PermissionError("Bu ishni tekshirishga ruxsatingiz yo’q")
    comment = (comment or "").strip()
    if not ok and not comment and not photo:
        raise ValueError("✗ bosilganda izoh yoki rasm yuboring")
    if score is not None:
        if not has(u, "grade"):
            raise PermissionError("Baho qo’yishga ruxsatingiz yo’q")
        if not 0 <= score <= (s["max_score"] or 100):
            raise ValueError(f"Ball 0 dan {s['max_score'] or 100} gacha bo’lishi kerak")
    if s["kind"] == "test" and ok and score is None:
        raise ValueError("Test uchun ball kiriting")
    run("UPDATE subs SET cphoto=? WHERE id=?", ("" if ok else photo, sid))
    run("UPDATE subs SET status=?,comment=?,score=?,checked=CURRENT_TIMESTAMP WHERE id=?", ("ok" if ok else "bad", "" if ok else comment, score, sid))
    return s


# ---- Bot ichidagi testlar (savollar JSON ko’rinishida tasks.quiz da saqlanadi) ----
GAP = re.compile(r"\[([^\[\]]+)\]")

def norm(x):
    return " ".join(str(x if x is not None else "").lower().replace("’", "'").split())

def clean_quiz(qs, mx):
    """Test yaratuvchidan kelgan savollarni tekshiradi va tozalaydi. Xato bo’lsa ValueError."""
    if not isinstance(qs, list) or not 1 <= len(qs) <= 60:
        raise ValueError("Savollar soni 1 dan 60 gacha bo’lsin")
    out, tot = [], 0
    for i, q in enumerate(qs, 1):
        if not isinstance(q, dict):
            raise ValueError("Noto’g’ri so’rov")
        e = lambda m: ValueError(f"{i}-savol: {m}")
        t = lambda k: str(q.get(k) or "").strip()
        try:
            pts = int(q.get("pts"))
        except Exception:
            raise e("ball raqam bo’lsin")
        if pts < 1:
            raise e("ball kamida 1 bo’lsin")
        f = q.get("fmt")
        o = {"fmt": f, "pts": pts, "q": t("q"), "hint": t("hint"), "exp": t("exp")[:1000]}
        try:
            sec = max(0, min(int(q.get("sec") or 0), 30 * 86400))  # savol vaqti (soniya), 0 = cheklanmagan
        except (TypeError, ValueError):
            raise e("vaqt raqam bo’lsin")
        if sec: o["sec"] = sec
        au = os.path.basename(t("audio"))
        if f in ("lmcq", "listen", "lgap", "lorder") and au and os.path.exists(f"{DATA}/uploads/{au}"):
            o["audio"] = au
        if f == "tf":
            q = {**q, "opts": ["To’g’ri", "Noto’g’ri"]}
        if f in ("tf", "odd"):
            f = o["fmt"] = "mcq"
        lines_ = lambda k: [x.strip() for x in str(q.get(k) or "").splitlines() if x.strip()]
        if f in ("read", "tfn"):
            if not t("text"):
                raise e("o’qish uchun matn yozing")
            o["passage"] = t("text")
        if f == "read":
            f = o["fmt"] = "mcq"
        if f == "lmcq":  # eshitib tanlash
            if not t("text"):
                raise e("eshittiriladigan so’z yoki gapni yozing")
            o.update(say=t("text"), q=o["q"] or "Eshitib, to’g’ri javobni tanlang")
            f = o["fmt"] = "mcq"
        def words(k):
            v = q.get(k)
            if isinstance(v, list):
                return [str(x).strip() for x in v if str(x).strip()]
            return [x.strip() for x in t(k).replace("،", ",").split(",") if x.strip()]
        def chunks(text):
            """Aralash bo’laklar: «so’z / so’z / bir necha so’z». Bo’sh bo’lsa so’zlarga bo’linadi."""
            raw = str(q.get("scr") or "")
            if not raw.strip():
                return None
            ch = [x.strip() for x in raw.split("/") if x.strip()]
            if sorted(norm(" ".join(ch)).split()) != sorted(norm(text).split()):
                raise e("aralash bo’laklar (slash bilan) to’g’ri gapdagi so’zlar bilan bir xil bo’lsin")
            return ch
        if f == "tfn":  # matn bo’yicha to’g’ri / noto’g’ri / berilmagan
            cs = [{"n": c.get("n", ""), "it": [x.strip() for x in str(c.get("it") or "").splitlines() if x.strip()]} for c in (q.get("cats") or [])[:3]]
            its = [norm(x) for c in cs for x in c["it"]]
            if len(cs) != 3 or not 2 <= len(its) <= 20 or len(set(its)) != len(its) or any("|" in x for x in its):
                raise e("2–20 ta har xil gap yozing, har biri yangi qatorda")
            o.update(fmt="cats", tfn=True, cats=cs, q=o["q"] or "Matnga qarab belgilang")
        elif f == "pick":  # gap ichidan tanlash: [to’g’ri|xato]
            ks = [k.split("|") for k in GAP.findall(t("text"))]
            if not 1 <= len(ks) <= 12 or any(len(k) < 2 or not all(x.strip() for x in k) for k in ks):
                raise e("har qavsda avval to’g’ri, keyin xato variantni yozing: [goes|go]")
            o.update(text=t("text"), q=o["q"] or "To’g’ri variantni tanlang")
        elif f == "extra":  # ortiqcha so’z
            w = t("text").split()
            ix = [j for j, x in enumerate(w) if "[" in x]
            if len(ix) != 1 or len(w) < 3:
                raise e("bitta ortiqcha so’zni [qavs] ichida belgilang")
            o.update(fmt="err", exw=True, words=[re.sub(r"[\[\]]", "", x) for x in w], ok=ix[0], key=t("key"), q=o["q"] or "Ortiqcha so’zni toping")
        elif f in ("trans", "lorder"):  # tarjima / eshitib gap tuzish
            w = t("text").split()
            if len(w) < 2 or (f == "trans" and not o["q"]):
                raise e("gapni (tarjimada asl gapni ham) yozing")
            o.update(fmt="order", text=" ".join(w), q=o["q"] or "Eshitib, gapni tuzing")
            if f == "trans":
                o["xtra"] = words("extra")[:6]
            else:
                o["say"] = t("heard") or o["text"]
                ch = chunks(o["text"])
                if ch: o["chunks"] = ch
        elif f in ("lgap", "letters"):  # eshitib to’ldirish / tushib qolgan harflar
            tx = t("text")
            if not GAP.search(tx):
                raise e("yashiriladigan joyni [qavs] ichida belgilang")
            o.update(fmt="gap", text=tx, q=o["q"] or ("Eshitib, bo’sh joylarni to’ldiring" if f == "lgap" else "Tushib qolgan harflarni yozing"))
            if f == "lgap":
                o["say"] = GAP.sub(lambda m: m.group(0)[1:-1].split("|")[0], tx)
            else:
                o["letter_gap"] = True
        elif f == "multi":
            ops = [str(x).strip() for x in q.get("opts") or []]
            ok = sorted({"ABCDEF".find(c) for c in t("key").upper() if c.isalpha()})
            if not o["q"] or len(ops) < 2 or not all(ops) or not ok or ok[0] < 0 or ok[-1] >= len(ops):
                raise e("savol, variantlar va to’g’ri harflarni (A,C) kiriting")
            o.update(opts=ops, ok=ok, text=", ".join(ops[j] for j in ok))
        elif f in ("spell", "listen"):
            w = t("text")
            if len(w) < 2 or (f == "spell" and " " in w):
                raise e("so’zni to’g’ri yozing")
            if f == "spell":
                o.update(fmt="order", letters=True, text=w, q=o["q"] or "Harflardan so’z tuzing")
            else:
                o.update(fmt="write", say=w, key=w, q=o["q"] or "Eshitganingizni yozing")
        elif f == "mcq":
            ops = [str(x).strip() for x in (q.get("opts") or [])]
            if not o["q"]:
                raise e("savolni yozing")
            if not 2 <= len(ops) <= 6 or not all(ops):
                raise e("2–6 ta variant yozing, bo’sh qoldirmang")
            ok = q.get("ok")
            if not isinstance(ok, int) or not 0 <= ok < len(ops):
                raise e("to’g’ri variantni belgilang")
            o.update(opts=ops, ok=ok)
        elif f == "match":
            pr = [[str(a).strip(), str(b).strip()] for a, b in (q.get("pairs") or []) if isinstance(a, (str, int)) and isinstance(b, (str, int))]
            if not 2 <= len(pr) <= 12 or any(not a or not b for a, b in pr):
                raise e("kamida 2 ta to’ldirilgan juftlik kerak")
            if len({norm(b) for _, b in pr}) != len(pr):
                raise e("tarjimalar bir xil bo’lmasin")
            o["pairs"] = pr
            mx_ = [str(x).strip() for x in (q.get("mextra") or []) if str(x).strip()][:8]
            if any(norm(x) in {norm(b) for _, b in pr} for x in mx_):
                raise e("ortiqcha variant to’g’ri javoblardan biri bilan bir xil bo’lmasin")
            if mx_: o["mextra"] = mx_
        elif f == "order":
            w = t("text").split()
            if len(w) < 2:
                raise e("gapda kamida 2 ta so’z bo’lsin")
            o["text"] = " ".join(w)
            ch = chunks(o["text"])
            if ch: o["chunks"] = ch
        elif f == "write":
            if not o["q"]:
                raise e("savolni yozing")
            o["key"] = t("key")
        elif f == "gap":
            tx = t("text")
            if not GAP.search(tx):
                raise e("bo’sh joyni [qavs] ichida belgilang")
            o["text"] = tx
        elif f == "gapopt":  # bo’sh joy + variantlar
            tx, ex = t("text"), words("extra")
            ks = GAP.findall(tx)
            if len(ks) != 1:
                raise e("gapda bitta bo’sh joyni [qavs] ichida belgilang")
            right = ks[0].split("|")[0].strip()
            if not 1 <= len(ex) <= 5:
                raise e("1–5 ta noto’g’ri variantni vergul bilan yozing")
            if norm(right) in [norm(x) for x in ex]:
                raise e("noto’g’ri variant to’g’ri javob bilan bir xil bo’lmasin")
            o.update(text=tx, opts=[right] + ex, q=o["q"] or "Bo’sh joyga mos so’zni tanlang")
        elif f == "bank":  # so’zlar banki
            tx, ex = t("text"), words("extra")
            if not 1 <= len(GAP.findall(tx)) <= 50:
                raise e("gapda bo’sh joy qoldiring va har biriga so’z qo’ying")
            o.update(text=tx, extra=ex[:50], q=o["q"] or "So’zlarni bo’sh joylarga qo’ying")
        elif f == "err":  # xato so’zni topish
            w = t("text").split()
            ix = [j for j, x in enumerate(w) if "[" in x or "]" in x]
            if len(ix) != 1 or not GAP.search(w[ix[0]]):
                raise e("bitta xato so’zni [qavs] ichida belgilang: She [go] to school")
            o.update(words=[GAP.sub(r"\1", x) for x in w], ok=ix[0], key=t("key"), q=o["q"] or "Gapdagi xato so’zni toping")
        elif f == "fix":  # xatoni tuzatish
            if len(t("text").split()) < 2 or not t("key"):
                raise e("xato gapni va uning to’g’ri shaklini yozing")
            o.update(fmt="write", wrong=t("text"), key=t("key"), q=o["q"] or "Gapdagi xatoni tuzating")
        elif f == "lines":  # gaplarni tartiblash
            ls = [x.strip() for x in str(q.get("text") or "").splitlines() if x.strip()]
            if not 2 <= len(ls) <= 12:
                raise e("2–12 ta gapni har birini yangi qatordan yozing")
            o.update(fmt="order", lines=ls, text=" ".join(ls), q=o["q"] or "Gaplarni to’g’ri tartibda joylang")
        elif f == "cats":  # guruhlarga ajratish
            cs, seen = [], set()
            for c in (q.get("cats") or [])[:4]:
                c = c if isinstance(c, dict) else {}
                n = str(c.get("n") or "").strip()
                it = [x.strip() for x in str(c.get("it") or "").split(",") if x.strip()]
                if not n or not it:
                    raise e("har guruhning nomini va so’zlarini (vergul bilan) yozing")
                for x in it:
                    if norm(x) in seen:
                        raise e(f"«{x}» ikki marta yozilgan")
                    seen.add(norm(x))
                cs.append({"n": n, "it": it})
            if len(cs) < 2 or len(seen) > 30:
                raise e("kamida 2 ta guruh, jami 30 tagacha so’z bo’lsin")
            o.update(cats=cs, q=o["q"] or "So’zlarni guruhlarga ajrating")
        else:
            raise e("savol turi noto’g’ri")
        tot += pts
        out.append(o)
    if tot != mx:
        raise ValueError(f"Ballar yig’indisi {tot}, eng yuqori ball {mx} bo’lishi kerak")
    return out

def unclean_quiz(raw):
    """Saqlangan testni tahrirlash formasiga qaytaradi."""
    out = []
    for q in json.loads(raw):
        f = q["fmt"]
        d = {"fmt": f, "pts": q["pts"], "q": q.get("q", ""), "hint": q.get("hint", ""), "audio": q.get("audio", ""), "exp": q.get("exp", ""), "sec": q.get("sec", 0)}
        blank = lambda: {"text": GAP.sub("___", q["text"]), "blanks": GAP.findall(q["text"])}
        if f == "mcq":
            d.update(opts=q["opts"], ok=q["ok"])
            if q.get("passage"): d.update(fmt="read", text=q["passage"])
            elif q.get("say"): d.update(fmt="lmcq", text=q["say"])
            elif q["opts"] == ["To’g’ri", "Noto’g’ri"]: d["fmt"] = "tf"
        elif f == "multi": d.update(opts=q["opts"], okm=q["ok"])
        elif f == "cats":
            sep = "\n" if q.get("tfn") else ", "
            d["cats"] = [{"n": c["n"], "it": sep.join(c["it"])} for c in q["cats"]]
            if q.get("tfn"): d.update(fmt="tfn", text=q["passage"])
        elif f == "order":
            d["text"] = q["text"]
            if q.get("chunks"): d["scr"] = " / ".join(q["chunks"])
            if q.get("letters"): d["fmt"] = "spell"
            elif q.get("lines"): d.update(fmt="lines", text="\n".join(q["lines"]))
            elif q.get("say"): d.update(fmt="lorder", heard=q["say"] if q["say"] != q["text"] else "")
            elif "xtra" in q: d.update(fmt="trans", extra=list(q["xtra"]))
        elif f == "write":
            d["key"] = q.get("key", "")
            if q.get("say"): d.update(fmt="listen", text=q["say"])
            elif q.get("wrong"): d.update(fmt="fix", text=q["wrong"])
        elif f == "gap":
            if q.get("say"): d.update(fmt="lgap", text=q["text"])
            elif q.get("letter_gap"): d.update(fmt="letters", text=q["text"])
            else: d.update(blank())
        elif f == "gapopt": d.update(blank(), extra=q["opts"][1:])
        elif f == "bank":
            d.update(blank(), bankw=", ".join([k.split("|")[0] for k in GAP.findall(q["text"])] + q.get("extra", [])))
        elif f == "err":
            w = list(q["words"])
            if q.get("exw"):
                w[q["ok"]] = "[" + w[q["ok"]] + "]"
                d.update(fmt="extra", text=" ".join(w), key=q.get("key", ""))
            else: d.update(text=" ".join(w), ew=q["ok"], key=q.get("key", ""))
        elif f == "match": d.update(pairs=q["pairs"], mextra=q.get("mextra", []))
        else: d["text"] = q.get("text", "")
        out.append(d)
    return out

def gap_parts(tx):
    parts, pos = [], 0
    for m in GAP.finditer(tx):
        parts += [tx[pos:m.start()], None]
        pos = m.end()
    return parts + [tx[pos:]]

def say_id(text):
    """Eshitish matnini serverda saqlaydi, o’quvchiga faqat kodi boradi (javob ko’rinmaydi)."""
    k = hashlib.sha1(text.encode()).hexdigest()
    os.makedirs(f"{DATA}/tts", exist_ok=True)
    p = f"{DATA}/tts/{k}.txt"
    if not os.path.exists(p):
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
    return k

def pub_quiz(raw):
    """O’quvchiga ko’rinadigan variant: to’g’ri javoblarsiz, aralashtirilgan."""
    if not raw:
        return None
    out = []
    for q in json.loads(raw):
        p = {"fmt": q["fmt"], "pts": q["pts"], "q": q.get("q", ""), "hint": q.get("hint", ""), "sec": q.get("sec", 0)}
        if q["fmt"] == "mcq":
            p["opts"] = q["opts"]
            if q.get("say"):
                p.update(say=say_id(q["say"]), audio=q.get("audio", ""))
        elif q["fmt"] == "gapopt":
            p["parts"] = gap_parts(q["text"])
            p["opts"] = random.sample(q["opts"], len(q["opts"]))
        elif q["fmt"] == "bank":
            p["parts"] = gap_parts(q["text"])
            b = [k.split("|")[0].strip() for k in GAP.findall(q["text"])] + q.get("extra", [])
            random.shuffle(b)
            p["bank"] = b
        elif q["fmt"] == "err":
            p["words"] = q["words"]
        elif q["fmt"] == "cats":
            p["names"] = [c["n"] for c in q["cats"]]
            p["items"] = random.sample([x for c in q["cats"] for x in c["it"]], sum(len(c["it"]) for c in q["cats"]))
        elif q.get("wrong"):
            p["wrong"] = q["wrong"]
        elif q.get("lines"):
            ls = list(q["lines"])
            for _ in range(5):
                random.shuffle(ls)
                if ls != q["lines"]:
                    break
            p.update(tokens=ls, lines=True)
        elif q["fmt"] == "multi":
            p["opts"] = q["opts"]
        elif q["fmt"] == "pick":
            p["parts"] = gap_parts(q["text"])
            p["choices"] = [random.sample([x.strip() for x in k.split("|")], len(k.split("|"))) for k in GAP.findall(q["text"])]
        elif q.get("say") and q["fmt"] == "write":
            p.update(fmt="listen", say=say_id(q["say"]), audio=q.get("audio", ""))
        elif q.get("letters"):
            w = list(q["text"])
            random.shuffle(w)
            p["tokens"] = w
        elif q["fmt"] == "match":
            p["left"] = [a for a, _ in q["pairs"]]
            r = [b for _, b in q["pairs"]] + list(q.get("mextra", []))
            random.shuffle(r)
            p["right"] = r
        elif q["fmt"] == "order":
            w = list(q["chunks"]) if q.get("chunks") else q["text"].split()
            orig = list(w)
            for _ in range(5):
                random.shuffle(w)
                if w != orig:
                    break
            p["tokens"] = w
        elif q["fmt"] == "gap":
            p["parts"] = gap_parts(q["text"])
        if q.get("passage"):
            p["passage"] = q["passage"]
        if q.get("say") and q["fmt"] in ("gap", "order"):
            p.update(say=say_id(q["say"]), audio=q.get("audio", ""))
        if q["fmt"] == "write" and not (q.get("say") and q.get("key")):
            p["man"] = True
        if q.get("tfn"):
            p["tfn"] = True
        if q.get("xtra"):
            p["tokens"] = random.sample(p["tokens"] + q["xtra"], len(p["tokens"]) + len(q["xtra"]))
        out.append(p)
    return out

def right_text(q):
    """To’g’ri javobning o’qiladigan ko’rinishi (topshirgandan keyin ko’rsatiladi)."""
    f = q["fmt"]
    if q.get("lines"): return "\n".join(q["lines"])
    if q.get("cats"): return "\n".join(f"{c['n']}: {', '.join(c['it'])}" for c in q["cats"] if c["it"])
    if f == "mcq": return q["opts"][q["ok"]]
    if f == "match": return "\n".join(f"{a} = {b}" for a, b in q["pairs"])
    if f in ("gap", "bank", "pick", "gapopt"): return ", ".join(k.split("|")[0] for k in GAP.findall(q["text"]))
    if f == "err": return q["words"][q["ok"]] + (f" → {q['key']}" if q.get("key") else "")
    if f == "write": return q.get("key", "").split("|")[0]
    return q.get("text", "")

def clean_ans(a):
    if not isinstance(a, list):
        return []
    r = []
    for x in a[:80]:
        if isinstance(x, bool) or x is None:
            r.append(None)
        elif isinstance(x, int):
            r.append(x)
        elif isinstance(x, list):
            r.append([str(y)[:500] for y in x[:80]])
        else:
            r.append(str(x)[:3000])
    return r

def grade_quiz(raw, ans):
    """(avtomatik ball, har savol natijasi, qo’lda tekshirish kerakmi)"""
    got, rows, manual = 0.0, [], False
    ans = ans if isinstance(ans, list) else []
    for i, q in enumerate(json.loads(raw)):
        a = ans[i] if i < len(ans) else None
        f, frac, man = q["fmt"], 0.0, False
        if f == "mcq":
            frac = 1.0 if isinstance(a, int) and a == q["ok"] else 0.0
        elif f == "match":
            a = a if isinstance(a, list) else []
            frac = sum(1 for j, (_, r) in enumerate(q["pairs"]) if j < len(a) and norm(a[j]) == norm(r)) / len(q["pairs"])
        elif f == "multi":
            frac = 1.0 if isinstance(a, list) and sorted(map(str, a)) == sorted(map(str, q["ok"])) else 0.0
        elif q.get("letters"):  # harflardan so’z tuzish: o’qituvchi tekshiradi
            man = True
        elif f == "order" and "xtra" in q:  # tarjima qilib tuzish: o’qituvchi tekshiradi
            man = True
        elif q.get("lines"):  # dialog: har bir o'z joyidagi gap uchun ball
            frac = sum(1 for x, y in zip(a if isinstance(a, list) else [], q["lines"]) if norm(x) == norm(y)) / len(q["lines"])
        elif f == "order":
            frac = 1.0 if isinstance(a, list) and norm(" ".join(map(str, a))) == norm(q["text"]) else 0.0
        elif f == "gapopt":
            frac = 1.0 if norm(a) in [norm(x) for x in GAP.findall(q["text"])[0].split("|")] else 0.0
        elif f == "err":
            frac = 1.0 if isinstance(a, int) and a == q["ok"] else 0.0
        elif f == "cats":
            want = {norm(x): j for j, c in enumerate(q["cats"]) for x in c["it"]}
            got_ = {}
            for s_ in (a if isinstance(a, list) else []):
                it, _, c = str(s_).rpartition("|")
                got_[norm(it)] = c
            frac = sum(1 for k, j in want.items() if got_.get(k) == str(j)) / len(want)
        elif f == "pick":
            ks = GAP.findall(q["text"])
            a = a if isinstance(a, list) else []
            frac = sum(1 for j, k in enumerate(ks) if j < len(a) and norm(a[j]) == norm(k.split("|")[0])) / len(ks)
        elif f in ("gap", "bank"):
            ks = GAP.findall(q["text"])
            a = a if isinstance(a, list) else []
            frac = sum(1 for j, k in enumerate(ks) if j < len(a) and norm(a[j]) in [norm(x) for x in k.split("|")]) / len(ks)
        elif q.get("key") and (q.get("wrong") or q.get("say")):  # xatoni tuzatish / eshitib yozish: avtomatik
            frac = 1.0 if norm(a) in [norm(x) for x in q["key"].split("|")] else 0.0
        else:
            man = True
        pts = round(q["pts"] * frac, 2)
        rows.append({"pts": pts, "max": q["pts"], "manual": man})
        manual = manual or man
        got += 0 if man else pts
    return round(got), rows, manual
