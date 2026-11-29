# سند طراحی فنی ماژول ربات بله و تلگرام هشتی

**نسخه سند:** ۱.۰  
**وضعیت:** `Draft — Ready for Review`  
**مرجع نیازمندی‌های ربات:** `bot-register-prd.md` (نسخه ۱.۲)  
**مرجع معماری هسته:** `tech-design-v2.md` (نسخه ۲.۰ — Head Migration `a7b61c4d92e0`)

---

## ۱. خلاصهٔ معماری و جایگاه در Monolith فعلی

ماژول ربات بله و تلگرام به‌عنوان یک زیرسیستم درون همان **Modular Monolith** فعلی (`backend/`) و با حفظ کامل اصول سادگی نسخهٔ ۲ پیاده‌سازی می‌شود: **بدون Docker، بدون Redis، بدون Celery/RQ/RabbitMQ و بدون افزودن سرویس Worker دائمی جدید.**

### ۱.۱. تصمیم‌های معماری کلیدی

1. **اجرا در همان سرور و پروسهٔ Backend (Webhook):** هر دو ربات بله و تلگرام آپدیت‌ها را از طریق Webhook به Nginx و سپس FastAPI/Uvicorn فعلی ارسال می‌کنند.
2. **تطابق با مدل Synchronous فعلی (`postgresql+psycopg`):** چون لایهٔ سرویس و Repository فعلی با SQLAlchemy 2 و `psycopg` به‌صورت Synchronous کار می‌کند، تمام هندلرهای دیتابیس و فراخوانی سرویس‌های ربات نیز در Endpointهای Synchronous (`def`) و با کلاینت HTTP همگام (`httpx.Client` با Timeout کنترل‌شده) پیاده‌سازی می‌شوند تا هیچ تعارضی با Event Loop یا Sessionهای SQLAlchemy ایجاد نشود.
3. **اشتراک مطلق لایهٔ Service:** ماژول ربات هیچ منطق مالی، محاسبهٔ بدهی یا کوئری مستقیم روی جداول مالی ندارد و دقیقاً سرویس‌های فعلی (`services/events.py`، `services/registrations.py`، `services/payments.py`، `services/finance.py`) را همراه با قفل‌ها و `run_idempotent` فراخوانی می‌کند.
4. **نگهداری وضعیت گفتگو (FSM) در PostgreSQL:** به‌جای حافظهٔ محلی یا Redis، وضعیت مکالمات چندمرحله‌ای در جدول `bot_conversations` ذخیره می‌شود تا با Restart شدن Uvicorn گفتگوها از بین نروند.
5. **اعلان‌های غیرمسدودکننده با Transactional Outbox بدون Worker دائمی:**
   - اعلان‌های ثبت‌نام و رسید درون **همان تراکنش دیتابیس** عملیات اصلی در جدول `bot_outbox` درج می‌شوند (بنابراین در صورت Rollback، هیچ اعلان شبحی ارسال نمی‌شود).
   - بلافاصله پس از Commit موفق، FastAPI `BackgroundTasks` تابع سبک `flush_outbox_batch` را بدون معطل‌کردن پاسخ HTTP کاربر/وب‌هوک اجرا می‌کند (ارسال فوری در ۹۹٪ مواقع).
   - برای تلاش مجدد (Retry) خطاهای موقت شبکه و پاک‌سازی دوره‌ای، یک **`systemd timer` استاندارد (هر ۱ دقیقه)** دستور یک‌باراجرای `python -m app.bot.cli flush-outbox` را اجرا می‌کند. به این ترتیب هیچ صف پیام خارجی یا Daemon دائمی اضافه روی سرور نداریم.
6. **جداسازی بله و تلگرام با Adapter Pattern:** تمام منطق گفتگو، کیبوردها و پیام‌ها مشترک است و فقط کلاینت ارتباطی پلتفرم در لایهٔ Adapter تفکیک می‌شود.

### ۱.۲. ساختار دایرکتوری‌های جدید در Backend

با حفظ دقیق لایه‌بندی `API → Service → Repository → PostgreSQL` در نسخهٔ ۲:

```text
backend/app/
├── api/
│   ├── bot_webhooks.py          # Webhook بله و تلگرام (خارج از مسیر Cookie/CSRF مرورگر)
│   ├── me.py                    # افزودن endpointهای اتصال/قطع اتصال ربات مهمان
│   └── admin/
│       └── bot_links.py         # اتصال ربات دبیر/مدیر و صدور لینک برای مهمان
├── bot/
│   ├── clients/
│   │   ├── base.py              # قرارداد BotPlatformClient و مدل‌های NormalizedUpdate
│   │   ├── telegram.py          # کلاینت تلگرام (با پشتیبانی پروکسی اختیاری)
│   │   └── bale.py              # کلاینت بله
│   ├── router.py                # دریافت Update نرمال‌شده، Dedup و مسیریابی
│   ├── fsm.py                   # خواندن/نوشتن وضعیت مکالمه روی bot_conversations
│   ├── keyboards.py             # سازنده دکمه‌های شیشه‌ای و Share Contact
│   ├── messages.py              # قالب پیام‌های فارسی، تاریخ شمسی و فرمت تومان
│   ├── outbox.py                # ارسال دسته Outbox با FOR UPDATE SKIP LOCKED و Backoff
│   ├── cli.py                   # دستورات CLI: flush-outbox، cleanup، set-webhooks
│   └── handlers/
│       ├── start_link.py        # /start، مصرف Deep Link توکن، Share Contact و Unlink
│       ├── events.py            # لیست رویدادهای بازِ پیش‌رو و جزئیات عمومی
│       ├── registration.py      # ثبت‌نام فردی و گروهی تا ۱۰ نفر + مرور و ویرایش لیست
│       ├── payment_submit.py    # نمایش کارت از settings، دریافت مبلغ و عکس/کد پیگیری
│       ├── payment_review.py    # تأیید و رد (با دلیل اختیاری/محدود) توسط مدیر/دبیر
│       └── wallet_settle.py     # نمایش وضعیت مالی، تخفیف، بدهی و تسویه کیف پول
├── models/
│   └── bot.py                   # ۵ جدول جدید ماژول ربات
├── repositories/
│   └── bot.py                   # کوئری‌ها و قفل‌های جداول ربات (بدون Commit)
├── schemas/
│   └── bot.py                   # اسکیماهای Pydantic برای APIهای لینک ربات و Webhook
└── services/
    ├── bot_links.py             # صدور توکن، اتصال، قطع اتصال و قلاب ابطال دبیر
    └── bot_notifications.py     # ساخت و درج اعلان‌های ثبت‌نام و رسید در bot_outbox
```

### ۱.۳. وابستگی‌های جدید پایتون

- `httpx`: برای فراخوانی APIهای بله و تلگرام و دانلود جریانی (Streaming) تصویر رسید با Timeout و پشتیبانی پروکسی.
- `jdatetime`: برای تبدیل تاریخ‌های میلادی (`event_date`) به شمسی در متن پیام‌های ربات (زیرا تبدیل فعلی فقط در `frontend/src/lib/format.ts` انجام می‌شود).

---

## ۲. مدل داده و Migration (Alembic)

Migration جدید بر پایهٔ Head فعلی (`a7b61c4d92e0`) و با رویکرد سازگار (Expand/Contract) نوشته می‌شود. هیچ تغییری روی Triggerهای Immutable فعلی (`wallet_ledger_immutable` و `event_discounts_immutable`) داده نمی‌شود.

### ۲.۱. تغییرات روی جداول موجود

| جدول | تغییر Schema | توضیح و سازگاری |
|---|---|---|
| `registrations` | گسترش قید CHECK ستون `source` از `('public','admin')` به `('public','admin','telegram','bale')` | داده‌های موجود بدون تغییر باقی می‌مانند؛ پنل وب و گزارش‌ها منبع ثبت‌نام ربات را نمایش می‌دهند |
| `payment_submissions` | افزودن ستون `source VARCHAR(16) NOT NULL DEFAULT 'web'` با قید CHECK در `('web','telegram','bale')` | همهٔ رکوردهای قبلی به‌صورت خودکار مقدار `'web'` می‌گیرند |
| `audit_logs` | بدون تغییر اسکیما | درج کلیدهای `channel` (`web`/`telegram`/`bale`) و `platform_user_id` درون `metadata_json` |

### ۲.۲. جداول جدید ماژول ربات

| جدول | ستون‌ها و قیود کلیدی |
|---|---|
| `bot_links` | `id BIGINT PK`, `platform VARCHAR(16) NOT NULL`, `platform_user_id BIGINT NOT NULL`, `platform_chat_id BIGINT NOT NULL`, `actor_type VARCHAR(16) NOT NULL`, `guest_id BIGINT FK -> guests.id ON DELETE RESTRICT`, `user_id BIGINT FK -> users.id ON DELETE RESTRICT`, `linked_via VARCHAR(24) NOT NULL` (`share_contact`/`web_token`/`admin_token`), `linked_at TIMESTAMPTZ NOT NULL`, `revoked_at TIMESTAMPTZ?`, `revoked_reason VARCHAR(64)?` |
| `bot_link_tokens` | `id BIGINT PK`, `token_hash VARCHAR(64) UNIQUE NOT NULL`, `platform VARCHAR(16) NOT NULL`, `actor_type VARCHAR(16) NOT NULL`, `guest_id BIGINT FK -> guests.id ON DELETE RESTRICT`, `user_id BIGINT FK -> users.id ON DELETE RESTRICT`, `issued_by_type VARCHAR(16) NOT NULL`, `issued_by_id BIGINT NOT NULL`, `expires_at TIMESTAMPTZ NOT NULL`, `used_at TIMESTAMPTZ?`, `revoked_at TIMESTAMPTZ?`, `created_at TIMESTAMPTZ NOT NULL` |
| `bot_conversations` | `id BIGINT PK`, `platform VARCHAR(16) NOT NULL`, `chat_id BIGINT NOT NULL`, `state VARCHAR(64) NOT NULL`, `payload_json JSONB NOT NULL DEFAULT '{}'::jsonb`, `expires_at TIMESTAMPTZ NOT NULL`, `updated_at TIMESTAMPTZ NOT NULL`؛ قید `UNIQUE(platform, chat_id)` |
| `bot_processed_updates` | `platform VARCHAR(16) NOT NULL`, `update_id BIGINT NOT NULL`, `received_at TIMESTAMPTZ NOT NULL`؛ کلید اصلی ترکیبی `(platform, update_id)` |
| `bot_outbox` | `id BIGINT PK`, `platform VARCHAR(16) NOT NULL`, `chat_id BIGINT NOT NULL`, `recipient_actor_type VARCHAR(16) NOT NULL`, `recipient_actor_id BIGINT NOT NULL`, `event_type VARCHAR(32) NOT NULL` (`registration_created`/`payment_submitted`/`payment_reviewed`/`payment_buttons_clear`), `ref_entity_type VARCHAR(32) NOT NULL`, `ref_entity_id BIGINT NOT NULL`, `payload_json JSONB NOT NULL`, `status VARCHAR(16) NOT NULL DEFAULT 'pending'` (`pending`/`processing`/`sent`/`dead`), `attempt_count INT NOT NULL DEFAULT 0`, `next_retry_at TIMESTAMPTZ NOT NULL`, `locked_at TIMESTAMPTZ?`, `last_error TEXT?`, `sent_message_id BIGINT?`, `created_at TIMESTAMPTZ NOT NULL`, `sent_at TIMESTAMPTZ?` |

### ۲.۳. قیود و ایندکس‌های PostgreSQL

- **قیود CHECK دامنه و یکپارچگی Actor (روی `bot_links` و `bot_link_tokens`):**
  - `platform IN ('telegram', 'bale')`
  - `actor_type IN ('guest', 'user')`
  - `(actor_type = 'guest' AND guest_id IS NOT NULL AND user_id IS NULL) OR (actor_type = 'user' AND user_id IS NOT NULL AND guest_id IS NULL)`
- **ایندکس‌های یکتای جزئی (Partial Unique Indexes) روی `bot_links`:**
  - `UNIQUE (platform, platform_user_id, actor_type) WHERE revoked_at IS NULL`
  - `UNIQUE (platform, guest_id) WHERE guest_id IS NOT NULL AND revoked_at IS NULL`
  - `UNIQUE (platform, user_id) WHERE user_id IS NOT NULL AND revoked_at IS NULL`
  - *دلیل طراحی:* یک دبیر که هم‌زمان هشتی‌نشین هم هست می‌تواند با همان اکانت پیام‌رسان یک اتصال کارمندی و یک اتصال مهمانی مستقل داشته باشد، اما هیچ اکانت پیام‌رسانی هرگز نمی‌تواند هم‌زمان به دو پروفایل مهمان یا دو حساب کارمندی وصل شود.
- **ایندکس‌های عملکردی:**
  - `bot_outbox(status, next_retry_at) WHERE status IN ('pending', 'processing')`
  - `bot_outbox(ref_entity_type, ref_entity_id, event_type)` (برای یافتن پیام‌های ارسال‌شده یک رسید جهت برداشتن دکمه‌ها پس از بررسی)
  - `bot_conversations(expires_at)` و `bot_processed_updates(received_at)`
  - `bot_link_tokens(guest_id)` و `bot_link_tokens(user_id)`

### ۲.۴. سازگاری با سیاست حذف امن مخاطب (بخش ۴.۴ نسخهٔ ۲)

در پیاده‌سازی فعلی، حذف امن مخاطب فقط در نبود حساب و هرگونه سابقهٔ وابسته مجاز است. با توجه به `ON DELETE RESTRICT` روی `bot_links.guest_id` و `bot_link_tokens.guest_id`:
- سرویس حذف امن مخاطب (`services/guests.py`) باید پیش از حذف، نبودن رکورد در `bot_links` و `bot_link_tokens` را نیز در کنار `guest_accounts`، `registrations` و `payment_submissions` بررسی کند و در صورت وجود سابقهٔ اتصال، حذف را با خطای تعارض (`409`) رد کند.

---

## ۳. لایهٔ Webhook، امنیت و Adapter دو پلتفرم

### ۳.۱. مسیرهای Webhook و امنیت

| متد و مسیر | اعتبارسنجی امنیتی | رفتار |
|---|---|---|
| `POST /api/bot/webhooks/telegram/{webhook_secret}` | مقایسهٔ زمان‌ثابت `hmac.compare_digest` برای `webhook_secret` + بررسی اجباری هدر `X-Telegram-Bot-Api-Secret-Token` | نرمال‌سازی، Dedup، اجرا، ثبت `BackgroundTasks` برای Outbox و بازگشت سریع `200 OK` |
| `POST /api/bot/webhooks/bale/{webhook_secret}` | مقایسهٔ زمان‌ثابت `hmac.compare_digest` برای `webhook_secret` (با حداقل ۳۲ بایت آنتروپی در مسیر) | نرمال‌سازی، Dedup، اجرا، ثبت `BackgroundTasks` برای Outbox و بازگشت سریع `200 OK` |

قواعد امنیتی Webhook:
- مسیرهای `/api/bot/webhooks/*` از کنترل Cookie/CSRF/Origin مرورگر جدا هستند و صرفاً از طریق Secret اختصاصی پلتفرم و Rate Limit سطح Nginx محافظت می‌شوند.
- عدم تطابق Secret پاسخ `403` برمی‌گرداند و مقدار Secret هرگز لاگ نمی‌شود.
- در صورت بروز خطای غیرمنتظره در منطق گفتگو، خطا بدون افشای دادهٔ حساس لاگ شده و به پیام‌رسان `200 OK` برگردانده می‌شود تا تلگرام یا بله وارد حلقهٔ تکراری Retry روی یک پیام معیوب نشود.
- در صورت غیرفعال‌بودن پرچم `HASHTI_TELEGRAM_BOT_ENABLED` یا `HASHTI_BALE_BOT_ENABLED`، مسیر مربوطه `404` برمی‌گرداند.

### ۳.۲. جلوگیری از پردازش تکراری (Update Deduplication)

در ابتدای `bot/router.py`، پیش از اجرای هر هندلر، رکورد `update_id` ثبت می‌شود:

```sql
INSERT INTO bot_processed_updates (platform, update_id, received_at)
VALUES (:platform, :update_id, now())
ON CONFLICT (platform, update_id) DO NOTHING
RETURNING update_id;
```

در صورت بازنگشتن ردیف، آپدیت تکراری است و بلافاصله بدون اجرای مجدد منطق `200 OK` برگردانده می‌شود.

### ۳.۳. مدل نرمال‌شده و تفاوت‌های بله و تلگرام

| قابلیت | تلگرام | بله | پیاده‌سازی در Adapter |
|---|---|---|---|
| Base API URL | `https://api.telegram.org/bot{TOKEN}` | `https://tapi.bale.ai/bot{TOKEN}` | پیکربندی در `core/config.py` |
| Deep Link | `https://t.me/{USERNAME}?start={TOKEN}` | `https://ble.ir/{USERNAME}?start={TOKEN}` | تولید در `services/bot_links.py` |
| دریافت فایل | `getFile` سپس `/file/bot{TOKEN}/{path}` | `getFile` سپس `/file/bot{TOKEN}/{path}` | کلاینت یکسان با Timeout و سقف ۵ مگابایت |
| پروکسی خروجی | در سرور ایران نیازمند پروکسی | مستقیم بدون پروکسی | متغیر اختیاری `HASHTI_TELEGRAM_PROXY_URL` فقط روی کلاینت تلگرام |
| `callback_data` | حداکثر ۶۴ بایت | حداکثر ۶۴ بایت | قالب کوتاه و قطعی مثل `pr:ok:1234` و `st:go:567:ab12cd` |
| حذف/ویرایش دکمه‌ها | `editMessageReplyMarkup` پایدار | ممکن است در برخی شرایط خطا دهد | اجرای Best-effort؛ در خطا فقط پیام متنی نتیجه ارسال می‌شود |

---

## ۴. احراز هویت و اتصال حساب (بدون رمز عبور و بدون OTP)

### ۴.۱. اتصال مهمان با `Share Contact`

1. ربات دکمهٔ `request_contact=True` را ارسال می‌کند.
2. پس از دریافت پیام، شرط امنیتی اجباری بررسی می‌شود:
   - `contact.user_id` نباید `None` باشد و باید دقیقاً برابر `message.from_user.id` باشد.
   - در غیر این صورت درخواست رد و رویداد امنیتی در `audit_logs` ثبت می‌شود.
3. شماره موبایل با همان تابع نرمال‌سازی هسته (`09xxxxxxxxx` منطبق بر Regex دیتابیس) نرمال می‌شود.
4. `services/bot_links.py` پروفایل را در `guests` جست‌وجو می‌کند:
   - **پروفایل موجود بود:** بررسی عدم تعارض اتصال فعال برای این `platform_user_id` و این `guest_id`، درج `bot_links` با `linked_via='share_contact'` و ثبت Audit Log در یک تراکنش.
   - **پروفایل موجود نبود:** بدون ساخت پروفایل، وضعیت FSM به `LINK_CONFIRM_NEW_GUEST` می‌رود:
     - انتخاب «اولین بار است»: دریافت نام و نام خانوادگی، سپس ساخت اتمیک `guests` + `wallets(balance=0)` + `bot_links` + Audit Log در یک تراکنش.
     - انتخاب «شماره‌ام متفاوت است»: نمایش راهنمای دریافت لینک اتصال از `/account` یا از دبیر رویداد.

### ۴.۲. اتصال با لینک یک‌بارمصرف (شمارهٔ متفاوت و مسیر الزامی دبیر/مدیر)

- تولید توکن: `secrets.token_urlsafe(32)`؛ فقط `SHA-256` آن در `bot_link_tokens.token_hash` ذخیره می‌شود.
- مدت اعتبار: **۱۰ دقیقه** برای لینک خودخدمت از وب، و **۲۴ ساعت** برای لینک صادره توسط دبیر/مدیر برای مهمان (مشابه عمر رمز موقت).
- هنگام صدور توکن جدید برای یک `(actor_type, actor_id, platform)`، توکن‌های استفاده‌نشدهٔ قبلی همان ترکیب با `revoked_at = now()` باطل می‌شوند.
- مصرف توکن هنگام `/start {RAW_TOKEN}` در یک تراکنش اتمیک:
  1. قفل ردیف توکن با `SELECT ... FOR UPDATE` روی `token_hash`.
  2. بررسی `used_at IS NULL`، `revoked_at IS NULL`، `expires_at > now()` و تطابق `platform`.
  3. برای `actor_type='user'`، قفل و بررسی `users.is_active == True`.
  4. اگر این `platform_user_id` قبلاً به پروفایل یا کارمند دیگری با همین `actor_type` متصل باشد، عملیات با پیام خطای شفاف رد می‌شود (تغییر مالکیت ضمنی ممنوع است).
  5. اگر پروفایل/کارمند قبلاً روی همین پلتفرم به اکانت دیگری وصل بوده، اتصال قبلی با `revoked_reason='replaced'` ابطال، اعلان قطع اتصال برای `chat_id` قبلی در Outbox درج و اتصال جدید ثبت می‌شود.
  6. ثبت `used_at = now()` و درج رویداد در `audit_logs`.

### ۴.۳. Endpointهای جدید وب برای مدیریت اتصال ربات

تمام مسیرهای زیر از همان مکانیزم Cookie، `X-CSRF-Token` و کنترل Origin نسخهٔ ۲ استفاده می‌کنند:

| گروه | متد و مسیر | مجوز و عملکرد |
|---|---|---|
| پورتال مهمان (`/api/me`) | `GET /api/me/bot-links` | مهمان فعال؛ وضعیت اتصال بله و تلگرام خود مهمان |
| پورتال مهمان (`/api/me`) | `POST /api/me/bot-links/tokens` | مهمان فعال؛ صدور لینک یک‌بارمصرف ۱۰ دقیقه‌ای برای `platform` انتخابی |
| پورتال مهمان (`/api/me`) | `DELETE /api/me/bot-links/{platform}` | مهمان فعال؛ قطع اتصال ربات روی آن پلتفرم + Audit Log |
| پنل کارمندان (`/api/admin`) | `GET /api/admin/me/bot-links` | دبیر فعال یا مدیر هشتی؛ وضعیت اتصال ربات کارمندی خود |
| پنل کارمندان (`/api/admin`) | `POST /api/admin/me/bot-links/tokens` | دبیر فعال یا مدیر هشتی؛ صدور لینک یک‌بارمصرف ۱۰ دقیقه‌ای کارمندی |
| پنل کارمندان (`/api/admin`) | `DELETE /api/admin/me/bot-links/{platform}` | دبیر فعال یا مدیر هشتی؛ قطع اتصال ربات کارمندی خود |
| مدیریت مخاطبان (`/api/admin`) | `POST /api/admin/guests/{guest_id}/bot-link-tokens` | دبیر فعال یا مدیر هشتی؛ صدور لینک ۲۴ ساعته یک‌بارمصرف برای مهمان (مشابه `temp-password`) |

### ۴.۴. ابطال فوری دسترسی دبیر

- در سرویس ویرایش/غیرفعال‌سازی کاربر مدیریتی (`PATCH /api/admin/users/{id}` وقتی `is_active` به `False` تغییر می‌کند)، درون **همان تراکنشی که `auth_sessions` باطل می‌شوند**، تمام ردیف‌های فعال `bot_links` و `bot_link_tokens` آن `user_id` نیز با `revoked_reason='user_deactivated'` باطل می‌شوند.
- علاوه بر آن، در هر اکشن مدیریتی ربات و نیز درست پیش از ارسال هر پیام Outbox کارمندی، `users.is_active == True` و عضویت در `event_secretaries` (برای دبیر) مجدداً بررسی می‌شود.

---

## ۵. ماشین حالت گفتگو (FSM) و یکپارچگی با سرویس‌های هسته

### ۵.۱. مدیریت وضعیت گفتگو در PostgreSQL

هر چت حداکثر یک ردیف در `bot_conversations` با انقضای پیش‌فرض **۳۰ دقیقه** دارد. لمس دکمهٔ «انصراف / منوی اصلی» در هر مرحله وضعیت را به `IDLE` بازمی‌گرداند و `payload_json` را خالی می‌کند.

| جریان | وضعیت‌های FSM | نکات کلیدی |
|---|---|---|
| ثبت‌نام فردی/گروهی | `REG_SELECT_EVENT` -> `REG_SELECT_MODE` -> `REG_INPUT_FIRST_NAME` -> `REG_INPUT_LAST_NAME` -> `REG_INPUT_PHONE` -> `REG_REVIEW_LIST` | ذخیره لیست اعضا (سقف ۱۰ نفر) و یک `submit_nonce` تصادفی در `payload_json` جهت Idempotency کلیک نهایی؛ امکان افزودن نفر جدید، حذف از لیست یا انصراف پیش از ثبت |
| ثبت رسید | `PAY_SELECT_EVENT` -> `PAY_INPUT_AMOUNT` -> `PAY_INPUT_PROOF` -> `PAY_CONFIRM` | نمایش شماره کارت و نام صاحب حساب از `settings` پیش از دریافت مبلغ؛ پذیرش عکس/فایل تصویری یا کد پیگیری یا هر دو؛ تولید `submit_nonce` برای `Idempotency-Key` |
| رد رسید | `REVIEW_REJECT_REASON` | ذخیره `payment_id` در `payload_json`؛ امکان ارسال متن دلیل (محدود به سقف هسته) یا لمس دکمهٔ «رد بدون دلیل» |

### ۵.۲. یکپارچگی دقیق با سرویس‌های نسخهٔ ۲

#### ۱. مشاهدهٔ رویدادها (`services/events.py`)
- از همان معیار نسخهٔ ۲ برای فهرست رویدادهای پیش‌روی باز استفاده می‌شود: `is_cancelled = false`، `is_historical_import = false`، `registration_status = 'open'` و مرز تاریخی بر اساس `Asia/Tehran`.
- شمارهٔ نمایشی (`event_number`)، پوستر (در صورت وجود `poster_path`) و وضعیت مستقل `time_mode` و `location_mode` نمایش داده می‌شوند.

#### ۲. ثبت‌نام فردی و گروهی (`services/registrations.py`)
- سرویس ثبت‌نام عمومی/گروهی با پارامتر `source='telegram'` یا `'bale'` فراخوانی می‌شود.
- **عدم بازنویسی پروفایل موجود:** برای موبایلی که در `guests` وجود دارد، رکورد موجود استفاده می‌شود و `first_name`/`last_name` جدید جایگزین آن نمی‌شود.
- **تراکنش مستقل برای هر عضو گروه:** مطابق بخش ۹.۱ نسخهٔ ۲، هر عضو در تراکنش مستقل پردازش می‌شود تا خطای یک عضو مانع ثبت بقیه نشود.
- **رفتار با ثبت‌نام لغوشده:** قید `UNIQUE(guest_id, event_id)` از ثبت‌نام دوم جلوگیری می‌کند و ثبت‌نام `cancelled` هرگز به‌صورت ضمنی فعال نمی‌شود.
- پس از پایان ثبت‌نام (فردی یا گروهی)، اگر حداقل یک عضو با موفقیت ثبت شده باشد، در یک تراکنش کوچک رکورد(های) اعلان تجمیعی در `bot_outbox` درج و پس از Commit از طریق `BackgroundTasks` ارسال می‌شوند. (برای ثبت‌نام فردی، درج در `bot_outbox` داخل همان تراکنش ثبت‌نام انجام می‌شود.)

#### ۳. ثبت رسید و پایپ‌لاین امن تصویر (`services/payments.py`)
- مهمان فقط می‌تواند رویدادهایی را انتخاب کند که در آن‌ها ثبت‌نام `active` دارد و `events.is_cancelled = false` است (بسته‌بودن ثبت‌نام مانع ارسال رسید نیست).
- در صورت ارسال تصویر یا فایل از سوی مهمان:
  1. پیش از شروع دانلود، `file_size` اعلامی پیام‌رسان بررسی و مقادیر بالای ۵ مگابایت فوراً رد می‌شوند.
  2. دریافت `file_path` با `getFile` و دانلود Streaming با `httpx.Client` (سقف Timeout ۱۵ ثانیه و قطع فوری جریان اگر بایت‌های دریافتی از ۵ مگابایت فراتر رفت).
  3. ارسال بایت‌های دریافت‌شده به **همان تابع پردازش و ذخیرهٔ تصویر نسخهٔ ۲** (بخش ۱۱.۲: کنترل MIME و Magic Bytes، Decode واقعی، سقف ۲۰ میلیون پیکسل و کنترل Decompression Bomb، اصلاح EXIF Orientation، تبدیل HEIC/HEIF به JPEG، ذخیرهٔ Original و Preview با نام تصادفی در `HASHTI_UPLOADS_DIR` و Cleanup فایل‌ها در صورت خطای دیتابیس).
  4. هیچ `file_id` پیام‌رسانی به‌عنوان مدرک پرداخت ذخیره نمی‌شود.
- کلید یکتایی در `run_idempotent` برابر `bot:{platform}:pay:{guest_id}:{submit_nonce}` است.

#### ۴. بررسی رسید توسط مدیر یا دبیر (`services/payments.py`)
- پیش از اجرای عملیات، `bot_links` فعال و `users.is_active` و مجوز رویداد (`super_admin` یا عضویت در `event_secretaries` همان رویداد) دوباره کنترل می‌شوند.
- تأیید با `Idempotency-Key` برابر `bot:{platform}:approve:{payment_id}:{user_id}` و رد با `bot:{platform}:reject:{payment_id}:{user_id}` از طریق `run_idempotent` و همان ترتیب قفل هسته اجرا می‌شوند.
- در صورت بررسی‌شده بودن قبلی (خطای `409` از سرویس هسته)، هندلر ربات وضعیت نهایی رسید را به کارمند اعلام و دکمه‌های پیام اعلان را به‌صورت Best-effort حذف می‌کند.

#### ۵. مشاهدهٔ وضعیت مالی و تسویه (`services/finance.py`)
- محاسبهٔ وضعیت مالی هر رویداد مستقیماً از سرویس مالی هسته خوانده می‌شود:
  $$\text{debt} = \text{active\_charges} - \text{active\_discounts} - \text{active\_settlements}$$
- مهمان در ربات می‌تواند ماندهٔ بدهی، تخفیف‌ها و موجودی کیف پول را ببیند و درخواست تسویهٔ کامل یا جزئی (تا سقف $\min(\text{debt}, \text{balance})$، بدون تخفیف) ثبت کند.
- مرحلهٔ تأیید نهایی با دکمهٔ دارای `nonce` انجام می‌شود و کلید یکتایی `bot:{platform}:settle:{registration_id}:{nonce}` به `run_idempotent` با ترتیب قفل `event -> registration -> wallet` پاس داده می‌شود.
- هیچ مسیر یا دکمه‌ای برای تسویه توسط مدیر/دبیر، ثبت تخفیف یا لغو نوبت تسویه در ربات وجود ندارد.

---

## ۶. معماری اعلان‌های غیرمسدودکننده (Transactional Outbox بدون Redis)

### ۶.۱. نقاط درج در `bot_outbox`

| رویداد منبع | محل درج | گیرندگان | محتوای `payload_json` |
|---|---|---|---|
| ثبت‌نام فردی موفق (وب، بله یا تلگرام) | هم‌تراکنش با ثبت‌نام | مدیران کل فعال + دبیران فعال منتسب به همان رویداد (دارای `bot_links` فعال) | `event_number`، عنوان رویداد، نام و موبایل مهمان، جدید/قبلی بودن مخاطب، `source`، تعداد کل ثبت‌نام‌های فعال |
| ثبت‌نام گروهی موفق (وب، بله یا تلگرام) | پس از پایان حلقه اعضا (در صورت وجود حداقل ۱ موفق) | همانند بالا (**یک پیام تجمیعی واحد** برای هر گیرنده و پلتفرم متصل) | `event_number`، عنوان رویداد، `source`، تعداد موفق‌ها، لیست نام و موبایل موفق‌ها، تعداد کل ثبت‌نام‌های فعال |
| ثبت رسید متصل به رویداد (وب یا ربات) | هم‌تراکنش با درج `payment_submissions` | مدیران کل فعال + دبیران فعال منتسب به همان رویداد (دارای `bot_links` فعال) | `payment_id`، عنوان و شمارهٔ رویداد، مشخصات مهمان، مبلغ، کد پیگیری، پرچم وجود تصویر (در زمان ارسال از `display_receipt_path` در `HASHTI_UPLOADS_DIR` خوانده می‌شود) |
| تأیید یا رد رسید (وب یا ربات) | هم‌تراکنش با Approve/Reject | ۱) مهمان صاحب رسید روی تمام پلتفرم‌های متصل؛ ۲) رکورد `payment_buttons_clear` برای پاک‌کردن دکمه‌های اعلان ارسال‌شده به مدیران/دبیران | مبلغ، عنوان رویداد، وضعیت نهایی، `reject_reason` (در صورت وجود) و موجودی جدید کیف پول در حالت تأیید |

### ۶.۲. مکانیزم ارسال بدون Redis و بدون Worker دائمی

1. **مسیر فوری (`BackgroundTasks`):**
   - هر Endpoint وب یا Webhook که رکوردی در `bot_outbox` درج کند، پس از Commit موفق، تابع `flush_outbox_batch(limit=20)` را به FastAPI `BackgroundTasks` می‌سپارد.
   - این کار با Session مستقل دیتابیس اجرا می‌شود تا پاسخ HTTP کاربر/وب‌هوک معطل API تلگرام یا بله نشود.
2. **مسیر بازیابی و تلاش مجدد (`systemd timer` هر ۱ دقیقه):**
   - تایمر سیستم‌عامل هر ۶۰ ثانیه دستور سبک `python -m app.bot.cli flush-outbox` را اجرا می‌کند و بلافاصله خارج می‌شود.
   - واکشی ایمن در برابر اجرای هم‌زمان (`BackgroundTasks` و `timer`):
     ```sql
     SELECT id
     FROM bot_outbox
     WHERE status = 'pending' AND next_retry_at <= now()
     ORDER BY id ASC
     FOR UPDATE SKIP LOCKED
     LIMIT 20;
     ```
   - ردیف‌های انتخاب‌شده در یک تراکنش کوتاه به `status = 'processing'` و `locked_at = now()` تغییر می‌کنند و سپس ارسال HTTP انجام می‌شود (تا قفل دیتابیس در طول درخواست شبکه باز نماند).
3. **سیاست خطا و Backoff:**
   - **پیش‌بررسی امنیتی:** پیش از ارسال هر پیام کارمندی، فعال‌بودن `bot_links` و `users.is_active` دوباره چک می‌شود؛ در صورت ابطال، ردیف با `status = 'dead'` و `last_error = 'recipient_revoked'` بسته می‌شود.
   - **موفقیت:** `status = 'sent'`، ذخیره `sent_message_id` و `sent_at = now()`.
   - **خطای دائمی (مثل `403` بلاک‌شدن ربات یا `400` نامعتبر بودن چت):** انتقال مستقیم به `status = 'dead'` بدون Retry.
   - **خطای موقت (Timeout، خطای شبکه، `429` یا `5xx`):** افزایش `attempt_count` و زمان‌بندی `next_retry_at` با Backoff نمایی (۱ دقیقه، ۳ دقیقه، ۱۰ دقیقه، ۳۰ دقیقه). پس از ۵ تلاش ناموفق، `status = 'dead'` و هشدار در لاگ عملیاتی ثبت می‌شود.
   - **بازیابی ردیف‌های گیرکرده:** ردیف‌هایی که بیش از ۲ دقیقه در وضعیت `processing` مانده‌اند (مثلاً در اثر Restart حین ارسال) توسط دستور CLI به `pending` برگردانده می‌شوند.
4. **پاک‌سازی دوره‌ای (Housekeeping):**
   - در یک اجرای روزانه (یا در همان CLI با فلگ `--cleanup`): حذف `bot_processed_updates` قدیمی‌تر از ۷ روز، حذف `bot_conversations` منقضی‌شده بیش از ۲۴ ساعت، و حذف ردیف‌های `sent` جدول `bot_outbox` قدیمی‌تر از ۳۰ روز (رکوردهای `dead` برای بررسی خطا نگه داشته می‌شوند).

---

## ۷. تغییرات حداقلی Frontend (Next.js 16)

تغییرات رابط کاربری صرفاً روی Routeهای واقعی موجود در نسخهٔ ۲ انجام می‌شوند:

| مسیر فعلی Frontend | تغییر موردنیاز |
|---|---|
| `/account` | افزودن کارت «اتصال به ربات بله و تلگرام» شامل وضعیت اتصال هر پلتفرم، دکمهٔ تولید و بازکردن لینک یک‌بارمصرف ۱۰ دقیقه‌ای، و دکمهٔ قطع اتصال |
| `/panel` (بخش حساب کاربری کارمند) | افزودن کارت اتصال/قطع اتصال ربات کارمندی برای مدیر هشتی و دبیران فعال |
| `/panel/guests/[id]` | افزودن دکمهٔ «صدور لینک اتصال ربات» (بله / تلگرام با اعتبار ۲۴ ساعته و کپی یک‌کلیکی) در کنار قابلیت فعلی «صدور رمز موقت» |
| `/panel/events/[id]` و `/panel/payments` | نمایش نشانگر منبع (`وب` / `تلگرام` / `بله`) در جدول ثبت‌نام‌ها و فهرست رسیدها |

تمام فراخوانی‌ها از طریق `frontend/src/lib/api.ts` با `credentials: same-origin` و `X-CSRF-Token` انجام می‌شوند.

---

## ۸. تنظیمات محیطی، امنیت اجرایی و استقرار

### ۸.۱. متغیرهای محیطی جدید (با پیشوند `HASHTI_*`)

هم‌راستا با قرارداد بخش ۱۵ نسخهٔ ۲، متغیرهای زیر به `core/config.py` و `.env` (خارج از Git) اضافه می‌شوند و مقادیر حساس در خطاهای Pydantic پنهان می‌مانند:

| متغیر | نقش |
|---|---|
| `HASHTI_TELEGRAM_BOT_ENABLED` | فعال/غیرفعال‌سازی ربات تلگرام (`false` به‌صورت پیش‌فرض در توسعه) |
| `HASHTI_TELEGRAM_BOT_TOKEN` | توکن ربات تلگرام (Secret) |
| `HASHTI_TELEGRAM_BOT_USERNAME` | نام کاربری ربات تلگرام برای ساخت Deep Link |
| `HASHTI_TELEGRAM_WEBHOOK_SECRET` | کلید تصادفی حداقل ۳۲ کاراکتر برای مسیر و هدر Webhook (Secret) |
| `HASHTI_TELEGRAM_PROXY_URL` | اختیاری؛ آدرس پروکسی خروجی HTTPS/SOCKS5 در صورت استقرار سرور در ایران |
| `HASHTI_BALE_BOT_ENABLED` | فعال/غیرفعال‌سازی ربات بله |
| `HASHTI_BALE_BOT_TOKEN` | توکن ربات بله (Secret) |
| `HASHTI_BALE_BOT_USERNAME` | نام کاربری ربات بله برای ساخت Deep Link |
| `HASHTI_BALE_WEBHOOK_SECRET` | کلید تصادفی حداقل ۳۲ کاراکتر برای مسیر Webhook بله (Secret) |
| `HASHTI_BOT_HTTP_TIMEOUT_SECONDS` | Timeout ارتباط با API پیام‌رسان‌ها (پیش‌فرض `10`) |

### ۸.۲. الگوهای استقرار (`deploy/`) و شبکه

- **واحدهای systemd اضافه در `deploy/`:**
  - `hashti-bot-outbox.service` (`Type=oneshot` برای اجرای `python -m app.bot.cli flush-outbox`)
  - `hashti-bot-outbox.timer` (اجرای هر ۱ دقیقه)
  - `hashti-bot-cleanup.timer` (اجرای روزانه `python -m app.bot.cli cleanup`)
- **Nginx:** مسیریابی `/api/bot/webhooks/` به Uvicorn با Rate Limit اختصاصی و `client_max_body_size` متناسب با آپدیت‌های متنی/JSON پیام‌رسان.
- **نکتهٔ سرور ایران برای تلگرام:** ربات بله روی سرور ایران مستقیم کار می‌کند. اگر سرور Production داخل ایران باشد، برای تلگرام یک Nginx Reverse Proxy سبک روی سرور لبه (خارج از ایران) صرفاً مسیر `/api/bot/webhooks/telegram/{secret}` را به سرور اصلی فوروارد می‌کند و خروجی از طریق `HASHTI_TELEGRAM_PROXY_URL` انجام می‌شود؛ در صورت استقرار خارج از ایران هر دو ربات مستقیم کار می‌کنند.
- **بکاپ و بازیابی:** چون تمام جداول ربات داخل همان دیتابیس PostgreSQL و تصاویر رسید داخل همان `HASHTI_UPLOADS_DIR` قرار دارند، اسکریپت‌های فعلی `pg_dump` و Backup/Restore به‌طور کامل آن‌ها را پوشش می‌دهند.
- **ثبت Webhook در انتشار:** دستور `python -m app.bot.cli set-webhooks` برای ثبت امن Webhook بله و تلگرام با `HASHTI_PUBLIC_ORIGIN` و Secretها در مراحل استقرار استفاده می‌شود.
- **نکتهٔ لاگ عملیاتی:** با توجه به نبود Middleware سراسری `request_id` در نسخهٔ ۲، لایهٔ Webhook و `outbox.py` شناسهٔ همبستگی محلی (`platform` + `update_id` یا `outbox_id`) را در لاگ‌های ساخت‌یافته بدون ثبت Token، Secret، شماره کارت کامل یا متن رمز ثبت می‌کنند.

---

## ۹. استراتژی تست خودکار (هم‌تراز با بخش ۱۶ نسخهٔ ۲)

تمام تست‌های Backend در `backend/tests/test_bot_*.py` روی **PostgreSQL واقعی محیط تست (`HASHTI_TEST_DATABASE_URL` با پسوند `_test`)** و با Fixture فعلی اجرا می‌شوند. فقط لایهٔ `BotPlatformClient` با یک `FakeBotClient` در حافظه جایگزین می‌شود تا هیچ درخواست واقعی به اینترنت ارسال نشود.

| گروه تست | سناریوهای اجباری |
|---|---|
| Webhook و Dedup | رد Secret اشتباه و هدر نامعتبر تلگرام با `403`، ارسال تکراری همان `update_id` و اثبات عدم اجرای مجدد |
| اتصال با `Share Contact` | اتصال موفق به پروفایل موجود، رد فوروارد شمارهٔ دیگران (`contact.user_id != from_user.id`) + Audit Log، عدم ساخت خودکار پروفایل برای شمارهٔ ناشناس، ساخت اتمیک `guest + wallet + bot_link` پس از تأیید «اولین بار» |
| اتصال با Deep Link | صدور و مصرف یک‌بارمصرف، رد توکن منقضی/باطل/مصرف‌شده، تست Race با دو Session مستقل روی یک توکن، رد اتصال اکانت پیام‌رسان متصل به پروفایل دیگر، اتصال هم‌زمان بله و تلگرام به یک پروفایل |
| ابطال دبیر و حذف امن مخاطب | غیرفعال‌سازی دبیر در وب و اثبات ابطال فوری `bot_links` و `bot_link_tokens`، رد کلیک بررسی رسید و انتقال Outbox او به `dead`؛ رد حذف امن مخاطب دارای `bot_links` با `409` |
| ثبت‌نام فردی و گروهی | ثبت با `source='telegram'/'bale'`، عدم بازنویسی نام و نام خانوادگی مخاطب موجود، عدم فعال‌سازی ضمنی ثبت‌نام `cancelled`، پردازش مستقل اعضای گروه، ثبت دقیقاً یک اعلان تجمیعی در `bot_outbox` برای گروه و اعلان فردی برای ثبت‌نام وب/ربات |
| رسید و دانلود فایل | نمایش شماره کارت از `settings`، رد فایل بیش از ۵ مگابایت، عبور فایل از پایپ‌لاین HEIC/Magic Bytes و ذخیره در مسیر خصوصی، Cleanup فایل در شکست، ثبت فقط با کد پیگیری، Idempotency در کلیک تکراری |
| بررسی رسید و هم‌زمانی | تأیید و رد (با دلیل و بدون دلیل) از ربات، دسترسی دبیر فقط به رویداد خودش، تست Race هم‌زمان Approve در وب و ربات با دو Session مستقل و اثبات درج دقیقاً یک `topup` و برابری `wallets.balance` با دفتر |
| تسویه در ربات | نمایش صحیح `debt` با لحاظ `event_discounts`، تسویه کامل و جزئی کیف پول بدون تخفیف، Idempotency و Race روی تسویه، مسدودبودن تسویه برای دیگران یا توسط دبیر در ربات |
| Outbox و Non-blocking | عدم درج رکورد Outbox در Rollback ثبت‌نام، موفقیت ثبت‌نام در خطای HTTP پیام‌رسان، `SKIP LOCKED` در اجرای هم‌زمان Flush، Backoff روی `500` و توقف فوری روی `403` |

معیار پذیرش فنی پیش از انتشار شامل موفقیت کامل دستورات استاندارد نسخهٔ ۲ است:

```powershell
Set-Location backend
.venv/Scripts/python.exe -m ruff check .
.venv/Scripts/python.exe -m pytest -q

Set-Location ../frontend
npm run typecheck
npm test
npm run build
```

---

## ۱۰. ترتیب پیشنهادی پیاده‌سازی

1. **Migration و مدل‌های ربات:** گسترش `registrations.source`، افزودن `payment_submissions.source`، ایجاد ۵ جدول ربات با Partial Unique Indexها و CHECKها، و به‌روزرسانی کنترل حذف امن مخاطب.
2. **سرویس اتصال حساب و APIهای وب:** پیاده‌سازی `services/bot_links.py`، مسیرهای `/api/me/bot-links` و `/api/admin/...` و اتصال قلاب ابطال فوری به غیرفعال‌سازی کاربر مدیریتی.
3. **لایهٔ Outbox و اعلان‌ها:** پیاده‌سازی `services/bot_notifications.py`، `bot/outbox.py` و `bot/cli.py` + اتصال قلاب درج اعلان ثبت‌نام (وب و ربات) و رسید (وب و ربات) همراه با `BackgroundTasks`.
4. **کلاینت‌های بله و تلگرام، Webhook و FSM:** پیاده‌سازی `TelegramClient`، `BaleClient`، `api/bot_webhooks.py`، Dedup و `bot/fsm.py`.
5. **هندلرهای گفتگو:** به ترتیب `start_link` -> `events` و `registration` -> `payment_submit` و `payment_review` -> `wallet_settle`.
6. **تغییرات حداقلی Frontend:** کارت‌های اتصال ربات در `/account` و `/panel`، دکمهٔ صدور لینک در `/panel/guests/[id]` و نشانگر منبع ثبت‌نام/رسید.
7. **تست‌های کامل روی PostgreSQL واقعی** و افزودن فایل‌های `systemd timer` و راهنمای Nginx به `deploy/`.