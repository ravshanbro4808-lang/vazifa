# Haeron Academy – vazifa tekshirish boti

Telegram bot + mini app (ingliz va koreys tili o’quv markazi uchun, onlayn/offlayn guruhlar) (Python, aiogram 3 + aiohttp, SQLite).

## Imkoniyatlar
- Admin (ega) guruh, o’quvchi, login/parol yaratadi; o’quvchilarni kuratorlarga taqsimlaydi
- O’quvchi: login-parol bilan kiradi, kun/vazifani tanlab daftarni rasmga olib yuboradi; Baholar; Sozlamalar (login/parolni o’zgartirish, ishlatilgan login qayta olinmaydi)
- Kurator: ✓ (izohsiz) / ✗ (izoh majburiy) – mini appda ham, chatda ham
- Haftalik test: eng yuqori ball va o’tish bali admin tomonidan belgilanadi
- Ruxsatlar o’zbekcha, faqat ega o’zgartiradi; server har so’rovda tekshiradi
- Tahlil: har o’quvchi foizi avtomatik hisoblanadi
- Chap burchakdagi «Ilovani ochish» tugmasi va /start dagi tugma
- Davomat: avval kurs, keyin shu kursdagi guruh tanlanadi; «Darsni ochish»da sana, boshlangan vaqt, mavzu va ixtiyoriy havola kiritiladi, so’ng hamma kirdi / kirmadi qilib belgilanadi
- Haftalik test 3 usulda qo’shiladi: havola bilan, fayl bilan (nima haqidaligi izohda) yoki bot ichida yaratiladi
- Bot ichidagi test: nechta savol, nechtasi ochiq, eng yuqori ball va har savolga ball belgilanadi. Ochiq: variantli, moslashtirish (so’z ↔ tarjima), tartiblash (aralash so’zlardan gap). Yopiq: yozma javob (ixtiyoriy kalit bilan) yoki bo’sh joyli gap `I [am] a student`
- Yangi turlar: bo’sh joy + variant (gapdan to’g’ri so’zni tanlash), so’zlar banki, xato so’zni topish, xatoni tuzatish, gaplar tartibi (dialog), guruhlash, eshitib tanlash
- Umumiy testlar bo’limi: haftalik testlar bilan bir xil imkoniyatlar, lekin test barcha guruhlarga birdaniga qo’shiladi (guruh tanlash shart emas)
- Oy oxiri testi: vazifa, haftalik test va davomatdan ALOHIDA foiz bilan hisoblanadi (o’quvchi ilovasida «Oy oxiri testi» halqasi, «Oy oxiri testlari» bo’limida guruh bo’yicha foizlar)
- Tekshirilgan: rasm bilan tekshirilgan vazifa/testlar va o’qituvchi belgilagan yoki ball qo’ygan vazifa/testlar birga ko’rinadi; o’quvchi va tur (vazifa / haftalik test / oy oxiri) bo’yicha saralanadi. Kalitsiz yozma javobli testlar «Tekshirish»da ball kutadi
- Kuratorga taqsimlash (Boshqaruv): 1) kurator(lar)ni tanlab o’quvchilarni belgilash yoki bir nechta kurator o’rtasida teng taqsimlash; 2) qo’lda: o’quvchini tanlab, kuratorlar ro’yxatidan belgilash. O’quvchi yuborgan ishlar (tekshirilmaganlari ham) o’z kuratoriga o’tadi
- Test natijalari: Testlar bo’limida testni bossangiz, har bir o’quvchi necha ball olgani va necha foiz bajargani (o’rtacha foiz, o’tganlar soni bilan) chiqadi; o’quvchini bossangiz uning sahifasi shu test ochilgan holda ochiladi
- O’quvchilar → o’quvchi: vazifa / haftalik test / oy oxiri bo’yicha saralanadi, testni bossangiz ball, foiz, o’tish bali, rasm va javoblar ko’rinadi
- Boshqaruv uch qismga bo’lingan: Kurs va guruh · O’quvchilar · Kuratorga taqsimlash
- Sertifikat: haftalik yoki oy oxiri testidan o’tgan o’quvchiga ball yozilgan rag’batlantirish sertifikati (Haeron Academy muhri bilan) avtomatik chatga yuboriladi; Baholar bo’limida «🏅 Sertifikat» tugmasi bilan qayta ko’rish va chatga yuborish mumkin. Haqiqiy muhr rasmi bo’lsa, `stamp.png` (shaffof fon) nomi bilan yuklang. `requirements.txt` ga `Pillow` qo’shilgan bo’lishi shart
- Test yaratish sayti (/studio): test nomi va o’tish bali majburiy, jami ball ixtiyoriy («Teng taqsimlash» tugmasi bor); yangi testda savol o’zi qo’shilmaydi; ro’yxatli maydonlarda Enter bosilsa, pastda yangi qator ochiladi (variantlar, so’zlar banki, moslashtirish, guruhlar); bo’sh joylar ___ bilan belgilanib, to’g’ri javoblar alohida yoziladi; so’z va tarjima hamda guruhlashda to’g’ri javob moslab belgilanadi; xato / ortiqcha so’z alohida maydonlarda; gap tuzishda aralash bo’laklar slash (/) bilan yoziladi; «Gap ichidan tanlash» olib tashlangan; vaqt (kun, soat, daqiqa, soniya) ixtiyoriy yoqiladi
- Yozma javob (kalitsiz), harflardan so’z tuzish va tarjima qilib tuzish avtomatik tekshirilmaydi: ilovada «Yozma ishlar» bo’limida, chatda esa /yozma buyrug’i orqali o’qituvchi yoki ega har savolga ball qo’yadi (savol balidan oshmaydi)
- Izoh yozilmagan savollarga sun’iy intellekt izoh yozishi uchun Railway Variables’ga `ANTHROPIC_API_KEY` qo’shing (ixtiyoriy: `ANTHROPIC_MODEL`)
- Kalitli savollar avtomatik tekshiriladi; kalitsiz yozma javoblarni o’qituvchi «Javoblar» tugmasi orqali ko’rib, umumiy ballni qo’lda qo’yadi

- Eslatmalar: To’lovlar, Vazifalar, Haftalik testlar va Oy oxiri testlari bo’limlari pastida «🔔 Eslatma yuborish». Oylar / vazifalar / testlarni tanlang (yoki «Hammasi»), bajarmaganlar ro’yxatidan hammasini yoki qo’lda tanlang. Eslatma chatga (📲 Bajarish tugmasi bilan, bosilsa aynan shu bo’limga kiradi) va o’quvchining «Eslatmalar» bo’limiga tushadi. Chatda ham: /eslatma buyrug’i yoki /start dagi «🔔 Eslatma yuborish» tugmasi
- Vaqtli testlar: ilova ichida va test yaratish saytida yaratilgan (havola orqali ulanadigan ham) testlarda har savolga kun / soat / daqiqa / soniya belgilanadi, yoki jami vaqt hamma savolga «Teng bo’lish» bilan bo’linadi. Savollar birma-bir chiqadi; vaqtida javob berilmasa keyingisiga o’tadi va javob qabul qilinmaydi. Faylli testlar faqat boshlanish/tugash vaqti bo’yicha ishlaydi
- Yangi fayllar: remind.py (eslatmalar), timer.py (vaqtli testlar). Ikkalasi ham avtomatik ulanadi

## 1. Bot yaratish
1. Telegramda @BotFather → `/newbot` → **BOT_TOKEN** oling.
2. Rasm qo’yish: BotFather → `/setuserpic`.
3. O’z Telegram ID ingizni @userinfobot dan bilib oling → **ADMIN_IDS**.

## 2. GitHub’ga yuklash
Hamma fayllar bitta qatorda (papkasiz). GitHub → New repository → Add file → Upload files: barcha fayllarni birdan tashlab, Commit qiling. `env-example.txt` faqat namuna – haqiqiy kalitlar faqat Railway Variables’da turadi.

## 3. Ishga tushirish (Railway misolida)
1. railway.app → New Project → Deploy from GitHub repo.
2. Variables: `BOT_TOKEN`, `ADMIN_IDS`, `ACADEMY_NAME` (masalan Haeron Academy), `DATA_DIR=/data`, `WEBAPP_URL` (keyingi qadamda).
3. **Volume** qo’shing va `/data` ga ulang. Baza va rasmlar shu yerda turadi, shuning uchun GitHub’ga yangi kod yuklaganda ma’lumotlar o’chmaydi.
4. Settings → Networking → Generate Domain. Chiqqan `https://...` manzilni `WEBAPP_URL` ga qo’ying va qayta ishga tushiring.

## 4. Birinchi foydalanish
1. Botga `/start` yozing (ega sifatida avtomatik tanilasiz).
2. Mini app → Boshqaruv: guruh → o’quvchi → vazifa.
3. Xodimlar bo’limida kuratorlarni Telegram ID bilan qo’shing va ruxsatlarini belgilang.
4. Mini app → Boshqaruv → Kuratorga taqsimlash.

## Mahalliy ishga tushirish
```
pip install -r requirements.txt
export BOT_TOKEN=... ADMIN_IDS=... WEBAPP_URL=https://... DATA_DIR=./data
python bot.py
```
(Mini app faqat Telegram ichida, https orqali ishlaydi.)

## Bo’limlar (xodimlar uchun)
Tekshirish · Tekshirilgan · O’quvchilar (kurs → guruh → o’quvchi → foizlar) · Davomat · Vazifalar · Testlar · Boshqaruv (kurs, guruh, o’quvchi) · Xodimlar (faqat ega).
- Vazifa: fayl, havola, bet raqami, mashqlar raqami (hammasi ixtiyoriy). Test: fayl va izoh (ixtiyoriy), eng yuqori va o’tish bali.
- Topshirdi / topshirmadi va davomat (kirdi / kirmadi) belgilari foizga darhol ta’sir qiladi.
- O’quvchi paroli: kamida 5 belgi, harf va raqam aralash. Parolni admin o’zi yozadi.
- Yangilanishdan keyin mavjud xodimlarga yangi ruxsatlar (davomat, topshirdi/topshirmadi) avtomatik berilmaydi: Xodimlar bo’limida yoqing.

## Test yaratish sayti (/studio) — oxirgi o’zgarishlar
- Yangi test bo’sh ochiladi: birinchi savolni o’zingiz tanlaysiz. «O’tish bali» majburiy, «Jami ball» ixtiyoriy (bo’sh qolsa savollar yig’indisi).
- Bo’sh joy (variantli): noto’g’ri variantlar alohida qatorda, Enter bosilsa yangi qator ochiladi. «Gap ichidan tanlash» olib tashlangan.
- Moslashtirish (so’z va tarjima) hamda guruhlarga ajratish: to’g’ri javobni variantni sudrab olib kelib belgilaysiz (telefonda: variantni, keyin joyni bosing).
- Yozma javob, harflardan so’z tuzish, tarjima qilib tuzish: avtomatik tekshirilmaydi, «Yozma ishlar» bo’limida (ilova va bot chatida) o’qituvchi/admin savolma-savol ball qo’yadi, ball savolga belgilangan balldan oshmaydi.
- Vaqt: har savolga yoki butun testga kun/soat/daqiqa/soniya; test boshlanishi va tugashi soat-daqiqagacha.
- Sayt dizayni: klassik (fil suyagi, grafit, antik oltin), yumaloq burchaklar, kunduzgi/tungi rejim.
