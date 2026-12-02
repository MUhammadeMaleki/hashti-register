# Backlog و برنامهٔ توسعه‌های هشتی

**مرجع نیازمندی‌های محصول:** `Hashti_PRD_v1.4.md`  
**مرجع طراحی فنی:** `tech-design-v3.md`  
**کاربرد این فایل:** ثبت، اولویت‌بندی و پیگیری تسک‌ها و توسعه‌های آیندهٔ سامانه و ربات‌های هشتی.

---

## توسعه‌های بعدی (Backlog)

| شناسه | اولویت | عنوان | شرح کوتاه و معیار پذیرش | وضعیت |
|---|---|---|---|---|
| — | — | *(توسعه‌های جدید اینجا اضافه می‌شوند)* | — | — |

---

## آرشیو اسپرینت تکمیل‌شده: پیاده‌سازی ربات ثبت‌نام هشتی

**مدت برنامه:** ۳ روز  
**تعداد تسک‌ها:** ۲۴  
**پیشرفت:** ۲۴ از ۲۴  
**مرجع محصول:** `Hashti_PRD_v1.4.md` — نسخهٔ ۱.۴  
**مرجع فنی:** `tech-design-v3.md` — نسخهٔ ۳.۰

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
