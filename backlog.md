# Backlog و برنامهٔ توسعه‌های هشتی

**مرجع نیازمندی‌های محصول:** `hashti-prd-v5.md`
**مرجع طراحی فنی:** `tech-design-v5.md`
**کاربرد این فایل:** ثبت، اولویت‌بندی و پیگیری تسک‌ها و توسعه‌های آیندهٔ سامانه و ربات‌های هشتی.

---

## توسعه‌های بعدی (Backlog)

| شناسه | اولویت | عنوان | شرح کوتاه و معیار پذیرش | وضعیت |
|---|---|---|---|---|
| CAMP-01 تا CAMP-12 | بالا | ماژول کمپین و دعوت به هشتی | طراحی‌شده در `campaign-prd.md` و `campaign-tech-design.md`؛ ارسال گروهی (تلگرام، بله، پیامک) با ماتریس انتخاب کانال، پوستر و دکمهٔ ثبت‌نام ربات، ردیابی تبدیل و ارسال مجدد امن ناموفق‌ها (جدول کامل در بخش انتهایی همین فایل) | انجام شده |

---

## آرشیو اسپرینت تکمیل‌شده: پیاده‌سازی ربات ثبت‌نام هشتی

**مدت برنامه:** ۳ روز  
**تعداد تسک‌ها:** ۲۴  
**پیشرفت:** ۲۴ از ۲۴  
**مرجع محصول:** `hashti-prd-v5.md` — نسخهٔ ۵.۰
**مرجع فنی:** `tech-design-v5.md` — نسخهٔ ۵.۰

### قواعد اجرا

1. کاربر شمارهٔ تسک را اعلام می‌کند؛ فقط همان تسک و پیش‌نیازهای لازم آن بررسی و اجرا می‌شود.
2. پیش از شروع، وابستگی‌های تسک کنترل می‌شوند. اجرای تسک بدون وابستگی تکمیل‌شده فقط با تصمیم صریح کاربر و با گزارش ریسک انجام می‌شود.
3. هنگام شروع، وضعیت «در حال انجام» و پس از عبور از معیار پذیرش، وضعیت «انجام‌شده» می‌شود. تسک دارای خطا یا نقص، «انجام‌شده» علامت نمی‌خورد.
4. پس از هر تسک، گزارش شامل فایل‌های تغییرکرده، کار انجام‌شده، دستورهای تست و نتیجهٔ آن‌ها، و موارد باقی‌مانده یا مسدودکننده ارائه می‌شود.
5. وضعیت‌ها: «باقی‌مانده»، «در حال انجام»، «انجام‌شده» و «مسدود».
6. تست دیتابیس روی PostgreSQL واقعی اجرا می‌شود. فقط کلاینت پیام‌رسان در تست‌های خودکار با Fake/Spy جایگزین می‌شود.
7. هیچ Token، Secret یا مقدار واقعی محیطی در Git ثبت نمی‌شود. Redis، Celery، RabbitMQ، Docker و وابستگی پایتون جدید اضافه نمی‌شود.

### برنامهٔ تسک‌ها

| شماره | روز | تسک | خروجی و معیار پذیرش | وابستگی | وضعیت |
|---|---:|---|---|---|---|
| RB-01 | ۱ | Baseline و تنظیمات اولیه | اجرای تست‌های فعلی و ثبت نقطهٔ شروع؛ افزودن تنظیمات ربات و نمونه‌های env بدون Secret؛ آماده‌سازی قراردادهای ماژول و عبور تست‌های موجود | ندارد | انجام‌شده |
| RB-02 | ۱ | Migration، مدل‌ها و Repositoryهای ربات | ساخت پنج جدول ربات، گسترش `source` و `actor_type`، قیود و ایندکس‌ها؛ اجرای موفق Migration روی PostgreSQL خالی و تست مدل‌ها | RB-01 | انجام‌شده |
| RB-03 | ۱ | قرارداد Actor و خواندن اطلاعات مهمان | پیاده‌سازی `GuestActorContext` و Refactor پروفایل، ثبت‌نام‌ها، کیف پول و جزئیات مالی بر اساس `owner_guest_id` با حفظ کامل قرارداد وب | RB-02 | انجام‌شده |
| RB-04 | ۱ | Refactor ثبت رسید | پشتیبانی `bot_guest` و `source` بدون نیاز به `guest_accounts`؛ حفظ Hash و Idempotency وب؛ عبور تست مهمان بدون حساب وب و تست‌های رسید فعلی | RB-03 | انجام‌شده |
| RB-05 | ۱ | Refactor تسویهٔ مهمان | پشتیبانی `bot_guest` با همان ترتیب قفل و سازگاری کلیدهای وب؛ عبور تست تسویه، مالکیت و Race | RB-03 | انجام‌شده |
| RB-06 | ۱ | ثبت‌نام Source دار و Outbox تجمیعی | تراکنش بیرونی و SAVEPOINT برای اعضا؛ عدم بازنویسی نام مخاطب؛ اعلان فقط برای اعضای جدید و عدم اعلان Admin؛ تست Retry، Rollback و خطای یک عضو | RB-02 | انجام‌شده |
| RB-07 | ۱ | اتصال بررسی رسید به Outbox | Skip اعلان‌های Pending، درج Clear برای پیام‌های Sent و اطلاع مهمان در همان تراکنش بررسی؛ تست شارژ یک‌باره و رفتار دکمهٔ جامانده | RB-02 | انجام‌شده |
| RB-08 | ۱ | ابطال دسترسی و حذف امن مخاطب | ابطال Link/Token هنگام غیرفعال‌شدن کاربر یا حساب مهمان؛ کنترل `bot_links` و `bot_link_tokens` در حذف امن؛ عبور تست‌های Regression | RB-02 | انجام‌شده |
| RB-09 | ۲ | سرویس اتصال و قطع اتصال حساب | توکن/کد یک‌بارمصرف، Share Contact، جایگزینی کنترل‌شده، Unlink و نقش دوگانه؛ Rate Limit پایدار کد بله و تست قوانین جدول اتصال | RB-02 | انجام‌شده |
| RB-10 | ۲ | APIهای مدیریت Bot Link | مسیرهای مهمان، کارمند و مدیریت اتصال مخاطب با Cookie/CSRF/Origin و Audit؛ تست مجوز، انقضا، جایگزینی و قطع مدیریتی | RB-09 | انجام‌شده |
| RB-11 | ۲ | Notification Service و Dispatcher | Dedup، کنترل زندهٔ گیرنده، Retry/Backoff، Recovery، Best-Effort Clear و CLI؛ تست Crash، خطاهای موقت/دائمی و Unlink | RB-06، RB-07 | انجام‌شده |
| RB-12 | ۲ | قرارداد پیام‌رسان و کلاینت تلگرام | NormalizedUpdate و کلاینت ارسال/ویرایش/دریافت فایل با Timeout و پروکسی HTTP/HTTPS؛ تست با Fake HTTP و بدون تماس واقعی | RB-01 | انجام‌شده |
| RB-13 | ۲ | فاز صفر و Adapter بله | اجرای پنج آزمایش واقعی بله و ثبت نتیجه؛ پیاده‌سازی Adapter متناسب با Deep Link یا کد امن، Share Contact امن یا Fallback و Webhook Secret | RB-09 | انجام‌شده |
| RB-14 | ۲ | Router، Dedup و Webhook بله | Dedup سه‌مرحله‌ای، `UpdateResult`، فیلتر چت خصوصی و حفاظت از Secret در Nginx/Uvicorn؛ تست Duplicate، خطای موقت و Payload خراب | RB-09، RB-13 | انجام‌شده |
| RB-15 | ۲ | Long Polling تلگرام | Advisory Lock، اجرای ترتیبی، Offset ایمن، Backoff و Graceful Shutdown؛ تست Restart روی `processing` و عدم گم‌شدن Update | RB-12، RB-14 | انجام‌شده |
| RB-16 | ۲ | FSM، کیبوردها و پیام‌ها | قفل چت، `flow_nonce`، انقضا، پیام‌های فارسی و کیبوردها؛ حفظ شمارندهٔ کد پس از Cancel/Reset و تست دو Update هم‌زمان | RB-09، RB-14 | انجام‌شده |
| RB-17 | ۳ | Handlerهای Start، Link و Unlink | پشتیبانی دو پلتفرم، نقش دوگانه، لینک/کد، Share Contact و قطع اتصال؛ تست کامل جریان‌ها در Router | RB-13، RB-16 | انجام‌شده |
| RB-18 | ۳ | مشاهدهٔ رویداد و ثبت‌نام ربات | ثبت‌نام فردی/گروهی تا ۱۰ نفر با مرور، ویرایش و انصراف؛ Idempotency با Nonce و تست End-to-End Handler | RB-06، RB-16 | انجام‌شده |
| RB-19 | ۳ | ثبت رسید ربات و دریافت امن فایل | انتخاب رویداد، نمایش کارت، دریافت مبلغ و مدرک، Magic Bytes و ذخیرهٔ خصوصی؛ تست حجم/قالب، Cleanup و Retry | RB-04، RB-12، RB-16 | انجام‌شده |
| RB-20 | ۳ | تأیید و رد رسید در ربات | دلیل اختیاری، کنترل مجوز زنده و Best-Effort Clear؛ تست Race وب/ربات، شارژ یک‌باره و دکمهٔ قدیمی | RB-07، RB-16 | انجام‌شده |
| RB-21 | ۳ | وضعیت مالی و تسویه در ربات | نمایش بدهی و موجودی و تسویهٔ دقیق `min(debt, balance)` با Nonce؛ تست کلیک تکراری، مالکیت و موجودی صفر | RB-05، RB-16 | انجام‌شده |
| RB-22 | ۳ | تغییرات Frontend | کارت اتصال در `/account` و `/panel`، مدیریت اتصال در `/panel/guests/[id]` و نشانگر منبع ثبت‌نام/رسید؛ عبور Typecheck و تست Frontend | RB-10 | انجام‌شده |
| RB-23 | ۳ | استقرار و بهره‌برداری | فایل‌های systemd برای Poller/Dispatch/Cleanup، تنظیم Nginx و Rate Limit و راهنمای اجرا بدون ثبت Secret؛ بررسی Syntax فایل‌ها | RB-14، RB-15 | انجام‌شده |
| RB-24 | ۳ | یکپارچه‌سازی و پذیرش نهایی | تکمیل تست‌های هم‌زمانی، Migration از صفر، Smoke لوکال، اجرای `ruff`، تمام `pytest`ها، Typecheck، تست و Build فرانت‌اند و گزارش محدودیت Smoke واقعی پیام‌رسان‌ها | RB-17 تا RB-23 | انجام‌شده |

### تقسیم روزها

- **روز ۱ — هسته و سازگاری:** RB-01 تا RB-08؛ Migration، Refactorهای مالی، ثبت‌نام و ابطال دسترسی.
- **روز ۲ — زیرساخت ربات:** RB-09 تا RB-16؛ اتصال حساب، Outbox، Adapterها، Webhook، Poller و FSM.
- **روز ۳ — جریان‌های کاربر و پذیرش:** RB-17 تا RB-24؛ Handlerها، Frontend، استقرار و تست نهایی.

### پیش‌نیاز بیرونی

- توکن تست بله برای RB-13 باید در دسترس باشد؛ در غیر این صورت نتیجهٔ فاز صفر و Adapter نهایی بله قابل تأیید نیست.
- برای Smoke واقعی تلگرام در RB-24 به توکن تست تلگرام نیاز است. تست‌های خودکار بدون توکن و با Fake Client انجام می‌شوند، اما نبود توکن برای Smoke واقعی صریح گزارش می‌شود.

### گزارش تکمیل اسپرینت

پس از RB-24، تعداد تسک‌های انجام‌شده/مسدود، نتیجهٔ تست‌های نهایی، محدودیت‌های باقی‌مانده و آمادگی انتقال تغییرات به شاخهٔ Git گزارش می‌شود.

### گزارش‌های تسک‌ها

#### RB-01 — انجام‌شده

- Baseline ثبت شد: Ruff و Typecheck موفق، تست Frontend با ۴ مورد موفق و Baseline Backend پس از راه‌اندازی PostgreSQL محلی با ۹۰ مورد موفق اجرا شد.
- تنظیمات تلگرام و بله با مقادیر غیرفعال پیش‌فرض، `SecretStr`، اعتبارسنجی Credentialها، پروکسی فقط HTTP/HTTPS و بررسی URL عمومی Webhook به `backend/app/core/config.py` اضافه شد.
- نمونه‌های بدون Secret در `backend/.env.example` و `deploy/env.example` اضافه شد.
- بستهٔ اولیهٔ `app.bot` با نوع `Platform` و زیربسته‌های `clients` و `handlers` ایجاد شد.
- هفت تست تنظیمات ربات در `backend/tests/test_bot_config.py` اضافه شد.
- بررسی نهایی: `ruff check .` موفق؛ `pytest -q` با نتیجهٔ **۹۷ مورد موفق**؛ `npm run typecheck` موفق؛ `npm test` با **۴ مورد موفق**.
- هیچ Commit یا تغییر Git انجام نشد. تغییرات فقط در Working Tree لوکال قرار دارند.

#### RB-02 — انجام‌شده

- Migration جدید `backend/alembic/versions/b7d2f4a91c30_bot_registration_schema.py` روی Head قبلی `a7b61c4d92e0` ساخته شد؛ Head فعلی `b7d2f4a91c30` است.
- پنج جدول `bot_links`، `bot_link_tokens`، `bot_conversations`، `bot_processed_updates` و `bot_outbox` با قیود، FKها، JSONB، ستون‌های مستقل Rate Limit و ایندکس‌های طرح v4 ایجاد شدند. سه Partial Unique Index اتصال فعال و ایندکس‌های Outbox/Update نیز تست شدند.
- مقادیر `telegram` و `bale` به `registrations.source` اضافه شد؛ `payment_submissions.source` با پیش‌فرض `web` و Check مربوط ساخته شد؛ `bot_guest` به Checkهای `wallet_transactions.actor_type` و `audit_logs.actor_type` اضافه شد. `idempotency_requests` بدون Check جدید باقی ماند.
- مدل‌های ربات در `backend/app/models/bot.py` و Exportها در `backend/app/models/__init__.py` اضافه شد؛ مدل‌های دامنه در `backend/app/models/domain.py` هم‌راستا شدند.
- Repositoryهای پایهٔ دریافت، جست‌وجوی اتصال فعال، Token، Conversation، Update و Outbox به همراه قفل اختیاری `FOR UPDATE` در `backend/app/repositories/bot.py` اضافه شدند؛ منطق Dedup و Dispatcher برای تسک‌های بعد باقی مانده است.
- چهار تست PostgreSQL واقعی در `backend/tests/test_bot_schema.py` اضافه شد. تست Migration از Schema خالی در `backend/tests/test_domain.py` و Head مورد انتظار در `backend/tests/test_health.py` به‌روزرسانی شد.
- بررسی نهایی: `ruff check .` موفق؛ `alembic heads` فقط `b7d2f4a91c30 (head)` را نشان داد؛ Migration از Schema خالی و تست‌های هدفمند **۵ مورد موفق**؛ Regression کامل `pytest -q` با نتیجهٔ **۱۰۱ مورد موفق**. فقط Warning قدیمی FastAPI TestClient باقی است.
- `git diff --check` خطای Whitespace نداشت و فایل جانبی تولیدشدهٔ تازه‌ای دیده نشد. هیچ Commit، Branch یا Push انجام نشد.

#### RB-03 — انجام‌شده

- قرارداد immutable `GuestActorContext` در `backend/app/services/actor.py` با تفکیک `owner_guest_id`، نوع و شناسهٔ Actor، کانال، شناسهٔ حساب وب و فرادادهٔ اتصال ربات پیاده‌سازی شد.
- سازنده‌های زمینهٔ وب و ربات اضافه شدند. مسیر وب همچنان `actor_id=guest_accounts.id` دارد و مسیر ربات از `guests.id` و `bot_link` استفاده می‌کند؛ `audit_metadata()` نیز فرادادهٔ کانال و ربات را تولید می‌کند.
- Dependency جدید `require_guest_context` در `backend/app/api/dependencies.py` حساب مهمان فعال را به زمینهٔ وب تبدیل می‌کند و در زنجیرهٔ `require_active_guest` باقی می‌ماند.
- Endpointهای خواندن پروفایل، ثبت‌نام‌ها، کیف پول، تراکنش‌ها و جزئیات مالی در `backend/app/api/me.py` اکنون فقط `owner_guest_id` را به سرویس‌ها می‌دهند.
- توابع `backend/app/services/guest_portal.py` به جای Actor و جست‌وجوی `guest_accounts`، مستقیماً `guest_id: int` می‌پذیرند و برای وب و ربات مشترک هستند. رفتار و Schema پاسخ وب تغییری نکرده است.
- دو تست در `backend/tests/test_bot_actor.py` برای حفظ هویت وب/ربات، فرادادهٔ Audit و خواندن دادهٔ مالک بدون حساب وب و جداسازی دادهٔ مهمان دیگر اضافه شد. Guard جدید در `backend/tests/test_security_review.py` ثبت شد.
- بررسی نهایی: تست‌های هدفمند **۳ مورد موفق**؛ `ruff check .` موفق؛ Regression کامل `pytest -q` با نتیجهٔ **۱۰۳ مورد موفق**. فقط Warning قدیمی FastAPI TestClient باقی است.
- تغییر ثبت رسید و تسویه مطابق برنامه به RB-04 و RB-05 موکول شده است. `git diff --check` خطای Whitespace نداشت؛ هیچ Commit، Branch یا Push انجام نشد.

#### RB-04 — انجام‌شده

- تابع `submit` در `backend/app/services/payments.py` اکنون `GuestActorContext` و پارامتر `source: Literal['web','telegram','bale'] = 'web'` می‌پذیرد.
- مالکیت رسید و کنترل ثبت‌نام رویداد با `owner_guest_id` انجام می‌شود و جست‌وجوی اجباری `guest_accounts` از Effect حذف شده است؛ بنابراین مهمان ربات بدون حساب وب می‌تواند رسید مستقل و رویدادی ثبت کند.
- رکورد رسید `source` واقعی را ذخیره می‌کند. Audit و `idempotency_requests` از `actor_type`/`actor_id` زمینه استفاده می‌کنند و فرادادهٔ کانال و اتصال ربات در Audit ثبت می‌شود.
- سازگاری وب حفظ شد: Hash رسید همچنان `SHA256(guest_account.id + ':' + key)` و Actor وب همان `guest/guest_account.id` است. Payload مربوط به Request Hash نیز تغییر نکرده است.
- تابع `list_mine` بر اساس `owner_guest_id` کار می‌کند و Endpointهای ثبت/فهرست رسید در `backend/app/api/me.py` از `require_guest_context` استفاده می‌کنند. پایپ‌لاین اعتبارسنجی تصویر وب دست‌نخورده مانده است.
- دو تست در `backend/tests/test_bot_payments.py` برای ثبت مستقل/رویدادی و Replay مهمان ربات بدون حساب وب، Source و Audit ربات، و سازگاری دقیق Hash و Actor وب اضافه شد.
- بررسی نهایی: تست‌های هدفمند رسید وب/ربات **۷ مورد موفق**؛ `ruff check .` موفق؛ Regression کامل `pytest -q` با نتیجهٔ **۱۰۵ مورد موفق**. فقط Warning قدیمی FastAPI TestClient باقی است.
- `git diff --check` خطای Whitespace نداشت. هیچ Commit، Branch یا Push انجام نشد.

#### RB-05 — انجام‌شده

- تابع `settle_registration` در `backend/app/services/settlements.py` اکنون هم `Actor` مدیر/دبیر و هم `GuestActorContext` مهمان وب/ربات را می‌پذیرد؛ رفتار سایر عملیات مالی Admin تغییری نکرده است.
- مالکیت ثبت‌نام برای `GuestActorContext` با `owner_guest_id` کنترل می‌شود و مهمان ربات بدون `guest_accounts` می‌تواند تسویه کند. دسترسی به ثبت‌نام مهمان دیگر با `registration_not_found` رد می‌شود.
- ترتیب قفل `lock_registration_wallet` یعنی Event → Registration → Wallet بدون تغییر حفظ شد. Race با دو Session واقعی PostgreSQL تست شد و فقط یکی از دو تسویهٔ رقابتی موجودی را مصرف کرد.
- تراکنش، Audit و `idempotency_requests` از نوع و شناسهٔ Actor زمینه استفاده می‌کنند و فرادادهٔ کانال/اتصال ربات در Audit ثبت می‌شود.
- سازگاری کلیدهای وب حفظ شد: `settlement:SHA256('guest:{guest_account.id}:{key}')` و Actor وب همان `guest/guest_account.id` است. Endpoint تسویهٔ مهمان در `backend/app/api/me.py` به `require_guest_context` منتقل شد.
- سه تست در `backend/tests/test_bot_settlements.py` برای تسویه و Replay ربات، مالکیت، Race و سازگاری دقیق کلید و Actor وب اضافه شد.
- بررسی نهایی: تست‌های هدفمند تسویه و Race **۱۵ مورد موفق**؛ `ruff check .` موفق؛ Regression کامل `pytest -q` پس از اجرای مجدد با نتیجهٔ **۱۰۸ مورد موفق**. فقط Warning قدیمی FastAPI TestClient باقی است.
- `git diff --check` خطای Whitespace نداشت. هیچ Commit، Branch یا Push انجام نشد.

#### RB-06 — انجام‌شده

- `backend/app/services/registrations.py` بازنویسی تراکنشی شد: رویداد یک‌بار با `FOR UPDATE` قفل می‌شود، همهٔ اعضا در یک تراکنش بیرونی و هر عضو در SAVEPOINT مستقل پردازش می‌شوند و فقط یک Commit نهایی وجود دارد.
- `register_one` پارامتر صریح `source` با مقادیر `public/admin/telegram/bale` و `register_public` پارامترهای `source` و `batch_id` پذیرش می‌کند. فرم عمومی به‌صورت پیش‌فرض `public` و UUID تازه استفاده می‌کند و ربات می‌تواند `batch_id` پایدار بدهد.
- ساخت مخاطب و کیف پول اتمیک باقی ماند؛ مخاطب موجود با شمارهٔ نرمال‌شده استفاده می‌شود و نام/نام خانوادگی قبلی بازنویسی نمی‌شود. رویداد تاریخی/آرشیوشده برای مسیر عمومی و ربات رد می‌شود.
- سرویس `backend/app/services/bot_notifications.py` برای هر اتصال فعال مدیر کل یا دبیر فعال منتسب، یک Outbox تجمیعی با `dedup_key=reg_batch:{batch_id}:{bot_link.id}` در همان تراکنش درج می‌کند. Payload فقط اعضای تازهٔ موفق، Source، اطلاعات رویداد و مجموع ثبت‌نام‌های فعال جدید را دارد.
- گیرندگان غیرفعال، دبیر غیرمنتسب و اتصال Revoked حذف می‌شوند؛ نقش دوگانهٔ مدیر/دبیر روی هر Link فقط یک رکورد دارد. ثبت‌نام `admin` هیچ Outbox تولید نمی‌کند.
- پنج تست در `backend/tests/test_bot_registrations.py` اضافه شد: سناریوی گروهی برای هر سه Source، خطای مستقل عضو، Retry با Batch ثابت، حفظ نام، گیرندگان، عدم اعلان Admin و Rollback کامل Batch هنگام خطای Outbox.
- بررسی نهایی: تست‌های هدفمند ثبت‌نام **۱۲ مورد موفق**؛ `ruff check .` موفق؛ Regression کامل در پس‌زمینه با نتیجهٔ **۱۱۳ مورد موفق** پایان یافت. فقط Warning قدیمی FastAPI TestClient باقی است.
- `git diff --check` خطای Whitespace نداشت و فایل جانبی تازه‌ای از تست‌ها ایجاد نشد. هیچ Commit، Branch یا Push انجام نشد.

#### RB-07 — انجام‌شده

- کوئری‌های `active_guest_links` (لینک‌های فعال مهمان با کنترل `revoked_at IS NULL` و فعال‌بودن `guest_accounts` در صورت وجود) و `payment_submitted_outboxes` (واکشی و قفل `FOR UPDATE` رکوردهای `pending`/`sent` مربوط به یک رسید در `bot_outbox`) به `backend/app/repositories/bot.py` اضافه شد.
- تابع `queue_payment_reviewed` در `backend/app/services/bot_notifications.py` پیاده‌سازی شد: اعلان‌های `payment_submitted` در وضعیت `pending` به `skipped` تغییر می‌کنند، برای اعلان‌های `sent` دارای `sent_message_id` یک رکورد `payment_buttons_clear` با `parent_outbox_id` و `dedup_key` یکتا (`pay_clear:{payment_id}:{row_id}`) درج می‌شود (بدون دست‌زدن به `processing` یا `sent` فاقد `sent_message_id`)، و برای هر اتصال فعال مهمان یک رکورد `payment_reviewed` با `dedup_key=pay_reviewed:{payment_id}:{link_id}` (شامل وضعیت نهایی، مبلغ، کد پیگیری، اطلاعات رویداد، دلیل رد در صورت ثبت و موجودی جدید کیف پول هنگام تأیید) ثبت می‌شود.
- تابع `review_payment` در `backend/app/services/payment_review.py` با حفظ کامل امضای فعلی (`approve: bool`, `reason: str | None`) درون همان تراکنش اتمیک پس از قفل رسید، ثبت نتیجه/شارژ کیف پول و Audit Log، تابع `queue_payment_reviewed` را صدا می‌زند.
- پنج تست PostgreSQL واقعی در `backend/tests/test_bot_payment_review.py` اضافه شد: تبدیل `pending` به `skipped` و درج `payment_buttons_clear`/`payment_reviewed` برای تأیید و Replay یکتا، رد رسید همراه با دلیل و حذف مهمان دارای `guest_account` غیرفعال، رفتار دکمهٔ جامانده بدون شارژ یا Outbox تکراری، مسابقهٔ هم‌زمان وب و ربات (دقیقاً یک شارژ `topup` و یک سری Outbox)، و Rollback کامل تراکنش در صورت خطای Outbox.
- بررسی نهایی: `ruff check backend` موفق؛ تست‌های هدفمند بررسی رسید (`tests/test_bot_payment_review.py` و `tests/test_payment_review.py`) **۸ مورد موفق**؛ Regression کامل `pytest -q` روی PostgreSQL با نتیجهٔ **۱۱۸ مورد موفق** پایان یافت. فقط Warning قدیمی FastAPI TestClient باقی است.
- هیچ Commit، Branch یا Push انجام نشد. تغییرات فقط در Working Tree لوکال قرار دارند.

#### RB-08 — انجام‌شده

- توابع Repository ابطال فوری در `backend/app/repositories/bot.py` اضافه شد: `revoke_active_user_links`، `revoke_unused_user_tokens`، `revoke_active_guest_links` و `revoke_unused_guest_tokens` (با قفل `FOR UPDATE` روی اتصال‌های فعال و بدون دست‌زدن به توکن‌های قبلاً مصرف‌شده یا سایر کاربران).
- ماژول `backend/app/services/bot_links.py` با توابع `revoke_user_bot_access` و `revoke_guest_bot_access` ایجاد شد که ضمن ابطال فوری `bot_links` و `bot_link_tokens` استفاده‌نشده، برای هر اتصال ابطال‌شده رویداد `bot_link.revoked` با فرادادهٔ کانال و دلیل در `audit_logs` ثبت می‌کند.
- در `backend/app/services/management.py` (`update_secretary`) هنگام تنظیم `is_active=False`، ابطال فوری `bot_links` و `bot_link_tokens` کاربر در همان تراکنش انجام می‌شود (تغییر رمز عبور به‌تنهایی فقط نشست وب را باطل می‌کند).
- در `backend/app/services/auth.py` تابع تراکنشی `set_guest_account_active` اضافه شد که هنگام غیرفعال‌سازی `guest_accounts.is_active=False`، نشست‌های وب، `bot_links` فعال و `bot_link_tokens` استفاده‌نشدهٔ آن مهمان را در همان تراکنش باطل می‌کند. همچنین تابع `active_bot_guest_context` در `backend/app/services/actor.py` افزوده شد تا پیش از ساخت زمینهٔ ربات، هم اتصال فعال و هم فعال‌بودن `guest_accounts` (در صورت وجود) را کنترل کند.
- در `backend/app/repositories/guests.py` (`guest_has_history`) بررسی صریح هر دو جدول `bot_links` و `bot_link_tokens` (حتی رکوردهای قطع‌شده، منقضی یا مصرف‌شده) اضافه شد تا حذف امن مخاطب (`DELETE /api/admin/guests/{id}`) با خطای کنترل‌شدهٔ `409 guest_has_history` رد شود و به خطای FK نرسد.
- سه تست PostgreSQL واقعی در `backend/tests/test_bot_access_revocation.py` اضافه شد: ابطال اتمیک لینک/توکن دبیر همراه حفظ نقش دوگانه و Rollback، ابطال اتمیک حساب مهمان و کنترل `active_bot_guest_context`، و رد حذف امن مخاطب در وجود هر نوع `bot_links` یا صرفاً `bot_link_tokens` (منقضی/مصرف‌شده/ابطال‌شده) در کنار حذف موفق مخاطب بدون سابقه.
- بررسی نهایی: `ruff check backend` موفق؛ تست‌های هدفمند (`test_bot_access_revocation.py`، `test_guests.py`، `test_management.py`، `test_security_review.py` و `test_bot_actor.py`) **۱۲ مورد موفق**؛ Regression کامل `pytest -q` روی PostgreSQL با نتیجهٔ **۱۲۱ مورد موفق** پایان یافت. فقط Warning قدیمی FastAPI TestClient باقی است.
- هیچ Commit، Branch یا Push انجام نشد. تغییرات فقط در Working Tree لوکال قرار دارند.

#### RB-09 — انجام‌شده

- کوئری‌های Repository اتصال و گفتگو در `backend/app/repositories/bot.py` اضافه شد: فهرست لینک‌های فعال مهمان/کارمند/کاربر پیام‌رسان (`active_links_for_guest`، `active_links_for_user`، `active_links_for_platform_user`)، ابطال توکن‌های استفاده‌نشده به تفکیک پلتفرم، `ensure_conversation_for_update` (با `ON CONFLICT DO NOTHING` + `FOR UPDATE`) و `reset_conversation_flow` که صرفاً فیلدهای FSM را ریست می‌کند و شمارنده‌های Rate Limit کد را دست‌نخورده نگه می‌دارد.
- سرویس کامل اتصال و قطع اتصال حساب در `backend/app/services/bot_links.py` پیاده‌سازی شد:
  - صدور توکن یک‌بارمصرف با `SHA-256` و ابطال خودکار توکن‌های استفاده‌نشدهٔ قبلی همان `(platform, actor_type, id)` (اعتبار ۱۰ دقیقه برای خودخدمت وب و ۲۴ ساعت برای صدور مدیریتی مهمان) و تولید کد کوتاه ۸ کاراکتری بله از الفبای ۳۲ حرفی خوانا (۴۰ بیت آنتروپی، اعتبار ۱۰ دقیقه) بدون ذخیره یا لاگ‌کردن مقدار خام توکن.
  - مصرف اتمیک توکن و کد با `SELECT ... FOR UPDATE` و اجرای دقیق قوانین جدول ۵.۱: اتصال تازه، حالت Idempotent برای همان اکانت پیام‌رسان، **جایگزینی کنترل‌شده** (ابطال اتصال قبلی با `revoked_reason='replaced'` + Flush پیش از درج اتصال تازه در همان تراکنش)، رد تغییر مالکیت ضمنی اکانت پیام‌رسان متصل به شخص دیگر (`platform_account_already_linked`)، و بررسی فعال‌بودن `users.is_active` و `guest_accounts.is_active`.
  - پیاده‌سازی `link_guest_by_share_contact` با کنترل قطعی `contact_user_id == platform_user_id`، نرمال‌سازی فرمت‌های شماره موبایل پیام‌رسان (`989...` / `+98...` / فارسی)، رد بازنویسی پروفایل قبلاً متصل به اکانت دیگر (`profile_already_linked`)، عدم ساخت خودکار پروفایل برای شمارهٔ ناشناس (`guest_not_found`) و تابع اتمیک `create_and_link_new_guest` پس از تأیید کاربر.
  - پیاده‌سازی `consume_link_code` با Rate Limit پایدار ۵ تلاش ناموفق در ۱۵ دقیقه روی `bot_conversations.link_code_failed_attempts` و `link_code_window_started_at` (مقاوم در برابر Cancel/Reset/انقضای گفتگو).
  - پیاده‌سازی نقش دوگانه (`get_platform_user_links`) و قطع اتصال مستقل (`unlink_by_platform_user`، `unlink_guest_platform` شامل `admin_revoked` با ابطال توکن‌های معوق، و `unlink_user_platform`) همراه ثبت کامل `AuditLog`.
- چهار تست جامع PostgreSQL واقعی در `backend/tests/test_bot_links.py` اضافه شد: قوانین کامل Share Contact و ساخت مهمان جدید، صدور/انقضا/جایگزینی/رقابت هم‌زمان مصرف توکن با دو Session مستقل، نقش دوگانه و قطع اتصال مجزا/مدیریتی، و قالب کد بله همراه Rate Limit پایدار و ریست پس از ۱۵ دقیقه.
- بررسی نهایی: `ruff check backend` موفق؛ تست‌های هدفمند (`tests/test_bot_links.py` و `tests/test_bot_access_revocation.py`) **۷ مورد موفق**؛ Regression کامل `pytest -q` روی PostgreSQL با نتیجهٔ **۱۲۵ مورد موفق** پایان یافت. فقط Warning قدیمی FastAPI TestClient باقی است.
- هیچ Commit، Branch یا Push انجام نشد. تغییرات فقط در Working Tree لوکال قرار دارند.

#### RB-10 — انجام‌شده

- Schema ورودی سخت‌گیرانهٔ `BotLinkTokenRequest` (شامل `platform` و پشتیبانی `short_code` صرفاً برای بله) در `backend/app/schemas/bot_links.py` ایجاد شد.
- مسیرهای مدیریت کارمند و مخاطب در `backend/app/api/admin/bot_links.py` پیاده‌سازی و در `backend/app/main.py` ثبت شدند:
  - خودخدمت کارمند: `GET /api/admin/me/bot-links`، `POST /api/admin/me/bot-links/tokens` (اعتبار ۱۰ دقیقه، هدر `Cache-Control: no-store`) و `DELETE /api/admin/me/bot-links/{platform}`.
  - مدیریت اتصال مهمان توسط دبیر فعال یا مدیر کل: `GET /api/admin/guests/{guest_id}/bot-links`، `POST /api/admin/guests/{guest_id}/bot-link-tokens` (اعتبار ۲۴ ساعت و نمایش یک‌باره با `Cache-Control: no-store`) و `DELETE /api/admin/guests/{guest_id}/bot-links/{platform}` (قطع فوری با `revoked_reason='admin_revoked'`، ابطال توکن‌های معوق و ثبت Audit Log).
- مسیرهای خودخدمت مهمان در `backend/app/api/me.py` اضافه شدند: `GET /api/me/bot-links`، `POST /api/me/bot-links/tokens` (اعتبار ۱۰ دقیقه، هدر `Cache-Control: no-store`) و `DELETE /api/me/bot-links/{platform}`. همچنین در `require_guest_context` (`backend/app/api/dependencies.py`) مشابه `current_actor` پس از ساخت زمینهٔ immutable یک `session.rollback()` برای بستن تراکنش خواندنی اضافه شد.
- تمام مسیرها دارای گارد احراز هویت Cookie و مسیرهای `POST`/`DELETE` دارای گاردهای `require_browser_origin` و `require_csrf` هستند (تأییدشده در `test_security_review.py`) و توکن خام در `audit_logs` ثبت نمی‌شود.
- دو تست کامل HTTP + PostgreSQL در `backend/tests/test_bot_link_api.py` اضافه شد: کنترل مجوز/نقش، CSRF/Origin، صدور توکن ۱۰ دقیقه‌ای و ۲۴ ساعته و کد کوتاه بله، انقضا، جایگزینی کنترل‌شده، قطع اتصال خودخدمت و قطع مدیریتی همراه با Audit و مسدودسازی دبیر غیرفعال.
- بررسی نهایی: `ruff check backend` موفق؛ تست‌های هدفمند (`tests/test_bot_link_api.py`، `tests/test_security_review.py` و `tests/test_bot_links.py`) **۹ مورد موفق**؛ Regression کامل `pytest -q` روی PostgreSQL با نتیجهٔ **۱۲۷ مورد موفق** پایان یافت. فقط Warning قدیمی FastAPI TestClient باقی است.
- هیچ Commit، Branch یا Push انجام نشد. تغییرات فقط در Working Tree لوکال قرار دارند.

#### RB-11 — انجام‌شده

- قرارداد پایهٔ ارسال پیام‌رسان (`BotDeliveryClient` و `BotDeliveryError` با تفکیک خطای موقت/دائمی و `retry_after_seconds`) در `backend/app/bot/clients/base.py` تعریف شد.
- توابع Repository مربوط به Outbox و پاک‌سازی در `backend/app/repositories/bot.py` اضافه شدند: `outbox_for_update`، `insert_outbox_if_absent` (با `ON CONFLICT DO NOTHING` روی `dedup_key`)، `claim_pending_outbox` (`FOR UPDATE SKIP LOCKED` با انتقال اتمیک به `processing`)، `recover_stuck_outbox` (بازیابی `processing` قدیمی‌تر از ۲ دقیقه) و `cleanup_bot_tables` (حفظ آخرین `update_id` نهایی تلگرام، حفظ ردیف‌های دارای پنجرهٔ فعال ۱۵ دقیقه‌ای کد بله، حذف ایمن والد/فرزند `sent`/`skipped` قدیمی‌تر از ۳۰ روز و حفظ ردیف‌های `dead`).
- تابع `queue_payment_submitted` به `backend/app/services/bot_notifications.py` اضافه و درون تراکنش ثبت رسید رویدادی در `backend/app/services/payments.py` متصل شد (با `dedup_key=pay_sub:{payment_id}:{link_id}`، بدون ارسال برای رسیدهای مستقل `event_id=None` و یکتاسازی مدیر کل/دبیر روی هر `bot_link.id`).
- سرویس Dispatcher در `backend/app/bot/dispatcher.py` پیاده‌سازی شد:
  - الگوی ۳ تراکنش کوتاه (Claim → اعتبارسنجی زنده → ثبت نتیجه) بدون باز نگه داشتن اتصال دیتابیس حین فراخوانی HTTP؛
  - کنترل زندهٔ گیرنده پیش از ارسال (`bot_links.revoked_at`، `users.is_active`، نقش `super_admin` یا `event_secretaries` برای اعلان‌های رویدادی، `guest_accounts.is_active` برای مهمان، و وضعیت `pending` رسید برای `payment_submitted`) با انتقال خودکار به `skipped`؛
  - ارسال متن فارسی و عکس رسید همراه دکمه‌های شیشه‌ای بررسی (`pr:ok:{id}` و `pr:no:{id}`) و ذخیرهٔ `sent_message_id`؛
  - پوشش پنجرهٔ میلی‌ثانیه‌ای `processing`: در صورت بررسی‌شدن رسید حین ارسال HTTP، درج اتمیک و اجرای فوری Best-Effort `payment_buttons_clear`؛
  - سیاست دقیق Retry/Backoff (۵ تلاش شامل فواصل ۱، ۳، ۱۰، ۳۰ دقیقه و انتقال به `dead` پس از شکست پنجم؛ انتقال فوری خطاهای دائمی مانند `403` به `dead`؛ مدیریت Best-Effort خطای دائمی روی `payment_buttons_clear` به‌صورت `skipped`).
- ماژول CLI در `backend/app/bot/cli.py` با زیرفرمان‌های عملیاتی `dispatch-once` و `cleanup` ایجاد و فراخوانی غیرمسدودکنندهٔ `schedule_outbox_dispatch` از طریق `BackgroundTasks` به مسیرهای وب (`public.py`، `me.py` و `admin/payments.py`) اضافه شد.
- پنج تست جامع PostgreSQL واقعی با `SpyBotClient` در `backend/tests/test_bot_dispatcher.py` اضافه شد: ارسال عکس/متن رسید و پاک‌سازی دکمه‌ها پس از تأیید، کنترل زندهٔ گیرنده (Unlink/غیرفعال‌سازی/لغو انتساب/بررسی قبلی)، فواصل دقیق Retry/Backoff و خطای دائمی و بازیابی Crash (`processing` > ۲ دقیقه)، پنجرهٔ میلی‌ثانیه‌ای بررسی حین ارسال HTTP، و پاک‌سازی دوره‌ای + CLI.
- بررسی نهایی: `ruff check backend` موفق؛ تست‌های هدفمند (`test_bot_dispatcher.py`، `test_bot_payment_review.py`، `test_bot_registrations.py`، `test_bot_payments.py`) **۱۷ مورد موفق**؛ Regression کامل `pytest -q` روی PostgreSQL با نتیجهٔ **۱۳۲ مورد موفق** پایان یافت. فقط Warning قدیمی FastAPI TestClient باقی است.
- هیچ Commit، Branch یا Push انجام نشد. تغییرات فقط در Working Tree لوکال قرار دارند.

#### RB-12 — انجام‌شده

- قرارداد یکپارچهٔ پیام‌رسان‌ها در `backend/app/bot/clients/base.py` تکمیل شد: مدل‌های immutable شامل `NormalizedUpdate`، `ContactPayload`، `FileAttachment`، خطای تخصصی `BotFileTooLargeError`، پروتکل `BotPlatformClient` و تابع مشترک `parse_bot_api_update` (پشتیبانی پیام متنی، مخاطب `contact`، بزرگ‌ترین اندازهٔ `photo`، فایل `document`، `callback_query`، رویدادهای پشتیبانی‌نشده و رد Payload خراب).
- کلاینت همگام تلگرام `TelegramBotClient` روی `httpx.Client` در `backend/app/bot/clients/telegram.py` پیاده‌سازی شد:
  - پشتیبانی صریح از پروکسی فقط HTTP/HTTPS (`validate_http_proxy_url`؛ رد `socks5://` بدون نیاز به `socksio`) و Timeoutهای صریح (۱۵ ثانیه برای API و دانلود، و `timeout + 10` معادل ۴۰ ثانیه برای `getUpdates`).
  - متدهای `send_message`، `send_photo`، `edit_message_text`، `clear_reply_markup`، `answer_callback_query`، `delete_webhook`، `get_updates`، `download_file` (کنترل پیشینی `file_size` + دانلود جریانی با سقف سخت ۵ مگابایت) و `normalize_update`.
  - تفکیک دقیق خطاهای دائمی (`400`/`403`/`404`) از موقت (`429` با استخراج `retry_after`، `5xx`، Timeout و خطاهای شبکه) همراه با سانسور کامل توکن ربات در پیام‌های خطا (`[REDACTED]`).
- اتصال `TelegramBotClient.from_settings` در `build_enabled_clients` (`backend/app/bot/dispatcher.py`) و بستن تمیز کلاینت‌ها (`close_clients`) در `dispatch_for_app` و `run_dispatch_once` (`backend/app/bot/cli.py`) انجام شد.
- چهار تست بدون تماس واقعی با شبکه (`httpx.MockTransport`) در `backend/tests/test_bot_telegram_client.py` اضافه شد: نرمال‌سازی انواع آپدیت‌ها، ارسال/ویرایش/پاک‌سازی/Polling و Timeout ۴۰ ثانیه‌ای، دانلود جریانی و سقف حجم، و دسته‌بندی خطاها/سانسور Secret/پروکسی HTTP(S).
- بررسی نهایی: `ruff check backend` موفق؛ تست‌های هدفمند (`test_bot_telegram_client.py` و `test_bot_config.py`) **۱۱ مورد موفق**؛ Regression کامل `pytest -q` روی PostgreSQL با نتیجهٔ **۱۳۶ مورد موفق** پایان یافت. فقط Warning قدیمی FastAPI TestClient باقی است.
- هیچ Commit، Branch یا Push انجام نشد. تغییرات فقط در Working Tree لوکال قرار دارند.

#### RB-13 — انجام‌شده

- پنج آزمایش عملی **فاز صفر بله** روی سرور واقعی `https://tapi.bale.ai` (بدون ثبت هیچ توکن یا شماره واقعی در ریپو) اجرا و نتیجه به‌شرح زیر ثبت شد:
  1. **Deep Link (`ble.ir/{bot}?start={TOKEN}`):** پارامتر `start` به شکل `/start {TOKEN}` تحویل داده نشد → **حالت Fallback کد کوتاه ۸ کاراکتری امن** (`ABCDEFGHJKLMNPQRSTUVWXYZ23456789`، اعتبار ۱۰ دقیقه، Rate Limit ۵ تلاش در ۱۵ دقیقه) به‌عنوان حالت پیش‌فرض بله فعال شد (`supports_deep_link=False`).
  2. **`contact.user_id` در `Share Contact`:** در ارسال شمارهٔ خود کاربر `contact.user_id == from.id` (با قالب `989...`) و در فوروارد مخاطب دیگر `contact.user_id != from.id` (مقدار شناسهٔ شخص دیگر) برگردانده شد → **`Share Contact` با کنترل مالکیت برای بله تأیید و فعال ماند (`supports_share_contact_owner=True`)**.
  3. **`editMessageReplyMarkup`:** برای هر دو پیام متنی و پیام عکس‌دار با `200 ok: true` پاسخ داد (`supports_edit_reply_markup=True`؛ همچنان Best-Effort در Dispatcher).
  4. **هدر Secret در Webhook:** `setWebhook` پارامتر `secret_token` را پذیرفت اما در `getWebhookInfo` بازتاب نداد؛ برای امنیت قطعی، حالت **مسیر Secret** (`/api/bot/webhooks/bale/{webhook_secret}` همراه `access_log off` و فیلتر لاگ) به‌عنوان حالت رسمی بله انتخاب شد (`supports_webhook_secret_header=False`).
  5. **`getFile` و دانلود فایل:** `getFile` مقدار `file_path` و `file_size` را برگرداند و دانلود از `/file/bot<TOKEN>/{file_path}` با `200 OK`، هدر `application/octet-stream` و Magic Bytes معتبر JPEG انجام شد.
- کلاینت همگام `BaleBotClient` و `BALE_CAPABILITIES` و `build_bale_webhook_url` در `backend/app/bot/clients/bale.py` پیاده‌سازی شد (شامل Timeout ۱۵ ثانیه‌ای، دانلود جریانی با سقف سخت ۵ مگابایت، سانسور توکن در خطاها و نرمال‌سازی آپدیت‌های واقعی بله).
- `BaleBotClient` به `build_enabled_clients` (`backend/app/bot/dispatcher.py`) و زیرفرمان `set-bale-webhook` به `backend/app/bot/cli.py` (بدون چاپ Secret) اضافه شد؛ همچنین `BotLinkTokenRequest` (`backend/app/schemas/bot_links.py`) به‌صورت پیش‌فرض برای بله حالت کد کوتاه (`short_code=True`) و برای تلگرام Deep Link (`short_code=False`) را برمی‌گزیند.
- سه تست Fake HTTP (`httpx.MockTransport`) بدون تماس واقعی در `backend/tests/test_bot_bale_client.py` اضافه شد.
- بررسی نهایی: `ruff check backend` موفق؛ تست‌های هدفمند (`test_bot_bale_client.py` و `test_bot_telegram_client.py`) **۷ مورد موفق**؛ Regression کامل `pytest -q` روی PostgreSQL با نتیجهٔ **۱۳۹ مورد موفق** پایان یافت. فقط Warning قدیمی FastAPI TestClient باقی است.
- هیچ Token یا Secret واقعی در Git یا فایل‌های پروژه ذخیره نشد و هیچ Commit، Branch یا Push انجام نشد.

#### RB-14 — انجام‌شده

- توابع Repository برای Dedup سه‌مرحله‌ای روی `bot_processed_updates` در `backend/app/repositories/bot.py` اضافه شد: `claim_processed_update` (با `ON CONFLICT DO NOTHING` + `FOR UPDATE` و بازیابی خودکار `processing` قدیمی‌تر از ۶۰ ثانیه)، `finalize_processed_update` و `release_processing_update`.
- روتر مشترک `backend/app/bot/router.py` با `UpdateResult` (`PROCESSED`، `FAILED_PERMANENT`، `DUPLICATE_FINAL`، `IN_PROGRESS`، `TRANSIENT_ERROR`) و `PermanentUpdateError` پیاده‌سازی شد:
  - تراکنش ۱ (Claim کوتاه پیش از هندلر)، مرحلهٔ ۲ (نرمال‌سازی، فیلتر اجباری `chat_type == 'private'` بدون ایجاد ردیف در `bot_conversations` برای گروه/سوپرگروه/کانال، و اجرای هندلر)، و تراکنش ۳ (ثبت `processed`/`failed_permanent` یا آزادسازی `processing` در خطاهای موقت دیتابیس/شبکه).
- مسیر Webhook بله (`POST /api/bot/webhooks/bale/{webhook_secret}`) در `backend/app/api/bot_webhooks.py` پیاده‌سازی و در `backend/app/main.py` ثبت شد: بررسی `hmac.compare_digest` (`403` در خطای Secret یا غیرفعال‌بودن)، پاسخ `503` در خطای موقت (`TRANSIENT_ERROR`)، پاسخ `200` برای Duplicate/Payload خراب، و زمان‌بندی `schedule_outbox_dispatch` پس از `PROCESSED`.
- فیلتر سانسور لاگ `WebhookSecretRedactionFilter` روی `uvicorn.access` در `create_app()` نصب و بلاک `location ^~ /api/bot/webhooks/bale/` با `access_log off;`، `limit_req` و `client_max_body_size 1m;` به `deploy/nginx.conf.example` اضافه شد.
- دو تست کامل PostgreSQL + HTTP در `backend/tests/test_bot_router_webhook.py` اضافه شد: Dedup سه‌مرحله‌ای، بازیابی `processing` بعد از ۶۰ ثانیه، فیلتر چت غیرخصوصی، Payload خراب، خطای موقت (`503`)، `403` روی Secret نامعتبر و اثبات حذف Secret از لاگ Uvicorn.
- بررسی نهایی: `ruff check backend` موفق؛ تست‌های هدفمند (`test_bot_router_webhook.py` و `test_security_review.py`) **۵ مورد موفق**؛ Regression کامل `pytest -q` روی PostgreSQL با نتیجهٔ **۱۴۱ مورد موفق** پایان یافت. فقط Warning قدیمی FastAPI TestClient باقی است.
- هیچ Commit، Branch یا Push انجام نشد. تغییرات فقط در Working Tree لوکال قرار دارند.

#### RB-15 — انجام‌شده

- کوئری‌های شروع تمیز Poller تلگرام در `backend/app/repositories/bot.py` اضافه شدند: `mark_telegram_processing_reclaimable` (عقب‌بردن `updated_at` ردیف‌های جامانده در وضعیت `processing` به ۱۲۰ ثانیه قبل جهت Reclaim فوری پس از Restart) و `initial_telegram_poll_offset` (محاسبهٔ `COALESCE(MAX(update_id) + 1, 0)` صرفاً از وضعیت‌های نهایی `processed` و `failed_permanent`).
- سرویس `TelegramPoller` در `backend/app/bot/poller.py` پیاده‌سازی شد:
  - تضمین تک‌نمونه‌بودن از طریق `pg_try_advisory_lock` روی اتصال اختصاصی PostgreSQL و آزادسازی امن در `finally` (`PollerAlreadyRunningError` در اجرای هم‌زمان نمونهٔ دوم).
  - اجرای `deleteWebhook(drop_pending_updates=False)`، آماده‌سازی Reclaim فوری و محاسبهٔ `offset` ایمن در شروع کار.
  - حلقهٔ ترتیبی `getUpdates(offset, timeout, allowed_updates=("message", "callback_query"))` با پیشروی سخت‌گیرانهٔ `offset` **صرفاً** در حالات نهایی (`PROCESSED`، `FAILED_PERMANENT`، `DUPLICATE_FINAL`) و فراخوانی فوری `dispatch_pending_outbox` پس از هر Update نهایی؛ توقف دسته بدون پیشروی `offset` و Backoff نمایی `(2, 5, 15, 30)` ثانیه در حالات `TRANSIENT_ERROR`، `IN_PROGRESS` یا خطای شبکه.
  - خروج آرام (Graceful Shutdown) با `SIGINT`/`SIGTERM` پس از اتمام Update جاری و آزادسازی Advisory Lock.
- زیرفرمان `poll-telegram` در `backend/app/bot/cli.py` به `TelegramPoller` و `install_shutdown_signals` متصل شد.
- سه تست جامع PostgreSQL واقعی در `backend/tests/test_bot_poller.py` اضافه شد: Restart روی Update در وضعیت `processing` با اثبات تنظیم `offset` روی همان Update و بازیابی فوری بدون گم‌شدن، پیشروی سخت‌گیرانهٔ `offset` + Backoff نمایی + ارسال فوری Outbox، و قفل Advisory Lock در برابر نمونهٔ دوم + Graceful Shutdown و آزادسازی قفل.
- بررسی نهایی: `ruff check backend` موفق؛ تست‌های هدفمند (`test_bot_poller.py` و `test_bot_router_webhook.py`) **۵ مورد موفق**؛ Regression کامل `pytest -q` روی PostgreSQL با نتیجهٔ **۱۴۴ مورد موفق** پایان یافت. فقط Warning قدیمی FastAPI TestClient باقی است.
- هیچ Commit، Branch یا Push انجام نشد. تغییرات فقط در Working Tree لوکال قرار دارند.

#### RB-16 — انجام‌شده

- ماشین وضعیت گفتگوی مبتنی بر PostgreSQL (`BotState`، `generate_flow_nonce`، `ConversationHandle` و `locked_conversation`) در `backend/app/bot/fsm.py` پیاده‌سازی شد:
  - قفل ردیف چت `(platform, chat_id)` با `INSERT ... ON CONFLICT DO NOTHING` + `SELECT ... FOR UPDATE` جهت سریال‌سازی کامل درخواست‌های هم‌زمان یک کاربر؛
  - تولید `flow_nonce` هشت کاراکتری و اعتبارسنجی constant-time (`verify_nonce`) بدون تغییر وضعیت در صورت عدم تطابق؛
  - انقضای خودکار مکالمه پس از ۳۰ دقیقه و بازگشت به `IDLE` (`reset_to_idle`) **بدون هیچ تغییری در ستون‌های Rate Limit کد بله** (`link_code_failed_attempts` و `link_code_window_started_at`).
- سازنده‌های کیبورد شیشه‌ای و Reply مشترک تلگرام/بله در `backend/app/bot/keyboards.py` پیاده‌سازی شدند: منوی اصلی، روش‌های اتصال حساب متناسب با قابلیت‌های فاز صفر هر پلتفرم (`lk:code` برای بله و `lk:web_help` برای تلگرام در کنار `Share Contact`)، قطع اتصال مجزای نقش دوگانه (`ul:guest`/`ul:user`)، فهرست/جزئیات رویداد، مرور/ویرایش گروهی با `flow_nonce`، ثبت/تأیید/رد رسید و تسویه (همگی با `callback_data <= 64` بایت).
- قالب پیام‌های فارسی، تبدیل تاریخ شمسی با `persiantools.jdatetime.JalaliDate`، فرمت تومان، حالت‌های مستقل زمان و مکان رویداد (`exact`/`approximate`/`tba`) و متن خطاهای شفاف بخش ۱۴ PRD در `backend/app/bot/messages.py` پیاده‌سازی شدند.
- سه تست جامع PostgreSQL واقعی در `backend/tests/test_bot_fsm_ui.py` اضافه شد: سریال‌سازی دو Update هم‌زمان با دو Session مستقل PostgreSQL، اعتبارسنجی `flow_nonce` + انقضای ۳۰ دقیقه‌ای + اثبات حفظ شمارندهٔ ۵ تلاش کد بله پس از Cancel، شروع Flow جدید و انقضای مکالمه، و تست تبدیل تاریخ شمسی/پیام‌های فارسی/سقف ۶۴ بایتی کیبوردها.
- بررسی نهایی: `ruff check backend` موفق؛ تست‌های هدفمند (`test_bot_fsm_ui.py`) **۳ مورد موفق**؛ Regression کامل `pytest -q` روی PostgreSQL با نتیجهٔ **۱۴۷ مورد موفق** پایان یافت. فقط Warning قدیمی FastAPI TestClient باقی است.
- هیچ Commit، Branch یا Push انجام نشد. تغییرات فقط در Working Tree لوکال قرار دارند.

#### RB-17 — انجام‌شده

- هندلرهای Start، Link و Unlink در `backend/app/bot/handlers/start_link.py` پیاده‌سازی و به `default_update_handler` در `backend/app/bot/router.py` متصل شدند:
  - `/start` (نمایش منوی متناسب با وضعیت زندهٔ اتصال مهمان و دبیر/مدیر)، `/start <TOKEN>` (مصرف یک‌بارمصرف توکن و نمایش نتیجهٔ اتصال/جایگزینی)، `/link` و `lk:menu`، `/cancel` و `fl:cancel` (بازگشت به `IDLE` با حفظ شمارندهٔ کد بله).
  - جریان کد کوتاه ۸ کاراکتری بله (`lk:code` → `LINK_AWAIT_CODE`) همراه Rate Limit پایدار ۵ تلاش در ۱۵ دقیقه.
  - جریان `Share Contact` (`lk:contact` → `LINK_AWAIT_CONTACT`) با کنترل مالکیت مخاطب، رد فوروارد مخاطب دیگر، هدایت شمارهٔ ناشناس به تأیید `LINK_CONFIRM_NEW_GUEST` با `flow_nonce` (بدون ساخت خودکار پروفایل)، و تکمیل نام/نام خانوادگی (`lk:new:{nonce}`) یا راهنمایی به لینک/کد وب (`lk:diff:{nonce}`).
  - پشتیبانی شفاف نقش دوگانه (مهمان + کارمند) در `/unlink` و `ul:menu` با دکمه‌های مجزای قطع اتصال `ul:guest` و `ul:user` بدون اثرگذاری بر نقش دیگر.
- سه تست End-to-End از مسیر `router.process_update` روی PostgreSQL واقعی در `backend/tests/test_bot_start_link_handlers.py` اضافه شد: جریان تلگرام (Deep Link، نقش دوگانه و قطع اتصال مجزا)، جریان کد بله + Cancel + Rate Limit، و جریان Share Contact (رد فوروارد، رد Nonce قدیمی، مسیر شمارهٔ متفاوت و ساخت اتمیک مهمان جدید).
- بررسی نهایی: `ruff check backend` موفق؛ تست‌های هدفمند (`test_bot_start_link_handlers.py`، `test_bot_router_webhook.py` و `test_bot_fsm_ui.py`) **۸ مورد موفق**؛ Regression کامل `pytest -q` روی PostgreSQL با نتیجهٔ **۱۵۰ مورد موفق** پایان یافت. فقط Warning قدیمی FastAPI TestClient باقی است.
- هیچ Commit، Branch یا Push انجام نشد. تغییرات فقط در Working Tree لوکال قرار دارند.

#### RB-18 — انجام‌شده

- توابع مشترک هندلرهای ربات (`live_role_flags`، `send_home_menu` و `answer_callback_safely`) به `backend/app/bot/handlers/common.py` منتقل و در `backend/app/bot/handlers/start_link.py` استفاده شدند؛ همچنین در `start_link.py` اعلان شفاف `flow_expired` هنگام انقضای ۳۰ دقیقه‌ای مکالمه و عبور تمیز دستورات اسلش دیگر (مانند `/events`) افزوده شد.
- هندلر مشاهدهٔ رویدادهای باز در `backend/app/bot/handlers/events.py` پیاده‌سازی شد:
  - فهرست رویدادهای پیش‌رو با وضعیت `registration_status='open'`، لغونشده و غیرآرشیوی مطابق مرز زمانی `Asia/Tehran` (`/events` و `ev:list`) همراه با حالت خالی راهنما (`no_open_events`) بدون نیاز به اتصال حساب؛
  - نمایش جزئیات عمومی رویداد (`ev:show:{id}`) مطابق حالت مستقل `time_mode` و `location_mode`، نمایش پوستر از `POSTER_DIR` (با رعایت سقف ۱۰۲۴ کاراکتر کپشن) و عدم افشای اطلاعات مهمانان یا دبیران.
- هندلر ثبت‌نام فردی و گروهی تا سقف ۱۰ نفر در `backend/app/bot/handlers/registration.py` پیاده‌سازی و همراه با `events.py` در `backend/app/bot/router.py` (`default_update_handler`) متصل شد:
  - پشتیبانی ثبت‌نام فردی (`rg:single:{id}`) و گروهی تا ۱۰ نفر (`rg:group:{id}`) بدون نیاز به اتصال حساب؛
  - ارائهٔ هر دو مسیر `Share Contact` («ارسال شماره همین اکانت») و ورود دستی شماره برای ثبت‌نام فردی یا نفر اول گروه بدون ساخت `BotLink`؛
  - مرور پیش‌نویس گروه، افزودن نفر بعدی تا سقف ۱۰ نفر، ویرایش (`rg:edt:{idx}:{nonce}`), حذف (`rg:del:{idx}:{nonce}`), بازگشت و انصراف (`fl:cancel` / `/cancel`)؛
  - ثبت نهایی Idempotent با قفل FSM و `flow_nonce` (`rg:sub:{nonce}`) از طریق `services/registrations.py:register_public(..., source=platform, batch_id=f"bot:{platform}:{chat_id}:{nonce}")` با گزارش نتیجهٔ هر عضو به‌تفکیک، حفظ نام مخاطبان موجود، درج Outbox تجمیعی و رد کلیک تکراری با پیام دکمهٔ منقضی.
- سه تست End-to-End از مسیر `router.process_update` روی PostgreSQL واقعی در `backend/tests/test_bot_registration_handlers.py` اضافه شد: فیلتر رویدادهای باز/بسته/لغوشده/آرشیوی/گذشته و نمایش پوستر بدون نشت نام دبیر، ثبت‌نام فردی تلگرام با Share Contact بدون ایجاد `BotLink` و عدم بازنویسی نام + Idempotency دکمهٔ تکراری، و ثبت‌نام گروهی بله شامل ویرایش/حذف عضو، خطای جزئی عضو تکراری، سقف ۱۰ نفر، انصراف، انقضای گفتگو و بسته‌شدن رویداد میانهٔ مسیر.
- بررسی نهایی: `ruff check backend` موفق؛ تست‌های هدفمند (`test_bot_registration_handlers.py`، `test_bot_registrations.py`، `test_bot_start_link_handlers.py` و `test_bot_fsm_ui.py`) **۱۴ مورد موفق**؛ Regression کامل `pytest -q` روی PostgreSQL با نتیجهٔ **۱۵۳ مورد موفق** پایان یافت. فقط Warning قدیمی FastAPI TestClient باقی است.
- هیچ Commit، Branch یا Push انجام نشد. تغییرات فقط در Working Tree لوکال قرار دارند.

#### RB-19 — انجام‌شده

- هستهٔ ثبت رسید در `backend/app/services/payments.py` به توابع همگام `validate_and_prepare_image` و `submit_from_bytes` تفکیک شد تا بدون نیاز به `asyncio.run` و با حفظ کامل یکتایی، Audit Log، ذخیره‌سازی خصوصی در `RECEIPT_DIR`، پاک‌سازی فایل‌ها در خطا و درج Outbox، هم مسیر وب (`async def submit`) و هم مسیر ربات از دقیقاً یک پایپ‌لاین مشترک استفاده کنند.
- آداپتر دریافت امن فایل در `backend/app/bot/media.py` پیاده‌سازی شد:
  - کنترل پیشینی `file_size <= 5MB` (بدون دانلود در صورت تجاوز از سقف) و کنترل جریانی (`BotFileTooLargeError`)؛
  - تشخیص قطعی MIME واقعی از Magic Bytes (`detect_receipt_mime`) برای هر چهار قالب `JPEG`، `PNG`، `WebP` و `HEIC` (جبران هدر `application/octet-stream` در بله و تلگرام) همراه با Decode واقعی Pillow، اصلاح EXIF و کنترل ۲۰ میلیون پیکسل؛
  - تفکیک خطاهای منطقی/قالب (`BotMediaError`) از خطاهای موقت شبکه (`BotDeliveryError(permanent=False)`) برای امکان Retry ایمن در Router.
- هندلر ثبت رسید در `backend/app/bot/handlers/payment_submit.py` پیاده‌سازی و در `backend/app/bot/router.py` ثبت شد:
  - دسترسی صرفاً برای مهمان متصل با کنترل زندهٔ `active_bot_guest_context` (بدون نیاز به حساب ورود وب `guest_accounts` و با مسدودسازی فوری در صورت غیرفعال‌بودن آن)؛
  - انتخاب رویداد صرفاً از میان رویدادهای لغونشده دارای ثبت‌نام `active` (شامل رویدادهایی که ثبت‌نام آن‌ها بسته شده است)، نمایش شماره کارت و نام صاحب حساب از `settings`، دریافت و اعتبارسنجی مبلغ به تومان (پشتیبانی ارقام فارسی و جداکننده)، دریافت تصویر رسید و/یا کد پیگیری و تأیید نهایی Idempotent با `flow_nonce` (`py:ok:{nonce}`) و کلید `bot:{platform}:pay:{nonce}` همراه دانلود فایل خارج از قفل دیتابیس.
- سه تست جامع روی PostgreSQL واقعی در `backend/tests/test_bot_payment_submit_handlers.py` اضافه شد: اعتبارسنجی Magic Bytes برای هر ۴ قالب با هدر `application/octet-stream` + رد حجم بیش از ۵ مگابایت، PDF/فایل جعلی، فایل خراب و Pixel Bomb؛ جریان End-to-End تلگرام بدون حساب وب با ذخیرهٔ فایل‌های `.original` و `.jpg` در فضای خصوصی، ثبت Outbox و Audit و رد کلیک تکراری؛ و جریان بله شامل ثبت کد پیگیری، Cleanup کامل فایل‌ها پس از خطای موقت دیتابیس + Retry بدون تکرار، و مسدودسازی حساب غیرفعال.
- بررسی نهایی: `ruff check backend` موفق؛ تست‌های هدفمند (`test_bot_payment_submit_handlers.py`، `test_bot_payments.py` و `test_payments.py`) **۹ مورد موفق**؛ Regression کامل `pytest -q` روی PostgreSQL با نتیجهٔ **۱۵۶ مورد موفق** پایان یافت. فقط Warning قدیمی FastAPI TestClient باقی است.
- هیچ Commit، Branch یا Push انجام نشد. تغییرات فقط در Working Tree لوکال قرار دارند.

#### RB-20 — انجام‌شده

- پارامتر اختیاری `channel: str = "web"` به `review_payment` در `backend/app/services/payment_review.py` اضافه شد تا کانال بررسی (`web`/`telegram`/`bale`) صریحاً در `AuditLog.metadata_json` ثبت شود و قرارداد فعلی وب کاملاً حفظ گردد.
- هندلر تأیید و رد رسید کارمندان در `backend/app/bot/handlers/payment_review.py` پیاده‌سازی و در `backend/app/bot/router.py` متصل شد:
  - کنترل زندهٔ اتصال کارمندی (`bot_links.actor_type='user'`)، فعال‌بودن `users.is_active` و مجوز نقش (`super_admin` یا دبیر منتسب در `event_secretaries`) پیش از هر اقدام؛
  - تأیید مستقیم رسید (`pr:ok:{payment_id}` مستقل از `flow_nonce`) با کلید `bot:{platform}:approve:{payment_id}:{user_id}`، شارژ دقیقاً یک‌بارهٔ کیف پول بدون تسویهٔ خودکار رویداد، و پاک‌سازی فوری Best-Effort دکمه‌های پیام؛
  - رد رسید (`pr:no:{payment_id}`) با انتقال FSM به `REVIEW_REJECT_REASON` (و هشدار کوتاه هنگام جایگزینی پیش‌نویس قبلی کاربر دوگانه بدون تغییر شمارندهٔ Rate Limit کد بله)، پشتیبانی هم‌زمان از تایپ دلیل رد (تا ۲۰۰۰ کاراکتر) یا رد بدون دلیل (`pr:nr:{payment_id}:{nonce}`) با کلید `bot:{platform}:reject:{payment_id}:{user_id}`؛
  - مدیریت دکمهٔ قدیمی پس از بررسی قبلی در وب یا ربات: نمایش وضعیت نهایی (و دلیل رد در صورت ثبت) همراه با پاک‌سازی Best-Effort دکمه‌های پیام بدون خطا یا شارژ مضاعف.
- سه تست جامع روی PostgreSQL واقعی در `backend/tests/test_bot_payment_review_handlers.py` اضافه شد: تأیید و رد با/بدون دلیل + کاربر دوگانه (حفظ شمارندهٔ کد بله) + Outbox مهمان و عدم تسویهٔ خودکار؛ کنترل مجوز زنده (کاربر نامتصل، دبیر غیرمنتسب، دبیر غیرفعال) و دکمهٔ قدیمی با Best-Effort Clear مقاوم در برابر خطای API؛ و تست Race هم‌زمان واقعی (`ThreadPoolExecutor` + `Barrier`) بین تأیید وب و تأیید ربات با تضمین دقیقاً یک `WalletTransaction`، یک `AuditLog` و یک اعلان مهمان.
- بررسی نهایی: `ruff check backend` موفق؛ تست‌های هدفمند (`test_bot_payment_review_handlers.py`، `test_bot_payment_review.py` و `test_payment_review.py`) **۱۱ مورد موفق**؛ Regression کامل `pytest -q` روی PostgreSQL با نتیجهٔ **۱۵۹ مورد موفق** پایان یافت. فقط Warning قدیمی FastAPI TestClient باقی است.
- هیچ Commit، Branch یا Push انجام نشد. تغییرات فقط در Working Tree لوکال قرار دارند.

#### RB-21 — انجام‌شده

- هندلر وضعیت مالی و تسویهٔ کیف پول در `backend/app/bot/handlers/wallet_settle.py` پیاده‌سازی و در `backend/app/bot/router.py` متصل شد:
  - دسترسی صرفاً برای مهمان متصل با کنترل زندهٔ `active_bot_guest_context` (پشتیبانی کامل بدون نیاز به حساب ورود وب `guest_accounts`، مسدودسازی فوری در صورت غیرفعال‌بودن حساب وب، و منع دسترسی کاربران صرفاً کارمند/مدیر به تسویه در ربات)؛
  - نمایش نمای کلی مالی در `/wallet` و `wl:menu`: موجودی زندهٔ کیف پول، فهرست ثبت‌نام‌های مهمان (فعال و لغوشده) همراه وضعیت حضور و ماندهٔ بدهی محاسبه‌شده با لحاظ تخفیف‌ها (`active_charges - active_discounts - active_settlements`) و آخرین رسیدهای پرداخت همراه دلیل رد در صورت وجود؛
  - نمایش جزئیات مالی هر ثبت‌نام (`st:show:{reg_id}`) با کنترل مالکیت قطعی، محاسبهٔ مبلغ قابل تسویه برابر `min(debt, balance)` (فقط برای ثبت‌نام `active` در رویداد لغونشده) و تولید دکمهٔ تأیید با `flow_nonce` (`st:ok:{reg_id}:{nonce}`) و مخفی‌کردن دکمهٔ تسویه هنگام صفر بودن موجودی یا بدهی؛
  - اجرای اتمیک و Idempotent تسویه در `st:ok:{reg_id}:{nonce}` از طریق `settle_registration(..., actor=GuestActorContext(actor_type="bot_guest", ...), key=f"bot:{platform}:settle:{reg_id}:{nonce}")` (بدون تخفیف و بدون مبلغ دلخواه) با حفظ کامل Audit Log و ریست ایمن FSM.
- سه تست جامع روی PostgreSQL واقعی در `backend/tests/test_bot_wallet_settle_handlers.py` اضافه شد: نمای کلی با تخفیف و رسید ردشده + تسویهٔ جزئی (`balance < debt`) و کامل (`balance >= debt`) بدون حساب وب + حالت موجودی صفر و بدهی صفر؛ کنترل مالکیت، منع دسترسی کاربر صرفاً کارمند، رویداد لغوشده و حساب مهمان غیرفعال؛ و تست Race هم‌زمان واقعی (`ThreadPoolExecutor` + `Barrier`) برای کلیک تکراری هم‌زمان روی `st:ok` و مسابقه هم‌زمان وب/ربات روی یک ثبت‌نام و کیف پول واحد با تضمین دقیقاً یک `WalletTransaction`.
- بررسی نهایی: `ruff check backend` موفق؛ تست‌های هدفمند (`test_bot_wallet_settle_handlers.py`، `test_bot_settlements.py` و `test_financial_races.py`) **۱۰ مورد موفق**؛ Regression کامل `pytest -q` روی PostgreSQL با نتیجهٔ **۱۶۲ مورد موفق** پایان یافت. فقط Warning قدیمی FastAPI TestClient باقی است.
- هیچ Commit، Branch یا Push انجام نشد. تغییرات فقط در Working Tree لوکال قرار دارند.

#### RB-22 — انجام‌شده

- فیلد افزایشی `source` برای نمایش نشانگر منبع در فرانت‌اند با حفظ کامل قراردادهای قبلی به خروجی سرویس‌های بک‌اند اضافه شد: `backend/app/services/payments.py` (`_serialize`)، `backend/app/services/attendance.py` (ثبت‌نام‌ها در `list_event_registrations`) و `backend/app/services/guests.py` (رسیدها در `profile`).
- کلاینت API و توابع برچسب فارسی اتصال ربات و منبع در `frontend/src/lib/bot-links.ts` پیاده‌سازی و ترجمهٔ فارسی کدهای خطای ربات به `frontend/src/lib/api.ts` و فیلد `source` به تایپ‌های `payments.ts`، `registrations.ts` و `guests.ts` اضافه شد.
- کامپوننت‌های مشترک `frontend/src/components/bot-links-card.tsx` (به‌همراه CSS Module) و `frontend/src/components/source-badge.tsx` ساخته و در صفحات هدف متصل شدند:
  - `/account` (`frontend/src/app/account/page.tsx`): کارت اتصال/قطع اتصال مهمان به ربات بله (کد یک‌بارمصرف ۸ کاراکتری) و تلگرام (لینک یک‌بارمصرف ۱۰ دقیقه‌ای با دکمهٔ بازکردن و کپی)، میان‌بر سریع در نوار پروفایل، و نشانگر منبع روی رسیدهای مهمان؛
  - `/panel` (`frontend/src/app/panel/page.tsx`) و `/panel/settings` (`frontend/src/app/panel/settings/page.tsx`): کارت اتصال/قطع اتصال حساب دبیر و مدیر کل به بله و تلگرام؛
  - `/panel/guests/[id]` (`frontend/src/components/guests/guest-profile.tsx`): نمایش وضعیت اتصال بله/تلگرام هشتی‌نشین، صدور لینک/کد یک‌بارمصرف ۲۴ ساعته (نمایش یک‌باره با کپی/پنهان‌کردن) و قطع فوری اتصال ربات، به‌همراه نشانگر منبع ثبت‌نام‌ها و رسیدها؛
  - `/panel/events/[id]` (`frontend/src/components/events/event-attendance-table.tsx`) و `/panel/payments` (`frontend/src/app/panel/payments/page.tsx`): نمایش نشانگر منبع (`فرم وب` / `پنل مدیریت` / `وب` / `ربات تلگرام` / `ربات بله`) برای ثبت‌نام‌ها و رسیدها.
- سه تست واحد جدید در `frontend/tests/bot-links.test.mjs` اضافه شد (برچسب‌های فارسی پلتفرم/منبع، مسیرها و هدرهای CSRF و ارسال `short_code: true` برای بله در تمام مسیرهای مهمان/کارمند/مدیریت مهمان، و ترجمهٔ خطاهای اتصال ربات).
- بررسی نهایی: `npm run typecheck` موفق؛ `npm test` (**۷ مورد موفق**)؛ `npm run build` (**موفق روی تمام ۲۰ مسیر**)؛ `ruff check backend` موفق؛ Regression کامل `pytest -q` روی PostgreSQL با نتیجهٔ **۱۶۲ مورد موفق** پایان یافت.
- هیچ Commit، Branch یا Push انجام نشد. تغییرات فقط در Working Tree لوکال قرار دارند.

#### RB-23 — انجام‌شده

- پنج فایل systemd (سرویس و تایمر) با سخت‌سازی کامل هم‌تراز `hashti-api.service` (`User=hashti`، `EnvironmentFile=/etc/hashti/hashti.env`، `ProtectSystem=strict`، `NoNewPrivileges=true`، `PrivateTmp=true`، `UMask=0077`) و بدون Docker/Redis/Celery در `deploy/` ایجاد شدند:
  - `deploy/hashti-telegram-poller.service` (سرویس `simple` با `Restart=always`، `RestartSec=5`، `TimeoutStopSec=45` و `ReadWritePaths=/var/lib/hashti/uploads`؛ فقط هنگام `HASHTI_TELEGRAM_BOT_ENABLED=true` فعال می‌شود)؛
  - `deploy/hashti-bot-dispatch.service` (`Type=oneshot`) و `deploy/hashti-bot-dispatch.timer` (اجرا هر ۱ دقیقه)؛
  - `deploy/hashti-bot-cleanup.service` (`Type=oneshot`) و `deploy/hashti-bot-cleanup.timer` (اجرای روزانه در ساعت ۰۴:۱۵ با `Persistent=true`).
- فایل `deploy/nginx.conf.example` برای مسیر `location ^~ /api/bot/webhooks/bale/` با `access_log off;`، `limit_req zone=hashti_bot_webhook burst=30 nodelay;`، `client_max_body_size 1m;` و `proxy_read_timeout 30s;` (پیش از `location /api/`) تکمیل و بازبینی شد.
- اسکریپت `deploy/update-release-ubuntu-22.04.sh` به‌روزرسانی شد تا در صورت فعال‌بودن `hashti-telegram-poller.service`، آن را هم‌زمان با انتشار جدید و در صورت بازگشت (Rollback) به‌طور خودکار ریستارت کند.
- بخش جامع «راه‌اندازی و بهره‌برداری ربات‌های بله و تلگرام» (بدون هیچ Secret یا توکن واقعی) به `deploy/README.md` اضافه شد.
- سه تست خودکار بررسی Syntax و امنیت فایل‌های استقرار در `backend/tests/test_bot_deploy_artifacts.py` اضافه شد (اعتبارسنجی INI فایل‌های systemd، توازن آکولاد و ترتیب Nginx، کامل‌بودن کلیدهای `env.example`، پایان خط LF لینوکسی و نبودن هیچ الگوی توکن واقعی در `deploy/`).
- بررسی نهایی: `ruff check backend` موفق؛ `pytest -q tests/test_bot_deploy_artifacts.py` (**۳ مورد موفق**)؛ و `bash -n deploy/update-release-ubuntu-22.04.sh` با کد خروج `0` موفق بود. (اجرای واقعی `nginx -t` و `systemd-analyze verify` منوط به سرور لینوکس هدف است.)
- هیچ Commit، Branch یا Push انجام نشد. تغییرات فقط در Working Tree لوکال قرار دارند.

#### RB-24 — انجام‌شده

- دو تست یکپارچه‌سازی و هم‌زمانی پذیرش نهایی در `backend/tests/test_bot_acceptance_integration.py` اضافه شد:
  - سناریوی کامل End-to-End از ابتدا تا انتها روی PostgreSQL واقعی (مشاهدهٔ رویداد ← ثبت‌نام ربات ← ارسال اعلان Dispatcher به دبیر ← اتصال مهمان با `Share Contact` بدون حساب وب ← ثبت رسید تصویری با Magic Bytes ← تحویل رسید به دبیر ← تأیید در ربات و اطلاع مهمان ← تسویهٔ `min(debt, balance)` در ربات ← قطع اتصال مدیریتی مهمان و مسدودسازی فوری دسترسی)؛
  - تست هم‌زمانی کلیک تکراری روی `rg:sub:{nonce}` با دو Thread و `Barrier` (ثبت دقیقاً یک مخاطب و یک ثبت‌نام) و بررسی Webhook بله روی `TestClient` (رد Secret نامعتبر با `403` و پردازش + Dedup ایمن با `200`).
- **Migration از صفر و Smoke لوکال (PostgreSQL 17 + FastAPI Uvicorn):**
  - روی اسکیمای کاملاً خالی `rb24_smoke_clean` دستور `alembic upgrade head` تا نسخهٔ `b7d2f4a91c30 (head)` با موفقیت اجرا شد.
  - دستورهای CLI شامل `python -m app.bot.cli dispatch-once` و `python -m app.bot.cli cleanup` با خروجی سالم اجرا شدند.
  - سرویس زندهٔ `uvicorn app.main:app` روی `127.0.0.1:8019` بالا آمد و مسیرهای `/api/health` (`200`)، `/api/health/ready` (`200`)، `/api/public/events` (`200`)، و `/api/bot/webhooks/bale/{secret}` (`403` برای Secret اشتباه و `200` برای Secret معتبر همراه سانسور واقعی `[REDACTED]` در لاگ `uvicorn.access`) تأیید و سپس اسکیمای موقت و سرویس تمیز پاک‌سازی شدند.
- **گیت‌های کیفیت نهایی:**
  - `backend\.venv\Scripts\ruff.exe check backend` → **All checks passed!**
  - `pytest -q` (کامل بک‌اند روی PostgreSQL واقعی) → **۱۶۷ مورد موفق** (۰ خطا، ۱ Warning قدیمی FastAPI TestClient).
  - فرانت‌اند: `npm run typecheck` (**۰ خطا**)، `npm test` (**۷ مورد موفق**)، `npm run build` (**موفق روی تمام ۲۰ مسیر**).
  - اسکن بهداشت Secretها در کل کد و `deploy/` → **۰ مورد** (هیچ توکن یا Secret واقعی در ریپازیتوری ثبت نشده است).
- **گزارش شفاف محدودیت‌های Smoke واقعی پیام‌رسان‌ها و محیط سرور:**
  - **بله:** پنج آزمایش فاز صفر در RB-13 به‌صورت واقعی روی `https://tapi.bale.ai` اجرا و تأیید شدند (بدون ذخیرهٔ توکن در Git)، اما تست دریافت Webhook واقعی از سرورهای بله نیازمند دامنهٔ HTTPS عمومی در سرور استقرار است.
  - **تلگرام:** Smoke زنده مقابل `https://api.telegram.org` با توکن آزمایشی (صرفاً از طریق متغیر محیطی موقت و بدون ذخیره در هیچ فایل یا Git) با موفقیت اجرا شد: `getMe`، `deleteWebhook(drop_pending_updates=False)`، `getUpdates`، پردازش واقعی `/start` در چت خصوصی از مسیر `router.process_update` روی PostgreSQL واقعی همراه ارسال منوی فارسی و کیبورد شیشه‌ای، `send_photo` همراه دکمهٔ شیشه‌ای، `clear_reply_markup` روی پیام تصویری و پیشروی/Ack ایمن `offset` همگی با موفقیت عبور کردند. (اسکیمای موقت Smoke پاک‌سازی شد.)
  - **لینوکس/Nginx/systemd:** Syntax فایل‌ها و اسکریپت‌ها به‌صورت خودکار و با `bash -n` بررسی شد؛ اجرای نهایی `nginx -t` و `systemd-analyze verify` روی سرور Ubuntu هدف انجام می‌شود.
- تمام ۱۸ معیار پذیرش بخش ۱۶ PRD و جدول تست بخش ۹ Tech Design بازبینی و پوشش داده شدند. هیچ Commit، Branch یا Push انجام نشد و تمام تغییرات به‌صورت تمیز در Working Tree لوکال آمادهٔ بررسی و انتشار هستند.

---

## برنامهٔ جدید: صورتحساب و لینک نظرسنجی هشتی

**تعداد تسک‌ها:** ۱۰ — سه تسک «انجام‌شده»، ۷ تسک «انجام نشده»
**مرجع محصول:** فصل ۲۲ `hashti-prd-v5.md`
**مرجع فنی:** فصل ۲۱ `tech-design-v5.md`
**قاعدهٔ انتشار:** ابتدا پیاده‌سازی و آزمون لوکال؛ Commit، Push و استقرار فقط پس از تأیید نسخهٔ لوکال. دیتابیس لوکال به سرور منتقل نمی‌شود.

### وضعیت تسک‌ها

| شناسه | تسک | وضعیت |
|---|---|---|
| BILL-01 | مدل داده، Migration و تنظیمات | انجام‌شده |
| BILL-02 | خواندن و فیلتر اطلاعات جدول مالی | انجام‌شده |
| BILL-03 | جداسازی رابط حضور و مالی | انجام‌شده |
| BILL-04 | لینک نظرسنجی و کانال‌های قابل استفاده | انجام‌شده |
| BILL-05 | ویرایش متن و پیش‌نمایش شخصی‌سازی‌شده | انجام‌شده |
| BILL-06 | تأیید ایمن، صف و تاریخچهٔ ارسال | انجام‌شده |
| BILL-07 | ارسال رباتی تلگرام و بله | انجام‌شده |
| BILL-08 | کاوه‌نگار و پیگیری تحویل پیامک | انجام‌شده |
| BILL-09 | رابط انتخاب، ارسال و پیگیری | انجام‌شده |
| BILL-10 | پذیرش یکپارچه و انتشار مشروط | آزمون فنی لوکال موفق؛ بازبینی و انتشار باقی‌مانده |

بعد از پیاده‌سازی هر تسک، وضعیت همان ردیف به‌روز می‌شود و گزارش کار در بخش «گزارش‌های پیاده‌سازی» در انتهای همین فایل ثبت می‌شود. تسک فقط پس از عبور از معیار تکمیل و ثبت نتیجهٔ آزمون‌ها «انجام‌شده» محسوب می‌شود.

### BILL-01 — مدل داده، Migration و تنظیمات — انجام‌شده

- افزودن لینک نظرسنجی هشتی، batch پیش‌نمایش، delivery و تاریخچهٔ تلاش‌ها با قیود/ایندکس‌های طرح فنی؛ تنظیمات محرمانهٔ کاوه‌نگار با حالت پیش‌فرض خاموش.
- **معیار تکمیل:** Migration روی PostgreSQL خالی و دارای داده اجرا شود؛ قید «یک پیام برای هر نفر در هر batch» و حفظ داده‌های مالی/ربات فعلی آزموده شود.
- **وابستگی:** ندارد.

### BILL-02 — خواندن و فیلتر اطلاعات جدول مالی — انجام‌شده

- ساخت endpoint صفحه‌بندی‌شدهٔ جدول مالی بر پایهٔ محاسبهٔ مالی موجود؛ فیلتر وضعیت در پایگاه‌داده و پیش از صفحه‌بندی، با خلاصهٔ سابقهٔ پیام و بدون query تکی برای هر نفر.
- **معیار تکمیل:** فقط ثبت‌نام فعال با حضور «حاضر» یا «غایب، با هزینه» بیاید؛ «غایب، بدون هزینه» حتی با رسید/موجودی مثبت نیاید؛ بدهی هشتی و کیف پول جدا و `total` درست باشند.
- **وابستگی:** BILL-01.

### BILL-03 — جداسازی رابط حضور و مالی — انجام‌شده

- سبک‌کردن جدول حضور و قراردادن جدول مالی زیر آن، بدون تب؛ انتقال سفارش، امور مالی، رسید و ستون‌های مالی به جدول دوم، با حفظ رفتار فعلی عملیات.
- **معیار تکمیل:** تغییر حضور هر دو جدول را تازه کند؛ سفارش/تسویه از جدول مالی کار کند؛ صفحه‌بندی و اسکرول افقی در دسکتاپ و موبایل درست باشند.
- **وابستگی:** BILL-02.

### BILL-04 — لینک نظرسنجی و کانال‌های قابل استفاده — انجام‌شده

- API ثبت/پاک‌کردن لینک HTTPS نظرسنجی برای همان هشتی و API دسته‌ایِ دسترس‌پذیری پیامک، تلگرام و بله برای ردیف‌های جدول مالی.
- **معیار تکمیل:** دبیر غیرمنتسب دسترسی نداشته باشد؛ کانال غیرفعال یا اتصال رباتِ قطع‌شده قابل انتخاب نباشد؛ بدون لینک نظرسنجی گزینهٔ ارسال آن غیرفعال باشد.
- **وابستگی:** BILL-01 و BILL-02.

### BILL-05 — ویرایش متن و پیش‌نمایش شخصی‌سازی‌شده — انجام‌شده

- ساخت سه حالت صورتحساب، نظرسنجی و پیام ترکیبی با متن عمومی قابل‌ویرایش و داده‌های مالی/لینکِ معتبرِ درج‌شده توسط سرور؛ پیش‌نمایش نهایی برای تک‌تک گیرندگان.
- **معیار تکمیل:** برای هر نفر مبلغ و لینک درست نمایش داده شود؛ نظرسنجیِ تنها متن مطالبهٔ بدهی نداشته باشد؛ ریز سفارش‌ها در پیامک/ربات نباشد؛ پیش‌نمایش هیچ پیام بیرونی نفرستد.
- **وابستگی:** BILL-02 و BILL-04.

### BILL-06 — تأیید ایمن، صف و تاریخچهٔ ارسال — انجام‌شده

- تأیید batch با بازبینی مبلغ، حضور، کانال و لینک نسبت به پیش‌نمایش؛ ایجاد deliveryهای یکتا و API نتیجه/تاریخچه برای کارکنان مجاز همان هشتی.
- **معیار تکمیل:** پیش‌نمایش منقضی یا تغییرکرده با خطای روشن رد شود؛ کلیک/درخواست تکراری پیام تکراری نسازد؛ snapshot و تلاش‌ها قابل پیگیری و مستقل از دفتر مالی باشند.
- **وابستگی:** BILL-01 و BILL-05.

### BILL-07 — ارسال رباتی تلگرام و بله — انجام‌شده

- worker پیام‌های تأییدشده با استفاده از کلاینت‌های فعلی ربات و کنترل زندهٔ اتصال و اعتبار داده‌ها پیش از ارسال؛ ثبت نتیجهٔ مستقل هر نفر.
- **معیار تکمیل:** پاسخ موفق فقط «ارسال‌شده» باشد، نه «خوانده‌شده»؛ خطای مبهم خودکار تکرار نشود؛ قطع اتصال یا تغییر بدهی پیام قدیمی نفرستد؛ تست با کلاینت Fake بگذرد.
- **وابستگی:** BILL-06.

### BILL-08 — کاوه‌نگار و پیگیری تحویل پیامک — انجام‌شده

- آداپتر ارسال شخصی‌سازی‌شده با `localid`، ذخیرهٔ شناسهٔ ارائه‌دهنده، پرس‌وجوی وضعیت و تفکیک «ارسال‌شده»، «تحویل‌شده»، «ناموفق» و «نامشخص».
- **معیار تکمیل:** کلید API از فرانت/گیت پنهان بماند؛ پاسخ نامعلوم یا خطا دوباره‌فرستی ناخواسته ایجاد نکند؛ آزمون Fake برای وضعیت‌ها و محدودیت لینک بگذرد. ارسال واقعی آزمایشی فقط پس از دریافت تنظیمات پنل و تأیید جداگانه انجام شود.
- **وابستگی:** BILL-06.

### BILL-09 — رابط انتخاب، ارسال و پیگیری — انجام‌شده

- انتخاب نفرات فقط از صفحهٔ فعلی جدول مالی؛ نمایش کانال‌های هر نفر، ویرایش متن، پیش‌نمایش فردی، تأیید یک نوبت، نتیجه/تاریخچه و هشدار ارسال مجددِ نامشخص. لینک امن پیام به پرداخت/پیگیری همان هشتی برسد.
- **معیار تکمیل:** یک نفر در نوبت ترکیبی تنها یک پیام داشته باشد؛ افراد تسویه‌شدهٔ حاضر فقط نظرسنجی بگیرند؛ شمار گیرندگان/کانال‌ها قبل از تأیید روشن باشد؛ تغییر صفحه انتخاب را پاک کند؛ رابط موبایل آزموده شود.
- **وابستگی:** BILL-03 تا BILL-08.

### BILL-10 — پذیرش یکپارچه و انتشار مشروط — آزمون فنی لوکال موفق؛ بازبینی و انتشار باقی‌مانده

- آزمون جریان کامل حضور ← سفارش/تخفیف/تسویه ← انتخاب ← پیش‌نمایش ← ارسال/خطا ← تاریخچه، همراه Migration، تست‌های backend/frontend، کنترل امنیت و Smoke لوکال.
- **معیار تکمیل:** همهٔ معیارهای فصل صورتحساب در `hashti-prd-v5.md` تأیید، نتیجهٔ تست‌ها و محدودیت‌های کاوه‌نگار/ربات گزارش و نسخهٔ لوکال برای بازبینی ارائه شود. **پس از تأیید صریح نسخهٔ لوکال**، Commit/Push و استقرار کد و Migration روی سرور انجام و برابری نسخهٔ لوکال، گیت و سرور بررسی شود؛ بدون انتقال دیتابیس لوکال.
- **وابستگی:** BILL-01 تا BILL-09؛ بخش انتشار وابسته به تأیید کاربر و آماده‌بودن تنظیمات کاوه‌نگار است.

### گزارش‌های پیاده‌سازی

برای هر تسک پس از اجرا، یک زیربخش با شناسهٔ آن (`#### BILL-XX — گزارش`) به این قسمت اضافه می‌شود و شامل کار انجام‌شده، فایل‌های تغییرکرده، آزمون‌ها و نتیجهٔ آن‌ها، و محدودیت‌ها یا موارد باقی‌مانده خواهد بود. تا پیش از اجرای تسک، گزارشی برای آن ثبت نمی‌شود.

#### BILL-01 — گزارش

- `events.survey_url` و سه مدل/جدول `event_message_batches`، `event_message_deliveries` و `event_message_attempts` با کلیدهای خارجی، قیود وضعیت/نوع/کانال، قید یکتای «یک پیام برای هر ثبت‌نام در هر نوبت» و ایندکس‌های تاریخچه و صف اضافه شدند. تنظیمات محیطی کاوه‌نگار با کلید محرمانه و حالت پیش‌فرض خاموش افزوده شد؛ هنوز هیچ ارسال پیامکی فعال نشده است.
- فایل‌های اصلی: `backend/app/models/domain.py`، `backend/app/models/messaging.py`، `backend/app/models/__init__.py`، `backend/alembic/versions/d0a6b91e4f23_event_message_schema.py`، `backend/app/core/config.py`، `backend/.env.example` و `deploy/env.example`. تست‌ها در `backend/tests/test_event_message_schema.py`، `backend/tests/test_event_message_config.py`، `backend/tests/test_domain.py` و `backend/tests/test_health.py` به‌روز شدند.
- آزمون تسک روی PostgreSQL تستِ مجزا: **۱۳ تست موفق**؛ شامل ارتقای شِمای خالی، ارتقا کنار رویداد و رکوردهای کیف پول/اتصال ربات، برگشت‌پذیری مهاجرت در تراکنش، قیود یکتایی و اعتبار داده، و خاموش‌بودن پیش‌فرض پیامک. `ruff check` موفق بود. تراکنش‌های مهاجرت آزمایشی برگردانده شدند؛ دیتابیس توسعه و سرور تغییر نکردند.
- اجرای رگرسیون کامل پیش از اصلاح دو انتظار قدیمیِ revision و تعداد جدول، ۱۷۹ موفق و ۵ ناموفق داشت. آن دو انتظار با مهاجرت جدید هماهنگ و در اجرای هدفمند دوباره موفق شدند. سه شکست نامرتبط باقی‌مانده: شمارش مطلقِ داده‌های قبلی در تست گزارش، و دو انتظار متن قدیمی در تست‌های ربات. اصلاح این بخش‌ها در محدودهٔ BILL-01 انجام نشد و پیش از پذیرش نهایی باید جداگانه بررسی شوند.
- هیچ Commit، Push، استقرار یا انتقال دیتابیس انجام نشد. API لینک نظرسنجی، پیش‌نمایش، صف و ارسال پیام در تسک‌های بعدی پیاده می‌شوند.

#### BILL-02 — گزارش

- مسیر مستقل `GET /api/admin/events/{event_id}/financial-registrations` افزوده شد؛ قرارداد جدول حضور قدیمی تغییر نکرد. پاسخ شامل `items`، `total`، `limit` و `offset` است. فقط ثبت‌نام‌های فعال با حضور `present` یا `absent_forfeited` در SQL و پیش از صفحه‌بندی انتخاب می‌شوند؛ ثبت‌نام لغوشده، `pending` و `absent_kept` حتی با رسید یا موجودی کیف پول وارد جدول مالی نمی‌شوند.
- فیلترهای `filter=all|debt|unsent|failed|changed` و `message_kind=bill|survey` فراهم شدند. برای فیلترهای پیامِ صورتحساب فقط بدهکاران، و برای فیلترهای نظرسنجی فقط حاضران بررسی می‌شوند؛ تغییر مبلغ یا لینک با تصویر آخرین پیام سنجیده می‌شود. خلاصهٔ آخرین پیام صورتحساب و نظرسنجی، رسیدهای منتسب به همان هشتی، هزینهٔ فعال، تخفیف، تسویه، بدهی هشتی و موجودی مستقل کیف پول در خروجی‌اند؛ خلاصهٔ پیام و رسیدها به‌صورت دسته‌ای خوانده می‌شوند و برای هر نفر query مجزا اجرا نمی‌شود.
- فایل‌ها: `backend/app/api/admin/attendance.py`، `backend/app/repositories/financial_registrations.py`، `backend/app/services/financial_registrations.py` و `backend/app/services/finance.py`؛ تست در `backend/tests/test_financial_registrations.py`. فرمول و کنترل ناوردایی مالی در تابع مشترک با محاسبهٔ فعلی نگه داشته شد. مجوز مسیر همان `require_event_secretary` است.
- آزمون اختصاصی: **۲ تست موفق** برای حضورهای چهارگانه، ثبت‌نام لغوشده، رسید/اعتبارِ فرد غایبِ بدون هزینه، تفکیک بدهی و کیف پول، فیلترها، صفحه‌بندی پس از فیلتر، تعداد query ثابت و مجوز دبیر. رگرسیون محدود حضور/مالی/مدیریت **۱۰ تست موفق**؛ رگرسیون گستردهٔ backend با کنارگذاشتن سه تست نامرتبطِ از قبل ناموفق **۱۸۳ تست موفق، ۳ کنارگذاشته‌شده**؛ `ruff check .` موفق. تنها هشدار قدیمی FastAPI TestClient باقی است.
- رابط جدول مالی و جابه‌جایی سفارش/عملیات مالی به آن در BILL-03 انجام می‌شود. هیچ Commit، Push، استقرار یا تغییر دیتابیس عملیاتی انجام نشد.

#### BILL-03 — گزارش

- جدول «هشتی‌نشین‌ها و حضور» به نام، موبایل، وضعیت ثبت‌نام، حضور، لینک پروفایل و لغو/فعال‌سازی ثبت‌نام محدود شد. جدول مستقل «مالی و صورتحساب» بلافاصله زیر آن قرار گرفت و هزینهٔ فعال، تخفیف، تسویه، بدهی همین هشتی، موجودی کیف پول، رسید همین هشتی، سفارش‌ها و امور مالی را از API تسک قبل می‌خواند. دو جدول زیر هم‌اند، بدون تب؛ بدهی و موجودی با عنوان و رنگ متمایز دیده می‌شوند.
- دیالوگ‌های موجودِ سفارش و امور مالی، بدون تغییر در منطق/API عملیاتی، از جدول حضور به جدول مالی منتقل شدند. تغییر حضور، ثبت‌نام، مبلغ ورودی، سفارش یا تسویه شمارندهٔ تازه‌سازی مشترک را افزایش می‌دهد و هر دو جدول را به‌روز می‌کند. صفحه‌بندی هر جدول مستقل است و در صورت حذف آخرین ردیف صفحه، شمارهٔ صفحه به بازهٔ معتبر برمی‌گردد؛ هر جدول محدودهٔ اسکرول افقی خودش را دارد.
- فایل‌ها: `frontend/src/components/events/event-attendance-table.tsx` و CSS آن، `frontend/src/components/events/event-financial-table.tsx` و CSS جدید آن، `frontend/src/components/events/event-editor.tsx`، `frontend/src/lib/registrations.ts` و `frontend/tests/registrations.test.mjs`.
- آزمون‌ها: `npm run typecheck` موفق؛ `npm test` با **۸ تست موفق** از جمله مسیرهای مستقل و صفحه‌بندی‌شدهٔ دو جدول؛ `git diff --check` موفق. بررسی کد CSS برای اسکرول افقی در عرض‌های کم انجام شد، اما بازبینی تصویری واقعی روی مرورگر دسکتاپ/موبایل در این نوبت انجام نشد و در پذیرش نهایی BILL-10 لازم است.
- هیچ Commit، Push، استقرار یا تغییر دیتابیس عملیاتی انجام نشد. انتخاب چندنفره و جریان ارسال پیام در تسک‌های بعدی می‌آید.

#### BILL-04 — گزارش

- `GET/PATCH /api/admin/events/{event_id}/survey-link` برای خواندن، ثبت و پاک‌کردن لینک نظرسنجی افزوده شد. فقط لینک بیرونی HTTPS با طول محدود و بدون اطلاعات ورود پذیرفته می‌شود؛ سرور لینک را باز نمی‌کند. تغییر لینک در لاگ ممیزی ثبت می‌شود و برای هشتی لغوشده قابل ویرایش نیست.
- `GET /api/admin/events/{event_id}/message-options?registration_ids=...` وضعیت پیامک، تلگرام و بله را برای حداکثر ۱۰۰ ردیف جدول مالی به‌صورت دسته‌ای برمی‌گرداند. ثبت‌نام خارج از همان هشتی، لغوشده، در انتظار حضور یا غایبِ بدون هزینه پذیرفته نمی‌شود. بدهی مثبت برای صورتحساب و حضور واقعی همراه لینک برای نظرسنجی لازم است؛ بستر غیرفعال یا اتصال رباتِ لغوشده قابل انتخاب نیست. شناسهٔ چت و کلید API در پاسخ نیستند.
- فایل‌ها: `backend/app/api/admin/event_messages.py`، `backend/app/schemas/event_messages.py`، `backend/app/services/event_messages.py`، `backend/app/repositories/financial_registrations.py` و `backend/app/main.py`؛ آزمون در `backend/tests/test_event_message_options.py`. محاسبهٔ مالی SQL بین جدول مالی و تشخیص امکان صورتحساب مشترک شد.
- آزمون هدفمند BILL-04 و BILL-02: **۳ تست موفق**. `ruff check backend/app` موفق. رگرسیون کامل backend: **۱۸۴ موفق، ۳ ناموفقِ قدیمی و نامرتبط** (دو انتظار متن ربات و یک شمارش مطلق در گزارش‌ها)؛ شکست تازه‌ای مربوط به این تسک دیده نشد.
- این تسک فقط API و اعتبارسنجی را آماده می‌کند؛ رابط انتخاب و ارسال در BILL-09، و بازبینی مجدد داده‌ها هنگام تأیید/ارسال در BILL-06 و BILL-07 انجام می‌شود. هیچ پیام، Commit، Push، استقرار یا تغییر دیتابیس عملیاتی در این تسک انجام نشد.

#### BILL-05 — گزارش

- `GET /api/admin/events/{event_id}/message-templates` قالب‌های پیش‌فرض سه نوع پیام و `POST /api/admin/events/{event_id}/message-previews` پیش‌نمایش شخصی‌سازی‌شده را برای حداکثر ۵۰ ثبت‌نام یکتا فراهم می‌کنند. هر ردیف فقط یک نوع پیام و یک کانال دارد. متن عمومیِ سلام، مقدمه و پایان قابل‌ویرایش است؛ شماره و عنوان هشتی، نام هشتی‌نشین، مبلغ‌های معتبر و لینک‌ها فقط در سرور درج می‌شوند. ورود شماره، لینک یا placeholder در بخش‌های قابل‌ویرایش رد می‌شود.
- صورتحساب فقط برای بدهی مثبت، نظرسنجی فقط برای حاضرِ دارای لینک، و پیام ترکیبی فقط برای شخص واجد هر دو شرط ساخته می‌شود. نظرسنجیِ تنها متن مطالبهٔ بدهی ندارد. پیامک فقط بدهی و لینک پیگیری را می‌آورد؛ ربات خلاصهٔ جمع هزینه، تخفیف، تسویه و بدهی را، بدون ریز سفارش، نشان می‌دهد. اعداد مبلغ و شمارهٔ هشتی فارسی‌اند. متن بلند پیامک با تخمین تعداد بخش‌ها هشدار می‌گیرد.
- پیش‌نمایش و snapshot مقصد/متن/مالی در `event_message_batches` با وضعیت `draft` و انقضای ۱۰دقیقه‌ای ذخیره می‌شود؛ هیچ `delivery` یا ارسال بیرونی ساخته نمی‌شود. اطلاعات چت ربات در پاسخ فرانت افشا نمی‌شود. لینک پیگیری `/events/{id}?payment=1` پنجرهٔ پرداخت همان هشتی را باز می‌کند و بازگشت امن پس از ورود یا تغییر رمز را حفظ می‌کند.
- فایل‌ها: `backend/app/api/admin/event_messages.py`، `backend/app/schemas/event_messages.py`، `backend/app/services/event_messages.py`، `backend/app/repositories/financial_registrations.py`، `backend/tests/test_message_previews.py` و بخش‌های کوچک مرتبط در `frontend/src/components/`، `frontend/src/app/change-password/page.tsx`، `frontend/src/lib/event-return-path.ts` و `frontend/tests/event-payment-link.test.mjs`.
- آزمون‌های هدفمند BILL-02/04/05 پس از آخرین تغییر backend: **۶ موفق**؛ `ruff check backend/app` موفق. رگرسیون backend با کنارگذاشتن همان سه شکست قدیمیِ نامرتبط: **۱۸۷ موفق، ۳ کنارگذاشته‌شده** (قبل از ریزاصلاح نهاییِ خواندن واحد؛ تست‌های هدفمند پس از آن دوباره موفق شدند). `npm run typecheck` و **۹ تست فرانت** موفق. بازبینی تصویری مرورگر انجام نشد.
- تأیید draft، کنترل کهنگی، صف، تاریخچه و پاک‌سازی draft منقضی در BILL-06 می‌آیند؛ کارگر ارسال در BILL-07/08 و رابط کامل انتخاب/پیش‌نمایش در BILL-09. هیچ پیام، Commit، Push یا استقراری انجام نشد؛ دیتابیس عملیاتی تغییر نکرد.

#### BILL-06 — گزارش

- `POST /api/admin/events/{event_id}/message-batches/{batch_id}/confirm` فقط برای سازندهٔ پیش‌نمایش یا مدیر هشتی مجاز است. batch، هشتی و ثبت‌نام‌های منتخب به ترتیب ثابت در یک تراکنش قفل می‌شوند؛ انقضا، لغو هشتی، حضور/ثبت‌نام، مبلغ و تخفیف/تسویه، لینک نظرسنجی، شماره یا اتصال ربات، تنظیمات کانال و متن نهایی دوباره سنجیده می‌شوند. هر مغایرت کل نوبت را با `409 preview_stale` رد می‌کند؛ تأیید تکراری همان deliveryهای قبلی را بازمی‌گرداند.
- هر گیرنده دقیقاً یک delivery یکتا در batch با وضعیت `queued` و snapshot مالی/متن دارد. هنوز هیچ پیام واقعی ارسال نمی‌شود و دفتر مالی تغییر نمی‌کند. draftهای منقضیِ بیش از یک روز هنگام پیش‌نمایش جدید پاک می‌شوند؛ draft تازه‌منقضی برای خطای روشنِ کهنگی باقی می‌ماند.
- API نتیجهٔ batch و تاریخچهٔ صفحه‌بندی‌شدهٔ هر ثبت‌نام، وضعیت، تلاش‌ها و مقصد snapshot پیامک را فقط به دبیر مجاز همان هشتی برمی‌گرداند. شناسهٔ چت ربات در پاسخ نیست. زمان‌ها با UTC یکسان‌سازی شده‌اند.
- فایل‌ها: `backend/app/api/admin/event_messages.py`، `backend/app/services/event_messages.py` و آزمون‌های `backend/tests/test_message_confirmation.py`. `ruff check backend/app backend/tests` موفق؛ آزمون‌های هدفمند BILL-02/04/05/06: **۱۰ موفق**. رگرسیون کامل: **۱۹۱ موفق، ۳ شکست قدیمی و نامرتبط** (دو انتظار متن ربات و یک شمارش مطلق گزارش‌ها)؛ شکست جدیدی از BILL-06 دیده نشد.
- هیچ Commit، Push، استقرار، تغییر دیتابیس عملیاتی یا ارسال پیام بیرونی انجام نشد. ارسال واقعی و بازبینی پیش از ارسال در BILL-07/08 می‌آیند.

#### BILL-07 — گزارش

- worker مستقل `dispatch_bot_event_messages` فقط deliveryهای تأییدشدهٔ تلگرام/بله را با `FOR UPDATE SKIP LOCKED` و تراکنش کوتاه برمی‌دارد. برای هر گیرنده تلاش یکتا با وضعیت `processing` ثبت می‌شود؛ پیش از تماس شبکه، متن، بدهی، حضور، لینک نظرسنجی، عنوان هشتی، اتصال فعال ربات، مقصد و تنظیمات کانال دوباره با پیش‌نمایش مقایسه می‌شوند. دادهٔ عوض‌شده `stale` می‌شود و پیامی نمی‌رود.
- تماس با کلاینت‌های فعلی ربات خارج از تراکنش است و متن بدون `parse_mode` ارسال می‌شود. شناسهٔ معتبرِ پاسخ فقط `sent` است، نه `delivered`؛ خطای قطعی `failed` و خطای شبکه/نتیجهٔ مبهم یا پاسخ بدون شناسه `unknown` می‌شود. هیچ‌یک خودکار تکرار نمی‌شوند؛ کار نیمه‌تمام قدیمی نیز به‌صورت محافظه‌کارانه `unknown` می‌شود. شکست یک نفر بقیهٔ نوبت را متوقف نمی‌کند. هیچ تغییری در دفتر مالی یا `bot_outbox` فعلی داده نشد.
- فرمان‌های محلی `python -m app.bot.cli dispatch-event-messages-once --limit 20` و `python -m app.bot.cli event-message-status` برای اجرای یک‌باره و پایش شمار وضعیت‌ها/قدیمی‌ترین صف افزوده شدند؛ هیچ زمان‌بند یا ارسال واقعی در این تسک اجرا نشد.
- فایل‌ها: `backend/app/services/event_message_dispatch.py`، `backend/app/bot/cli.py`، بازاستفادهٔ بررسی زنده در `backend/app/services/event_messages.py` و `backend/tests/test_event_message_dispatch.py`. `ruff check app tests` موفق؛ **۶ آزمون FakeClient** برای ارسال، کهنگی، قطع اتصال، خطای قطعی/مبهم، بازیابی، استقلال گیرندگان و قفل همزمان موفق. رگرسیون کامل backend: **۱۹۷ موفق، همان ۳ شکست قدیمیِ نامرتبط** (دو متن قدیمی ربات و یک شمارش مطلق گزارش‌ها)؛ شکست جدیدی نبود.
- هیچ Commit، Push، استقرار، تغییر دیتابیس عملیاتی یا پیام واقعی انجام نشد. ارسال پیامک در BILL-08 و رابط انتخاب/پیگیری در BILL-09 می‌آیند.

#### BILL-08 — گزارش

- آداپتر REST کاوه‌نگار با درخواست HTTPS و `POST` ساخته شد. هر پیام تأییدشدهٔ SMS با `localid` برابر شناسهٔ پایدار delivery ارسال می‌شود؛ `messageid` و وضعیت ارائه‌دهنده جداگانه ذخیره می‌شوند. کلید API فقط از تنظیمات محرمانهٔ بک‌اند خوانده می‌شود و متن پاسخ/نشانی حاوی کلید در خطاها ذخیره یا چاپ نمی‌شود.
- worker پیامک پیش از تماس شبکه، همان کنترل زندهٔ بدهی، حضور، شماره و متن تسک BILL-07 را انجام می‌دهد. پاسخ پذیرفته‌شده `sent` است، نه `delivered`؛ خطای قطعی `failed` و نتیجهٔ مبهم `unknown` می‌شود. هیچ وضعیت مبهمی خودکار دوباره ارسال نمی‌شود. استعلام مستقل، وضعیت را با `messageid` یا برای پاسخ مبهم با `localid` می‌گیرد و تحویل، شکست یا نامشخص‌بودن را تفکیک می‌کند؛ بازه‌های استعلام مطابق مستندات به‌ترتیب ۴۸ و ۱۲ ساعت‌اند. کد `100` اثبات شکست نیست و وضعیت قطعیِ ساختگی تولید نمی‌کند.
- فرمان‌های محلی `python -m app.bot.cli dispatch-sms-once --limit 20` و `python -m app.bot.cli reconcile-sms-once --limit 20` افزوده شدند؛ هیچ‌کدام در این تسک با کلید واقعی اجرا نشدند. محدودیت لینک در پنل کاوه‌نگار با کد `420` در آزمون Fake پوشش داده شد و پیش از ارسال واقعی نیاز به بررسی تنظیمات پنل دارد. مرجع قرارداد: [مستندات REST کاوه‌نگار](https://kavenegar.com/rest.html).
- فایل‌ها: `backend/app/services/kavenegar.py`، `backend/app/services/sms_message_dispatch.py`، بخش مشترک `backend/app/services/event_message_dispatch.py`، `backend/app/bot/cli.py` و آزمون‌های `backend/tests/test_kavenegar.py` و `backend/tests/test_sms_message_dispatch.py`. آزمون هدفمند پیامک و صف ربات: **۱۷ موفق**؛ `ruff check app tests` موفق؛ رگرسیون کامل بک‌اند: **۲۰۸ موفق، همان ۳ شکست قدیمیِ نامرتبط** (دو انتظار متن قدیمی ربات و یک شمارش مطلق گزارش‌ها).
- هیچ پیامک واقعی، Commit، Push، استقرار یا تغییر دیتابیس عملیاتی انجام نشد. رابط انتخاب و پیگیری در BILL-09 می‌آید.

#### BILL-09 — گزارش

- جدول مالی هشتی فیلترهای «دارای بدهی»، «بدون ارسال»، «ناموفق» و «مبلغ/لینک تغییرکرده» با موضوع صورتحساب یا نظرسنجی را از API صفحه‌بندی‌شده می‌خواند. وضعیت آخرین پیام هر موضوع و تغییر پس از آن کنار هر نفر دیده می‌شود. بسترهای در دسترس هر نفر مشخص‌اند و انتخاب تکی/همه فقط در صفحهٔ فعلی انجام می‌شود؛ تغییر صفحه، فیلتر یا تازه‌سازی انتخاب را پاک می‌کند.
- بخش پیام‌رسانی زیر جدول مالی افزوده شد: ثبت لینک HTTPS نظرسنجی و نمایش دامنهٔ آن، تعیین نوع و کانال هر گیرنده، ویرایش متن عمومی قالب‌ها، پیش‌نمایش متن نهاییِ شخصی‌سازی‌شده و مبلغ هر نفر، شمار پیام‌ها به تفکیک بستر و هشدار پیامک چندبخشی. برای پیام قبلی با نتیجهٔ نامشخص، تأیید آگاهانهٔ احتمال ارسال تکراری لازم است. پیش‌نمایش منقضی یا تغییرکرده دوباره درخواست می‌شود. تأیید نوبت فقط deliveryها را در صف قرار می‌دهد؛ نتیجهٔ مستقل هر نفر با تازه‌سازی و تاریخچهٔ کامل همان ثبت‌نام قابل پیگیری است.
- رابط موبایل برای فیلترها و فرم پیام به چیدمان کم‌عرض تغییر می‌کند و جدول مالی اسکرول افقی مستقل دارد. فایل‌ها: `frontend/src/components/events/event-financial-table.tsx` و CSS آن، `frontend/src/components/events/event-message-panel.tsx` و CSS جدید آن، `frontend/src/lib/event-messages.ts`، `frontend/src/lib/registrations.ts`، `frontend/src/lib/api.ts` و تست‌های فرانت مرتبط.
- `npm run typecheck` موفق؛ `npm test` با **۱۱ تست موفق**؛ آزمون‌های بک‌اندِ گزینهٔ کانال، پیش‌نمایش و تأیید/تاریخچه **۸ موفق**. بازبینی تصویری واقعی دسکتاپ/موبایل و آزمون پذیرش یکپارچه در BILL-10 لازم است.
- هیچ پیام واقعی، Commit، Push، استقرار یا تغییر دیتابیس عملیاتی انجام نشد. ارسال بیرونی تنها با اجرای worker مستقل و پس از تأیید جداگانهٔ کاربر انجام می‌شود.

#### BILL-10 — گزارش پذیرش لوکال

- آزمون یکپارچهٔ جدید مسیر جدول مالی ← انتخاب کانال و پیش‌نمایش پیام ترکیبی ← تأیید صف ← خطای قطعی Fake ← تاریخچه/وضعیت جدول را پوشش می‌دهد و ثابت می‌کند تعداد سفارش، تخفیف و تراکنش کیف پول در اثر پیام‌رسانی تغییر نمی‌کند. فایل: `backend/tests/test_bill_acceptance.py`.
- سه انتظار قدیمی تست‌ها با متن فعلی ربات و دادهٔ واقعیِ دیتابیس تست هماهنگ شد؛ منطق برنامه برای این موارد تغییر نکرد. فایل‌ها: `backend/tests/test_bot_acceptance_integration.py`، `backend/tests/test_bot_payment_review_handlers.py` و `backend/tests/test_reports.py`.
- Migration افزایشی `d0a6b91e4f23` پس از بازبینی روی دیتابیس **لوکال** اعمال و `alembic current` روی `head` تأیید شد؛ دیتابیس سرور یا دادهٔ لوکال به سرور منتقل نشد. `ruff check app tests`، **۲۱۲ تست بک‌اند**، `npm run typecheck`، **۱۱ تست فرانت** و `npm run build` موفق بودند. Smoke مسیر سلامت API و صفحهٔ ورود لوکال هر دو HTTP ۲۰۰ بود. تنها هشدار آزمون‌ها مربوط به deprecation در وابستگی Starlette/httpx است.
- مجوز دبیر همان هشتی، Origin/CSRF برای تغییرات، کنترل snapshot پیش از تأیید و ارسال، یکتایی پیام هر نفر در نوبت، تفکیک `sent` از `delivered` و ماندگاری تاریخچه با تست‌های Fake و بازبینی کد بررسی شد. فایل `backend/.env` شامل کلیدها در `.gitignore` است؛ هیچ SMS واقعی یا worker ارسال صورتحساب اجرا نشد و کاوه‌نگار محلی خاموش ماند.
- سایت و API روی `127.0.0.1:3000` و `127.0.0.1:8000` بالا آمدند. هویت توکن‌های تلگرام و بله با `getMe` تأیید و در تنظیمات محلی فعال شد؛ polling تلگرام اجرا شد. بله در کد فعلی فقط webhook دارد و بدون نشانی HTTPS عمومی، پیام ورودی به لوکال نمی‌رسد؛ برای آزمون تعاملی بله باید مسیر دریافت جداگانه فراهم شود. بازبینی تصویری واقعی پنل در دسکتاپ/موبایل و ارسال آزمایشی کاوه‌نگار هنوز انجام نشده‌اند.
- Commit، Push و استقرار مطابق توافق فقط پس از تأیید صریح نسخهٔ لوکال انجام می‌شوند؛ تا آن زمان BILL-10 از نظر انتشار کامل نیست.

#### BILL-10 — اصلاح پردازش خودکار صف پیام ربات در لوکال

- علت ماندن پیام‌های تأییدشده در صف این بود که `poll-telegram` فقط صف عادی ربات را پردازش می‌کرد و صف جدید صورتحساب/نظرسنجی تنها فرمان یک‌باره داشت. فرمان پیوستهٔ `work-event-messages` با توقف ایمن، فاصلهٔ قابل‌تنظیم و لاگ بدون متن پیام/کلید افزوده شد؛ این worker به پیامک کاوه‌نگار دست نمی‌زند.
- تست worker و مسیرهای ارسال با Fake و کل مجموعهٔ **۲۱۴ تست بک‌اند** موفق بود. دو پیام تستی تأییدشدهٔ محمد ملکی، یکی ترکیبی و یکی صورتحساب، با رضایت کاربر روی لوکال پردازش شدند: `sent=2`، `queued=0`، بدون `failed` یا `unknown`. `sent` تأیید دریافت/خواندن نیست. worker محلی برای پیام‌های بعدی روشن ماند.
- همچنان هیچ Commit، Push یا استقراری انجام نشد؛ برای انتشار بعدی، این پردازشگر باید به‌عنوان سرویس مستقل کنار API و poller راه‌اندازی شود.

#### BILL-10 — اصلاح رابط مالی و الگوی مشترک پیام در لوکال

- شماره تماس و وضعیت هر سه بسترِ تلگرام، بله و پیامک در ردیف مالی آشکار شد. فاصله و ظاهر بخش پیام‌رسانی، فیلدهای انتخاب، پیش‌نمایش و پنجرهٔ تاریخچه بازطراحی شد.
- در هر نوبت یک نوع پیام و یک الگوی متن مشترک برای گیرندگان انتخاب می‌شود؛ بستر هر نفر مستقل می‌ماند. پس از ساخت پیش‌نمایش، همان الگو قابل ویرایش است و متغیرهای نام، اطلاعات مالی و لینک‌ها هنگام ساخت متن نهاییِ هر نفر در سرور جای‌گذاری می‌شوند. تغییر الگو پیش‌نمایش قبلی را غیرقابل‌تأیید می‌کند. مسیر قدیمی API برای نوبت‌های موجود حفظ شد.
- آزمون‌های هدفمند پیش‌نمایش/تأیید/ارسال/پذیرش بک‌اند **۱۵ موفق**، مجموعهٔ کامل بک‌اند **۲۱۵ موفق**، `ruff check`، `npm run typecheck` و **۱۱ تست فرانت** موفق بودند. هیچ پیام واقعی، Commit، Push یا استقراری در این اصلاح انجام نشد.

#### پرداخت هشتی با رسید — پیاده‌سازی محلی (۲۰۲۶/۱۲/۰۹)

- انجام شد: ایجاد ورودی هنگام ثبت‌نام، بدون وابستگی به حضور؛ ثبت حضور ورودی را تکرار نمی‌کند. ثبت‌نام مجدد پس از لغو، ورودی جدید می‌سازد ولی از کیف پول خودکار برداشت نمی‌کند.
- تأیید رسید هشتی در یک تراکنش، شارژ و تسویهٔ همان حساب/هشتی تا سقف مبلغ رسید و بدهی زنده را انجام می‌دهد. موجودی قبلی مصرف نمی‌شود؛ اضافهٔ مبلغ و رسید مستقل در کیف پول می‌ماند. تسویهٔ خودکار در سابقهٔ قابل‌لغو ثبت می‌شود.
- ربات‌های تلگرام و بله: شارژ مستقل، پرداخت هشتی‌ها، ثبت رسید مستقیم حتی با کیف پول خالی، ادامهٔ پرداخت بعد از اتصال حساب، مرحلهٔ اختیاری پرداخت پس از ثبت‌نام، راهنمای سهم همراه در ثبت‌نام گروهی و دکمهٔ پرداخت زیر صورتحساب/پیام ترکیبی اضافه شد. مبلغ یا مالکیت از متن پیام قدیمی گرفته نمی‌شود؛ مجدداً بررسی می‌شود.
- متن فرم رسید صفحهٔ هشتی و پروفایل سایت با منطق جدید هماهنگ شد. انتقال اعتبار همراه همچنان دستی و با اصلاح دو کیف پول است.
- دو مهاجرت روی دیتابیس محلی اعمال شد. فقط ثبت‌نام فعالِ بدون سابقهٔ هزینه با حضور نامشخص در هشتی آینده برای ورودی اولیه تکمیل می‌شود؛ آرشیو و لغوشده‌ها تغییر نمی‌کنند. آزمون اختصاصی این محدودیت موفق بود.
- نتیجهٔ بررسی: مجموعهٔ کامل بک‌اند **۲۳۲ تست موفق**؛ پس از آخرین اصلاح مسیر ربات **۱۵ تست هدفمند موفق** (شامل تست‌های جدید ثبت‌نام فردی و گروهی). **۱۱ تست فرانت**، TypeScript، بررسی ایستای فایل‌های تغییرکرده و smoke اتصال فرانت/API/PostgreSQL موفق بود. هشدار موجود مربوط به مهاجرت آیندهٔ TestClient از httpx است.
- فرانت و بک روی localhost روشن شدند. هیچ پیام واقعی ارسال نشد، poller/worker ربات روشن نشد، Commit/Push/Deploy انجام نشد و دیتابیس آنلاین دست‌نخورده ماند.

## تغییر منطق ثبت‌نام در سایت — «شما و همراهانتان» و ورود با OTP

مرجع طراحی فنی: فصل ۲۲ [tech-design-v5.md](tech-design-v5.md). قراردادهای جدید، از جمله اتمیک‌بودن ثبت گروه در سایت، در WEBREG-01 تثبیت شده‌اند.

تاریخ برنامه‌ریزی: ۲۰۲۶/۱۲/۱۱. وضعیت: برنامه‌ریزی؛ هیچ‌یک از تسک‌های این بخش هنوز پیاده‌سازی نشده است.

### دامنه و قواعد مورد توافق

- این بخش فقط سایت را پوشش می‌دهد؛ تغییر مسیر ثبت‌نام ربات‌ها تسک مستقل آینده است. منطق مالی، مالکیت وجه، رسید، تخفیف و تسویه تغییر نمی‌کند.
- فرم شامل «شما» (غیرقابل حذف) و همراهان اختیاری است؛ دکمه «افزودن همراه» و عنوان‌های «همراه اول شما»، «همراه دوم شما» و… استفاده می‌شوند. «شما» همان صاحب حساب واردشده است، نه ادعای احراز هویت واقعی فرد پشت گوشی. صحت نام همراهان و رضایت آن‌ها با OTP تضمین نمی‌شود.
- کاربر دارای نشست معتبر، اطلاعات خود را از حساب می‌بیند و با تأیید نهایی ثبت‌نام می‌کند؛ ورود یا OTP مجدد لازم نیست. حساب‌های قدیمی مشمول تأیید اجباری، مهاجرت هویت یا مسدودسازی جدید نمی‌شوند؛ قواعد تأیید شماره برای ساخت/فعال‌سازی حساب از این پس اعمال می‌شوند.
- کاربر واردنشده می‌تواند فرم را تکمیل کند؛ پیش از ثبت نهایی وارد حساب می‌شود. پیش‌نویس تا آن زمان ثبت‌نام، بدهی، پروفایل همراه یا اعلان ثبت‌نام ایجاد نمی‌کند. ظرفیت طبق PRD فقط اطلاع مدیریتی است و رزرو یا مانع ثبت‌نام نیست.
- ورود با رمز و ورود با کد پیامکی دو انتخاب مستقل‌اند. OTP ورود، رمز موجود را تغییر نمی‌دهد. ساخت/فعال‌سازی حساب جدید و بازیابی رمز نیز با اثبات مالکیت شماره انجام می‌شوند. تعیین رمز هنگام ورود/ساخت حساب با OTP اجباری نیست؛ امکان تعیین رمز بعدی باید فراهم باشد.
- شمارهٔ تأییدشده به پروفایل موجود همان شماره وصل می‌شود؛ اگر پروفایلی نیست، مشخصات لازم گرفته می‌شود. وجود پروفایل با وجود حساب ورود یکسان نیست. اتصال به پروفایل و افشای مشخصات آن قبل از اثبات مالکیت شماره انجام نمی‌شود.
- اگر شمارهٔ پیش‌نویس با حساب واردشده متفاوت باشد، تفاوت صریحاً نمایش داده می‌شود و کاربر با اطلاعات حساب تأیید می‌کند یا حساب را عوض می‌کند؛ اتصال براساس نام یا تبدیل خودکار اطلاعات قبلی به همراه ممنوع است.
- ثبت‌کنندهٔ همراهان قابل پیگیری است؛ همراهان OTP دریافت نمی‌کنند و صرف ثبت‌نامشان حساب ورود یا رمز ایجاد نمی‌کند. اگر خود کاربر قبلاً ثبت‌نام فعال دارد، فقط همراهان جدید اضافه می‌شوند و هزینهٔ خودش تکرار نمی‌شود.
- محدودیت‌های موجود تعداد افراد حفظ می‌شوند؛ تعیین سقف تازه یا یکسان‌سازی سایت و ربات شرط این کار نیست. حفاظت از ارسال OTP و تکرار درخواست‌ها همچنان لازم است.
- کار ابتدا در لوکال انجام می‌شود؛ این جدول مجوز Push یا Deploy نیست. انتشار پس از تأیید جداگانه است و دیتابیس لوکال هرگز به سرور منتقل نمی‌شود.

### جدول تسک‌ها

| شناسه | عنوان | توضیحات و معیار تکمیل | وابستگی | وضعیت انجام |
| --- | --- | --- | --- | --- |
| WEBREG-01 | تثبیت قرارداد مسیر ثبت‌نام و حساب | بررسی مسیرهای فعلی و تعریف قرارداد API، حالت‌های پیش‌نویس/ورود/تأیید، خطاهای قابل نمایش، تشخیص پروفایل در برابر حساب و ثبت‌کنندهٔ گروه. حفظ رفتار حساب‌های قدیمی و API مورد استفادهٔ ربات‌ها؛ مستندکردن رفتار ثبت گروه در خطای یک عضو و ظرفیت غیرالزام‌آور. | — | انجام شده |
| WEBREG-02 | زیرساخت امن چالش OTP | ایجاد مدل و مهاجرت افزایشی برای چالش‌های کوتاه‌عمر و مقید به شماره و هدف، نگهداری امن کد بدون متن خام، مصرف یک‌باره و اتمیک، سقف تلاش، فاصله ارسال مجدد و محدودیت شماره/مبدأ. عدم ثبت کد و کلید در لاگ؛ آزمون انقضا، تکرار و هم‌زمانی. | WEBREG-01 | انجام شده |
| WEBREG-03 | اتصال ارسال کد به کاوه‌نگار | استفاده از کلاینت/تنظیمات موجود در صورت سازگاری و تعریف تنظیم الگوی تأیید OTP مستقل از متن صورتحساب. مدیریت timeout و خطای ارائه‌دهنده، جلوگیری از ارسال بی‌رویه و خروجی غیرقابل استفاده برای کشف حساب‌ها. تست با Fake؛ کلید و کد در Git یا لاگ نیاید؛ ارسال واقعی فقط در آزمون کنترل‌شده. | WEBREG-02 | انجام شده؛ آزمون واقعی معوق |
| WEBREG-04 | بک‌اند ورود، ایجاد حساب و بازیابی با OTP | پیاده‌سازی ورود بدون تغییر رمز، ساخت/فعال‌سازی حساب پس از تأیید شماره و اتصال امن به پروفایل موجود یا ایجاد پروفایل جدید؛ صدور نشست با حفاظت‌های فعلی. بازیابی/تعیین رمز با مجوز مناسب و حفظ ورود با رمز. رعایت حساب غیرفعال، جلوگیری از ساخت تکراری و مصرف چالش در هدف دیگر؛ بدون اجبار OTP برای حساب‌های قدیمی. | WEBREG-02، WEBREG-03 | انجام شده؛ فعال‌سازی واقعی معوق |
| WEBREG-05 | رابط ورود و تکمیل حساب | دو انتخاب روشن «ورود با رمز عبور» و «ورود با کد یک‌بارمصرف»، ورود کد، شمارش معکوس ارسال مجدد، اصلاح شماره، خطا و تلاش دوباره. فرم نام برای پروفایل جدید و مسیر بازیابی/تعیین رمز؛ بازگشت امن به پیش‌نویس ثبت‌نام. ظاهر فارسی، RTL، موبایل و دسترس‌پذیر با پذیرش ارقام فارسی و انگلیسی. | WEBREG-04 | انجام شده؛ فعال‌سازی واقعی معوق |
| WEBREG-06 | ثبت‌نام احرازشده در بک‌اند سایت | الزام نشست معتبر در endpoint ثبت‌نام سایت و استخراج هویت «شما» از نشست، نه دادهٔ قابل جعل فرم. ثبت نسبت ثبت‌کننده با همراهان و ممیزی مناسب؛ عدم ساخت حساب ورود برای همراه. مسیر ربات/ادمین جدا و سازگار بماند. کنترل شماره تکراری، خودِ ازقبل‌ثبت‌نام‌شده، همراه تکراری و وضعیت هشتی؛ ظرفیت مانع نیست. جلوگیری اتمیک از ثبت یا هزینهٔ تکراری در retry و درخواست هم‌زمان. | WEBREG-01، WEBREG-04 | انجام شده |
| WEBREG-07 | بازطراحی فرم «شما و همراهانتان» | جایگزینی عنوان نفر اول با «شما»، پرکردن از حساب برای کاربر واردشده و غیرقابل‌تغییر بودن شمارهٔ حساب از این فرم. افزودن/حذف همراه با عنوان مناسب، خطاهای هر عضو و نمایش ثبت‌نام قبلی خود کاربر. حفظ محدودیت فعلی تعداد، ظاهر هماهنگ سایت و موبایل؛ عدم تغییر منطق مالی. | WEBREG-06 | انجام شده |
| WEBREG-08 | پیش‌نویس، بازگشت از ورود و تأیید نهایی | حفظ محدود و امن پیش‌نویس هنگام ورود/ساخت حساب/انقضای نشست، تعیین عمر و پاک‌سازی پس از موفقیت یا انصراف و عدم ذخیره رمز/OTP در آن. نمایش اختلاف حساب با شمارهٔ فرم و جلوگیری از ثبت خاموش برای فرد دیگر. خلاصهٔ قابل اصلاح و تأیید نهایی؛ برای نشست معتبر ورود اضافی نباشد. مدیریت نتیجهٔ اعضا، وضعیت هشتی و تکرار درخواست مطابق قرارداد WEBREG-01. | WEBREG-05، WEBREG-07 | انجام شده |
| WEBREG-09 | آزمون یکپارچه و رگرسیون | آزمون ورود با رمز و OTP، ساخت حساب با/بدون پروفایل، بازیابی، حفظ رفتار حساب قدیمی، حساب غیرفعال، اختلاف شماره، ثبت فردی/گروهی و افزودن همراه به ثبت‌نام موجود. پوشش انقضای نشست/کد، محدودیت‌ها، ظرفیت غیرالزام‌آور، هم‌زمانی، دوبار کلیک و دورزدن فرانت؛ اطمینان از عدم تغییر مالی و عدم شکستن ربات و ثبت‌نام مدیریتی. | WEBREG-03، WEBREG-04، WEBREG-06، WEBREG-08 | انجام شده |
| WEBREG-10 | پذیرش لوکال، مستندسازی و آماده‌سازی انتشار | بازبینی واقعی دسکتاپ/موبایل، دسترس‌پذیری و متن‌ها؛ اجرای تست‌ها، typecheck و build، بررسی مهاجرت افزایشی و تنظیمات امن کاوه‌نگار. ثبت نتایج و محدودیت‌ها در همین بخش و تهیه چک‌لیست انتشار شامل جداسازی env و دیتابیس‌ها. استقرار یا Push فقط با تأیید بعدی؛ صرف آماده‌سازی به معنی انتشار نیست. | WEBREG-09 | انجام شده؛ محدودیت‌ها و فعال‌سازی واقعی OTP معوق |

### شیوهٔ ثبت پیشرفت

- وضعیت پایهٔ هر ده تسک «انجام نشده» است؛ در شروع به «در حال انجام» و فقط پس از تکمیل معیارها و بررسی به «انجام شده» تغییر کند. مانع یا کار ناتمام باید صریح نوشته شود.
- بعد از اجرای هر تسک، گزارش با عنوان `WEBREG-XX — گزارش` در همین بخش اضافه شود: تغییرات واقعی، فایل‌ها و مهاجرت‌ها، آزمون‌ها و نتیجه، تصمیم‌های نهایی، محدودیت‌ها و موارد باقی‌مانده.
- هر اجرای مهاجرت، ارسال پیامک واقعی، تغییر تنظیمات یا انتشار با ذکر محیط لوکال/سرور ثبت شود؛ هیچ مقدار محرمانه یا دادهٔ شخصی در گزارش نوشته نشود.

### گزارش اجرای تسک‌ها

#### WEBREG-01 — گزارش

- مسیرهای واقعی `POST /api/public/events/{event_id}/register`، `POST /api/auth/guest/register`، `POST /api/auth/guest/login`، مدل‌های `Guest`/`GuestAccount`/`Registration` و سرویس مشترک ثبت‌نام بررسی شدند. قرارداد نهایی پاسخ، خطا، idempotency، پیش‌نویس، تأیید، هویت صاحب حساب و ثبت‌کنندهٔ همراه در [سند طراحی فنی](tech-design-v5.md) تثبیت شد.
- در سایت، گروه به‌شکل همه یا هیچ ثبت می‌شود. عضو فعالِ ازقبل‌ثبت‌نام‌شده نتیجهٔ `already_registered` می‌گیرد و هزینهٔ دوباره ایجاد نمی‌کند؛ ثبت‌نام لغوشده با این مسیر بازفعال نمی‌شود. در پیاده‌سازی اولیهٔ این تسک، برخلاف PRD، ظرفیت به‌عنوان مانع سخت در نظر گرفته شد؛ این تصمیم بعداً اصلاح شد و ظرفیت فقط اطلاع مدیریتی است. مسیر ربات فعلی، که نتیجهٔ جزئی می‌دهد، مستقل می‌ماند.
- حساب‌های قدیمی بدون OTP اجباری به ثبت‌نام ادامه می‌دهند. مسیر ساخت حساب بدون اثبات شماره هم‌زمان با فعال‌شدن مسیر جدید بسته می‌شود؛ نشست و شمارهٔ ثبت‌کننده از سرور خوانده می‌شود. ویرایش پروفایل و تغییر شماره در دامنهٔ این تسک‌ها نیست.
- در مرحلهٔ قراردادی فقط `backlog.md` و سند طراحی ثبت‌نام وب (اکنون ادغام‌شده در `tech-design-v5.md`) تغییر کردند. هیچ migration، تغییر کد/دیتابیس، ارسال پیامک، Push یا Deploy انجام نشد. برای آن تسکِ قراردادی تست خودکار جدید لازم نبود؛ تطبیق با کد و بررسی سند انجام شد. PostgreSQL اختصاصی پروژه، API و فرانت روی لوکال روشن شدند و smoke اتصال فرانت/API/PostgreSQL موفق بود.

#### WEBREG-02 — گزارش

- مدل‌های `AuthOtpChallenge` و `AuthOtpRateBucket` و مهاجرت افزایشی `c6a04e9b172d` اضافه شدند. چالش به هدف، شماره و nonce مرورگر مقید است؛ فقط HMAC شماره/مرورگر/کد ذخیره می‌شود. کلید HMAC ورودی سرویس است و در دیتابیس و لاگ قرار نمی‌گیرد. کد شش‌رقمی با مولد امن ساخته می‌شود.
- سرویس پایهٔ `issue_challenge`، `mark_delivery` و `verify_challenge` افزوده شد. چالش ابتدا `pending` است و تا ثبت وضعیت ارسال `sent` یا `uncertain` قابل مصرف نیست. انقضای ۳ دقیقه، پنج تلاش اشتباه، مصرف یک‌باره با قفل ردیف، ابطال کد قبلی در ارسال مجدد و قفل advisory برای شمارنده‌های شماره/IP اجرا شد. فاصلهٔ ارسال مجدد ۶۰ ثانیه و سقف‌های پایه ۵ بار در ساعت و ۱۰ بار در روز برای شماره و ۲۰ بار در ساعت برای مبدأ است.
- فایل‌ها: `backend/app/models/otp.py`، `backend/app/models/__init__.py`، `backend/app/services/otp_challenges.py`، مهاجرت فوق و `backend/tests/test_otp_challenges.py`. انتظار نسخه و تعداد جدول در `test_domain.py`، `test_health.py` و `test_event_message_schema.py` هماهنگ شد. ۱۰ آزمون هدفمند مهاجرت و OTP، از جمله مسابقهٔ واقعی دو اتصال PostgreSQL برای مصرف یک کد، موفق و بررسی `ruff` موفق بود.
- پس از تأیید میزبان `127.0.0.1:55432` و دیتابیس `hashti_dev`، مهاجرت فقط روی دیتابیس توسعهٔ لوکال اجرا شد و `alembic current` به `head` رسید. هیچ SMS واقعی، تغییر env، Push یا Deploy انجام نشد. سامانهٔ لوکال همچنان روشن است.
- در WEBREG-03 آداپتر کاوه‌نگار و تنظیم کلید مستقل OTP اضافه می‌شود؛ در WEBREG-04 API و صدور نشست/مجوز بعد از تأیید کد پیاده می‌شود. بنابراین هنوز فرم یا endpoint کاربر برای OTP فعال نیست.

#### WEBREG-03 — گزارش

- مسیر مستقل OTP در کلاینت کاوه‌نگار با Verify Lookup اضافه شد؛ تنظیم فعال‌سازی، کلید HMAC مستقل و نام الگوی تأیید از env خوانده می‌شوند. تنظیم OTP مستقل از فعال‌سازی پیامک صورتحساب است و به‌صورت پیش‌فرض خاموش است.
- سرویس ارسال، چالش را با محدودیت‌های WEBREG-02 ایجاد می‌کند، تراکنش را پیش از تماس شبکه می‌بندد و نتیجهٔ ارسال را به `sent`، `failed` یا `uncertain` تبدیل می‌کند. پاسخ سرویس شماره، کد و کلید را افشا نمی‌کند و به وجود حساب کاربری وابسته نیست.
- فایل‌ها: `backend/app/core/config.py`، `backend/app/services/kavenegar.py`، `backend/app/services/otp_delivery.py`، نمونه‌تنظیمات `backend/.env.example` و `deploy/env.example` و آزمون‌های `backend/tests/test_otp_delivery.py`. آزمون Fake شامل قرارداد Verify Lookup، خطاهای قطعی/نامطمئن و جلوگیری از درخواست تکراری است. ۱۸ آزمون هدفمند OTP و کاوه‌نگار موفق و lint فایل‌های تغییرکرده موفق بود.
- الگوی Verify Lookup هنوز در پنل کاوه‌نگار ساخته نشده است؛ بنابراین ارسال واقعی آزمایش یا فعال نشد. `.env` عملیاتی، کلیدها، سرور و Git تغییر نکردند. پس از ساخت و تأیید الگو، آزمون واقعی کنترل‌شده و پیکربندی فعال‌سازی باید جداگانه انجام شود. API و فرم ورود با OTP در WEBREG-04 و WEBREG-05 پیاده می‌شوند.

#### WEBREG-04 — گزارش

- APIهای `otp/request`، `otp/verify`، `account/complete`، `password/reset` و `password/set` برای هشتی‌نشین اضافه شدند. چالش و مجوز تکمیل به مرورگر و هدف مقیدند؛ مجوز در Cookie امن و HttpOnly است و یک‌بارمصرف مصرف می‌شود. ورود OTP رمز موجود را تغییر نمی‌دهد؛ حساب غیرفعال رد می‌شود و وضعیت «تغییر رمز اجباری» حفظ می‌ماند.
- مهاجرت افزایشی `d7b15f0c283e` ستون رمز حساب هشتی‌نشین را nullable، زمان تأیید شماره را اضافه و جدول grant کوتاه‌عمر را ایجاد کرد. پروفایل موجود و کیف پولش هنگام ساخت حساب تکرار نمی‌شود؛ پروفایل جدید و کیف پول در یک تراکنش ساخته می‌شوند. بازگشت مهاجرت در حضور حساب بدون رمز عمداً رد می‌شود تا رمز ساختگی وارد نشود.
- فایل‌های اصلی: `backend/app/api/otp_auth.py`، `backend/app/services/otp_accounts.py`، `backend/app/services/otp_grants.py`، مدل‌ها، schema، migration و آزمون‌های `test_otp_accounts.py` و `test_otp_routes.py`. ۴۰ تست متمرکز احراز هویت، OTP و مهاجرت موفق؛ smoke لوکال فرانت/API/PostgreSQL موفق؛ lint و `git diff --check` موفق. مهاجرت فقط روی `hashti_dev` لوکال اجرا و head بررسی شد.
- در اجرای کل مجموعهٔ بک‌اند، ۲۴۴ تست موفق و ۷ تست ناموفق بود. سه شکست ناشی از روشن‌بودن ربات‌های لوکال در `.env` و یک شکست ناشی از متن قدیمی انتظار ربات بود؛ سه شکست انتظار نسخه/تعداد جدول مهاجرت با همین تسک اصلاح و در تست متمرکز تأیید شدند. این شکست‌های نامرتبط در این تسک تغییر داده نشدند.
- الگوی `hashti` در پنل کاوه‌نگار ساخته شده ولی هنوز در حال بررسی است؛ OTP در `.env` عملیاتی خاموش ماند و SMS واقعی ارسال نشد. مسیر قدیمی ساخت حساب بدون OTP عمداً تا بازطراحی هم‌زمان فرانت در WEBREG-05 باز است؛ هنگام فعال‌کردن مسیر جدید باید همان‌زمان بسته شود. هیچ Push یا Deploy انجام نشد.

#### WEBREG-05 — گزارش

- صفحهٔ ورود هشتی‌نشین دو روش روشن «ورود با رمز عبور» و «ورود با کد پیامکی» دارد. مسیر کد شامل درخواست، ورود شش رقم، شمارش معکوس ارسال مجدد، اصلاح شماره، تکمیل نام برای پروفایل تازه، اتصال پروفایل موجود، رمز اختیاری و بازیابی رمز است. ورود دبیر و ورود با رمز فعلی حفظ شدند؛ `next` تنها از مسیر امن موجود عبور می‌کند. کد و grant در URL یا ذخیره‌سازی مرورگر قرار نمی‌گیرند.
- API وضعیت فعال‌بودن OTP اضافه شد. تا تأیید الگوی کاوه‌نگار و روشن‌شدن تنظیم OTP، دکمهٔ ورود با کد غیرفعال است و ساخت حساب قبلی در لوکال کار می‌کند؛ با روشن‌شدن OTP، مسیر قدیمی ثبت‌نام بدون کد در بک‌اند با `otp_required` بسته می‌شود. هیچ تغییر واقعی در `.env` یا ارسال پیامک انجام نشد.
- فایل‌های اصلی: `frontend/src/components/otp-auth-forms.tsx`، `frontend/src/app/login/page.tsx`، `frontend/src/app/globals.css`، `frontend/src/lib/api.ts`، `frontend/tests/api.test.mjs` و endpoint/تست‌های بک‌اند. تست TypeScript، ۱۲ تست فرانت، build و ۱۰ تست متمرکز بک‌اند موفق شدند. smoke اتصال فرانت/API/PostgreSQL موفق بود؛ API لوکال `enabled:false` برمی‌گرداند. تصویر دسکتاپ و نمای باریک ۵۰۰ پیکسلی با مرورگر headless بازبینی شد؛ بازبینی تعاملی واقعی موبایل در پذیرش WEBREG-10 باقی می‌ماند.
- بازگشت از ورود به مسیر هشتی از `next` امن استفاده می‌کند؛ نگهداری پیش‌نویس فرم ثبت‌نام خود هشتی دامنهٔ WEBREG-08 است. الگوی `hashti` هنوز تأیید نشده؛ Push و Deploy انجام نشد.

#### WEBREG-06 — گزارش

- endpoint ثبت‌نام وب حالا Origin، CSRF و نشست فعال هشتی‌نشین می‌خواهد. بدنه فقط `request_id` و `companions` دارد؛ «شما» از حساب نشست خوانده می‌شود و قرارداد قدیمی `members` رد می‌شود. سرویس جداگانهٔ `register_web` افزوده شد؛ سرویس ثبت‌نام ربات و ادمین تغییر نکردند.
- ثبت گروهی همه‌یا‌هیچ است: شمارهٔ تکراری و شمارهٔ خود، نام/شمارهٔ نامعتبر، ثبت‌نام لغوشده و وضعیت بسته/لغوشدهٔ هشتی بررسی می‌شوند. کنترل مسدودکنندهٔ ظرفیت که ابتدا اینجا اضافه شده بود، طبق PRD حذف شد. ثبت‌نام فعال قبلی نتیجهٔ `already_registered` می‌گیرد و هزینهٔ دوباره ایجاد نمی‌کند. قفل رویداد و کلید UUID در محدودهٔ حساب/هشتی، تکرار و درخواست هم‌زمان را اتمیک می‌کنند. نسبت ثبت‌کننده، اعضا و پاسخ حداقلی در جدول‌های جدید نگهداری می‌شود؛ حساب ورود برای همراه ساخته نمی‌شود.
- فایل‌ها: `backend/app/api/public.py`، `backend/app/services/registrations.py`، مدل `web_registration.py`، schema، migration `e29d8c4a0f61` و `test_web_registration.py`. مهاجرت افزایشی فقط روی دیتابیس توسعهٔ لوکال `hashti_dev` در `127.0.0.1:55432` اجرا شد؛ داده‌ای حذف نشد. ۱۷ آزمون هدفمند ثبت وب، ربات و schema موفق بودند و lint فایل‌های تغییرکرده موفق بود.
- سه آزمون قدیمی `test_registration_core.py` هنوز قرارداد ثبت‌نام آزادِ پیشین را آزمایش می‌کنند و با قرارداد امنیتی جدید شکست می‌خورند؛ بازنویسی آن‌ها در WEBREG-09 لازم است. فرم فعلی سایت نیز تا WEBREG-07/08 هنوز بدنهٔ قدیمی را می‌فرستد، بنابراین ثبت‌نام از UI موقتاً قابل انجام نیست؛ این فاصلهٔ گذار نباید با بازکردن مسیر بدون احراز هویت حل شود. هیچ Push، Deploy یا تغییر آنلاین انجام نشد.

#### WEBREG-07 — گزارش

- فرم ثبت‌نام عمومی هشتی با بخش «شما» و «همراهان شما» بازطراحی شد. برای نشست معتبر، نام و شمارهٔ «شما» از پروفایل خوانده و غیرقابل‌ویرایش نمایش داده می‌شود؛ ثبت‌نام قبلی خودِ کاربر تشخیص داده می‌شود و افزودن همراه به آن ممکن است. برای کاربر خارج از حساب، پیوند ورود/ساخت حساب نشان داده می‌شود؛ ارسال بدون نشست ممکن نیست.
- همراهان به‌صورت مستقل اضافه/حذف می‌شوند، سقف ۱۹ همراه (۲۰ نفر با خودِ کاربر) رعایت شده و خطای دارای شاخص عضو کنار همان همراه نشان داده می‌شود. کل فرم به قرارداد جدید `request_id` و `companions` متصل شد؛ شناسهٔ درخواست در retry بدون ویرایش ثابت می‌ماند. متن‌ها، کارت «شما»، فهرست همراهان و نمای باریک موبایل با رنگ‌های سایت هماهنگ شدند. منطق مالی تغییر نکرد.
- فایل‌های اصلی: `frontend/src/components/web-registration-form.tsx`، alias سازگاری `public-registration-form.tsx`، `frontend/src/lib/registrations.ts`، `frontend/src/lib/api.ts` و `frontend/src/app/globals.css`. Typecheck، ۱۲ تست فرانت و build موفق بودند؛ فرانت و بک‌اند لوکال هر دو پاسخ ۲۰۰ دادند.
- نگهداری پیش‌نویس هنگام رفتن به صفحهٔ ورود، تأیید نهایی پیش از ارسال و مدیریت کامل خطای تغییر وضعیت در WEBREG-08 است. تا آن تسک، کاربر خارج از حساب ابتدا وارد می‌شود و بعد فرم را پر می‌کند. آزمون‌های قدیمی قرارداد آزاد در WEBREG-09 بازنویسی می‌شوند. هیچ Push، Deploy یا تغییر سرور انجام نشد.

#### WEBREG-08 — گزارش

- فرم ثبت‌نام سایت اکنون سه گام ویرایش، مرور و تأیید نهایی و نتیجه دارد. مهمان بدون نشست می‌تواند اطلاعات خودش و همراهان را به‌عنوان پیش‌نویس وارد کند؛ پس از ورود/ساخت حساب، بدون ارسال خودکار به همان هشتی برمی‌گردد و خلاصهٔ قابل‌اصلاح می‌بیند. کاربر واردشده مستقیم به مرور می‌رود. مسیر بازگشت `#registration` فقط برای URL مجاز همان هشتی به allowlist افزوده و آزموده شد.
- پیش‌نویس نسخه‌دار برای هر هشتی در `sessionStorage` همان تب ذخیره می‌شود؛ عمر آن ۳۰ دقیقه است و فقط مشخصات فرم، شناسهٔ درخواست و شناسهٔ حساب تأییدشده را نگه می‌دارد، نه رمز، OTP، grant یا token. دادهٔ اضافی/خراب/منقضی هنگام بازیابی رد یا حذف می‌شود. در صورت غیرفعال‌بودن storage، فرم در حافظهٔ صفحه حفظ می‌شود و پیش از رفتن به ورود هشدار داده می‌شود. موفقیت و انصراف صریح پیش‌نویس را پاک می‌کنند.
- اختلاف شمارهٔ پیش‌نویس با حساب و تعویض حساب پیش از ثبت هشدار می‌دهد؛ کاربر باید اصلاح پیش‌نویس و حفظ همراهان را صریح تأیید کند یا با حساب دیگری وارد شود. پیش از مرور و پیش از ارسال، پروفایل و وضعیت هشتی تازه‌خوانی می‌شود. خطای عضو و وضعیت هشتی دادهٔ فرم را پاک نمی‌کند؛ UUID در timeout/پاسخ نامعلوم برای retry حفظ و تنها با ویرایش بدنه یا conflict عوض می‌شود. نشست منقضی به ورود دوباره می‌رسد و ارسال خودکار ندارد.
- فایل‌ها: `frontend/src/components/web-registration-form.tsx`، `frontend/src/lib/web-registration-draft.ts`، `frontend/src/lib/event-return-path.ts`، CSS و تست‌های متناظر. Typecheck، ۱۳ تست فرانت و build موفق بودند؛ فرانت و بک‌اند لوکال هر دو پاسخ ۲۰۰ دادند. آزمون یکپارچهٔ مرورگر و بازنویسی تست‌های قدیمی قرارداد آزاد در WEBREG-09 باقی است. هیچ Push، Deploy یا تغییر دیتابیس/سرور انجام نشد.

#### WEBREG-09 — گزارش

- آزمون‌های قدیمی ثبت‌نام آزاد با قرارداد امن جدید هماهنگ شدند: مسیر وب بدون نشست/CSRF رد می‌شود، اما رفتار ثبت گروهیِ جزئی ربات در سرویس خودش و ثبت مدیریتی مستقل همچنان آزموده می‌شود. آزمون سفر کامل محصول اکنون با ورود مهمان و بدنهٔ جدید ثبت‌نام اجرا می‌شود.
- آزمون یکپارچهٔ درخواست و تأیید OTP جعلی، ساخت حساب بدون رمز، ثبت‌نام هشتی و ایجاد هزینهٔ ورودی اضافه شد. آزمون‌های موجود ساخت حساب با/بدون پروفایل، بازیابی رمز، حساب غیرفعال، انقضای کد و grant، محدودیت درخواست، اختلاف شماره/هویت نشست، ظرفیت غیرالزام‌آور، تکرار UUID، دوبار ارسال و منع دورزدن فرانت نیز اجرا شدند. هیچ پیامک واقعی ارسال نشد.
- در رگرسیون هم‌زمانی، ساخت یک همراه تازه در دو هشتی متفاوت می‌توانست مسابقهٔ ایجاد پروفایل داشته باشد. برای مسیر وب، قفل تراکنشی شماره همراه با ترتیب ثابت اضافه و آزمون شد. ثبت‌نام دوباره هزینهٔ تکراری نمی‌سازد و ثبت هزینهٔ ورودی موجودی کیف پول را کم نمی‌کند.
- تست‌های وابسته به وضعیت روشن ربات در `.env` لوکال از تنظیمات واقعی جدا شدند و انتظار متن قدیمی پیام اتصال به‌روزرسانی شد. اجرای کامل بک‌اند: ۲۵۴ تست موفق، یک هشدار deprecation کتابخانه؛ فرانت: ۱۳ تست موفق و TypeScript بدون خطا. lint فایل‌های تغییرکرده و `git diff --check` موفق بودند. بازبینی تعاملی مرورگر/موبایل و build نهایی در WEBREG-10 است. هیچ Push، Deploy یا تغییری در دیتابیس اصلی لوکال/آنلاین انجام نشد.

#### WEBREG-10 — گزارش پذیرش لوکال و چک‌لیست انتشار

- تصویر واقعی صفحهٔ ورود در دسکتاپ و نمای ۵۰۰ پیکسلی، و صفحهٔ هشتی و فرم ثبت‌نام در نمای ۵۰۰ پیکسلی بررسی شد؛ بریدگی آشکار در این عرض دیده نشد. Chrome headless این محیط عرض CSS کمتر از ۵۰۰ پیکسل نداد و ابزار مرورگر تعاملی هم اجرا نشد؛ بنابراین آزمون واقعی ۳۹۰ پیکسل، تعامل لمسی/صفحه‌کلید و سفر کامل UI باید پیش از انتشار روی دستگاه/مرورگر مناسب انجام شود. تصویر ۳۹۰ پیکسلیِ بریده‌شده از viewport ۵۰۰، شاهد باگ واکنش‌گرایی محسوب نشد.
- بازبینی معنایی فرم ورود یک نقص کوچک نشان داد: انتخاب هشتی‌نشین/دبیر `tablist` ناقص بود. به گروه دکمه با `aria-pressed` و استایل متناظر تغییر کرد؛ منطق ورود تغییر نکرد. متن‌های فارسی، برچسب‌های فرم، فوکوس و پذیرش رقم فارسی/انگلیسی به‌صورت کد و نمای موجود بررسی شدند؛ ممیزی کامل دسترس‌پذیری تعاملی انجام نشد.
- دیتابیس توسعهٔ لوکال بدون reset یا انتقال داده دوباره راه‌اندازی شد. `alembic current` و `heads` هر دو `e29d8c4a0f61` هستند. سه migration جدید افزایشی بررسی شدند؛ downgrade مربوط به حساب‌های بدون رمز، در صورت وجود چنین حسابی عمداً مجاز نیست و بازگشت انتشار باید به‌صورت forward-fix طراحی شود، نه downgrade کور. هیچ migration یا داده‌ای روی سرور اجرا/منتقل نشد.
- نتیجهٔ پذیرش: ۲۵۴ تست بک‌اند موفق (فقط یک هشدار deprecation وابستگی)، ۱۳ تست فرانت موفق، `npm run typecheck` و `npm run build` موفق، `git diff --check` بدون خطای whitespace. lint سراسری سه خطای ازپیش‌موجود و خارج از این تسک در `backend/app/bot/poller.py` دارد؛ این فایل تغییر نکرد. سلامت API، صفحهٔ ورود و صفحهٔ هشتی لوکال هر سه HTTP ۲۰۰ بودند.
- تنظیمات OTP در لوکال همچنان خاموش است؛ کلید API کاوه‌نگار در محیط موجود است، اما secret مستقل OTP و نام الگوی Verify Lookup تنظیم نشده‌اند. پیامک واقعی، تأیید پذیرش الگوی `hashti` و فعال‌سازی OTP آزمایش نشدند. هیچ مقدار محرمانه در این گزارش یا Git ثبت نشد.
- چک‌لیست پیش از انتشار: (۱) بازبینی تعاملی دسکتاپ و موبایل باریک، ورود با رمز/OTP، بازگشت به پیش‌نویس و ثبت فردی/گروهی؛ (۲) تأیید نهایی الگوی کاوه‌نگار، تنظیم secret مستقل و تصادفی OTP، نام الگو و کلید API در env همان محیط و ارسال آزمایشی کنترل‌شده؛ (۳) جدا نگه‌داشتن env، توکن ربات‌ها و دیتابیس لوکال از سرور، بدون کپی دیتابیس توسعه؛ (۴) نسخه‌پشتیبان و برنامهٔ بازگشت دادهٔ عملیاتی، سپس migration افزایشی روی سرور پیش از نسخهٔ هماهنگ API/فرانت؛ (۵) بررسی HTTPS/Origin/CSRF، health/ready و لاگِ بدون کد/کلید؛ (۶) فعال‌کردن تدریجی OTP پس از آزمون واقعی و پایش خطاها، با راه بازگشت از طریق خاموش‌کردن feature و forward-fix در صورت نیاز. Push و Deploy نیازمند درخواست جداگانه‌اند و در این تسک انجام نشدند.

#### WEBREG — فعال‌سازی OTP لوکال پس از تأیید الگو

- پس از اعلام تأیید الگوی `hashti`، فقط در `backend/.env` لوکال OTP روشن و نام الگو ثبت شد و secret تصادفی ۳۲ بایتی مستقل از secret نشست ساخته شد. کلید API موجود استفاده شد؛ سوئیچ مستقل پیامک صورتحساب تغییر نکرد. مقادیر محرمانه در گزارش ثبت نشده‌اند.
- تنظیمات برنامه با اعتبارسنجی داخلی بارگذاری شد؛ API لوکال پس از راه‌اندازی دوباره، health/ready برابر `ok` و endpoint دسترس‌پذیری OTP برابر `enabled=true` برگرداند. پیامک واقعی ارسال نشد و مسیر دریافت/تأیید کد هنوز آزمون میدانی نشده است. سرور آنلاین، Git و دیتابیس آنلاین تغییری نکردند.

#### WEBREG — اصلاح سیاست ظرفیت مطابق PRD

- کنترل مسدودکنندهٔ ظرفیت از مسیر ثبت‌نام احرازشدهٔ وب حذف شد؛ ظرفیتِ صفر، پر یا عبور از عدد ظرفیت، مانع ثبت‌نام فردی/گروهی نیست. سایر کنترل‌ها، اتمیک‌بودن گروه و جلوگیری از ثبت و هزینهٔ تکراری باقی ماندند. خطای قدیمی `capacity_exceeded` از متن‌های فرانت برداشته و بندهای متعارض طراحی فنی با PRD v1.4 هماهنگ شدند.
- تست ثبت‌نام وب با ظرفیت ۲ و ثبت نفر سوم پاس شد: ۳ تست هدفمند موفق. ۶ تست رگرسیون ثبت‌نام قدیمی و سفر محصول نیز با خاموش‌کردن OTP فقط برای فرایند تست موفق بودند؛ با OTP فعالِ لوکال، دو تست قدیمی ساخت حساب به‌درستی `otp_required` می‌گیرند و هنوز برای حالت فعال بازنویسی نشده‌اند. lint فایل‌های تغییرکرده موفق بود. دیتابیس واقعی، Git و سرور آنلاین تغییر نکردند.

#### BOTREG — همسان‌سازی ثبت‌نام ربات با سایت (نسخهٔ لوکال)

- دکمه‌های ثبت‌نام هشتی در بله و تلگرام به «فقط خودم» و «خودم و همراهانم» تغییر کردند. هر دو مسیر اتصال فعال مهمان می‌خواهند و هویت عضو اصلی فقط از پروفایل متصل خوانده می‌شود؛ نام و شمارهٔ او دوباره پرسیده نمی‌شود.
- مسیر «فقط خودم» بلافاصله ثبت می‌شود. در مسیر همراهان فقط نام، نام خانوادگی و موبایل همراهان گرفته می‌شود؛ خود کاربر همیشه عضو اصلی است، ثبت فقط دیگران وجود ندارد و سقف مجموع گروه با سایت برابر ۲۰ نفر (خود کاربر + حداکثر ۱۹ همراه) است.
- سرویس `register_bot` گروه را همه یا هیچ ثبت می‌کند. ثبت فعال قبلی موفقیت بدون اثر تکراری است؛ شمارهٔ تکراری داخلی یا ثبت‌نام لغوشده کل تراکنش، هزینه‌ها و اعلان‌ها را Rollback می‌کند. همراهان حساب ورود یا اتصال ربات خودکار نمی‌گیرند.
- متن مرور، نتیجه، ارقام شماره‌ها و توضیح مالکیت رسید به‌روزرسانی شد. مرحلهٔ پرداخت پس از موفقیت حفظ شده و رسید همچنان متعلق به ثبت‌کننده است؛ سهم همراهان نیازمند هماهنگی با دبیر است.
- ۱۷ تست هدفمند ثبت‌نام/پرداخت و دو تست پذیرش کامل ربات موفق شدند. مجموعهٔ کامل بک‌اند با خاموش‌کردن موقت OTP فقط در فرایند تست، بدون تغییر فایل env، با نتیجهٔ ۲۵۵ تست موفق و یک هشدار deprecation کتابخانه پایان یافت. API، فرانت، poller تلگرام، poller بله و worker پیام‌های لوکال با env موجود اجرا شدند؛ health دیتابیس و پاسخ فرانت موفق بود.
- تغییرات در این مرحله فقط لوکال‌اند؛ Push و Deploy انجام نشده است.

## تکمیل مسیر ثبت‌نام و احراز هویت ربات‌های تلگرام و بله

هدف این بخش، تبدیل توافق نهایی ربات به پنج مرحلهٔ مستقل و قابل‌آزمون است. معیار اصلی این است که کاربر ناشناس پیش از ساخت یا اتصال حساب، به منوی اصلی و امکانات ربات دسترسی نداشته باشد. تمام تغییرات ابتدا فقط روی نسخهٔ لوکال انجام می‌شوند؛ این جدول مجوز Commit، Push یا Deploy نیست.

### قواعد قطعی

- مسیر کاربر جدید از همان `/start` با ارسال شماره آغاز می‌شود و منوی اصلی فقط پس از ساخت یا اتصال موفق حساب نمایش داده می‌شود.
- شمارهٔ موجود به همان پروفایل هشتی‌نشین متصل می‌شود؛ شمارهٔ جدید پس از دریافت نام و نام خانوادگی، یک پروفایل تازه می‌سازد.
- کاربری که قبلاً با شمارهٔ دیگری ثبت شده است از لینک یا کد یک‌بارمصرف سایت استفاده می‌کند و پروفایل تکراری برای او ساخته نمی‌شود.
- ثبت‌نام هشتی فقط دو حالت «فقط خودم» و «خودم و همراهانم» دارد. ثبت‌نام فقط دیگران مجاز نیست و عضو اصلی همیشه صاحب حساب متصل است.
- ثبت گروهی اتمیک است؛ یا همهٔ اعضا ثبت می‌شوند یا هیچ تغییری، هزینه یا اعلان ناقصی باقی نمی‌ماند.
- رسید و مبلغ پرداختی متعلق به صاحب حساب متصل است. انتقال سهم همراهان همچنان با اطلاع به دبیر و اصلاح دستی انجام می‌شود.

### جدول تسک‌ها

| شناسه | عنوان | توضیحات و معیار تکمیل | وابستگی | وضعیت انجام |
| --- | --- | --- | --- | --- |
| BOTFLOW-01 | اجباری‌کردن احراز هویت از شروع ربات | بازطراحی `/start` و «شروع مجدد» در تلگرام و بله: کاربر بدون اتصال فعال فقط پیام خوش‌آمد، دکمهٔ ارسال شماره و راه جایگزین اتصال با لینک/کد را ببیند. «هشتی‌های آینده»، راهنما و منوی اصلی تا ساخت یا اتصال موفق حساب در دسترس نباشند و callback یا فرمان مستقیم نیز نتواند این گیت را دور بزند. کاربر متصل مستقیم وارد منوی اصلی شود. | — | انجام شده |
| BOTFLOW-02 | تکمیل ساخت یا اتصال حساب با شماره | پس از Share Contact، مالکیت شماره کنترل شود؛ شمارهٔ موجود به پروفایل همان شخص وصل گردد و برای شمارهٔ جدید نام و نام خانوادگی فقط یک‌بار گرفته و حساب ساخته شود. مسیر «قبلاً با شمارهٔ دیگری ثبت شده‌ام» به لینک/کد سایت هدایت شود. خطا، انصراف، انقضای جریان، تکرار درخواست و جلوگیری از ساخت پروفایل تکراری در هر دو ربات آزموده شوند. | BOTFLOW-01 | انجام شده |
| BOTFLOW-03 | ثبت‌نام فردی با هویت حساب متصل | گزینهٔ «فقط خودم» بدون پرسیدن دوبارهٔ نام، نام خانوادگی یا شماره، صاحب حساب متصل را ثبت کند. ثبت فعال قبلی اثر مالی یا اعلان تکراری نسازد؛ ثبت لغوشده و وضعیت هشتی پیام روشن داشته باشند. پس از موفقیت، مسیر پرداخت همان هشتی نمایش داده شود. | BOTFLOW-02 | انجام شده |
| BOTFLOW-04 | ثبت‌نام اتمیک خودم و همراهانم | صاحب حساب همیشه عضو اول و غیرقابل‌حذف باشد. برای هر همراه فقط نام، نام خانوادگی و موبایل گرفته شود و امکان افزودن، ویرایش، حذف و مرور نهایی وجود داشته باشد. سقف ۲۰ نفر با خود کاربر رعایت شود؛ شمارهٔ تکراری یا خطای هر عضو کل عملیات را Rollback کند و برای همراهان حساب ورود یا اتصال ربات ساخته نشود. | BOTFLOW-03 | انجام شده |
| BOTFLOW-05 | پرداخت، آزمون پذیرش و مستندسازی نهایی | بعد از ثبت فردی یا گروهی، «پرداخت هشتی» و «شارژ کیف پول» با مالکیت مبلغ برای صاحب حساب کار کنند؛ مبلغ اضافه در کیف پول او بماند و متن سهم همراهان نیاز به هماهنگی با دبیر را توضیح دهد. سفر کامل کاربر جدید و موجود در تلگرام و بله، دورزدن گیت با callback/فرمان مستقیم، اتمیک‌بودن گروه و عدم دوباره‌کاری مالی آزموده شوند. نتیجهٔ هر تسک و محدودیت‌های باقی‌مانده در همین فایل ثبت شود. | BOTFLOW-01 تا BOTFLOW-04 | انجام شده |

#### BOTFLOW-01 — گزارش

- گیت احراز هویت در Router مشترک تلگرام و بله قرار گرفت. کاربر بدون اتصال فعال هشتی‌نشینی از `/start` فقط پیام شروع و روش‌های «ارسال شماره تماس» و اتصال جایگزین با لینک/کد را می‌بیند؛ منوی هشتی‌ها، راهنما، ثبت‌نام، کیف پول و پرداخت نمایش داده نمی‌شوند.
- فرمان‌ها و callbackهای مستقیم `/hashti`، `/help`، `ev:list`، `rg:*` و `py:*` نیز این گیت را دور نمی‌زنند. callback پرداخت `st:*` فقط مقصد امن بازگشت را نگه می‌دارد و پیش از اتصال هیچ تسویه‌ای انجام نمی‌دهد.
- اتصال فعال دبیر/مدیر همچنان برای بررسی رسید و عملیات مدیریتی معتبر است و با گیت مهمان مسدود نمی‌شود. اتصال هشتی‌نشین غیرفعال با پیام مخصوص حساب غیرفعال متوقف می‌شود. کاربر متصل مستقیم منوی اصلی را می‌بیند.
- متن قدیمی «دیدن هشتی‌ها بدون اتصال حساب» حذف و راهنما با دو حالت «فقط خودم» و «خودم و همراهانم» و سقف مجموع ۲۰ نفر هماهنگ شد.
- تست دورزدن گیت برای فرمان‌ها و callbackها اضافه شد. lint فایل‌های تغییرکرده موفق و رگرسیون کامل بک‌اند با OTP خاموش فقط در فرایند تست: **۲۵۶ تست موفق** و یک هشدار deprecation وابستگی. دیتابیس عملیاتی، Git و سرور آنلاین تغییر نکردند.

#### BOTFLOW-02 — گزارش

- Share Contact فقط وقتی پذیرفته می‌شود که شناسهٔ مالک contact با شناسهٔ فرستنده یکی باشد. شماره با رقم فارسی/عربی، `+98`، `98` یا `0098` به قالب واحد تبدیل می‌شود؛ شمارهٔ موجود بدون تغییر نام و مشخصات به همان پروفایل وصل می‌شود و حساب غیرفعال یا اتصال متعلق به اکانت دیگر رد می‌شود.
- برای شمارهٔ ناشناخته ابتدا تأیید «اولین بارمه» یا «با شمارهٔ دیگری ثبت‌نام کردم» نمایش داده می‌شود. در حالت اول نام و نام خانوادگی هرکدام فقط یک‌بار گرفته و پروفایل، کیف پول صفر و اتصال ربات در یک تراکنش ساخته می‌شوند. حالت دوم بدون ساخت پروفایل به لینک یک‌بارمصرف تلگرام یا کد اتصال بله هدایت می‌شود.
- قفل تراکنشی پایدار برای هویت پیام‌رسان و شماره اضافه شد. اگر تلگرام و بله هم‌زمان ساخت یک شماره را تأیید کنند، دقیقاً یک پروفایل و یک کیف پول ساخته می‌شود و هر دو اتصال به همان پروفایل می‌رسند. اگر پروفایل بین ارسال شماره و تکمیل نام از مسیر دیگری ساخته شده باشد، اطلاعات موجود بازنویسی نمی‌شود و پیام «حسابت پیدا شد» نمایش داده می‌شود.
- کیبورد قدیمی هشتی‌ها در مراحل قبل از اتصال حذف شد. انصراف و انقضای جریان هیچ پروفایل ناقصی باقی نمی‌گذارند و کاربر دوباره به مسیر امن شروع برمی‌گردد.
- lint فایل‌های تغییرکرده موفق بود؛ ۱۹ تست هدفمند اتصال/ساخت/انصراف/انقضا/هم‌زمانی و کل مجموعهٔ **۹۳ تست ربات** موفق شدند. تنها هشدار مربوط به deprecation کتابخانهٔ تست است. Git، سرور آنلاین و دیتابیس آنلاین تغییر نکردند.

#### BOTFLOW-03 — گزارش

- گزینهٔ «فقط خودم» فقط از هویت اتصال فعال ربات استفاده می‌کند و بدون دریافت دوبارهٔ نام، نام خانوادگی یا موبایل، همان هشتی‌نشین را ثبت می‌کند. نام و مشخصات پروفایل موجود در این مسیر بازنویسی نمی‌شوند.
- تکرار ثبت‌نام فعال به‌صورت موفقیت بدون اثر جانبی پاسخ داده می‌شود و ثبت‌نام، هزینهٔ ورودی و اعلان مدیریتی دوباره ساخته نمی‌شوند. ثبت‌نام لغوشده خودکار فعال نمی‌شود و کلیک قدیمی پس از بسته یا لغوشدن هشتی با پیام روشن متوقف می‌شود.
- برای هشتی دارای ورودی، نتیجهٔ موفق دکمهٔ «پرداخت ورودی من» را با شناسهٔ همان هشتی (`st:event:{event_id}`) نمایش می‌دهد؛ بنابراین کاربر مستقیماً وارد وضعیت مالی و مسیر ثبت رسید همان هشتی می‌شود.
- متن خطای ثبت‌نام لغوشده برای حالت فردی و گروهی یکدست شد. lint موفق و سه تست هدفمند مسیر فردی موفق شدند. اجرای گستردهٔ تست‌های دارای نام bot، **۹۲ تست موفق** داشت؛ چهار تست قدیمی API وب به‌دلیل استفاده از helper ثبت‌نام بدون OTP و دریافت خطای مورد انتظار جدید `otp_required` شکست خوردند و به منطق این تسک مربوط نیستند. Git و سرور آنلاین تغییر نکردند.

#### BOTFLOW-04 — گزارش

- مسیر «خودم و همراهانم» صاحب حساب متصل را همیشه به‌عنوان عضو اصلی و خارج از فهرست قابل‌ویرایش همراهان نگه می‌دارد. برای همراهان فقط نام، نام خانوادگی و موبایل گرفته می‌شود و افزودن، ویرایش، حذف، بازگشت به مرور و ثبت نهایی با nonce یک‌بارمصرف انجام می‌شوند.
- سقف مجموع گروه ۲۰ نفر است: صاحب حساب + حداکثر ۱۹ همراه. دکمهٔ افزودن پس از رسیدن به سقف حذف می‌شود و callback دست‌ساز نیز نمی‌تواند از سقف عبور کند. شمارهٔ صاحب حساب یا هر شمارهٔ تکراری در همراهان قبل از هر نوشتن رد می‌شود.
- `register_bot` تمام گروه را در یک تراکنش ثبت می‌کند. ثبت‌نام لغوشدهٔ هر عضو، بسته یا لغوشدن هشتی و خطای اعلان باعث باقی‌ماندن ثبت‌نام، پروفایل، کیف پول، هزینهٔ ورودی، AuditLog یا Outbox ناقص نمی‌شوند. همراه تازه فقط پروفایل هشتی‌نشین و کیف پول می‌گیرد و برایش `GuestAccount` یا `BotLink` ساخته نمی‌شود.
- تشخیص هشتی لغوشده در لایهٔ مشترک ثبت‌نام اصلاح شد تا به‌جای «پیدا نشد»، خطای روشن `event_cancelled` برگردد؛ این حالت در لغوشدن وسط فرایند گروهی نیز آزموده شد.
- lint موفق بود. **۹ تست هدفمند** ربات و سپس **۱۴ تست رگرسیون** ثبت‌نام ربات، عمومی و وب موفق شدند؛ تنها هشدار مربوط به deprecation کتابخانهٔ تست است. Git، env، دیتابیس آنلاین و سرور آنلاین تغییر نکردند.

#### BOTFLOW-05 — گزارش

- بعد از ثبت فردی یا گروهی پولی، دکمهٔ پرداخت به وضعیت مالی ثبت‌نام خود صاحب حساب در همان هشتی می‌رود. اگر کیف پول اعتبار داشته باشد تسویه فقط با تأیید کاربر انجام می‌شود؛ اگر اعتبار کافی نباشد، ثبت رسید همان هشتی در دسترس است. «شارژ کیف پول» نیز مستقل باقی مانده و هیچ هشتی را خودکار تسویه نمی‌کند.
- رسید هشتی همیشه با `guest_id` صاحب اتصال فعال ثبت می‌شود. پس از تأیید، فقط بدهی همان شخص تا سقف مبلغ رسید تسویه و اضافهٔ مبلغ در کیف پول خودش نگه داشته می‌شود. ثبت گروهی مالکیت پول را میان همراهان تقسیم نمی‌کند و متن نتیجه صریحاً توضیح می‌دهد انتقال سهم همراهان باید با اطلاع دبیر انجام شود.
- تست پذیرش گروه پولی تکمیل شد: برای صاحب حساب و همراهان هزینهٔ ورودی ساخته می‌شود، اما دکمهٔ پرداخت و ثبت رسید دقیقاً به ثبت‌نام صاحب حساب و همان هشتی متصل است. ثبت فعال تکراری هزینهٔ جدید نمی‌سازد.
- سفرهای کاربر جدید و موجود، تلگرام و بله، اتصال شماره، ثبت فردی و گروهی، جلوگیری از callback/فرمان مستقیم ناشناس، ثبت رسید تصویری یا کد پیگیری، تأیید/رد دبیر، تسویهٔ جزئی و کامل، مبلغ اضافه، لغو اتصال، هم‌زمانی و idempotency پوشش داده شدند.
- lint موفق و مجموعهٔ **۲۹ تست پذیرش تخصصی ربات** بدون خطا اجرا شد. رگرسیون کامل بک‌اند با خاموش‌کردن OTP فقط در فرایند تست و بدون تغییر `.env` نیز با نتیجهٔ **۲۵۸ تست موفق** و یک هشدار deprecation پایان یافت.
- هر پنج تسک این بخش تکمیل‌اند. تغییرات همچنان فقط لوکال هستند؛ Git، فایل env و سرور آنلاین تغییر نکردند.

## محتوای تکمیلی صفحه هشتی — گزارش، ویدئو، قاب‌ها و بیشتر بخوانید

تاریخ برنامه‌ریزی: ۲۰۲۶/۱۲/۱۴. این بخش صرفاً برنامهٔ توسعه است؛ وضعیت پایهٔ تمام تسک‌ها «انجام نشده» است.

### مرجع الزامی طراحی و دامنه

- مرجع بصری، [نسخهٔ داخل پروژه](docs/hashti-event-sections.html) از فایل ارسالی کاربر است؛ SHA-256 نسخهٔ مبنا: `8C8EB9E0B869E20D9639625F70B92F1A9F28DC8AA044D75A4A8206EA1D10560E`. قرارداد مسیرها، داده‌ها و تفاوت نمونه با توافق کاربر در [سند تسک ۱](docs/event-content-contract.md) ثبت شده است.
- HTML مبنای چیدمان، رنگ، قاب، حاشیه، سایه، الگوهای تزئینی، فاصله‌ها و رفتار ریسپانسیو است؛ طراحی تازه یا جایگزینی سلیقه‌ای با کارت‌های عمومی مجاز نیست. تطبیق فنی با کامپوننت‌ها و فونت فعلی سامانه انجام شود. اختلاف ضروری با طرح باید مشخص و ثبت شود؛ تغییر ظاهری عمده نیازمند توافق کاربر است.
- توضیحات و داده‌های نمونهٔ داخل HTML به‌تنهایی نیازمندی محصول نیستند؛ توافق‌های این بخش مقدم‌اند. همگام‌سازی هایلایت با صوت، کپشن/برچسب قابل‌ویرایش عکس‌ها، کارت «دیدن همه» و محدودیت سه‌تایی محتوا در دامنه نیستند.
- مدیریت هر چهار بخش فقط در صفحهٔ مدیریت/ویرایش هشتیِ موجود اضافه می‌شود، نه فرم اولیهٔ ایجاد هشتی. استفادهٔ معمول پس از برگزاری است؛ قفل اجباری براساس تاریخ برگزاری درخواست نشده است. دسترسی دبیر و مدیر مطابق مجوزهای فعلی همان هشتی باشد.
- نمایش عمومی زیر دو باکس موجود «ثبت‌نام در هشتی» و «درباره این هشتی»، به‌ترتیب گزارش، ویدئو، قاب‌ها و بیشتر بخوانید است. بخش‌ها مستقل‌اند؛ بخش فاقد محتوا و فاصلهٔ خالی آن نمایش داده نشود. سایر بخش‌های صفحه و منطق ثبت‌نام، مالی و ربات‌ها تغییر نمی‌کنند.
- ابتدا پیاده‌سازی و آزمون فقط در لوکال؛ پس از پذیرش تست توسط کاربر، مرحلهٔ Push و سپس Deploy انجام می‌شود. این جدول مجوز انتشار فعلی نیست. دیتابیس محلی منتقل نشود و env و توکن‌های ربات سرور مستقل بمانند.

### جدول تسک‌ها

| شناسه | عنوان | جزئیات و معیار تکمیل | وابستگی | وضعیت انجام |
| --- | --- | --- | --- | --- |
| EVENTCONTENT-01 | تثبیت قرارداد و نگهداری مرجع طراحی | بررسی صفحهٔ عمومی، صفحهٔ مدیریت هشتی، مجوزها، آپلود موجود و ساختار API؛ نگهداری نسخهٔ بدون تغییر HTML در docs و تأیید hash. تعیین ساختار ذخیرهٔ گزارش غنی، داده‌های ویدئو، تصاویر و محتوای مرتبط؛ تعریف خالی‌بودن متن غنی، حذف، ذخیره و خطاها. ثبت قراردادها و تفاوت‌های HTML با توافق کاربر در همین بخش. | — | انجام شده |
| EVENTCONTENT-02 | مدل داده و API محتوا | مهاجرت افزایشی برای عنوان/متن گزارش/لینک صوت، عنوان/خلاصه/تصویر/مدت/لینک ویدئو، مجموعه عکس‌ها و مجموعه مطالب مرتبط. API خواندن عمومی و نوشتن با مجوز مدیریت همان هشتی؛ حفظ هشتی‌های قدیمی با دادهٔ خالی. اعتبارسنجی لینک و مدت، پاک‌سازی محتوای غنی با قالب‌های مجاز و جلوگیری از اجرای HTML ناامن. ذخیرهٔ بخشی نباید محتوای بخش دیگر را پاک کند؛ آزمون مجوز، ذخیره، خواندن و حذف. | EVENTCONTENT-01 | انجام شده |
| EVENTCONTENT-03 | زیرساخت آپلود و حذف تصاویر | استفاده از مسیر آپلود فعلی در صورت سازگاری برای تامنیل ویدئو، عکس مطالب و انتخاب چندتایی گالری. اعتبارسنجی نوع/حجم تصویر، نام فایل امن، نمایش پیشرفت و خطای هر فایل، مدیریت تلاش مجدد بدون ساخت عکس تکراری و حذف بدون آسیب به فایل مشترک. ترتیب درج و قاب‌ها خودکار و پایدار باشند؛ کنترل مرتب‌سازی دستی نداشته باشیم. محدودیت فنی حجم مستند شود؛ سقف دلخواه برای تعداد عکس‌ها ایجاد نشود. | EVENTCONTENT-02 | انجام شده |
| EVENTCONTENT-04 | فرم مدیریت گزارش و ادیتور | افزودن سکشن «گزارش هشتی» فقط به مدیریت هشتی موجود: عنوان ساده، ادیتور و لینک MP3. ابزارهای ادیتور شامل بولد، هایلایت نارنجی دستی، نقل‌قول و فقط یک سطح تیتر با شمارهٔ خودکار فارسی؛ امکان بازگرداندن قالب به متن عادی. ذخیره و بارگذاری مجدد باید قالب‌ها را حفظ کند؛ متن خالی ادیتور واقعاً خالی تلقی شود. بازخورد ذخیره/خطا و ظاهر RTL هماهنگ پنل. | EVENTCONTENT-02 | انجام شده |
| EVENTCONTENT-05 | نمایش گزارش و پلیر صوت مطابق HTML | پیاده‌سازی باکس کرم، حاشیه سرمه‌ای، سایه نارنجی، تزئین بالایی، عنوان، خط‌چین، نقل‌قول آبی و شماره تیتر دایره‌ای دقیقاً بر مبنای HTML. در حضور متن، ارتفاع ثابت مطابق breakpointهای مرجع و اسکرول فقط متن؛ عنوان و پلیر ثابت. پلیر واقعی پخش/توقف، دانلود، سرعت و زمان فارسی با موج نمایشی مرجع؛ عدم پخش خودکار و مدیریت خطای فایل. هر فیلد خالی مستقل مخفی؛ همه خالی یعنی حذف کل بخش؛ خط‌چین فقط بین دو قسمت موجود و بدون فضای ثابت اضافی در حالت بدون متن. بررسی محدودیت دانلود لینک خارجی و ثبت راهکار. | EVENTCONTENT-04 | انجام شده |
| EVENTCONTENT-06 | مدیریت و نمایش ویدئوی هشتی | سکشن مدیریت با عنوان، خلاصه، انتخاب تصویر، مدت زمان و لینک. نمایش کارت مطابق HTML: تامنیل افقی ۱۶:۹ و دکمه پخش روی آن، زمان فارسی، متن میانی و قسمت نارنجی با دکمه یوتیوب. هر دو دکمه به همان لینک در تب جدید با حفاظت مناسب متصل شوند؛ پخش درون‌صفحه‌ای نداریم. بدون لینک کل بخش مخفی؛ عنوان/خلاصه/مدت خالی مخفی و نبود عکس با جایگزین سادهٔ طرح مدیریت شود. بررسی چینش موبایل. | EVENTCONTENT-02، EVENTCONTENT-03 | انجام شده |
| EVENTCONTENT-07 | مدیریت و نمایش قاب‌های هشتی | سکشن مدیریت فقط برای انتخاب هم‌زمان چند عکس، مشاهدهٔ نتیجهٔ آپلود و حذف عکس؛ بدون فیلد کپشن، انتخاب قاب یا ترتیب دستی. نمایش همهٔ تصاویر در اسکرول افقی مطابق HTML: زمینه و نقش هشتی آبی، بند و گیره، قاب‌های متنوع با چرخش و سایه، شمارنده واقعی فارسی و راهنمای کشیدن. تخصیص قاب پایدار؛ افزودن حرکت ملایم آویزان‌شدن با رعایت کاهش حرکت. در موبایل عکس‌ها و قاب‌ها از ارتفاع/عرض صفحه بیرون نزنند؛ عکس‌ها کشیده نشوند. بدون عکس بخش مخفی و کارت «دیدن همه» اضافه نشود. | EVENTCONTENT-03 | انجام شده |
| EVENTCONTENT-08 | مدیریت و نمایش بیشتر بخوانید | سکشن «بیشتر بخوانید» با افزودن، ویرایش و حذف چند محتوا؛ هر مورد فقط عنوان، عکس، توضیح کوتاه و لینک دارد. نمایش کارت لینک‌شده با تصویر طاقی، لایهٔ رنگی پشت قاب، فلش دایره‌ای، عنوان و خلاصهٔ حداکثر سه‌خطی مطابق HTML؛ چینش چندستونی و اختلاف ارتفاع کارت‌ها در دسکتاپ مطابق مرجع و سازگاری موبایل. تعداد پویا و بدون محدودیت سه‌تایی نمونه؛ محتوای بدون لینک معتبر منتشر نشود و مجموعهٔ خالی مخفی باشد. | EVENTCONTENT-02، EVENTCONTENT-03 | انجام شده |
| EVENTCONTENT-09 | یکپارچه‌سازی و پذیرش ظاهری لوکال | اتصال چهار بخش به صفحهٔ عمومی با ترتیب مقرر و فرم مدیریت موجود؛ هیچ‌کدام در ایجاد اولیه ظاهر نشوند. تطبیق دیداری با HTML در دسکتاپ و موبایل با دادهٔ واقعی محلی: گزارش بلند، نقل‌قول/هایلایت/تیترها، عنوان بلند، صوت تنها، متن تنها، ویدئو، تصاویر متعدد و کارت‌های متعدد. بررسی حذف مستقل بخش‌ها، حالت همه خالی، اسکرول داخلی و افقی، راست‌به‌چپ، فوکوس و کنترل با صفحه‌کلید. ثبت شواهد و اختلاف‌های باقی‌مانده در گزارش تسک. | EVENTCONTENT-05 تا EVENTCONTENT-08 | در حال انجام |
| EVENTCONTENT-10 | آزمون نهایی و آماده‌سازی انتشار | آزمون هدفمند ذخیره/بازخوانی/حذف، مجوزها، محتوای غنی و آپلود نامعتبر، لینک‌ها و استقلال بخش‌ها؛ اجرای بررسی نوع و build و رگرسیون متناسب با تغییر. بررسی مهاجرت روی دیتابیس محلی و سازگاری هشتی‌های موجود. بالا آوردن لوکال برای تست کاربر، ثبت نتایج و محدودیت‌ها و تکمیل چک‌لیست انتشار شامل مهاجرت، فایل‌های رسانه و حفظ تنظیمات سرور. انجام این تسک به‌معنی Push/Deploy نیست؛ انتشار پس از پذیرش کاربر، سپس بررسی ریلیز و سلامت سرور به‌صورت جدا ثبت شود. | EVENTCONTENT-09 | در حال انجام |

### ثبت وضعیت و گزارش انجام هر تسک

- هنگام شروع، وضعیت همان ردیف «در حال انجام» شود؛ فقط بعد از تکمیل معیارها و بررسی متناسب «انجام شده» شود. کار ناقص یا مسدود با علت و موارد باقی‌مانده مشخص شود.
- بعد از هر تسک، زیر همین بخش یک گزارش با عنوان `EVENTCONTENT-XX — گزارش` اضافه شود. گزارش باید شامل تاریخ و محیط، تغییرات واقعی و فایل‌های مرتبط، تغییر دیتابیس/مهاجرت در صورت وجود، بررسی‌ها و نتیجه، میزان تطبیق با HTML، تصمیم‌های اجرایی و موارد باقی‌مانده باشد.
- در گزارش بصری مشخص شود کدام قسمت‌های HTML مبنا قرار گرفته‌اند؛ تغییر یا حذف قابلیت نسبت به توافق در گزارش پنهان نشود. وضعیت «انجام شده» بدون گزارش تکمیل نشود.
- از ثبت توکن، کلید یا دادهٔ شخصی در گزارش خودداری شود. وضعیت Commit/Push/Deploy و محیط مربوط به هر اقدام صریحاً نوشته شود.

### گزارش اجرای تسک‌های محتوای تکمیلی

#### EVENTCONTENT-01 — گزارش

- ۲۰۲۶/۱۲/۱۴، فقط لوکال: صفحهٔ عمومی، فرم مشترک ساخت/ویرایش هشتی، APIهای مدیریتی و عمومی، شرط انتساب دبیر، مدل هشتی و آپلود پوستر بررسی شد. مشخص شد سکشن‌ها باید فقط با `eventId` موجود در فرم مدیریت دیده شوند و آپلود فعلی مخصوص پوستر است.
- کپی عین HTML ارسالی در [docs/hashti-event-sections.html](docs/hashti-event-sections.html) ثبت شد. SHA-256 مبدأ و مقصد برابر `8C8EB9E0B869E20D9639625F70B92F1A9F28DC8AA044D75A4A8206EA1D10560E` است؛ این فایل مبنای اجباری تطبیق بصری تسک‌های بعدی است.
- [قرارداد فنی](docs/event-content-contract.md) شامل محل اتصال، شکل سند گزارش و فهرست داده‌های دیگر، APIهای مستقل، مجوز، سیاست فایل، نمایش حالت‌های خالی، خطاها و تفاوت‌های آگاهانهٔ HTML نمونه با توافق کاربر ثبت شد. حدهای دقیق طول/حجم و طراحی endpoint در تسک‌های ۲ و ۳ قطعی می‌شوند.
- بررسی: hash فایل مرجع و مسیرهای موجود تأیید شد؛ در این تسک کد اجرایی، دیتابیس و سرور تغییر نکرد و آزمون اجرایی لازم نبود. Commit، Push و Deploy انجام نشد.

#### EVENTCONTENT-02 — گزارش

- ۲۰۲۶/۱۲/۱۴، فقط لوکال: مدل‌های `EventContent`، `EventGalleryImage` و `EventRelatedContent` و مهاجرت افزایشی `f2c1a8b7d903` ساخته شدند. هشتی‌های موجود محتوای تهی می‌گیرند و هیچ دادهٔ قدیمی بازنویسی نمی‌شود. مهاجرت روی دیتابیس توسعهٔ محلی اجرا شد؛ دیتابیس آزمون جداگانه نیز آن را در fixture خود اعمال کرد.
- جزئیات عمومی و مدیریتی هشتی اکنون `content` را برمی‌گردانند. APIهای مستقل ذخیرهٔ گزارش و ویدئو، ساخت/ویرایش/حذف مطلب مرتبط و حذف رکورد تصویر گالری با مجوز دبیر منصوب/مدیر کل، CSRF و ثبت ردپای تغییر اضافه شدند. نوشتن هر بخش دیگر بخش‌ها را پاک نمی‌کند؛ شمارهٔ تیتر از ترتیب متن محاسبه خواهد شد.
- گزارش به‌صورت سند محدود ساخت‌یافته ذخیره می‌شود؛ HTML آزاد پذیرفته نمی‌شود. قالب‌های `bold`/`highlight`، سه نوع گرهٔ متن، لینک‌های امن و دامنهٔ یوتیوب اعتبارسنجی می‌شوند. حدود دقیق طول متن و مدت در [قرارداد](docs/event-content-contract.md) ثبت شده‌اند.
- آزمون‌های هدفمند و رگرسیون API عمومی: ۴ موفق، شامل مهاجرت، ذخیره و بازخوانی مستقل، پاک‌کردن گزارش/مطلب، رد سند و URL نامعتبر، CSRF و منع دبیر غیرمنصوب. `ruff check` و `git diff --check` موفق بودند؛ دیتابیس توسعه روی head مهاجرت است. تنها هشدار مربوط به وابستگی TestClient است.
- URLهای تصویر در پاسخ API پیش‌بینی شده‌اند؛ آپلود/سرو فایل و حذف فایل فیزیکی متعلق به EVENTCONTENT-03 است. ظاهر HTML در این تسک تغییر نکرده و مبنای تسک‌های ۵ تا ۸ می‌ماند. Commit، Push و Deploy انجام نشد.

#### EVENTCONTENT-03 — گزارش

- ۲۰۲۶/۱۲/۱۴، فقط لوکال: API آپلود/حذف تصویر ویدئو و مطالب مرتبط، آپلود چندتایی/حذف تک‌عکس گالری و مسیرهای خواندن عمومی تصویر اضافه شد. مجوز دبیر همان هشتی، CSRF و اعتبارسنجی مبدأ برای تغییرات حفظ شده است. تصویر واقعی از روی محتوا بررسی، جهت EXIF اصلاح، خروجی JPEG و نام فایل تصادفی ساخته می‌شود؛ تصویر هشتی غیرفعال یا تصویر متعلق به هشتی دیگر عمومی نمی‌شود.
- تصاویر در `uploads_root()/event-content/{event_id}` خارج از release نگهداری می‌شوند. جایگزینی/حذف پس از بررسی ارجاع‌های باقی‌مانده فایل را پاک می‌کند. مهاجرت `a6d3e1f8b204` هش تصویر گالری را اضافه کرد تا تلاش دوباره تصویر تکراری نسازد؛ مهاجرت روی دیتابیس توسعهٔ محلی اجرا شد. ترتیب گالری به‌صورت خودکار و پایدار است و سقف تعداد کل ندارد.
- حد هر تصویر ۵ مگابایت، ۲۰ میلیون پیکسل و ضلع ۵٬۰۰۰ پیکسل؛ سقف دادهٔ تبدیل‌شدهٔ هر درخواست چندتصویری ۵۰ مگابایت است. `frontend/src/lib/events.ts` متدهای آپلود/حذف و callback شمارش پیشرفت و خطای هر فایل را دارد؛ UI نمایش آن در EVENTCONTENT-07 ساخته می‌شود. درصد بایت‌های منتقل‌شده هنوز ارائه نمی‌شود. شرح endpointها و محدودیت‌ها در [قرارداد](docs/event-content-contract.md) ثبت شد و مسیر media به یادداشت استقرار افزوده شد.
- بررسی: ۳ تست هدفمند موفق برای ذخیره/بازخوانی، آپلود چندتایی، جلوگیری از تکرار، رد فایل نامعتبر و حذف؛ `ruff check`، TypeScript typecheck و `git diff --check` موفق. هشدار TestClient مربوط به وابستگی موجود است. HTML مبنای طراحی همچنان بدون تغییر است؛ در این تسک UI عمومی/مدیریتی جدیدی پیاده نشده و انطباق بصری متعلق به تسک‌های ۵ تا ۹ است. Commit، Push و Deploy انجام نشد.

#### EVENTCONTENT-04 — گزارش

- ۲۰۲۶/۱۲/۱۴، فقط لوکال: سکشن «گزارش هشتی» در `frontend/src/components/events/event-editor.tsx` فقط برای هشتی موجود اضافه شد؛ در صفحهٔ ساخت اولیه دیده نمی‌شود. کامپوننت و CSS مستقل در `event-report-editor.tsx` و `event-report-editor.module.css` قرار گرفتند. عنوان، متن غنی و URL صوت MP3 جداگانه و با API مخصوص گزارش ذخیره می‌شوند، بنابراین ذخیرهٔ اطلاعات پایه یا سایر محتواها را بازنویسی نمی‌کند.
- ابزارهای بولد، هایلایت نارنجی، تیتر تک‌سطحی، نقل‌قول و بازگشت به متن عادی اضافه شدند. تیترها در ادیتور با شمارهٔ ترتیبی فارسی نمایش داده می‌شوند؛ خود شماره در سند ذخیره نمی‌شود. سند API فقط از پاراگراف/تیتر/نقل‌قول و نشانه‌های مجاز ساخته می‌شود؛ paste به متن ساده محدود است و متن سفید/خالی به سند خالی تبدیل می‌شود. بارگذاری مجددِ مقدار ذخیره‌شده قالب‌ها را بازسازی می‌کند؛ اعتبارسنجی حد متن و لینک MP3، پیام موفقیت/خطا و حالت غیرفعال برای هشتی لغوشده اضافه شد.
- بررسی: `npm run typecheck`، `npm run build` و ۱۳ تست سبک فرانت موفق بودند. مهاجرت یا تغییر دیتابیس در این تسک نداشتیم. HTML مرجع در این تسک برای ساخت ظاهر عمومی استفاده نشده؛ بخش عمومی گزارش و پلیر با انطباق بصری در EVENTCONTENT-05 است. UI مدیریت با سبک فیلدها و دکمه‌های پنل و RTL هماهنگ شد. تست تعاملی مرورگر و بازبینی دیداری نهایی در EVENTCONTENT-09 باقی است. Commit، Push و Deploy انجام نشد.

#### EVENTCONTENT-05 — گزارش

- ۲۰۲۶/۱۲/۱۴، فقط لوکال: `EventReportSection` پس از مجموعهٔ «دربارهٔ این هشتی» و ثبت‌نام در صفحهٔ عمومی هر هشتی قرار گرفت. داده از `content.report` در API عمومی خوانده می‌شود و متن به‌صورت اجزای امن React (نه HTML خام) نمایش داده می‌شود. عنوان، صوت و متن مستقل‌اند؛ فیلد خالی مخفی است، کل بخش در نبود همهٔ فیلدها حذف می‌شود و خط‌چین فقط میان سربرگ موجود و متن موجود می‌آید.
- ظاهر `event-report-section.module.css` از بخش `#report` در [HTML مرجع](docs/hashti-event-sections.html) گرفته شد: زمینهٔ کرم، حاشیهٔ سرمه‌ای، سایهٔ سخت نارنجی، نوار تزئینی بالا، برچسب شمارهٔ هشتی، خط‌چین، شمارهٔ فارسی در دایرهٔ تیتر، هایلایت نارنجی و نقل‌قول آبی چرخیده با نشان «”». هنگام وجود متن، ارتفاع باکس ۶۶۰/۶۰۰/۵۸۰ پیکسل در breakpointهای مرجع است و فقط متن اسکرول می‌شود؛ سربرگ و پلیر ثابت‌اند. بدون متن، باکس به اندازهٔ محتوای موجود جمع می‌شود. فونت سایت حفظ شده است.
- پلیر سفارشی با `audio` واقعی، پخش/توقف، چرخهٔ سرعت، زمان فارسی، موج تزئینی ثابت، لینک دانلود/بازکردن و پیام خطای فایل پیاده شد؛ پخش خودکار ندارد. به‌علت محدودیت مرورگر، ویژگی `download` برای MP3 بیرون از دامنه ممکن است نادیده گرفته شود؛ در این صورت لینک در تب تازه باز می‌شود و کاربر از آنجا فایل را دریافت می‌کند. هایلایت متن دستی است و به زمان صوت متصل نیست، مطابق تصمیم ثبت‌شده در قرارداد.
- بررسی: `npm run typecheck`، `npm run build`، ۱۳ تست سبک فرانت و `git diff --check` موفق. مهاجرت/تغییر دیتابیس نداشتیم. بازبینی دیداری با دادهٔ واقعی و مرورگر در EVENTCONTENT-09 باقی است. Commit، Push و Deploy انجام نشد.

#### EVENTCONTENT-06 — گزارش

- ۲۰۲۶/۱۲/۱۴، فقط لوکال: سکشن مدیریت «ویدئوی هشتی» به صفحهٔ ویرایش هشتی موجود اضافه شد، نه فرم ساخت اولیه. عنوان، خلاصه، مدت به‌شکل دقیقه:ثانیه یا ساعت:دقیقه:ثانیه و لینک HTTPS یوتیوب با API مستقل ذخیره می‌شوند. تصویر جداگانه بارگذاری/حذف می‌شود؛ پیش‌نمایش افقی ۱۶:۹، محدودیت ۵ مگابایت، پیام خطا/موفقیت و امکان انتخاب دوبارهٔ همان فایل فراهم است. فرم در هشتی لغوشده غیرفعال است.
- کارت عمومی بعد از گزارش قرار گرفت. HTML مرجع بخش `#video` مبنا بود: زمینهٔ سفید و حاشیه/سایهٔ سرمه‌ای، تامنیل افقی ۱۶:۹ با دکمهٔ پخش و زمان فارسی، متن میانی و ستون نارنجی با دکمهٔ تماشای یوتیوب. هر دو دکمه همان لینک معتبر را در تب تازه با `noopener noreferrer` باز می‌کنند؛ پخش درون صفحه نیست. بدون لینک کل کارت مخفی می‌شود؛ عنوان، خلاصه و زمان خالی مستقل حذف می‌شوند و نبود عکس با جایگزین ساده در همان قاب مدیریت می‌شود. در عرض زیر ۹۰۰ پیکسل ستون نارنجی زیر بخش اصلی می‌آید.
- پاسخ فایل‌های محتوایی عمومی `Cache-Control: no-store` گرفت تا جایگزینی تامنیل پشت نسخهٔ کش‌شده نماند. بررسی: `npm run typecheck`، `npm run build`، ۱۳ تست سبک فرانت، `ruff check` و ۳ تست هدفمند محتوای بک‌اند موفق؛ یک هشدار شناخته‌شدهٔ TestClient باقی است. مهاجرت تازه لازم نبود. بازبینی بصری مرورگر با دادهٔ واقعی در EVENTCONTENT-09 است. Commit، Push و Deploy انجام نشد.

#### EVENTCONTENT-07 — گزارش

- ۲۰۲۶/۱۲/۱۴، فقط لوکال: سکشن مدیریت «قاب‌های هشتی» فقط برای هشتی موجود اضافه شد. دبیر می‌تواند چند عکس را هم‌زمان انتخاب کند، پیشرفت شمارشی و نتیجه/خطای هر فایل را ببیند، عکس‌های ثبت‌شده را مشاهده و یک عکس مشخص را با تأیید حذف کند. کنترل کپشن، انتخاب قاب یا مرتب‌سازی دستی وجود ندارد. هر فایل جداگانه ارسال می‌شود تا خطای یکی بقیه را متوقف نکند؛ انتخاب دوبارهٔ عکس به‌سبب هش ذخیره‌شده در API رکورد تکراری ایجاد نمی‌کند. سقف تعداد کل اعمال نشده و حد هر فایل ۵ مگابایت است.
- بخش عمومی پس از کارت ویدئو افزوده شد و فقط با عکس موجود دیده می‌شود. از `#gallery` در [HTML مرجع](docs/hashti-event-sections.html) زمینهٔ گرادیان آبی، نقش هشتی، بند افقی، گیره‌های رنگی، سه اندازه/نسبت قاب، چرخش، سایهٔ سخت، اسکرول افقی snap، شمارندهٔ واقعی فارسی و راهنمای کشیدن گرفته شد. قاب‌ها با `id` عکس به‌شکل پایدار انتخاب می‌شوند؛ عکس‌ها `object-fit:cover` دارند تا کشیده نشوند. حرکت ملایم آویزان‌شدن با `prefers-reduced-motion` خاموش می‌شود؛ عرض قاب در موبایل به viewport محدود است. کپشن/برچسب تاریخ و کارت نمونهٔ «دیدن همه» عمداً طبق توافق حذف شدند.
- بررسی: `npm run typecheck`، `npm run build`، ۱۳ تست فرانت، ۳ تست هدفمند API عکس و `git diff --check` موفق. هشدار شناخته‌شدهٔ TestClient باقی است. مهاجرت تازه لازم نبود. تطبیق دیداری مرورگر با عکس واقعی و موبایل در EVENTCONTENT-09 باقی است. Commit، Push و Deploy انجام نشد.

#### EVENTCONTENT-08 — گزارش

- ۲۰۲۶/۱۲/۱۴، فقط لوکال: سکشن «بیشتر بخوانید» در ویرایش هشتی موجود اضافه شد. دبیر می‌تواند هر تعداد مطلب با عنوان، توضیح مختصر، لینک معتبر و عکس بسازد، ویرایش کند یا حذف کند؛ عکس هر مطلب نیز جداگانه قابل بارگذاری/حذف است. فرم پس از ساختِ متاداده عکس را بارگذاری می‌کند؛ اگر عکس خطا بدهد، مطلب باقی می‌ماند و برای تلاش دوباره قابل ویرایش است. بدون عکس، مطلب در پنل با وضعیت «منتشر نشده» می‌ماند؛ کارت عمومی فقط با عنوان، لینک معتبر و عکس نمایش داده می‌شود. در هشتی لغوشده عملیات غیرفعال است.
- بخش عمومی پس از گالری قرار گرفت. ظاهر از `#articles` در [HTML مرجع](docs/hashti-event-sections.html) گرفته شد: برچسب «بیشتر بخوانید»، تیتر «مقاله‌های مرتبط» با زیرخط نارنجی، تصویر طاقی ۱۰:۱۱ با لایهٔ رنگی پشت آن، فلش دایره‌ای، عنوان و خلاصهٔ حداکثر سه‌خطی. کارت‌ها لینک امن در تب تازه‌اند؛ تعداد پویاست و در دسکتاپ هر کارت دوم از هر سه کارت کمی پایین‌تر قرار می‌گیرد. در عرض کم، چینش واکنش‌گراست؛ مجموعهٔ خالی مخفی است. تیتر/فیلد اضافی و سقف سه کارتِ نمونه وارد محصول نشد.
- بررسی: `npm run typecheck`، `npm run build`، ۱۳ تست سبک فرانت، ۳ تست هدفمند API محتوا/تصویر و `git diff --check` موفق؛ هشدار شناخته‌شدهٔ TestClient باقی است. مهاجرت تازه لازم نبود. بازبینی دیداری و تعاملی با دادهٔ واقعی در EVENTCONTENT-09 باقی است. Commit، Push و Deploy انجام نشد.

#### EVENTCONTENT-09 — گزارش موقت

- ۲۰۲۶/۱۲/۱۴، فقط لوکال: فرانت و بک‌اند روی پورت‌های ۳۰۰۰ و ۸۰۰۰ اجرا شدند. چهار بخش در صفحهٔ عمومی، بعد از ثبت‌نام/درباره و به ترتیب گزارش، ویدئو، قاب‌ها و بیشتر بخوانید هستند؛ هر چهار فرم مدیریت فقط برای هشتی موجود در `EventEditor` رندر می‌شوند. دادهٔ آزمایشی شامل عنوان و گزارش بلند، تیترهای شماره‌دار، بولد/هایلایت/نقل‌قول، فایل صوت، ویدئو، سه عکس و سه کارت در هشتی محلی ۱ ساخته شد. صفحهٔ عمومی با HTTP 200 همهٔ بخش‌ها را برگرداند و سه endpoint نمونهٔ تصویر HTTP 200 و `image/jpeg` داشتند.
- اسکرین‌شات‌های محلی [دسکتاپ](.local/eventcontent09-desktop-full.png) و [موبایل](.local/eventcontent09-mobile.png) ثبت شدند. چیدمان RTL، جایگاه بخش‌ها، باکس گزارش با اسکرول داخلی، کارت ویدئو و اسکرول افقی قاب‌ها در این دو نما بدون شکست آشکار دیده شد. تصاویر آزمایشی فقط رنگی/ساختگی‌اند و برای قضاوت دربارهٔ برش عکس واقعی مناسب نیستند. حالت‌های «فقط صوت»، «فقط متن»، «همهٔ فیلدهای گزارش خالی» و «ویدئو بدون لینک» با رندر واقعی صفحه بررسی و موفق شدند. `npm run typecheck` موفق بود. همهٔ رکوردهای آزمایشی پس از بررسی پاک شدند؛ جداول محتوای رویداد دوباره خالی‌اند.
- باقی‌مانده: ابزار کنترل تعاملی مرورگر و Browser Use هر دو با خطای `failed to write kernel assets` باز نشدند. بنابراین فوکوس و پیمایش واقعی با صفحه‌کلید، تعامل پلیر و ادیتور مدیریت، حذف مستقل از UI و تطبیق دقیق تصویرهای واقعی هنوز مشاهده نشده‌اند. در کد، ناحیه‌های اسکرول `tabIndex=0` و کنترل‌های صوتی `button`/`a` و لینک‌های ویدئو/کارت‌ها `a` هستند، اما این جایگزین آزمون تعاملی نیست. تا انجام این موارد، تسک کامل علامت نمی‌خورد. Commit، Push و Deploy انجام نشد.

#### EVENTCONTENT-10 — گزارش موقت و چک‌لیست انتشار

- ۲۰۲۶/۱۲/۱۴، فقط لوکال: `npm run typecheck`، `npm test` (۱۳ تست)، `npm run build` و ۱۰ تست هدفمند بک‌اند در `test_event_content.py`، `test_public.py`، `test_management.py` و `test_storage.py` موفق شدند. تست‌های محتوای هشتی ذخیره/بازخوانی/پاک‌سازی مستقل، مجوز و CSRF، سند غنی/URL نامعتبر، آپلود چندتایی و تکراری، فایل نامعتبر و حذف رسانه را پوشش می‌دهند. `ruff check` برای فایل‌های بک‌اند مرتبط و `git diff --check` موفق بود. تنها هشدار هدفمند، هشدار شناخته‌شدهٔ Starlette TestClient است.
- مهاجرت دیتابیس لوکال `a6d3e1f8b204 (head)` است. هشتی‌های موجود ۱ و ۲ بدون محتوای جدید همچنان از API عمومی و صفحهٔ فرانت HTTP 200 می‌دهند. فرانت و بک‌اند دوباره روی `127.0.0.1:3000` و `127.0.0.1:8000` بالا هستند. داده‌های نمونهٔ تسک ۹ پاک شده‌اند.
- اجرای کل تست‌های بک‌اند هنوز سبز نیست: ابتدا fixture تست قدیمی احراز هویت، OTP فعالِ `.env` لوکال را ناخواسته به ارث می‌برد؛ در `backend/tests/test_auth.py` فقط `otp_enabled=False` صریح شد و ۵ تست همان فایل پاس شدند. سپس تست پذیرش قدیمی ربات در `test_bot_acceptance_integration.py` روی نمایش فارسی شماره کارت شکست؛ متن فعلی ربات شمارهٔ کارت را عمداً با رقم انگلیسی در `<code>` برای کپی‌کردن می‌فرستد. این تفاوت خارج از تغییرات محتوای هشتی است و تا روشن‌شدن انتظار محصول، تست یا رفتار ربات تغییر نکرد. لینت کل `app` نیز سه خطای قدیمی در `app/bot/poller.py` دارد؛ فایل‌های مرتبط با این تسک پاک‌اند.
- چک‌لیست پیش از انتشار: (۱) تکمیل موارد تعاملی باقی‌ماندهٔ EVENTCONTENT-09 و تأیید کاربر روی لوکال؛ (۲) تعیین تکلیف انتظار تست ربات و اجرای مجدد رگرسیون کامل؛ (۳) تهیهٔ نسخهٔ پشتیبان از دیتابیس و پوشهٔ آپلود سرور؛ (۴) حفظ `.env`، توکن‌های ربات، تنظیمات OTP/پیامک و مسیر پایدار `HASHTI_UPLOADS_DIR` سرور، بدون انتقال env لوکال؛ (۵) پس از Push و پیش از/همراه راه‌اندازی نسخهٔ جدید، اجرای `alembic upgrade head` و بررسی revision؛ (۶) build و راه‌اندازی سرویس‌های نسخهٔ جدید با دسترسی نوشتن به پوشهٔ media؛ (۷) smoke test هشتی قدیمی و هشتی دارای گزارش/ویدئو/عکس/مطلب، آپلود/حذف و مجوز دبیر، سپس بررسی لاگ و سلامت سرویس‌ها. هیچ Push یا Deploy در این تسک انجام نشد.
- به‌خاطر وابستگی به پذیرش تعاملی تسک ۹ و رگرسیون کاملِ سبزنشده، وضعیت این تسک تا رفع موارد بالا «در حال انجام» می‌ماند.

---

## ماژول کمپین و دعوت به هشتی (Campaigns)

تاریخ برنامه‌ریزی: ۲۰۲۶/۱۲/۱۶. این بخش برنامهٔ پیاده‌سازی ماژول کمپین بر مبنای طراحی نهایی‌شده است؛ وضعیت پایهٔ تمام تسک‌ها «انجام نشده» است.

- **مرجع نیازمندی‌های محصول:** [campaign-prd.md](campaign-prd.md)
- **مرجع طراحی فنی:** [campaign-tech-design.md](campaign-tech-design.md)
- **قواعد اجرا:** تصمیم‌های محصول نهایی شده‌اند (دسترسی یکسان برای مدیر هشتی و دبیر فعال). ابتدا پیاده‌سازی و آزمون کامل روی محیط لوکال با PostgreSQL واقعی انجام می‌شود و Push/Deploy فقط پس از اتمام و تأیید صریح کاربر خواهد بود. هیچ زیرساخت اضافه (Redis، Celery، Docker یا سرویس systemd جدید) اضافه نمی‌شود.

### جدول تسک‌ها

| شناسه | عنوان تسک | توضیحات | ارجاع به PRD و Tech Design | معیار پذیرش | وابستگی | وضعیت |
|---|---|---|---|---|---|---|
| CAMP-01 | مدل داده، Sequence پیامک و Migration کمپین‌ها | ایجاد جداول `campaigns`، `campaign_deliveries` و `campaign_attempts`، ایجاد `campaign_sms_local_id_seq` با شروع از `1000000000` و افزودن ستون‌های `source_campaign_id` و `source_campaign_channel` روی `registrations` همراه با قیود `CHECK`، یکتایی و ایندکس‌ها در یک مهاجرت جدید Alembic. | PRD: §۲، §۵<br>Tech: §۲.۱ تا §۲.۵ | اجرای موفق `alembic upgrade head` روی PostgreSQL خالی و دیتابیس توسعهٔ محلی؛ عبور تست مدل‌ها، قیود `bot_link`/`target_event_id`، یکتایی `(campaign_id, guest_id, channel)` و عدم تداخل `sms_local_id` با `event_message_deliveries.id`. | — | انجام شده |
| CAMP-02 | سرویس و API فیلتر مخاطبان و ماتریس کانال‌ها | پیاده‌سازی `GET /api/admin/campaigns/audience` (جستجو، فیلتر برچسب علاقه، هشتی‌های قبلی، سابقهٔ حضور، بدهی/کیف پول، کانال متصل، سن/جنسیت و `exclude_registered` برای هشتی هدف)، `POST /api/admin/campaigns/audience/select` (انتخاب ستونی و انتخاب هوشمند رایگان‌محور تا ۱٬۰۰۰ مخاطب) و `GET /api/admin/campaigns/defaults`. | PRD: §۳، §۴.۲ (گام ۲)<br>Tech: §۵.۱، §۵.۲ | بازگرداندن دقیق دسترسی `telegram`/`bale`/`sms` و پرچم `already_registered` برای هر فرد؛ صحت فیلترهای ترکیبی، رعایت سقف ۱٬۰۰۰ مخاطب و کنترل دسترسی نقش‌های مجاز با تست روی PostgreSQL واقعی. | CAMP-01 | انجام شده |
| CAMP-03 | پیش‌نمایش، اعتبارسنجی الگو، تأیید و لغو کمپین | پیاده‌سازی `POST /api/admin/campaigns/previews`، `POST /api/admin/campaigns/{id}/confirm` و `POST /api/admin/campaigns/{id}/cancel`؛ رندر متغیرها (`{نام}`، `{هشتی}`، `{لینک_هشتی}` با `?c={id}` در پیامک و...)، پشتیبانی از متن اختیاری جداگانهٔ پیامک، برآورد پارت SMS، هشدارهای ایمنی، انقضای ۳۰ دقیقه‌ای، قفل `FOR UPDATE`، درج صف `campaign_deliveries` و ثبت `AuditLog`. | PRD: §۲، §۴.۲ (گام ۱ و ۳)، §۶<br>Tech: §۵.۲ | رد کانال ناموجود (`422`)، رد متن بیش از ۹۵۰ نویسه با پوستر، رد پیش‌نمایش منقضی/تغییریافته (`409 preview_stale`)، عدم تأیید تکراری در هم‌زمانی، لغو صرفاً ردیف‌های `queued` بدون دست‌زدن به ارسال‌شده‌ها و عبور تست‌های PostgreSQL. | CAMP-02 | انجام شده |
| CAMP-04 | ارتقای `send_photo` تلگرام/بله و کش `file_id` پوستر | افزودن `parse_mode` و `photo_file_id` به کلاینت‌های تلگرام و بله و افزودن `send_photo_with_file_id` با حفظ کامل سازگاری `send_photo` فعلی؛ ذخیرهٔ `telegram_file_id` و `bale_file_id` روی `campaigns` پس از اولین ارسال موفق و fallback خودکار به بایت فایل در صورت نامعتبرشدن `file_id`. | PRD: §۴.۲ (گام ۱)<br>Tech: §۴.۱ | ارسال موفق پوستر همراه با caption بولد و `reply_markup` در هر دو کلاینت (تست Fake HTTP)؛ در ارسال به چند مخاطب فقط یک‌بار بایت فایل آپلود شود و ارسال‌های بعدی با `file_id` انجام شوند. | CAMP-01 | انجام شده |
| CAMP-05 | Worker ارسال تلگرام/بله با اولویت و مدیریت `429` | پیاده‌سازی `dispatch_bot_campaign_messages` با `FOR UPDATE SKIP LOCKED`، اعتبارسنجی لحظه‌ای پیش از ارسال (`stale`)، throttling، مدیریت `429 retry_after` با `next_retry_at` (تا ۳ تلاش خودکار)، تفکیک `failure_kind` (`retryable`/`permanent`) و اتصال به `hashti-event-messages.service` پس از اولویت `event_message_deliveries`. | PRD: §۵.۳، §۶<br>Tech: §۱، §۳، §۴.۱ | اولویت پیام‌های رویداد/صورتحساب بر کمپین، عدم ارسال تکراری در اجرای هم‌زمان دو worker، بازگشت خودکار `429` به صف، ثبت `permanent` برای `403` و `retryable` برای خطای موقت/۵xx و عدم تکرار خودکار `unknown`. | CAMP-03، CAMP-04 | انجام شده |
| CAMP-06 | ارسال پیامک کمپین و پیگیری تحویل کاوه‌نگار | پیاده‌سازی `dispatch_sms_campaign_messages` و `reconcile_campaign_sms_statuses` با `sms_local_id` اختصاصی و ادغام در دستورهای CLI موجود `dispatch-sms-messages` و `reconcile-sms-messages` (پس از صف پیام‌های رویداد و بدون نیاز به تایمر systemd جدید). | PRD: §۵.۱، §۵.۳<br>Tech: §۲.۱، §۴.۲ | ارسال پیامک با `sms_local_id >= 1000000000` بدون تداخل با پیام‌های رویداد، تعیین‌تکلیف صحیح `sent`/`delivered`/`failed`/`unknown` در reconcile و ثبت کامل `campaign_attempts`. | CAMP-03 | انجام شده |
| CAMP-07 | دکمه‌های شیشه‌ای دعوت در ربات و ثبت کلیک/تبدیل | افزودن prefix کوتاه `cp:` (`cp:s`، `cp:g`، `cp:e`) به `app/bot/router.py`، ثبت یک‌بارهٔ `clicked_at` روی `campaign_deliveries` و انتقال `source_campaign_id` و `source_campaign_channel` در ثبت‌نام تک‌نفره و گروهی ربات (شامل همراهان). | PRD: §۴.۲ (گام ۱)، §۵.۲<br>Tech: §۲.۵، §۴.۱، §۶ | کلیک روی دکمهٔ پیام دعوت `clicked_at` را idempotent ثبت کند؛ ثبت‌نام فردی و گروهی از دکمه با `source_campaign_id` و کانال دقیق ذخیره شود و رفتار استاندارد ربات در حالت بسته یا تکراری حفظ شود. | CAMP-01، CAMP-05 | انجام شده |
| CAMP-08 | ردیابی لینک پیامک (`?c={id}`) در سایت و API گزارش/Retry | ذخیرهٔ پارامتر `?c={id}` در صفحهٔ عمومی هشتی و `web-registration-draft.ts` (حفظ حتی پس از ورود OTP) و اعتبارسنجی امن آن در ثبت‌نام وب؛ پیاده‌سازی `GET /api/admin/campaigns`، `GET /api/admin/campaigns/{id}` (آمار تحویل + تبدیل مستقیم/غیرمستقیم/همراهان) و `POST /api/admin/campaigns/{id}/retry` (تلاش مجدد امن با `sms_local_id` تازه). | PRD: §۵.۱، §۵.۲، §۵.۳<br>Tech: §۴.۲، §۵.۲، §۶ | تفکیک دقیق ثبت‌نام مستقیم پیامک/ربات، غیرمستقیم پس از `confirmed_at` و همراهان؛ حذف ثبت‌نام‌های قبل از ارسال از آمار؛ حفظ `attempt 1` و تولید `sms_local_id` تازه در retry و الزام `acknowledge_unknown` برای `unknown`. | CAMP-03، CAMP-06، CAMP-07 | انجام شده |
| CAMP-09 | کلاینت Frontend، ناوبری و فهرست کمپین‌ها (`/panel/campaigns`) | ایجاد `frontend/src/lib/campaigns.ts` با ترجمهٔ فارسی خطاها و CSRF، افزودن گزینهٔ «کمپین‌ها» در `AppShell` و ساخت صفحهٔ فهرست `/panel/campaigns` شامل وضعیت تحویل، آمار تبدیل و دکمهٔ «ساخت کمپین مشابه (کپی)». | PRD: §۴.۱<br>Tech: §۷ | نمایش صحیح فهرست صفحه‌بندی‌شده با ظاهر RTL/موبایل هماهنگ پنل، کارکرد دکمهٔ کپی، و عبور `npm run typecheck` و تست واحد `campaigns.ts`. | CAMP-08 | انجام شده |
| CAMP-10 | فرم ساخت کمپین و جدول ماتریس مخاطبان/کانال‌ها (`/panel/campaigns/new`) | ساخت `campaign-content-form.tsx` (نوع کمپین، هشتی هدف، پوستر، متن اصلی و متن اختیاری پیامک، متغیرهای کلیکی، شمارندهٔ کاراکتر و پارت SMS) و `campaign-audience-table.tsx` (جستجو و فیلترها، ۳ ستون چک‌باکس تلگرام/بله/پیامک با غیرفعال‌بودن کانال ناموجود، انتخاب ستونی، «انتخاب هوشمند»، حفظ انتخاب در تغییر فیلتر/صفحه و نوار خلاصه). | PRD: §۴.۲ (گام ۱ و ۲)<br>Tech: §۵.۱، §۷ | امکان فیلتر ترکیبی با حفظ انتخاب‌ها میان فیلترها و صفحات، غیرفعال‌بودن چک‌باکس کانال ناموجود برای هر فرد، صحت «انتخاب هوشمند»، نمایش زندهٔ شمارنده/پارت و عبور تست واحد مدیریت انتخاب‌ها. | CAMP-09 | انجام شده |
| CAMP-11 | پیش‌نمایش، صفحهٔ گزارش و دیالوگ ارسال مجدد (`/panel/campaigns/[id]`) | ساخت `campaign-preview-dialog.tsx` (نمونهٔ واقعی ربات با پوستر/دکمه و نمونهٔ پیامک + آمار و هشدارها + تأیید نهایی) و صفحهٔ `/panel/campaigns/[id]` با کارت‌های تحویل و تبدیل، جدول `deliveries` فیلترپذیر، توقف صف، `campaign-retry-dialog.tsx` (پیش‌فرض انتخاب فقط `retryable` + تیک صریح `unknown`) و دکمهٔ «ارسال پیگیری از کانال جایگزین». | PRD: §۴.۲ (گام ۳)، §۵.۱ تا §۵.۳<br>Tech: §۵.۲، §۷ | ابطال پیش‌نمایش هنگام تغییر متن/انتخاب‌ها، تازه‌سازی وضعیت زنده، کارکرد دقیق توقف صف و ارسال مجدد، انتقال افراد بلاک‌شده به فرم کمپین پیگیری با کانال جایگزین و عبور `typecheck` و `build`. | CAMP-10 | انجام شده |
| CAMP-12 | آزمون یکپارچهٔ محلی، بازبینی محصول و آماده‌سازی انتشار | اجرای تست‌های رگرسیون PostgreSQL، `ruff check .`، `npm run typecheck`، `npm test`، `npm run build` و آزمون End-to-End لوکال (ارسال دعوت با پوستر و دکمه، کلیک ربات، ثبت‌نام از `?c={id}`، گزارش تبدیل و ارسال مجدد ناموفق‌ها) و ثبت چک‌لیست انتشار بدون افزودن سرویس systemd جدید. | PRD: §۷، §۸<br>Tech: §۸، §۹ | عبور ۱۰۰٪ تست‌های کمپین و رگرسیون مرتبط در Backend/Frontend، بیلد موفق production، پذیرش دستی کاربر روی لوکال؛ Push و Deploy صرفاً پس از تأیید جداگانهٔ کاربر. | CAMP-11 | انجام شده |
