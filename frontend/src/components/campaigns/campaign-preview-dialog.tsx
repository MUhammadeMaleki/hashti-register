"use client";

import { useEffect, useRef } from "react";
import {
  campaignChannelLabel,
  type CampaignPreviewResponse,
} from "@/lib/campaigns";
import { persianDigits } from "@/lib/format";
import { Button } from "@/components/ui";
import styles from "./campaigns.module.css";

export function CampaignPreviewDialog({
  preview,
  busy,
  error,
  onConfirm,
  onClose,
}: {
  preview: CampaignPreviewResponse;
  busy: boolean;
  error: string;
  onConfirm: () => void;
  onClose: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    if (dialog && !dialog.open) dialog.showModal();
  }, []);

  const hasWarnings =
    preview.warnings.already_registered_count > 0 ||
    preview.warnings.recent_same_event_count > 0 ||
    preview.warnings.multi_channel_guest_count > 0;

  return (
    <dialog ref={ref} className={styles.dialog} onCancel={(e) => { e.preventDefault(); onClose(); }}>
      <div className={styles.sectionHead}>
        <div>
          <span className={styles.kicker}>گام ۳ از ۳ — پیش‌نمایش نهایی</span>
          <h3>بررسی پیش از قرار دادن در صف ارسال</h3>
          <p>
            مخاطبان یکتا: {persianDigits(preview.recipient_count)} نفر · کل ارسال‌ها:{" "}
            {persianDigits(preview.delivery_count)}
          </p>
        </div>
        <Button type="button" className="secondary" disabled={busy} onClick={onClose}>
          بستن
        </Button>
      </div>

      <div className={styles.statGrid} style={{ marginTop: ".85rem" }}>
        <div className={styles.statBox}>
          <span>تلگرام</span>
          <strong>{persianDigits(preview.channel_counts.telegram)}</strong>
        </div>
        <div className={styles.statBox}>
          <span>بله</span>
          <strong>{persianDigits(preview.channel_counts.bale)}</strong>
        </div>
        <div className={styles.statBox}>
          <span>پیامک</span>
          <strong>{persianDigits(preview.channel_counts.sms)}</strong>
          {preview.channel_counts.sms > 0 && (
            <small>مجموع ~{persianDigits(preview.sms_parts_total)} پارت فارسی</small>
          )}
        </div>
      </div>

      {hasWarnings && (
        <div className="alert error" role="status" style={{ marginTop: ".85rem" }}>
          <strong>هشدارهای پیش از ارسال:</strong>
          <ul style={{ margin: ".35rem 0 0", paddingInlineStart: "1.2rem" }}>
            {preview.warnings.already_registered_count > 0 && (
              <li>
                {persianDigits(preview.warnings.already_registered_count)} نفر از انتخاب‌شده‌ها هم‌اکنون در این هشتی ثبت‌نام کرده‌اند.
              </li>
            )}
            {preview.warnings.recent_same_event_count > 0 && (
              <li>
                برای {persianDigits(preview.warnings.recent_same_event_count)} نفر در ۲۴ ساعت گذشته کمپین دعوت همین هشتی ارسال شده است.
              </li>
            )}
            {preview.warnings.multi_channel_guest_count > 0 && (
              <li>
                برای {persianDigits(preview.warnings.multi_channel_guest_count)} نفر بیش از یک بستر ارسال انتخاب شده است.
              </li>
            )}
          </ul>
        </div>
      )}

      <div className={styles.previewGrid}>
        {preview.sample_bot && (
          <div className={styles.previewCard}>
            <strong>
              نمونهٔ پیام ربات ({campaignChannelLabel[preview.sample_bot.channel]} — برای{" "}
              {preview.sample_bot.guest_name})
            </strong>
            {preview.include_poster && preview.poster_url && (
              <img src={preview.poster_url} alt="پوستر هشتی" className={styles.previewPoster} />
            )}
            <pre className={styles.previewText}>{preview.sample_bot.body_text}</pre>
            {preview.include_register_buttons && (
              <div className={styles.botBtnRow}>
                <span className={styles.botBtnMock}>👤 ثبت‌نام خودم</span>
                <span className={styles.botBtnMock}>👥 خودم و همراهانم</span>
              </div>
            )}
          </div>
        )}

        {preview.sample_sms && (
          <div className={styles.previewCard}>
            <strong>
              نمونهٔ پیامک (برای {preview.sample_sms.guest_name} — ~
              {persianDigits(preview.sample_sms.parts)} پارت)
            </strong>
            <pre className={styles.previewText}>{preview.sample_sms.body_text}</pre>
          </div>
        )}
      </div>

      {error && <p className="alert error" role="alert" style={{ marginTop: ".8rem" }}>{error}</p>}

      <div className={styles.actionsRow} style={{ marginTop: "1rem" }}>
        <Button type="button" className="secondary" disabled={busy} onClick={onClose}>
          بازگشت و ویرایش
        </Button>
        <Button type="button" className="primary" disabled={busy} onClick={onConfirm}>
          {busy ? "در حال ثبت در صف…" : "تأیید و قرار دادن در صف ارسال"}
        </Button>
      </div>
    </dialog>
  );
}
