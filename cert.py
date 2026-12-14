"""Rag‘batlantirish sertifikati (PNG). Testdan o‘tgan o‘quvchiga beriladi.
Shriftlar shu papkada: cert-serif.ttf, cert-sans.ttf, cert-script.ttf.
Haqiqiy muhr rasmi bo‘lsa, uni stamp.png nomi bilan shu papkaga qo‘ying (fon shaffof PNG) — chizilgan muhr o‘rniga o‘sha qo‘yiladi."""
import os, io, math, random, time
from PIL import Image, ImageDraw, ImageFont, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 2000, 1414
TEAL, TEAL2, GOLD, GOLD2, INK, MUTE, PAPER = (15, 118, 110), (22, 163, 148), (196, 146, 52), (233, 196, 120), (24, 40, 38), (96, 112, 108), (252, 249, 241)
STAMP = (32, 72, 178)
BLUE, RED, GREEN, PLUM = (38, 74, 143), (174, 59, 44), (44, 114, 92), (119, 58, 105)
SAEK = (RED, GOLD, GREEN, BLUE, PLUM)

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

def ornament(d, x, y, sx, sy):
    """Burchakdagi naqsh."""
    for i, r in enumerate((90, 62, 34)):
        d.arc([x - r, y - r, x + r, y + r], 0, 360, fill=(RED, GREEN, BLUE)[i], width=3)
    d.line([x, y, x + sx * 170, y], fill=GOLD, width=3); d.line([x, y, x, y + sy * 170], fill=GOLD, width=3)
    d.ellipse([x - 12, y - 12, x + 12, y + 12], fill=PLUM)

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
    pct = round(100 * score / mx) if mx else 0
    date = date or time.strftime("%d.%m.%Y", time.gmtime(time.time() + 5 * 3600))
    im = Image.new("RGBA", (W, H), PAPER + (255,)); d = ImageDraw.Draw(im)
    # yumshoq fon naqshi
    for i in range(0, W + H, 46):
        d.line([i, 0, i - H, H], fill=(244, 239, 226), width=2)
    d.rectangle([34, 34, W - 34, H - 34], outline=BLUE, width=16)
    d.rectangle([62, 62, W - 62, H - 62], outline=RED, width=5)
    d.rectangle([76, 76, W - 76, H - 76], outline=GREEN, width=4)
    for x, y, sx, sy in ((120, 120, 1, 1), (W - 120, 120, -1, 1), (120, H - 120, 1, -1), (W - 120, H - 120, -1, -1)):
        ornament(d, x, y, sx, sy)

    center(d, 150, "HAERON ACADEMY", F("sans", 34, 800), RED, track=10)
    center(d, 205, "SERTIFIKAT", F("serif", 150, 800), BLUE)
    center(d, 380, "RAG‘BATLANTIRISH SERTIFIKATI", F("sans", 28, 700), GREEN, track=8)
    for i in range(25):  # sekdong tasmasi
        d.rectangle([W / 2 - 500 + i * 40, 432, W / 2 - 464 + i * 40, 442], fill=SAEK[i % 5])
    center(d, 455, "Hurmatli o‘quvchi", F("serif", 40, 500), MUTE)
    nf = F("script", 130)
    while d.textlength(name, font=nf) > W - 520 and nf.size > 70: nf = F("script", nf.size - 6)
    center(d, 505, name, nf, INK)
    d.line([W / 2 - 430, 685, W / 2 + 430, 685], fill=GOLD, width=3)
    for i, col in zip((-1, 0, 1), (RED, BLUE, GREEN)):
        d.ellipse([W / 2 + i * 30 - 10, 675, W / 2 + i * 30 + 10, 695], fill=col)

    body = (f"Sizni «{title}» ({kind.lower()}) bo‘yicha {score} ball to‘plaganingiz bilan "
            f"chin qalbimizdan tabriklaymiz va ushbu sertifikatni sizga taqdim qilamiz!")
    bf = F("sans", 38, 500); y = 718
    for ln in wrap(d, body, bf, W - 480):
        center(d, y, ln, bf, INK); y += 56

    # ball nishoni
    bx, by, br = W / 2, y + 120, 92
    d.ellipse([bx - br - 14, by - br - 14, bx + br + 14, by + br + 14], fill=GOLD2)
    d.ellipse([bx - br, by - br, bx + br, by + br], fill=RED, outline=GOLD, width=6)
    d.text((bx, by - 22), f"{score}/{mx}", font=F("serif", 54 if len(f"{score}/{mx}") <= 5 else 44, 800), fill=(255, 255, 255), anchor="mm")
    d.text((bx, by + 34), f"{pct}%", font=F("sans", 34, 800), fill=GOLD2, anchor="mm")

    # pastki qism: sana va guruh (chap), imzo (o‘ng)
    lf, vf = F("sans", 24, 600), F("sans", 34, 700)
    ly = H - 330
    d.text((250, ly), "SANA", font=lf, fill=MUTE); d.text((250, ly + 34), date, font=vf, fill=INK)
    if group: d.text((250, ly + 96), "GURUH", font=lf, fill=MUTE); d.text((250, ly + 130), group, font=vf, fill=INK)
    sx = W - 780
    d.text((sx + 160, ly + 40), "Haeron", font=F("script", 74), fill=PLUM, anchor="mm")
    d.line([sx, ly + 96, sx + 320, ly + 96], fill=INK, width=2)
    d.text((sx + 160, ly + 124), "Haeron Academy rahbariyati", font=F("sans", 24, 600), fill=MUTE, anchor="mm")
    st = stamp(330); im.alpha_composite(st, (int(sx + 330), int(ly - 200)))

    # eslatma
    nf2 = F("sans", 25, 500)
    note = "Eslatma: bu sertifikat o‘quvchini rag‘batlantirish uchun berildi. Tijorat emas, boshqa joylarda tan olinmaydi."
    ny = H - 150
    for ln in wrap(d, note, nf2, W - 520):
        center(d, ny, ln, nf2, MUTE); ny += 36

    out = io.BytesIO(); im.convert("RGB").save(out, "PNG", optimize=True); return out.getvalue()
