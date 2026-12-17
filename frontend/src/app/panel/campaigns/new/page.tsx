"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { AppShell } from "@/components/app-shell";
import { CampaignAudienceTable } from "@/components/campaigns/campaign-audience-table";
import { CampaignContentForm } from "@/components/campaigns/campaign-content-form";
import { CampaignPreviewDialog } from "@/components/campaigns/campaign-preview-dialog";
import { Button } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import {
  CAMPAIGN_CHANNELS,
  campaignChannelLabel,
  campaignsApi,
  selectionMapToList,
  selectionSummary,
  type AudienceFilterParams,
  type CampaignChannel,
  type CampaignDefaults,
  type CampaignKind,
  type CampaignPreviewResponse,
  type SelectionMap,
} from "@/lib/campaigns";
import { persianDigits } from "@/lib/format";
import styles from "@/components/campaigns/campaigns.module.css";

const CHANNEL_DOT: Record<CampaignChannel, string> = {
  telegram: styles.dotTelegram,
  bale: styles.dotBale,
  sms: styles.dotSms,
};

const defaultFilters = (targetEventId: number | null): AudienceFilterParams => ({
  q: "",
  interest_tag_ids: [],
  attended_event_ids: [],
  attendance_history: "all",
  finance_filter: "all",
  channel_filter: "all",
  age_min: null,
  age_max: null,
  gender: null,
  target_event_id: targetEventId,
  exclude_registered: true,
});

function NewCampaignInner() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const copyId = Number(searchParams.get("copy") ?? 0) || null;
  const fallbackFromId = Number(searchParams.get("fallback_from") ?? 0) || null;
  const initialEventParam = Number(searchParams.get("event_id") ?? 0) || null;

  const [defaults, setDefaults] = useState<CampaignDefaults | null>(null);
  const [title, setTitle] = useState("");
  const [kind, setKind] = useState<CampaignKind>("event_invite");
  const [targetEventId, setTargetEventId] = useState<number | null>(initialEventParam);
  const [includePoster, setIncludePoster] = useState(false);
  const [includeButtons, setIncludeButtons] = useState(true);
  const [messageTemplate, setMessageTemplate] = useState("");
  const [useCustomSms, setUseCustomSms] = useState(false);
  const [smsTemplate, setSmsTemplate] = useState("");
  const [sourceCampaignId, setSourceCampaignId] = useState<number | null>(null);
  const [filters, setFilters] = useState<AudienceFilterParams>(() => defaultFilters(initialEventParam));
  const [selections, setSelections] = useState<SelectionMap>({});
  const [preview, setPreview] = useState<CampaignPreviewResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [previewError, setPreviewError] = useState("");
  const [infoNotice, setInfoNotice] = useState("");

  useEffect(() => {
    let active = true;
    campaignsApi.defaults(initialEventParam)
      .then(async (def) => {
        if (!active) return;
        setDefaults(def);
        const sourceId = fallbackFromId ?? copyId;
        if (sourceId) {
          try {
            const src = await campaignsApi.get(sourceId, { limit: 100 });
            if (!active) return;
            setTitle(fallbackFromId ? `پیگیری کانال جایگزین — ${src.title}` : `کپی — ${src.title}`);
            setKind(src.kind);
            const evId = src.target_event?.id ?? null;
            setTargetEventId(evId);
            setIncludePoster(src.include_poster);
            setIncludeButtons(src.include_register_buttons);
            setMessageTemplate(src.message_template);
            setUseCustomSms(Boolean(src.sms_template));
            setSmsTemplate(
              src.sms_template
                ?? (src.kind === "general"
                  ? (def.templates.general_sms ?? "سلام {نام}\n")
                  : def.templates.event_invite_sms),
            );
            setSourceCampaignId(src.id);
            setFilters(defaultFilters(evId));

            if (fallbackFromId) {
              const failedRows = src.deliveries.items.filter((d) => d.status === "failed");
              const failedByGuest = new Map<number, Set<string>>();
              for (const row of failedRows) {
                if (!failedByGuest.has(row.guest_id)) failedByGuest.set(row.guest_id, new Set());
                failedByGuest.get(row.guest_id)!.add(row.channel);
              }
              const audience = await campaignsApi.audience(
                { ...defaultFilters(evId), exclude_registered: false },
                100,
                0,
              );
              if (!active) return;
              const nextMap: SelectionMap = {};
              for (const person of audience.items) {
                const failedChannels = failedByGuest.get(person.guest_id);
                if (!failedChannels) continue;
                const alt = CAMPAIGN_CHANNELS.find(
                  (ch) => !failedChannels.has(ch) && person.channels[ch],
                );
                if (alt) nextMap[person.guest_id] = [alt];
              }
              setSelections(nextMap);
              setInfoNotice(
                `مخاطبان ناموفق کمپین #${persianDigits(src.id)} با کانال جایگزین در دسترس پیش‌انتخاب شدند.`,
              );
            }
            return;
          } catch { /* fall back to fresh defaults */ }
        }
        const firstOpen = def.events.find((e) => e.id === initialEventParam)
          ?? def.events.find((e) => e.registration_status === "open")
          ?? def.events[0]
          ?? null;
        setKind("event_invite");
        setTargetEventId(firstOpen?.id ?? null);
        setIncludePoster(Boolean(firstOpen?.has_poster));
        setIncludeButtons(true);
        setMessageTemplate(def.templates.event_invite);
        setSmsTemplate(def.templates.event_invite_sms);
        setFilters(defaultFilters(firstOpen?.id ?? null));
      })
      .catch((caught) => { if (active) setError(errorMessage(caught)); });
    return () => { active = false; };
  }, [copyId, fallbackFromId, initialEventParam]);

  function handleKindChange(nextKind: CampaignKind) {
    setKind(nextKind);
    setPreview(null);
    const generalSms = defaults?.templates.general_sms ?? "سلام {نام}\n";
    if (nextKind === "general") {
      setTargetEventId(null);
      setIncludePoster(false);
      setFilters((prev) => ({ ...prev, target_event_id: null }));
      if (defaults && messageTemplate === defaults.templates.event_invite) {
        setMessageTemplate(defaults.templates.general);
      }
      if (defaults && (smsTemplate === defaults.templates.event_invite_sms || !smsTemplate.trim())) {
        setSmsTemplate(generalSms);
      }
    } else if (defaults) {
      const first = defaults.events.find((e) => e.registration_status === "open") ?? defaults.events[0] ?? null;
      setTargetEventId(first?.id ?? null);
      setIncludePoster(Boolean(first?.has_poster));
      setFilters((prev) => ({ ...prev, target_event_id: first?.id ?? null }));
      if (messageTemplate === defaults.templates.general || !messageTemplate.trim()) {
        setMessageTemplate(defaults.templates.event_invite);
      }
      if (smsTemplate === generalSms || !smsTemplate.trim()) {
        setSmsTemplate(defaults.templates.event_invite_sms);
      }
    }
  }

  function handleEventChange(nextEventId: number | null) {
    setTargetEventId(nextEventId);
    setPreview(null);
    setFilters((prev) => ({ ...prev, target_event_id: nextEventId }));
    const ev = defaults?.events.find((item) => item.id === nextEventId) ?? null;
    setIncludePoster(Boolean(ev?.has_poster));
  }

  const summary = selectionSummary(selections);
  const step1Done = Boolean(
    title.trim() && messageTemplate.trim() && (kind === "general" || targetEventId !== null),
  );
  const step2Done = summary.deliveries > 0;

  function scrollToSection(id: string) {
    document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  async function buildPreview() {
    if (!title.trim()) {
      setError("عنوان داخلی کمپین را وارد کنید.");
      return;
    }
    if (kind === "event_invite" && !targetEventId) {
      setError("برای کمپین دعوت به هشتی، ابتدا هشتی هدف را انتخاب کنید.");
      return;
    }
    if (summary.deliveries === 0) {
      setError("دست‌کم یک مخاطب و یک بستر ارسال انتخاب کنید.");
      return;
    }
    setBusy(true);
    setError("");
    setPreviewError("");
    try {
      const result = await campaignsApi.preview({
        title: title.trim(),
        kind,
        target_event_id: kind === "event_invite" ? targetEventId : null,
        include_poster: kind === "event_invite" ? includePoster : false,
        include_register_buttons: kind === "event_invite" ? includeButtons : false,
        message_template: messageTemplate,
        sms_template: useCustomSms && smsTemplate.trim() ? smsTemplate : null,
        audience_filter: filters as unknown as Record<string, unknown>,
        selections: selectionMapToList(selections),
        source_campaign_id: sourceCampaignId,
      });
      setPreview(result);
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  async function confirmSend() {
    if (!preview) return;
    setBusy(true);
    setPreviewError("");
    try {
      const confirmed = await campaignsApi.confirm(preview.campaign_id);
      router.push(`/panel/campaigns/${confirmed.id}`);
    } catch (caught) {
      setPreviewError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className={styles.pageStack}>
      <section className={styles.introBanner}>
        <div>
          <span className={styles.kicker}>کمپین و اطلاع‌رسانی</span>
          <h2>ساخت کمپین جدید</h2>
          <p>متن پیام را آماده کنید، مخاطبان و بستر ارسال هر فرد را انتخاب کنید و پس از پیش‌نمایش، ارسال را تأیید کنید.</p>
        </div>
        <div className={styles.introActions}>
          <Link href="/panel/campaigns" className="button secondary">
            بازگشت به کمپین‌ها
          </Link>
        </div>
      </section>

      {infoNotice && <p className="alert success" role="status">{infoNotice}</p>}
      {error && <p className="alert error" role="alert">{error}</p>}

      {!defaults ? (
        <p role="status">در حال بارگذاری تنظیمات کمپین…</p>
      ) : (
        <>
          <nav className={styles.stepper} aria-label="مراحل ساخت کمپین">
            <button
              type="button"
              className={`${styles.stepBtn} ${step1Done ? styles.stepBtnDone : styles.stepBtnActive}`}
              onClick={() => scrollToSection("campaign-step-1")}
            >
              <span className={styles.stepCircle}>{step1Done ? "✓" : "۱"}</span>
              <span className={styles.stepInfo}>
                <span className={styles.stepTitle}>متن و تنظیمات پیام</span>
                <span className={styles.stepSub}>
                  {title.trim() ? title.trim() : "عنوان و متن پیام را بنویسید"}
                </span>
              </span>
            </button>

            <button
              type="button"
              className={`${styles.stepBtn} ${
                step2Done ? styles.stepBtnDone : step1Done ? styles.stepBtnActive : ""
              }`}
              onClick={() => scrollToSection("campaign-step-2")}
            >
              <span className={styles.stepCircle}>{step2Done ? "✓" : "۲"}</span>
              <span className={styles.stepInfo}>
                <span className={styles.stepTitle}>مخاطبان و بستر ارسال</span>
                <span className={styles.stepSub}>
                  {step2Done
                    ? `${persianDigits(summary.recipients)} مخاطب · ${persianDigits(summary.deliveries)} ارسال`
                    : "انتخاب هشتی‌نشین‌ها و کانال‌ها"}
                </span>
              </span>
            </button>

            <button
              type="button"
              className={`${styles.stepBtn} ${step1Done && step2Done ? styles.stepBtnActive : ""}`}
              disabled={busy || !step2Done}
              onClick={buildPreview}
            >
              <span className={styles.stepCircle}>۳</span>
              <span className={styles.stepInfo}>
                <span className={styles.stepTitle}>پیش‌نمایش و تأیید نهایی</span>
                <span className={styles.stepSub}>
                  {step1Done && step2Done
                    ? "آماده برای پیش‌نمایش و ثبت در صف"
                    : "پس از تکمیل گام ۱ و ۲ فعال می‌شود"}
                </span>
              </span>
            </button>
          </nav>

          <CampaignContentForm
            defaults={defaults}
            title={title}
            onTitleChange={(v) => { setTitle(v); setPreview(null); }}
            kind={kind}
            onKindChange={handleKindChange}
            targetEventId={targetEventId}
            onTargetEventChange={handleEventChange}
            includePoster={includePoster}
            onIncludePosterChange={(v) => { setIncludePoster(v); setPreview(null); }}
            includeButtons={includeButtons}
            onIncludeButtonsChange={(v) => { setIncludeButtons(v); setPreview(null); }}
            messageTemplate={messageTemplate}
            onMessageTemplateChange={(v) => { setMessageTemplate(v); setPreview(null); }}
            useCustomSms={useCustomSms}
            onUseCustomSmsChange={(v) => { setUseCustomSms(v); setPreview(null); }}
            smsTemplate={smsTemplate}
            onSmsTemplateChange={(v) => { setSmsTemplate(v); setPreview(null); }}
          />

          <CampaignAudienceTable
            events={defaults.events}
            filters={filters}
            onFiltersChange={setFilters}
            selections={selections}
            onSelectionsChange={(next) => { setSelections(next); setPreview(null); }}
          />

          <div className={styles.stickyFooter}>
            <div className={styles.summaryChips}>
              <strong>
                {summary.deliveries > 0
                  ? `${persianDigits(summary.recipients)} مخاطب (${persianDigits(summary.deliveries)} ارسال)`
                  : "هنوز مخاطبی انتخاب نشده"}
              </strong>
              {CAMPAIGN_CHANNELS.map((ch) => (
                <span key={ch} className={styles.pill}>
                  <span className={`${styles.dot} ${CHANNEL_DOT[ch]}`} aria-hidden="true" />
                  {campaignChannelLabel[ch]}: {persianDigits(summary.counts[ch])}
                </span>
              ))}
              {summary.deliveries > 0 && !title.trim() && (
                <span className={`${styles.pill} ${styles.pillWarn}`}>
                  عنوان داخلی کمپین در گام ۱ خالی است
                </span>
              )}
            </div>
            <Button
              type="button"
              className="primary"
              disabled={busy || summary.deliveries === 0}
              onClick={buildPreview}
            >
              {busy
                ? "در حال ساخت پیش‌نمایش…"
                : "مشاهدهٔ پیش‌نمایش و تأیید ارسال"}
            </Button>
          </div>
        </>
      )}

      {preview && (
        <CampaignPreviewDialog
          preview={preview}
          busy={busy}
          error={previewError}
          onConfirm={confirmSend}
          onClose={() => setPreview(null)}
        />
      )}
    </div>
  );
}

export default function NewCampaignPage() {
  return (
    <AppShell kind="user">
      <Suspense fallback={<p role="status">در حال بارگذاری…</p>}>
        <NewCampaignInner />
      </Suspense>
    </AppShell>
  );
}
