"use client";

import { useRef, type ReactNode } from "react";
import {
  estimateSmsParts,
  stripBoldMarkdown,
  type CampaignDefaults,
  type CampaignEventChoice,
  type CampaignKind,
} from "@/lib/campaigns";
import { formatToman, persianDigits } from "@/lib/format";
import styles from "./campaigns.module.css";

function renderSampleText(
  template: string,
  kind: CampaignKind,
  ev: CampaignEventChoice | null,
  isSms = false,
): string {
  const eventNumber = ev ? `هشتی ${persianDigits(ev.event_number)}` : "هشتی ۴۲";
  const eventTitle = ev?.title || "شب گفت‌وگو";
  const eventTime = ev?.time_summary || "پنجشنبه ساعت ۱۹";
  const entryFee = ev
    ? (ev.entry_fee === 0 ? "رایگان" : formatToman(ev.entry_fee))
    : "۱۰۰٬۰۰۰ تومان";
  const link = ev ? `hashti.ir/events/${ev.id}?c=…` : "hashti.ir";

  let text = template
    .replaceAll("{نام_کامل}", "سارا احمدی")
    .replaceAll("{نام}", "سارا")
    .replaceAll("{هشتی}", eventNumber)
    .replaceAll("{عنوان_هشتی}", eventTitle)
    .replaceAll("{زمان_هشتی}", eventTime)
    .replaceAll("{مکان_هشتی}", "کافه هشتی")
    .replaceAll("{ورودی}", entryFee)
    .replaceAll(
      "{جزئیات_هشتی}",
      kind === "event_invite" ? "توضیحات و یادداشت هشتی اینجا قرار می‌گیرد" : "",
    )
    .replaceAll("{لینک_هشتی}", link);

  text = text.replace(/\n{3,}/g, "\n\n").trim();
  return isSms ? stripBoldMarkdown(text) : text;
}

function renderBoldNodes(text: string): ReactNode[] {
  if (!text) return ["متن پیام اینجا به‌صورت زنده نمایش داده می‌شود…"];
  const parts = text.split(/(\*\*[^*\n]+\*\*)/g);
  return parts.map((part, idx) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return <strong key={idx}>{part.slice(2, -2)}</strong>;
    }
    return part;
  });
}

export function CampaignContentForm({
  defaults,
  title,
  onTitleChange,
  kind,
  onKindChange,
  targetEventId,
  onTargetEventChange,
  includePoster,
  onIncludePosterChange,
  includeButtons,
  onIncludeButtonsChange,
  messageTemplate,
  onMessageTemplateChange,
  useCustomSms,
  onUseCustomSmsChange,
  smsTemplate,
  onSmsTemplateChange,
}: {
  defaults: CampaignDefaults;
  title: string;
  onTitleChange: (value: string) => void;
  kind: CampaignKind;
  onKindChange: (value: CampaignKind) => void;
  targetEventId: number | null;
  onTargetEventChange: (eventId: number | null) => void;
  includePoster: boolean;
  onIncludePosterChange: (checked: boolean) => void;
  includeButtons: boolean;
  onIncludeButtonsChange: (checked: boolean) => void;
  messageTemplate: string;
  onMessageTemplateChange: (value: string) => void;
  useCustomSms: boolean;
  onUseCustomSmsChange: (checked: boolean) => void;
  smsTemplate: string;
  onSmsTemplateChange: (value: string) => void;
}) {
  const mainRef = useRef<HTMLTextAreaElement>(null);
  const smsRef = useRef<HTMLTextAreaElement>(null);
  const selectedEvent: CampaignEventChoice | null =
    kind === "event_invite" && targetEventId !== null
      ? defaults.events.find((ev) => ev.id === targetEventId) ?? null
      : null;

  const tokens = kind === "event_invite" ? defaults.tokens.event_invite : defaults.tokens.general;
  const maxMain = includePoster && kind === "event_invite"
    ? defaults.limits.poster_caption_max
    : defaults.limits.text_max;
  const effectiveSmsText = useCustomSms && smsTemplate.trim() ? smsTemplate : messageTemplate;
  const smsParts = estimateSmsParts(effectiveSmsText);
  const charRatio = Math.min(100, Math.round((messageTemplate.length / Math.max(1, maxMain)) * 100));
  const charFillClass = messageTemplate.length > maxMain
    ? styles.charFillOver
    : charRatio >= 85
      ? styles.charFillWarn
      : "";
  const liveBotSample = renderSampleText(messageTemplate, kind, selectedEvent, false);
  const liveSmsSample = renderSampleText(effectiveSmsText, kind, selectedEvent, true);

  function insertToken(target: "main" | "sms", token: string) {
    const el = target === "main" ? mainRef.current : smsRef.current;
    const current = target === "main" ? messageTemplate : smsTemplate;
    const setter = target === "main" ? onMessageTemplateChange : onSmsTemplateChange;
    if (!el) {
      setter(current + token);
      return;
    }
    const start = el.selectionStart ?? current.length;
    const end = el.selectionEnd ?? current.length;
    const next = current.slice(0, start) + token + current.slice(end);
    setter(next);
    requestAnimationFrame(() => {
      el.focus();
      const pos = start + token.length;
      el.setSelectionRange(pos, pos);
    });
  }

  return (
    <section className={`${styles.sectionCard} ${styles.sectionAccent}`} aria-labelledby="campaign-step-1">
      <div className={styles.sectionHead}>
        <div>
          <span className={styles.kicker}>گام ۱ از ۳</span>
          <h3 id="campaign-step-1">تنظیمات و متن پیام کمپین</h3>
          <p>نوع کمپین و متن دعوت یا اطلاع‌رسانی را آماده کنید.</p>
        </div>
        <div className={styles.segmented} role="tablist" aria-label="نوع کمپین">
          <button
            type="button"
            role="tab"
            aria-selected={kind === "event_invite"}
            className={`${styles.segBtn} ${kind === "event_invite" ? styles.segBtnActive : ""}`}
            onClick={() => onKindChange("event_invite")}
          >
            دعوت به هشتی
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={kind === "general"}
            className={`${styles.segBtn} ${kind === "general" ? styles.segBtnActive : ""}`}
            onClick={() => onKindChange("general")}
          >
            پیام عمومی
          </button>
        </div>
      </div>

      <div className={styles.gridTwo}>
        <div className={styles.fieldGroup}>
          <label htmlFor="campaign-title" className={styles.fieldLabel}>
            عنوان داخلی کمپین (برای گزارش و پیگیری)
          </label>
          <input
            id="campaign-title"
            className={styles.textInput}
            value={title}
            maxLength={160}
            placeholder={kind === "event_invite" ? "مثلاً: دعوت هشتی ۴۲ — علاقه‌مندان سینما" : "مثلاً: اطلاع‌رسانی برنامهٔ پاییز"}
            onChange={(event) => onTitleChange(event.target.value)}
          />
        </div>

        {kind === "event_invite" && (
          <div className={styles.fieldGroup}>
            <label htmlFor="campaign-event" className={styles.fieldLabel}>هشتی هدف</label>
            <select
              id="campaign-event"
              className={styles.selectInput}
              value={targetEventId ?? ""}
              onChange={(event) =>
                onTargetEventChange(event.target.value ? Number(event.target.value) : null)
              }
            >
              <option value="">انتخاب هشتی…</option>
              {defaults.events.map((ev) => (
                <option key={ev.id} value={ev.id}>
                  هشتی {persianDigits(ev.event_number)} — {ev.title}
                  {ev.registration_status === "open" ? " (ثبت‌نام باز)" : " (بسته)"}
                </option>
              ))}
            </select>
          </div>
        )}
      </div>

      {selectedEvent && (
        <div className={styles.eventSummary}>
          {selectedEvent.poster_url && (
            <img src={selectedEvent.poster_url} alt="" className={styles.eventThumb} />
          )}
          <div style={{ flex: 1, minWidth: 0 }}>
            <div style={{ display: "flex", alignItems: "center", gap: ".5rem", flexWrap: "wrap" }}>
              <strong>
                هشتی {persianDigits(selectedEvent.event_number)} — {selectedEvent.title}
              </strong>
              <span
                className={`${styles.pill} ${
                  selectedEvent.registration_status === "open" ? styles.pillOk : styles.pillMuted
                }`}
              >
                {selectedEvent.registration_status === "open" ? "ثبت‌نام باز" : "ثبت‌نام بسته"}
              </span>
            </div>
            <div className={styles.guestMeta}>
              <span>🗓 {selectedEvent.time_summary}</span>
              <span>·</span>
              <span>🎟 ورودی: {selectedEvent.entry_fee === 0 ? "رایگان" : formatToman(selectedEvent.entry_fee)}</span>
              <span>·</span>
              <span>{selectedEvent.has_poster ? "🖼 دارای پوستر" : "بدون پوستر"}</span>
            </div>
          </div>
        </div>
      )}

      {kind === "event_invite" && (
        <div className={styles.toggleGroup}>
          <label className={styles.toggleCard}>
            <input
              type="checkbox"
              checked={includePoster}
              disabled={!selectedEvent?.has_poster}
              onChange={(event) => onIncludePosterChange(event.target.checked)}
            />
            <span>
              ارسال با پوستر هشتی در تلگرام و بله
              {selectedEvent && !selectedEvent.has_poster ? " (پوستر ندارد)" : ""}
            </span>
          </label>
          <label className={styles.toggleCard}>
            <input
              type="checkbox"
              checked={includeButtons}
              onChange={(event) => onIncludeButtonsChange(event.target.checked)}
            />
            <span>دکمه‌های ثبت‌نام مستقیم در ربات (فقط خودم / خودم و همراهانم)</span>
          </label>
        </div>
      )}

      <div className={styles.composerGrid}>
        <div className={styles.composerMain}>
          <div className={styles.composerBox}>
            <div className={styles.composerBoxHead}>
              <label htmlFor="campaign-main-text" className={styles.fieldLabel}>
                متن پیام {useCustomSms ? "(مخصوص تلگرام و بله)" : "(تلگرام، بله و پیامک)"}
              </label>
              <div className={styles.charMeter}>
                <div className={styles.charTrack} aria-hidden="true">
                  <div
                    className={`${styles.charFill} ${charFillClass}`}
                    style={{ width: `${charRatio}%` }}
                  />
                </div>
                <span className={messageTemplate.length > maxMain ? styles.overLimit : ""}>
                  {persianDigits(messageTemplate.length)} / {persianDigits(maxMain)} نویسه
                </span>
              </div>
            </div>

            <div className={styles.composerTokens}>
              <span style={{ fontSize: ".74rem", color: "#587185", fontWeight: 700 }}>افزودن متغیر:</span>
              {tokens.map((tok) => (
                <button
                  key={tok}
                  type="button"
                  className={styles.tokenBtn}
                  onClick={() => insertToken("main", tok)}
                >
                  {tok}
                </button>
              ))}
            </div>

            <textarea
              ref={mainRef}
              id="campaign-main-text"
              className={styles.composerTextarea}
              value={messageTemplate}
              onChange={(event) => onMessageTemplateChange(event.target.value)}
              placeholder="متن پیام را بنویسید؛ برای برجسته‌کردن در ربات از **متن** استفاده کنید."
            />

            <div className={styles.composerBoxFoot}>
              <span>
                {kind === "event_invite"
                  ? "متغیر {جزئیات_هشتی} توضیحات، میزبانان و یادداشت عمومی را خودکار درج می‌کند."
                  : "برای برجسته‌کردن در تلگرام و بله از **متن** استفاده کنید."}
              </span>
              {!useCustomSms && (
                <span>برآورد پیامک: ~{persianDigits(smsParts)} پارت فارسی</span>
              )}
            </div>
          </div>

          <div className={`${styles.smsDrawer} ${useCustomSms ? styles.smsDrawerActive : ""}`}>
            <div className={styles.smsDrawerHead}>
              <label className={styles.toggleCard} style={{ background: "#fff" }}>
                <input
                  type="checkbox"
                  checked={useCustomSms}
                  onChange={(event) => onUseCustomSmsChange(event.target.checked)}
                />
                <span>متن پیامک جدا از متن تلگرام و بله باشد</span>
              </label>
              <span className={`${styles.pill} ${useCustomSms ? styles.pillWarn : styles.pillMuted}`}>
                ~{persianDigits(smsParts)} پارت فارسی
              </span>
            </div>
            <p style={{ margin: 0, fontSize: ".76rem", color: "#587185" }}>
              به‌طور پیش‌فرض متن بالا برای پیامک هم ارسال می‌شود؛ برای کاهش هزینهٔ پیامک می‌توانید متن کوتاه‌تر بنویسید.
            </p>
            {useCustomSms && (
              <div className={styles.composerBox} style={{ borderColor: "#e6b892" }}>
                <div className={styles.composerTokens} style={{ background: "#fffaf5" }}>
                  <span style={{ fontSize: ".74rem", color: "#9c4a00", fontWeight: 700 }}>متغیر پیامک:</span>
                  {tokens.map((tok) => (
                    <button
                      key={tok}
                      type="button"
                      className={styles.tokenBtn}
                      onClick={() => insertToken("sms", tok)}
                    >
                      {tok}
                    </button>
                  ))}
                </div>
                <textarea
                  ref={smsRef}
                  id="campaign-sms-text"
                  className={`${styles.composerTextarea} ${styles.textareaSmall}`}
                  value={smsTemplate}
                  onChange={(event) => onSmsTemplateChange(event.target.value)}
                  placeholder="متن کوتاه پیامک…"
                />
                <div className={styles.composerBoxFoot} style={{ background: "#fffaf5" }}>
                  <span>
                    {persianDigits(smsTemplate.length)} / {persianDigits(defaults.limits.sms_max)} نویسه
                  </span>
                  <span>برآورد پیامک: ~{persianDigits(smsParts)} پارت فارسی</span>
                </div>
              </div>
            )}
          </div>
        </div>

        <aside className={styles.previewPane} aria-label="پیش‌نمایش لحظه‌ای پیام">
          <div className={styles.previewPaneHead}>
            <strong>پیش‌نمایش لحظه‌ای ربات</strong>
            <span className={styles.pill}>
              <span className={`${styles.dot} ${styles.dotTelegram}`} aria-hidden="true" />
              تلگرام و بله
            </span>
          </div>

          <div className={styles.previewBubble}>
            {kind === "event_invite" && includePoster && selectedEvent?.poster_url && (
              <img
                src={selectedEvent.poster_url}
                alt="پوستر هشتی"
                className={styles.previewBubblePoster}
              />
            )}
            <div className={styles.previewBubbleBody}>{renderBoldNodes(liveBotSample)}</div>
            {kind === "event_invite" && includeButtons && (
              <div className={styles.botBtnRow}>
                <span className={styles.botBtnMock}>👤 ثبت‌نام خودم</span>
                <span className={styles.botBtnMock}>👥 خودم و همراهانم</span>
              </div>
            )}
          </div>

          <div className={styles.previewSmsMock}>
            <div className={styles.previewSmsHead}>
              <span>پیش‌نمایش پیامک</span>
              <span>~{persianDigits(smsParts)} پارت</span>
            </div>
            <div className={styles.previewBubbleBody} style={{ fontSize: ".77rem" }}>
              {liveSmsSample || "متن پیامک…"}
            </div>
          </div>

          <p className={styles.previewNote}>
            نمونه با نام فرضی «سارا»؛ خروجی نهایی و لینک واقعی قبل از ارسال در گام ۳ نمایش داده می‌شود.
          </p>
        </aside>
      </div>
    </section>
  );
}
