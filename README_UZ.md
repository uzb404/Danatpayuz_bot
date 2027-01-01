# DONATPAY PRO

Telegram Mini App, FastAPI backend, YuPay top-up integratsiyasi va admin tasdiqlaydigan karta-to'lov/balans oqimi.

## Kerakli sozlamalar

`.env` faylini ochib quyidagilarni o'zingiz kiriting. Token yoki API kalitni chatga yubormang:

- `BOT_TOKEN` — BotFather bergan token.
- `YUPAY_API_KEY` — YuPay merchant API kaliti (`ypk_` bilan boshlanishi kerak).
- `BOT_PUBLIC_URL` — backend ochiladigan ommaviy HTTPS manzil. `127.0.0.1` Telegram Mini App uchun yetarli emas.
- `ADMIN_IDS` — admin Telegram raqamli ID'lari, bir nechta bo'lsa vergul bilan.
- `ADMIN_WEB_PASSWORD` — admin panel paroli; kamida 24 belgilik, noyob parol bo'lsin.
- `MANUAL_CARD_NUMBER` va `MANUAL_CARD_HOLDER` — foydalanuvchilarga ko'rsatiladigan karta rekvizitlari.

Bot va Mini App'ni sinash uchun karta rekvizitlarini keyinroq kiritish mumkin; ular bo'lmasa balans to'ldirish endpointi xavfsizlik uchun ishlamaydi. Karta raqami foydalanuvchi to'lov sahifasida ko'rinadi. `ADMIN_IDS` ni bilmasangiz, botda `/myid` yuborib o'z ID'ingizni oling, `.env` ga yozib botni qayta ishga tushiring. Admin ID bo'lmasa ham to'lov so'rovlarini ochib bo'lmaydi. Bot tokeni va YuPay API kalitini hech qachon frontendga yoki Gitga joylamang. `.gitignore` `.env`, ma'lumotlar bazasi va loglarni chetda qoldiradi.
Deploy paketiga `.env`, `.venv`, lokal ma'lumotlar bazasi, loglar va backup nusxalarni qo'shmang. Hostingda maxfiy sozlamalarni platformaning secret/environment-variable bo'limida saqlang. Ilova backup HTML fayllarini public static manzil orqali bermaydi.

Admin panelga kirishda `ADMIN_IDS` dagi Telegram ID va `ADMIN_WEB_PASSWORD` ishlatiladi. `ADMIN_WEB_PASSWORD` ni repozitoriyga, frontendga yoki chatga joylamang; HTTPS orqali oching. Botdagi `/admin` buyrug'i admin uchun maxsus Web App tugmasini beradi; parolni bot chatiga yubormang.

## Windows'da ishga tushirish

PowerShell'da loyiha papkasida:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\setup.ps1
```

`.env` ni to'ldirgach:

```powershell
.\start.ps1
```

Skript avval majburiy sozlamalarni tekshiradi, backend health-check'dan o'tgach botni ishga tushiradi. To'xtatish uchun `Ctrl+C`. Backend lokal manzili `http://127.0.0.1:8000`.

Cloudflare `cloudflared` CLI o'rnatilgan bo'lsa, vaqtinchalik HTTPS tunnel bilan lokal sinov uchun:

```powershell
.\start.ps1 -QuickTunnel
```

Tunnel URL har ishga tushganda o'zgaradi va faqat `start.ps1` ishlayotgan paytda faol bo'ladi; PowerShell oynasini yopmang. Skript botni ishga tushirishdan oldin HTTPS health-check bajaradi. Telegram'dagi eski tugma/xabar eski URL'ni saqlashi mumkin — qayta ishga tushirgach botga `/start` yuborib yangi havoladan foydalaning. Quick Tunnel doimiy hosting o'rnini bosmaydi; ishlab chiqarishda doimiy domenli hosting va `.env` dagi `BOT_PUBLIC_URL` dan foydalaning.

## Xarid va admin oqimi

Web admin panelini ochish: Telegram botga shaxsiy chatda `/admin` yuboring, berilgan tugmani bosing, so'ng `ADMIN_IDS` dagi Telegram ID va `ADMIN_WEB_PASSWORD` bilan kiring. Yoki HTTPS manzilga `/admin` qo'shib oching. Panel ko'rsatkichlar, to'lovlar, buyurtmalar, foydalanuvchilar, balans harakati, katalog, savdo hisoboti va promokodlarni boshqaradi. Katalog bo'limida YuPay snapshot'ini API'dan yangilash, umumiy/o'yin ustamasini belgilash, mahsulotni yashirish va maxsus narx qo'yish mumkin. Maxsus narx YuPay tannarxidan past bo'lishi mumkin emas; mahsulot narxi yangi buyurtmalarga darhol qo'llanadi, mavjud buyurtmalar o'zgarmaydi. Balans tuzatishlari sabab bilan audit jurnaliga yoziladi.

Admin parolini PowerShell'da generatsiya qilish uchun: `[guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')`. Natijani `.env` ichidagi `ADMIN_WEB_PASSWORD` ga yozing; uni chatga yubormang. Admin login urinishlarini cheklash xotirada saqlanadi; bir nechta server worker/instans ishlatiladigan production'da umumiy rate-limit va HTTPS reverse proxy sozlang.

1. Foydalanuvchi Mini App'da UZS summasini kiritib 5 daqiqalik karta-to'lov so'rovi ochadi.
2. Bank ilovasida pul o'tkazadi; imkon bo'lsa izohga `DONATPAY #so'rov_raqami` yozadi.
3. 5 daqiqa ichida Mini App'da “To'ladim” tugmasini bosib so'rovni tekshiruvga yuboradi. Tranzaksiya ID'si ixtiyoriy, lekin admin tekshiruvi uchun foydali.
4. Admin botda `/payments` buyrug'ini yuborib, bank hisobidan pul kelganini tekshiradi. Faqat shundan keyin “Tasdiqlash” tugmasini bosadi; tasdiq balansga bir marta yoziladi.
5. Mahsulot xaridi balansdan yechilib YuPay'ga yuboriladi. Admin `/refund <buyurtma_id>` ni faqat YuPay panelida buyurtma bajarilmaganini tekshirgandan keyin ishlatadi.

Foydalanuvchi “To'ladim” deb yolg'on yuborishi mumkin; bu balansga pul qo'shmaydi. Admin bank o'tkazmasini tekshirmasdan tasdiqlamasligi kerak. YuPay timeout/aloqa xatosi bo'lsa, takroriy xarid yoki refunddan oldin YuPay merchant panelida `DONATPAY-<buyurtma_id>` ni tekshiring.

## HTTPS/hosting

Telegram Web App HTTPS talab qiladi. Backend internetdan `BOT_PUBLIC_URL` orqali ochilishi va shu URL BotFather'dagi Mini App URL'iga mos bo'lishi kerak. Ishlab chiqarishda doimiy domenli HTTPS hosting, zaxira nusxalar, monitoring va serverdagi maxfiy sozlamalar zarur. `start.ps1` lokal backend va polling botni ishga tushiradi; `-QuickTunnel` bilan vaqtinchalik Cloudflare HTTPS tunnel ham ochadi.
Production'ga chiqarishdan oldin doimiy domenni `BOT_PUBLIC_URL` va BotFather Mini App sozlamasiga kiriting, real YuPay merchant kaliti hamda narxlarni tekshiring, admin/karta ma'lumotlarini sozlang va sinov xaridini bajaring. SQLite bitta server instansiyasi uchun; bir nechta instans yoki yuqori trafikda doimiy saqlanadigan, umumiy ma'lumotlar bazasini tanlang. Lokal tunnel production hosting o'rnini bosmaydi.

Serverga joylashdan oldin `requirements.txt`, `app/` (shu jumladan `app/static/` dizayn va rasm fayllari) hamda `data/yupay_prices.json` ni joylang. Hosting panelida maxfiy sozlamalarni environment variable/secret sifatida kiriting; `.env`, `.venv`, lokal `.db`, log va backup fayllarni server paketiga qo'shmang. Backendni process manager ostida, HTTPS reverse proxy ortida ishga tushiring; Telegram botning polling jarayonini esa bitta nusxada alohida doimiy jarayon sifatida yurgizing. Ishga tushgach `/health` manzilini, Mini App'ni Telegram ichida, balans/to'lov va buyurtma oqimlarini tekshiring. Hosting turi aniqlanmaguncha providerga xos deploy fayli (masalan, Docker yoki platforma manifesti) qo'shilmagan.

## Hozirgi cheklovlar

- Karta o'tkazmasi avtomatik tan olinmaydi; admin bank ilovasidan qo'lda tekshiradi.
- Mini App katalogi ishga tushganda mahalliy `data/yupay_prices.json` snapshot'idan xizmat qiladi. Yangilash admin panelidan qo'lda boshlanadi; YuPay API xato qaytarsa eski snapshot saqlanadi. Serverga chiqishdan oldin admin panelda sinxronlashni tekshiring.
- Umumiy ustama ilk DB yaratilganda `YUPAY_MARKUP_UZS` dan olinadi (standart 812 UZS); keyingi o'zgarishlar admin panelda saqlanadi. O'yin ustamasi bunga qo'shiladi; mahsulot narx override'i yakuniy sotuv narxini belgilaydi.
- Foyda hisoboti taxminiy yalpi foydani ko'rsatadi. Yangi buyurtmalarda YuPay tannarxi saqlanadi; avvalgi buyurtmalarda tannarx bo'lmagani uchun ularning foydasi aniq hisoblanmaydi.
- YuPay timeout/aloqa uzilsa, order status'ini merchant panelida tekshirmasdan qayta yubormang.
- Ishga tushirishdan oldin real YuPay merchant API kaliti, karta rekvizitlari, admin ID va HTTPS domen bilan sinov buyurtmasi bajaring.
- Admin sessiyasi 8 soatdan keyin tugaydi va chiqishda bekor qilinadi; `ADMIN_IDS` hamda 24+ belgilik parolni sozlamasdan ilova ishga tushmaydi.

Testlarni lokal ishga tushirish:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
```
