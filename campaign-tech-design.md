# سند طراحی فنی — ماژول کمپین و دعوت به هشتی

**نسخه سند:** ۱.۰ (طراحی پیش از پیاده‌سازی)  
**وضعیت:** آمادهٔ بازبینی فنی (پیاده‌سازی نشده)  
**مرجع نیازمندی‌های محصول:** `campaign-prd.md`  
**مرجع معماری هسته:** `tech-design-v5.md`

---

## ۱. اصول معماری و انطباق با سامانهٔ فعلی

ماژول کمپین کاملاً منطبق بر معماری **Modular Monolith** هشتی طراحی می‌شود و **هیچ زیرساخت جدیدی** (Redis، Celery، RabbitMQ، Object Storage یا سرویس `systemd` اضافه) وارد سامانه نمی‌کند:

1. **دیتابیس**: ۳ جدول مستقل در PostgreSQL (`campaigns`، `campaign_deliveries`، `campaign_attempts`) + یک Sequence مجزا برای `sms_local_id` + ستون‌های سبک attribution روی ثبت‌نام برای شمارش دقیق تبدیل.
2. **جداسازی کامل از پیام‌های مالی رویداد**: جداول `event_message_*` دست‌نخورده می‌مانند تا هیچ ریسکی متوجه صورتحساب‌ها، نظرسنجی‌ها و قیود مالی آن‌ها نشود.
3. **استفاده مجدد از Workerها و Timerهای موجود**:
   - `hashti-event-messages.service` (ارسال تلگرام و بله)
   - `hashti-sms-dispatch.timer` (ارسال پیامک کاوه‌نگار)
   - `hashti-sms-reconcile.timer` (استعلام وضعیت تحویل پیامک)
   در هر چرخه، **اولویت نخست** با `event_message_deliveries` است و سپس سهمیهٔ باقیمانده به `campaign_deliveries` اختصاص می‌یابد.
4. **حفظ مدل At-Most-Once**: هیچ تراکنش دیتابیس هنگام فراخوانی شبکه (تلگرام/بله/کاوه‌نگار) باز نمی‌ماند، وضعیت `unknown` خودکار تکرار نمی‌شود، و تلاش مجدد کنترل‌شده با ثبت `attempt` جدید انجام می‌گیرد.
5. **بهینه‌سازی مصرف پهنای باند و RAM سرور**: پوستر هشتی در تلگرام و بله پس از اولین ارسال موفق، از طریق `file_id` کش‌شده روی کمپین برای بقیهٔ مخاطبان ارسال می‌شود.

---

## ۲. مدل داده (PostgreSQL / Alembic)

یک Migration جدید با وابستگی به head فعلی (`c8d4e2f1a609`) موارد زیر را ایجاد می‌کند.

### ۲.۱. Sequence اختصاصی `campaign_sms_local_id_seq`
در `sms_message_dispatch.py`، شناسهٔ `event_message_deliveries.id` (شروع از ۱) به‌عنوان `localid` به کاوه‌نگار ارسال می‌شود. برای جلوگیری قطعی از تداخل `localid` در حساب کاوه‌نگار:

```sql
CREATE SEQUENCE campaign_sms_local_id_seq START WITH 1000000000 INCREMENT BY 1;
```

هر ردیف `campaign_deliveries` با کانال `sms` هنگام ایجاد (و نیز در هر بار **ارسال مجدد دستی** روی یک ردیف ناموفق) مقدار تازه از `nextval('campaign_sms_local_id_seq')` می‌گیرد.

### ۲.۲. جدول `campaigns`

| ستون | نوع | توضیح و قید |
| :--- | :--- | :--- |
| `id` | `BIGSERIAL PK` | شناسهٔ کمپین |
| `title` | `VARCHAR(160) NOT NULL` | عنوان داخلی کمپین |
| `kind` | `VARCHAR(16) NOT NULL` | `CHECK (kind IN ('event_invite', 'general'))` |
| `target_event_id` | `BIGINT FK -> events.id (RESTRICT)` | nullable؛ قید: `(kind = 'event_invite' AND target_event_id IS NOT NULL) OR (kind = 'general' AND target_event_id IS NULL)` |
| `include_poster` | `BOOLEAN NOT NULL DEFAULT false` | ارسال همراه پوستر در تلگرام/بله؛ در `general` باید `false` باشد (فاز اول) |
| `include_register_buttons` | `BOOLEAN NOT NULL DEFAULT true` | افزودن دکمهٔ شیشه‌ای ثبت‌نام در `event_invite` |
| `status` | `VARCHAR(16) NOT NULL DEFAULT 'draft'` | `CHECK (status IN ('draft', 'queued', 'cancelled'))` |
| `message_template` | `TEXT NOT NULL` | متن اصلی (یا متن ربات) |
| `sms_template` | `TEXT NULL` | متن اختیاری کوتاه‌تر برای پیامک |
| `audience_filter_json` | `JSONB NOT NULL DEFAULT '{}'` | اسنپ‌شات فیلترهای استفاده‌شده برای ثبت تاریخچه |
| `draft_json` | `JSONB NOT NULL` | اسنپ‌شات انتخاب‌های `(guest_id, channel)` و گزینه‌ها برای بررسی هنگام `confirm` |
| `telegram_file_id` | `TEXT NULL` | کش `file_id` پوستر پس از اولین ارسال موفق تلگرام |
| `bale_file_id` | `TEXT NULL` | کش `file_id` پوستر پس از اولین ارسال موفق بله |
| `source_campaign_id` | `BIGINT FK -> campaigns.id (SET NULL)` | اختیاری؛ وقتی کمپین به‌عنوان «پیگیری از کانال جایگزین» یا «کپی» ساخته شده |
| `created_by` | `BIGINT NOT NULL FK -> users.id (RESTRICT)` | کاربر سازنده |
| `created_at` | `TIMESTAMPTZ NOT NULL DEFAULT now()` | زمان ایجاد پیش‌نویس |
| `expires_at` | `TIMESTAMPTZ NOT NULL` | انقضای پیش‌نویس (`created_at + 30 min`) |
| `confirmed_at` | `TIMESTAMPTZ NULL` | زمان تأیید و ورود به صف |
| `cancelled_at` | `TIMESTAMPTZ NULL` | زمان توقف صف توسط اپراتور |

ایندکس‌ها:
- `ix_campaigns_created_at (created_at DESC)`
- `ix_campaigns_target_event (target_event_id, created_at DESC)`

### ۲.۳. جدول `campaign_deliveries`

| ستون | نوع | توضیح و قید |
| :--- | :--- | :--- |
| `id` | `BIGSERIAL PK` | شناسهٔ تحویل |
| `campaign_id` | `BIGINT NOT NULL FK -> campaigns.id (RESTRICT)` | کمپین والد |
| `guest_id` | `BIGINT NOT NULL FK -> guests.id (RESTRICT)` | مخاطب هدف |
| `channel` | `VARCHAR(16) NOT NULL` | `CHECK (channel IN ('telegram', 'bale', 'sms'))` |
| `bot_link_id` | `BIGINT NULL FK -> bot_links.id (RESTRICT)` | قید: `(channel = 'sms' AND bot_link_id IS NULL) OR (channel IN ('telegram', 'bale') AND bot_link_id IS NOT NULL)` |
| `destination_snapshot` | `VARCHAR(255) NOT NULL` | `platform_chat_id` برای ربات یا شماره موبایل نرمال‌شده برای پیامک |
| `body_text` | `TEXT NOT NULL` | متن نهایی رندرشده برای همین فرد و کانال |
| `sms_local_id` | `BIGINT NULL UNIQUE` | فقط برای `channel = 'sms'` (`NOT NULL`)؛ در هر retry مقدار تازه می‌گیرد |
| `status` | `VARCHAR(16) NOT NULL DEFAULT 'queued'` | `CHECK (status IN ('queued', 'processing', 'sent', 'delivered', 'failed', 'unknown', 'stale', 'cancelled'))` |
| `failure_kind` | `VARCHAR(16) NULL` | `CHECK (failure_kind IS NULL OR failure_kind IN ('retryable', 'permanent'))` — برای تفکیک خطای موقت/سامانه از بلاک دائمی |
| `next_retry_at` | `TIMESTAMPTZ NULL` | زمان مجاز تلاش بعدی (مخصوص پاسخ `429 retry_after` بدون ناموفق‌کردن ردیف) |
| `auto_retry_count` | `INTEGER NOT NULL DEFAULT 0` | شمارندهٔ تلاش‌های خودکار `429` (حداکثر ۳) |
| `provider_message_id` | `VARCHAR(128) NULL` | شناسهٔ پیام در تلگرام/بله/کاوه‌نگار |
| `provider_status` | `VARCHAR(64) NULL` | کد وضعیت کاوه‌نگار |
| `attempt_count` | `INTEGER NOT NULL DEFAULT 0` | تعداد کل تلاش‌ها (`>= 0`) |
| `last_error` | `TEXT NULL` | کد خطای آخرین تلاش |
| `clicked_at` | `TIMESTAMPTZ NULL` | اولین زمان کلیک کاربر روی دکمهٔ شیشه‌ای ربات |
| `created_at` | `TIMESTAMPTZ NOT NULL DEFAULT now()` | زمان ایجاد |
| `updated_at` | `TIMESTAMPTZ NOT NULL DEFAULT now()` | آخرین تغییر |
| `sent_at` | `TIMESTAMPTZ NULL` | زمان ارسال موفق |
| `delivered_at` | `TIMESTAMPTZ NULL` | زمان تحویل نهایی (پیامک) |

قیود و ایندکس‌ها:
- `uq_campaign_deliveries_campaign_guest_channel (campaign_id, guest_id, channel)`
- `ix_campaign_deliveries_queue (channel, status, next_retry_at, id) WHERE status = 'queued'`
- `ix_campaign_deliveries_campaign_status (campaign_id, status, channel)`
- `ix_campaign_deliveries_guest_created (guest_id, created_at DESC)`
- `ix_campaign_deliveries_provider_msg (provider_message_id) WHERE provider_message_id IS NOT NULL`

### ۲.۴. جدول `campaign_attempts`

| ستون | نوع | توضیح |
| :--- | :--- | :--- |
| `id` | `BIGSERIAL PK` | شناسهٔ تلاش |
| `delivery_id` | `BIGINT NOT NULL FK -> campaign_deliveries.id (RESTRICT)` | ردیف تحویل والد |
| `attempt_number` | `INTEGER NOT NULL` | `> 0`؛ `UNIQUE (delivery_id, attempt_number)` |
| `trigger` | `VARCHAR(16) NOT NULL DEFAULT 'initial'` | `'initial' | 'rate_limit' | 'manual_retry'` |
| `sms_local_id` | `BIGINT NULL` | ثبت `local_id` استفاده‌شده در همان تلاش پیامکی (برای audit و reconcile) |
| `started_at` | `TIMESTAMPTZ NOT NULL DEFAULT now()` | شروع تلاش |
| `finished_at` | `TIMESTAMPTZ NULL` | پایان تلاش |
| `outcome` | `VARCHAR(16) NOT NULL` | `processing | sent | delivered | failed | unknown | stale` |
| `provider_message_id` | `VARCHAR(128) NULL` | شناسهٔ بازگشتی سرویس‌دهنده |
| `error_code` | `VARCHAR(128) NULL` | کد خطا |

### ۲.۵. ردیابی مستقیم ثبت‌نام (Attribution روی `registrations`)
برای شمارش دقیق ثبت‌نام‌های مستقیم (چه از دکمهٔ ربات و چه از لینک پیامک `?c={id}` در سایت)، دو ستون اختیاری به `registrations` اضافه می‌شود:
- `source_campaign_id`: `BIGINT NULL FK -> campaigns.id (SET NULL)`
- `source_campaign_channel`: `VARCHAR(16) NULL` (`'telegram' | 'bale' | 'sms'`, با قید `CHECK` هماهنگ با `source_campaign_id IS NOT NULL`)
- ایندکس جزئی: `ix_registrations_source_campaign (source_campaign_id) WHERE source_campaign_id IS NOT NULL`

*(اگر کاربر از کمپین دعوت شده باشد و ثبت‌نام گروهی انجام دهد، `source_campaign_id` هم روی ثبت‌نام خودش و هم روی همراهان همان نوبت ثبت می‌شود، و در گزارش می‌توانیم «مهمان دعوت‌شده» را از «همراهانِ جذب‌شده» دقیق تفکیک کنیم چون `guest_id` دعوت‌شده‌ها در `campaign_deliveries` مشخص است.)*

---

## ۳. چرخهٔ حیات وضعیت‌ها و جریان ارسال

```mermaid
stateDiagram-v2
    [*] --> queued : confirm campaign
    queued --> cancelled : admin cancel
    queued --> processing : worker claim (SKIP LOCKED)
    processing --> stale : pre-send validation failed
    processing --> queued : 429 retry_after (auto_retry < 3)
    processing --> sent : provider accepted
    processing --> delivered : SMS instant delivery
    processing --> failed : provider/client error (retryable / permanent)
    processing --> unknown : network timeout / worker crash
    sent --> delivered : SMS reconcile
    sent --> failed : SMS reconcile (undelivered)
    unknown --> delivered : SMS reconcile (by local_id)
    unknown --> failed : SMS reconcile (by local_id)
    failed --> queued : admin manual_retry (new attempt + new sms_local_id)
    unknown --> queued : admin manual_retry (explicit ack only)
```

---

## ۴. جزئیات فنی ارسال در هر بستر

### ۴.۱. تلگرام و بله (پوستر، `file_id` Cache، دکمه‌ها و Throttling)
1. **ارتقای `BotDeliveryClient.send_photo`** در [base.py](file:///d:/MainLand/Careers/Careers/Hashti%20Assist/backend/app/bot/clients/base.py)، [telegram.py](file:///d:/MainLand/Careers/Careers/Hashti%20Assist/backend/app/bot/clients/telegram.py) و [bale.py](file:///d:/MainLand/Careers/Careers/Hashti%20Assist/backend/app/bot/clients/bale.py):
   - افزودن پارامترهای اختیاری `parse_mode: str | None = None` و `photo_file_id: str | None = None`.
   - برگرداندن `(message_id, file_id)` از یک متد کمکی جدید (مثل `send_photo_with_file_id`) تا متد موجود `send_photo -> int` در بخش رسیدها بدون هیچ شکست سازگاری باقی بماند.
   - هنگام ارسال ردیف اول کمپین روی یک کانال (مثلاً `telegram`) با `include_poster=True`:
     - پوستر از مسیر امن `uploads_root() / "posters" / event.poster_path` خوانده می‌شود (فقط با بررسی امن مسیر و وجود فایل؛ اگر فایل حذف شده باشد، قبل از ارسال به `stale` یا fallback متن بدون پوستر تصمیم‌گیری شفاف می‌شود — طراحی امن: هنگام `_validate_campaign_job` چک شود).
     - پس از اولین ارسال موفق، `file_id` بازگشتی روی `campaigns.telegram_file_id` (یا `bale_file_id`) ذخیره می‌شود تا ارسال‌های بعدی همان کمپین بدون آپلود مجدد فایل و با سرعت بالا انجام شوند.
     - اگر در ارسال بعدی تلگرام/بله خطای نامعتبر بودن `file_id` داد، یک‌بار با بایت فایل ارسال و `file_id` تازه ذخیره می‌شود.
2. **دکمه‌های شیشه‌ای دعوت (Bot Callbacks)**:
   - جزئیات هشتی (توضیحات، میزبان و یادداشت عمومی) از طریق متغیر `{جزئیات_هشتی}` درون خود پیام دعوت درج می‌شود و زیر پیام فقط دو دکمهٔ ثبت‌نام قرار می‌گیرد (با کلیدهای کوتاه زیر ۲۵ بایت، بسیار کمتر از سقف ۶۴ بایت تلگرام):
     - `cp:s:{campaign_id}:{event_id}` → ثبت‌نام تک‌نفره (`rg:single`) با ذخیرهٔ `source_campaign_id` و ثبت `clicked_at` روی `campaign_deliveries`.
     - `cp:g:{campaign_id}:{event_id}` → شروع ثبت‌نام گروهی (`rg:group`) با نگهداری `campaign_id` در state FSM (`BotConversation.payload_json`) تا زمان ثبت نهایی.
     - (کلید `cp:e:{campaign_id}:{event_id}` صرفاً برای سازگاری با پیام‌های ارسال‌شدهٔ قبلی در `router.py` پشتیبانی می‌شود.)
   - هندلر جدید `cp:` در [router.py](file:///d:/MainLand/Careers/Careers/Hashti%20Assist/backend/app/bot/router.py) فقط `clicked_at` را به‌صورت idempotent (`WHERE clicked_at IS NULL`) ثبت می‌کند و سپس دقیقاً به هندلرهای موجود `events.py` و `registration.py` واگذار می‌کند تا هیچ منطق ثبت‌نامی تکرار نشود.
3. **Throttling و مدیریت `429`**:
   - در `dispatch_bot_campaign_messages`: فاصلهٔ کوتاه بین ارسال‌های متوالی در هر batch (مثلاً ۵۰ میلی‌ثانیه برای تلگرام ≈ ۲۰ پیام/ثانیه، و ۱۵۰ میلی‌ثانیه برای بله).
   - اگر `BotDeliveryError` با `status_code == 429` دریافت شود و `auto_retry_count < 3`:
     - `status` به `queued` برمی‌گردد، `auto_retry_count += 1` و `next_retry_at = now + timedelta(seconds=retry_after or 5)`.
     - یک `campaign_attempts` با `outcome = 'failed'` و `error_code = 'bot_api_429'` ثبت می‌شود تا کامل قابل ردیابی باشد.
   - دسته‌بندی `failure_kind`:
     - `permanent`: کدهای `400` (مثل `chat not found`) و `403` (کاربر ربات را مسدود کرده).
     - `retryable`: کدهای `5xx`، `client_unavailable`، خطای پروکسی/پیکربندی، یا `429` پس از تمام‌شدن سقف تلاش خودکار.

### ۴.۲. پیامک کاوه‌نگار و ردیابی لینک سایت (`?c={id}`)
1. **رندر لینک در پیامک**:
   - متغیر `{لینک_هشتی}` برای کانال `sms` به‌صورت `{public_origin}/events/{event_id}?c={campaign_id}` رندر می‌شود (و برای تلگرام/بله `{public_origin}/events/{event_id}`).
2. **انتقال `campaign_id` در Frontend**:
   - در صفحهٔ عمومی رویداد [events/[id]/page.tsx](file:///d:/MainLand/Careers/Careers/Hashti%20Assist/frontend/src/app/(public)/events/%5Bid%5D/page.tsx) و [web-registration-draft.ts](file:///d:/MainLand/Careers/Careers/Hashti%20Assist/frontend/src/lib/web-registration-draft.ts):
     - اگر query param `?c=<positive_int>` در URL بود، به‌همراه `event_id` در `sessionStorage` ذخیره می‌شود (با عمر مثلاً ۲۴ ساعت، ایزوله به همان `event_id`).
     - هنگام ارسال درخواست ثبت‌نام وب، `campaign_id` اختیاری در بدنهٔ JSON فرستاده می‌شود.
3. **اعتبارسنجی امن Attribution در Backend**:
   - سرویس ثبت‌نام وب فقط زمانی `source_campaign_id` را ذخیره می‌کند که:
     1. کمپین با آن `id` وجود داشته باشد، `status == 'queued'` (تأییدشده) و `target_event_id == event_id` باشد.
     2. برای همان `guest_id` ثبت‌نام‌کننده (یا سرگروه)، یک ردیف در `campaign_deliveries` برای آن کمپین وجود داشته باشد (تا لینک دست‌کاری‌شده یا فورواردشده آمار مستقیم را خراب نکند؛ یا در صورت تمایل فورواردهای معتبر نیز جداگانه بررسی شوند).
4. **یکپارچه‌سازی با Timerهای SMS**:
   - `app.bot.cli dispatch-sms-messages` ابتدا `dispatch_sms_event_messages` و سپس (با باقی‌ماندهٔ `limit`) `dispatch_sms_campaign_messages` را اجرا می‌کند.
   - `app.bot.cli reconcile-sms-messages` ابتدا `reconcile_sms_statuses` (پیام‌های رویداد) و سپس `reconcile_campaign_sms_statuses` را با `sms_local_id` اجرا می‌کند.
   - در نتیجه **هیچ تغییر systemd در سرور لازم نیست**!

---

## ۵. قرارداد APIها (`/api/admin/campaigns`)

تمام مسیرهای `/api/admin/campaigns` با `require_active_admin` (دسترسی یکسان برای `super_admin` و `secretary` فعال) و تمام مسیرهای تغییردهنده با `require_browser_origin` و `require_csrf` محافظت می‌شوند.

### ۵.۱. جستجو و فیلتر مخاطبان (ماتریس انتخاب)
- `GET /api/admin/campaigns/audience`
  - پارامترها:
    - `q` (جستجو نام/موبایل)
    - `interest_tag_ids` (لیست اختیاری ID برچسب‌ها)
    - `attended_event_ids` (لیست اختیاری هشتی‌های قبلی)
    - `attendance_history` (`all | any | none`)
    - `finance_filter` (`all | debtor | has_credit`)
    - `channel_filter` (`all | telegram | bale | any_bot | sms_only`)
    - `age_min`, `age_max`, `gender`
    - `target_event_id` (اختیاری؛ برای پرچم `already_registered`)
    - `exclude_registered` (`bool`, پیش‌فرض `true` وقتی `target_event_id` داده شده)
    - `limit` (پیش‌فرض ۳۰، حداکثر ۱۰۰)، `offset`
  - خروجی هر ردیف:
    ```json
    {
      "guest_id": 104,
      "full_name": "سارا محمدی",
      "phone": "09120001122",
      "attended_count": 3,
      "wallet_balance": 50000,
      "total_debt": 0,
      "tags": [{"id": 2, "name": "سینما"}],
      "already_registered": false,
      "channels": {"telegram": true, "bale": false, "sms": true}
    }
    ```
- `POST /api/admin/campaigns/audience/select`
  - ورودی: همان فیلترها + `mode: "channel" | "smart"` + `channel?: "telegram" | "bale" | "sms"`.
  - خروجی: فهرست آمادهٔ `items: [{guest_id, channel}]` (تا سقف ۱٬۰۰۰ مخاطب) + `truncated: bool` + `total_matched: int` برای انتخاب یک‌کلیکی همهٔ نتایج فیلترشده بدون نیاز به لود تک‌تک صفحات.

### ۵.۲. پیش‌فرض‌ها، پیش‌نمایش، تأیید، لغو و ارسال مجدد
- `GET /api/admin/campaigns/defaults?event_id=...`
  - برمی‌گرداند: وضعیت فعال‌بودن هر کانال در سرور (`enabled_channels`)، متن‌های پیش‌فرض آماده برای دعوت و پیام عمومی، و فهرست متغیرهای مجاز.
- `POST /api/admin/campaigns/previews` (`201 Created`)
  - ورودی:
    ```json
    {
      "title": "دعوت هشتی ۴۲ - علاقه‌مندان سینما",
      "kind": "event_invite",
      "target_event_id": 42,
      "include_poster": true,
      "include_register_buttons": true,
      "message_template": "سلام {نام} عزیز...",
      "sms_template": "سلام {نام}، دعوت به {هشتی}: {لینک_هشتی}",
      "audience_filter": {},
      "selections": [{"guest_id": 104, "channel": "telegram"}]
    }
    ```
  - اعتبارسنجی‌ها:
    - یکتایی `(guest_id, channel)`، حداکثر ۱٬۰۰۰ مخاطب یکتا.
    - بررسی دسترسی کانال (اگر برای مهمان بدون اتصال فعال تلگرام/بله انتخاب شده باشد ← `422 channel_unavailable`).
    - بررسی متغیرهای الگو و سقف طول (`<= 950` نویسه وقتی `include_poster=true`).
    - بررسی وجود پوستر روی دیسک وقتی `include_poster=true`.
  - خروجی: `campaign_id`، `expires_at`، آمار به تفکیک کانال + برآورد پارت SMS، نمونهٔ رندرشدهٔ ربات و پیامک، و `warnings` (ثبت‌نام‌شده‌های موجود، ارسال اخیر ۲۴ ساعته برای همان هشتی، چندکاناله برای یک فرد).
- `POST /api/admin/campaigns/{campaign_id}/confirm`
  - قفل `FOR UPDATE` روی `campaigns`، بررسی منقضی‌نشدن `expires_at` و معتبر بودن مجدد کانال‌ها/هشتی؛ در صورت تغییر ← `409 preview_stale`.
  - درج یکجای ردیف‌های `campaign_deliveries` (`status='queued'`) + تخصیص `sms_local_id` برای ردیف‌های پیامک + ثبت `AuditLog("campaign.confirmed")`.
- `POST /api/admin/campaigns/{campaign_id}/cancel`
  - تغییر `status='cancelled'` روی ردیف‌های `queued` همان کمپین و ثبت `AuditLog("campaign.cancelled")`.
- `POST /api/admin/campaigns/{campaign_id}/retry`
  - ورودی: `delivery_ids: list[int]` + `acknowledge_unknown: bool = false`.
  - فقط ردیف‌های `failed` (و در صورت `acknowledge_unknown=true`، ردیف‌های `unknown`) را مجاز می‌داند.
  - قبل از بازگرداندن به `queued`، اعتبارسنجی می‌کند که هشتی لغو نشده و اتصال ربات/شماره هنوز معتبر است.
  - برای ردیف‌های `sms` مقدار تازه از `campaign_sms_local_id_seq` می‌گیرد، `status='queued'`، `auto_retry_count=0`، `next_retry_at=None` قرار می‌دهد و در `AuditLog("campaign.retried")` ثبت می‌کند.
- `GET /api/admin/campaigns` و `GET /api/admin/campaigns/{campaign_id}`
  - فهرست صفحه‌بندی‌شده و گزارش کامل کمپین (آمار تحویل، آمار تبدیل مستقیم/غیرمستقیم/همراهان، و جدول صفحه‌بندی‌شدهٔ `deliveries` با فیلتر `status`، `channel` و `failure_kind`).

---

## ۶. کوئری آمار تبدیل (Conversion Attribution)

در `GET /api/admin/campaigns/{campaign_id}` برای کمپین‌های `event_invite` با `confirmed_at IS NOT NULL`:
- **مجموعهٔ مخاطبان دعوت‌شده (`invited_guests`)**: `SELECT DISTINCT guest_id FROM campaign_deliveries WHERE campaign_id = :id AND status IN ('sent', 'delivered')`
- **کلیک ربات**: تعداد `DISTINCT guest_id` با `clicked_at IS NOT NULL` به تفکیک `telegram` و `bale`.
- **ثبت‌نام مستقیم (قطعی)**:
  - ردیف‌های `registrations` با `event_id = target_event_id`، `status != 'cancelled'`، `source_campaign_id = :id`:
    - تفکیک `guest_id IN invited_guests` (مهمان دعوت‌شده) از `guest_id NOT IN invited_guests` (همراهان جذب‌شده).
    - تفکیک بر اساس `source_campaign_channel` (`telegram` / `bale` / `sms`).
- **ثبت‌نام غیرمستقیم پس از ارسال**:
  - ردیف‌های `registrations` با `event_id = target_event_id`، `status != 'cancelled'`، `source_campaign_id IS NULL`، `guest_id IN invited_guests` و `created_at >= campaign.confirmed_at`.

این طراحی صفر جدول اضافه برای آمار دارد و همیشه با لغو یا ثبت‌نام‌های جدید هم‌گام است.

---

## ۷. ساختار فایل‌های پیشنهادی (ماژولار و سبک)

### Backend
- `backend/alembic/versions/<rev>_campaigns_schema.py` — مهاجرت جداول، sequence و ستون‌های attribution
- `backend/app/models/campaigns.py` — مدل‌های `Campaign`، `CampaignDelivery`، `CampaignAttempt`
- `backend/app/schemas/campaigns.py` — اسکیماهای Pydantic
- `backend/app/repositories/campaigns.py` — کوئری‌های فیلتر مخاطبان، صف و آمار تبدیل
- `backend/app/services/campaigns.py` — منطق پیش‌نمایش، رندر الگو، تأیید، لغو و ارسال مجدد
- `backend/app/services/campaign_dispatch.py` — Worker ارسال تلگرام/بله (با کش `file_id` و مدیریت `429`) و پیامک کاوه‌نگار + reconcile
- `backend/app/api/admin/campaigns.py` — روتر `/api/admin/campaigns`
- ویرایش‌های محدود در: `app/bot/clients/{base,telegram,bale}.py`، `app/bot/router.py`، `app/bot/cli.py`، `app/services/registrations.py`

### Frontend
- `frontend/src/lib/campaigns.ts` — کلاینت تایپ‌دار API کمپین‌ها
- `frontend/src/app/panel/campaigns/page.tsx` — فهرست کمپین‌ها
- `frontend/src/app/panel/campaigns/new/page.tsx` — صفحهٔ ساخت کمپین
- `frontend/src/app/panel/campaigns/[id]/page.tsx` — صفحهٔ گزارش، تبدیل و ارسال مجدد
- `frontend/src/components/campaigns/`:
  - `campaign-content-form.tsx` — فرم نوع، هشتی، پوستر، متن و متغیرها
  - `campaign-audience-table.tsx` — فیلترها + جدول ماتریس کانال‌ها (تلگرام / بله / پیامک) + انتخاب هوشمند
  - `campaign-preview-dialog.tsx` — پیش‌نمایش واقعی ربات/پیامک + هشدارها + تأیید نهایی
  - `campaign-retry-dialog.tsx` — انتخاب ناموفق‌ها برای ارسال مجدد + گزینهٔ کانال جایگزین

---

## ۸. استراتژی تست (پیش از انتشار)

1. **تست‌های مدل و مهاجرت روی PostgreSQL واقعی**: صحت قیود `CHECK`، یکتایی `(campaign_id, guest_id, channel)` و عدم تداخل `campaign_sms_local_id_seq` با `event_message_deliveries.id`.
2. **تست‌های فیلتر و دسترسی**: صحت فیلترهای ترکیبی مخاطبان، حذف ثبت‌نام‌شده‌های فعلی، رد کانال ناموجود (`422`)، و کنترل نقش `super_admin`/`secretary` و CSRF/Origin.
3. **تست‌های Dispatch و هم‌زمانی**:
   - اولویت `event_message_deliveries` بر `campaign_deliveries` در Worker مشترک.
   - کش‌شدن `telegram_file_id` / `bale_file_id` (فقط یک آپلود بایت تصویر برای N مخاطب).
   - رفتار `429 retry_after` (بازگشت به `queued` با `next_retry_at` و سقف تلاش).
   - `FOR UPDATE SKIP LOCKED` در اجرای هم‌زمان دو worker (بدون ارسال تکراری).
4. **تست‌های Retry و Fallback**: حفظ `attempt 1`، تولید `sms_local_id` تازه در تلاش دوم، و مسدودبودن retry خودکار روی `unknown`.
5. **تست‌های ردیابی تبدیل**: ثبت‌نام از دکمهٔ ربات (`cp:s` و `cp:g`)، ثبت‌نام از لینک پیامک `?c={id}` در سایت، ثبت‌نام غیرمستقیم، و شمارش جداگانهٔ همراهان.
6. **تست‌های واحد Frontend**: مدیریت انتخاب‌های چندصفحه‌ای، دکمهٔ انتخاب هوشمند، نگهداری `?c={id}` در draft ثبت‌نام، و کلاینت `campaigns.ts`.

---

## ۹. فازبندی پیشنهادی پیاده‌سازی

1. **فاز ۱ — دیتابیس و سرویس‌های هسته**: Migration، مدل‌ها، فیلتر مخاطبان، پیش‌نمایش، تأیید، لغو و APIها + تست‌های PostgreSQL.
2. **فاز ۲ — ارسال در Workerها و ربات**: ارتقای `send_photo` (پوستر + `file_id` cache + `parse_mode`)، هندلر `cp:` در ربات، یکپارچه‌سازی با `hashti-event-messages.service` و تایمرهای پیامک، و مکانیزم retry/429.
3. **فاز ۳ — ردیابی تبدیل در سایت و گزارش کمپین**: پارامتر `?c={id}` در صفحهٔ هشتی و ثبت‌نام وب + کوئری آمار مستقیم/غیرمستقیم/همراهان.
4. **فاز ۴ — رابط کاربری پنل (`/panel/campaigns`)**: فهرست، فرم ساخت با ماتریس کانال‌ها، پیش‌نمایش و صفحهٔ گزارش/ارسال مجدد + تست‌های Frontend.
5. **فاز ۵ — آزمون یکپارچهٔ محلی و استقرار**: `pytest`، `ruff`، `typecheck`، `npm test`، `next build`، تست زندهٔ لوکال و سپس انتشار روی سرور (بدون نیاز به افزودن سرویس systemd جدید).
