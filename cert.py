"""Rag‘batlantirish sertifikati (PNG). Testdan o‘tgan o‘quvchiga beriladi.
Shriftlar shu papkada: cert-serif.ttf, cert-sans.ttf, cert-script.ttf.
Haqiqiy muhr rasmi bo‘lsa, uni stamp.png nomi bilan shu papkaga qo‘ying (fon shaffof PNG) — chizilgan muhr o‘rniga o‘sha qo‘yiladi."""
import os, io, math, random, time, unicodedata
from PIL import Image, ImageDraw, ImageFont, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 2000, 1414
TEAL, TEAL2, GOLD, GOLD2, INK, MUTE, PAPER = (224,98,24), (245,140,70), (196,146,52), (233,196,120), (44,26,30), (118,100,100), (255,250,244)
STAMP = (32,72,178)
PLUMC = (194,37,92)

def F(name, size, wght=None):
    f = ImageFont.truetype(os.path.join(HERE, f"cert-{name}.ttf"), size)
    if wght:
        try: f.set_variation_by_axes([wght])
        except Exception: pass
    return f

def center(d, y, text, font, fill, track=0):
    if not track:
        w = d.textlength(text, font=font); d.text(((W - w) / 2, y), text, font=font, fill=fill); return
    ws = [d.textlength(c, font=font) for c in text]; x = (W - sum(ws) - track * (len(text) - 1)) / 2
    for c, cw in zip(text, ws):
        d.text((x, y), c, font=font, fill=fill); x += cw + track

def wrap(d, text, font, maxw):
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if d.textlength(t, font=font) <= maxw: cur = t
        else: lines.append(cur); cur = w
    return lines + [cur] if cur else lines

def clean(s, fallback=""):
    """Yopishgan belgilar (Zalgo), emoji va ko‘rinmas belgilarni olib tashlaydi."""
    s = unicodedata.normalize("NFKC", str(s or ""))
    ok = lambda c: c in " '’‘ʻʼ.-«»()/" or unicodedata.category(c)[0] in "LN"
    return " ".join("".join(c for c in s if ok(c)).split()) or fallback

def _glyph(font, ch):
    im = Image.new("L", (300, 300), 0); ImageDraw.Draw(im).text((40, 40), ch, font=font, fill=255)
    return im.tobytes()

def safe(text, font, fallback=""):
    """Shriftda yo‘q harflarni (kvadratcha bo‘lib chiqadiganlarni) olib tashlaydi."""
    nd = _glyph(font, "\U0010FFFD"); cache = {}
    ok = lambda c: c.isspace() or cache.setdefault(c, _glyph(font, c) != nd)
    return " ".join("".join(c for c in text if ok(c)).split()) or fallback

def corner(d, x, y, sx, sy):
    """Burchak naqshi: ichkariga qaragan yarim doiralar."""
    a0 = {(1, 1): 0, (-1, 1): 90, (-1, -1): 180, (1, -1): 270}[(sx, sy)]
    for r, col, w in ((150, GOLD, 4), (118, PLUMC, 3), (86, GOLD, 4), (54, PLUMC, 3)):
        d.arc([x - r, y - r, x + r, y + r], a0, a0 + 90, fill=col, width=w)
    d.ellipse([x - 12, y - 12, x + 12, y + 12], fill=GOLD)

def ornament(d, x, y, sx, sy):
    """Burchakdagi naqsh."""
    for i, r in enumerate((36,75,61)):
        d.arc([x - r, y - r, x + r, y + r], 0, 360, fill=GOLD if i != 1 else TEAL, width=3)
    d.line([x, y, x + sx * 170, y], fill=GOLD, width=3); d.line([x, y, x, y + sy * 170], fill=GOLD, width=3)
    d.ellipse([x - 9, y - 9, x + 9, y + 9], fill=TEAL)

def stamp(size=420, year=None):
    custom = os.path.join(HERE, "stamp.png")
    if os.path.exists(custom):
        im = Image.open(custom).convert("RGBA"); im.thumbnail((size, size)); return im
    S = size * 2; im = Image.new("RGBA", (S, S), (0, 0, 0, 0)); d = ImageDraw.Draw(im); c = S / 2
    col = STAMP + (235,)
    for r, w in ((c - 8, 14), (c - 38, 5), (c * 0.56, 5), (c * 0.53, 3)):
        d.ellipse([c - r, c - r, c + r, c + r], outline=col, width=w)
    f = F("sans", int(S * 0.072), 800)
    txt = "HAERON ACADEMY • O‘QUV MARKAZI • TOSHKENT • "
    rr = c - 92; n = len(txt)
    for i, ch in enumerate(txt):
        a = -90 + 360 * i / n
        g = Image.new("RGBA", (int(S * 0.12), int(S * 0.12)), (0, 0, 0, 0)); gd = ImageDraw.Draw(g)
        gd.text((g.width / 2, g.height / 2), ch, font=f, fill=col, anchor="mm")
        g = g.rotate(-a - 90, resample=Image.BICUBIC)
        x, y = c + rr * math.cos(math.radians(a)), c + rr * math.sin(math.radians(a))
        im.alpha_composite(g, (int(x - g.width / 2), int(y - g.height / 2)))
    for k in (-1, 0, 1):  # uchta yulduzcha
        cx, cy, R1 = c + k * S * 0.07, c - S * 0.13, S * 0.024
        d.polygon([(cx + (R1 if j % 2 == 0 else R1 * 0.42) * math.cos(math.radians(-90 + 36 * j)),
                    cy + (R1 if j % 2 == 0 else R1 * 0.42) * math.sin(math.radians(-90 + 36 * j))) for j in range(10)], fill=col)
    d.text((c, c), "HAERON", font=F("serif", int(S * 0.115), 800), fill=col, anchor="mm")
    d.text((c, c + S * 0.1), str(year or time.gmtime().tm_year), font=F("sans", int(S * 0.06), 800), fill=col, anchor="mm")
    # haqiqiy muhrdek: siyoh notekis tushgan
    rnd = random.Random(7); a = im.getchannel("A"); px = a.load()
    for _ in range(int(S * S * 0.05)):
        x, y = rnd.randrange(S), rnd.randrange(S)
        if px[x, y]: px[x, y] = int(px[x, y] * rnd.uniform(0.15, 0.75))
    im.putalpha(a.filter(ImageFilter.GaussianBlur(0.8)))
    return im.rotate(-14, resample=Image.BICUBIC).resize((size, size), Image.LANCZOS)

def make(name, title, kind, score, mx, group="", date=None):
    """PNG baytlarini qaytaradi. kind: 'Haftalik test' yoki 'Oy oxiri testi'."""
    PLUM, DARK, ROSE = (194,37,92), (74,24,36), (240,110,120)
    pct = round(100 * score / mx) if mx else 0
    name = safe(clean(name), F("script", 140), "") or safe(clean(name), F("sans", 60, 800), "") or "O‘quvchi"
    title = safe(clean(title, "Test"), F("sans", 36, 500), "Test")
    if len(title) > 48: title = title[:45].rstrip() + "…"
    group = safe(clean(group), F("sans", 34, 800))
    date = date or time.strftime("%d.%m.%Y", time.gmtime(time.time() + 5 * 3600))
    im = Image.new("RGBA", (W, H), PAPER + (255,)); d = ImageDraw.Draw(im)
    for r in range(120,700,34):  # giyosh naqsh: ikki burchakdan chiqadigan nozik halqalar
        for x, y in ((0, 0), (W, H)):
            d.ellipse([x - r, y - r, x + r, y + r], outline=(248,230,220), width=2)
    d.rectangle([0, 0, W - 1, H - 1], fill=None)
    frame = Image.new("RGBA", (W, H), DARK + (255,)); m = Image.new("L", (W, H), 255)
    ImageDraw.Draw(m).rounded_rectangle([44, 44, W - 45, H - 45], radius=90, fill=0)
    frame.putalpha(m); im.alpha_composite(frame)
    outer = Image.new("L", (W, H), 0)
    ImageDraw.Draw(outer).rounded_rectangle([0, 0, W - 1, H - 1], radius=130, fill=255)
    d.rounded_rectangle([44, 44, W - 45, H - 45], radius=90, outline=GOLD, width=10)
    d.rounded_rectangle([72, 72, W - 73, H - 73], radius=66, outline=PLUM, width=3)

    def mid(y, text, font, fill):
        d.text((W / 2, y), text, font=font, fill=fill, anchor="ms")

    def fit(text, face, size, maxw, wght=None):
        f = F(face, size, wght)
        while d.textlength(text, font=f) > maxw and size > 30:
            size -= 4; f = F(face, size, wght)
        return f

    for k, (cx_, cy_) in enumerate(((100, 100), (W - 100, 100), (W - 100, H - 100), (100, H - 100))):
        corner(d, cx_, cy_, 1 if cx_ < W / 2 else -1, 1 if cy_ < H / 2 else -1)
    for sx_ in (-1, 1):  # sarlavha yonidagi chiziq va rombchalar
        x0 = W / 2 + sx_ * 360; x1 = W / 2 + sx_ * 640
        d.line([x0, 153, x1, 153], fill=GOLD, width=3); d.polygon([(x1 + sx_ * 14, 153), (x1, 143), (x1 - sx_ * 2, 153), (x1, 163)], fill=GOLD)
    center(d, 135, "HAERON ACADEMY", F("sans", 36, 800), PLUM, track=14)
    mid(345, "SERTIFIKAT", F("serif", 150, 800), DARK)
    center(d, 390, "RAG‘BATLANTIRISH SERTIFIKATI", F("sans", 27, 700), GOLD, track=9)
    mid(512, "Hurmatli o‘quvchi", F("serif", 38, 500), MUTE)
    mid(675, name, fit(name, "script", 140, W - 520), PLUM)
    d.line([520, 735, W - 520, 735], fill=GOLD, width=3)
    d.polygon([(W / 2, 721), (W / 2 + 16, 735), (W / 2, 749), (W / 2 - 16, 735)], fill=GOLD)
    body = (f"Sizni «{title}» ({kind.lower()}) bo‘yicha {score} ball to‘plaganingiz bilan "
            f"chin qalbimizdan tabriklaymiz va ushbu sertifikatni sizga taqdim qilamiz!")
    bf = F("sans", 36, 500); lines = wrap(d, body, bf, W - 500)[:3]
    for i, ln in enumerate(lines):
        mid(808 + i * 54, ln, bf, INK)

    # medal: soya, ikki dumli lenta, tishli oltin chekka, ichki halqalar
    cx, cy = W / 2, 1062
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0)); sd = ImageDraw.Draw(sh)
    sd.ellipse([cx - 120, cy - 100, cx + 120, cy + 150], fill=(74, 24, 36, 90))
    im.alpha_composite(sh.filter(ImageFilter.GaussianBlur(22)))
    for k, col, dk in ((-1, ROSE, (214, 84, 98)), (1, PLUM, (150, 24, 70))):
        d.polygon([(cx + k * 22, cy + 55), (cx + k * 96, cy + 70), (cx + k * 138, cy + 165), (cx + k * 98, cy + 145), (cx + k * 70, cy + 175)], fill=col)
        d.polygon([(cx + k * 22, cy + 55), (cx + k * 52, cy + 62), (cx + k * 84, cy + 170), (cx + k * 70, cy + 175), (cx + k * 62, cy + 110)], fill=dk)
    n = 56
    d.polygon([(cx + (128 if j % 2 == 0 else 112) * math.cos(math.pi * j / (n / 2)), cy + (128 if j % 2 == 0 else 112) * math.sin(math.pi * j / (n / 2))) for j in range(n)], fill=GOLD)
    d.ellipse([cx - 104, cy - 104, cx + 104, cy + 104], fill=GOLD2)
    d.ellipse([cx - 98, cy - 98, cx + 98, cy + 98], fill=DARK)
    d.ellipse([cx - 84, cy - 84, cx + 84, cy + 84], outline=GOLD2, width=3)
    d.text((cx, cy - 20), f"{score}/{mx}", font=fit(f"{score}/{mx}", "serif", 60, 138, 800), fill=(255, 255, 255), anchor="mm")
    d.line([cx - 44, cy + 12, cx + 44, cy + 12], fill=GOLD2, width=2)
    d.text((cx, cy + 46), f"{pct}%", font=F("sans", 34, 800), fill=GOLD2, anchor="mm")

    lf, vf = F("sans", 24, 600), F("sans", 34, 800)
    d.text((250, 1030), "Sana", font=lf, fill=MUTE); d.text((250, 1064), date, font=vf, fill=INK)
    if group:
        d.text((250, 1128), "Guruh", font=lf, fill=MUTE); d.text((250, 1162), group, font=fit(group, "sans", 34, 420, 800), fill=INK)
    d.text((1360, 1125), "Haeron", font=F("script", 78), fill=PLUM, anchor="ms")
    d.line([1200, 1145, 1520, 1145], fill=INK, width=2)
    d.text((1360, 1180), "Haeron Academy rahbariyati", font=F("sans", 23, 600), fill=MUTE, anchor="mm")
    im.alpha_composite(stamp(250), (1620, 925))

    nf = F("sans", 23, 500)
    mid(1295, "Eslatma: bu sertifikat o‘quvchini rag‘batlantirish uchun berildi. Tijorat emas, boshqa joylarda tan olinmaydi.", nf, MUTE)
    white = Image.new("RGBA", (W, H), (255, 255, 255, 255)); white.paste(im, (0, 0), outer)
    out = io.BytesIO(); white.convert("RGB").save(out, "PNG", optimize=True); return out.getvalue()
