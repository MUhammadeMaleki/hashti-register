"use client";

import { useEffect, useRef, useState } from "react";
import {
  campaignChannelLabel,
  campaignStatusLabel,
  type CampaignDeliveryRow,
} from "@/lib/campaigns";
import { persianDigits } from "@/lib/format";
import { Button } from "@/components/ui";
import styles from "./campaigns.module.css";

export function CampaignRetryDialog({
  deliveries,
  busy,
  error,
  onSubmit,
  onClose,
}: {
  deliveries: CampaignDeliveryRow[];
  busy: boolean;
  error: string;
  onSubmit: (deliveryIds: number[], acknowledgeUnknown: boolean) => void;
  onClose: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const candidates = deliveries.filter((d) => d.status === "failed" || d.status === "unknown");
  const [selected, setSelected] = useState<number[]>(() =>
    candidates.filter((d) => d.status === "failed" && d.failure_kind !== "permanent").map((d) => d.id),
  );
  const [ackUnknown, setAckUnknown] = useState(false);

  useEffect(() => {
    const dialog = ref.current;
    if (dialog && !dialog.open) dialog.showModal();
  }, []);

  const hasSelectedUnknown = candidates.some(
    (d) => d.status === "unknown" && selected.includes(d.id),
  );

  function toggle(id: number, checked: boolean) {
    setSelected((prev) => (checked ? [...prev, id] : prev.filter((item) => item !== id)));
  }

  return (
    <dialog ref={ref} className={styles.dialog} onCancel={(e) => { e.preventDefault(); onClose(); }}>
      <div className={styles.sectionHead}>
        <div>
          <span className={styles.kicker}>ارسال مجدد کنترل‌شده</span>
          <h3>انتخاب ردیف‌های ناموفق برای ارسال دوباره</h3>
          <p>
            خطاهای موقت/سامانه به‌طور پیش‌فرض انتخاب شده‌اند؛ خطاهای دائمی (مثل مسدودکردن ربات) و وضعیت نامشخص به‌طور پیش‌فرض انتخاب نشده‌اند.
          </p>
        </div>
        <Button type="button" className="secondary" disabled={busy} onClick={onClose}>
          بستن
        </Button>
      </div>

      <div className={styles.tableWrap} style={{ marginTop: ".8rem" }}>
        <table className={styles.matrixTable}>
          <thead>
            <tr>
              <th style={{ width: "3rem", textAlign: "center" }}>انتخاب</th>
              <th>مخاطب</th>
              <th>بستر</th>
              <th>وضعیت / علت</th>
              <th>تلاش‌ها</th>
            </tr>
          </thead>
          <tbody>
            {candidates.map((row) => (
              <tr key={row.id}>
                <td style={{ textAlign: "center" }}>
                  <input
                    type="checkbox"
                    className={styles.rowCheck}
                    checked={selected.includes(row.id)}
                    onChange={(e) => toggle(row.id, e.target.checked)}
                  />
                </td>
                <td>
                  <strong>{row.guest_name}</strong>
                  <div className={styles.guestMeta}>
                    <span dir="ltr">{persianDigits(row.phone)}</span>
                  </div>
                </td>
                <td>{campaignChannelLabel[row.channel]}</td>
                <td>
                  <span
                    className={`${styles.pill} ${
                      row.status === "unknown" ? styles.pillWarn : styles.pillDanger
                    }`}
                  >
                    {campaignStatusLabel[row.status] ?? row.status}
                    {row.failure_kind === "permanent" ? " (دائمی)" : ""}
                    {row.failure_kind === "retryable" ? " (قابل تلاش مجدد)" : ""}
                  </span>
                  {row.last_error && (
                    <div className={styles.guestMeta} dir="ltr">{row.last_error}</div>
                  )}
                </td>
                <td>{persianDigits(row.attempt_count)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {hasSelectedUnknown && (
        <label className={styles.toggleCard} style={{ marginTop: ".8rem", color: "#9c4a00" }}>
          <input
            type="checkbox"
            checked={ackUnknown}
            onChange={(e) => setAckUnknown(e.target.checked)}
          />
          <span>
            آگاهم که ردیف‌های «نامشخص» ممکن است پیش‌تر به کاربر رسیده باشند و مسئولیت احتمال ارسال مجدد را می‌پذیرم.
          </span>
        </label>
      )}

      {error && <p className="alert error" role="alert" style={{ marginTop: ".75rem" }}>{error}</p>}

      <div className={styles.actionsRow} style={{ marginTop: "1rem" }}>
        <Button type="button" className="secondary" disabled={busy} onClick={onClose}>
          انصراف
        </Button>
        <Button
          type="button"
          className="primary"
          disabled={busy || selected.length === 0 || (hasSelectedUnknown && !ackUnknown)}
          onClick={() => onSubmit(selected, hasSelectedUnknown && ackUnknown)}
        >
          {busy
            ? "در حال بازگرداندن به صف…"
            : `ارسال مجدد (${persianDigits(selected.length)} ردیف)`}
        </Button>
      </div>
    </dialog>
  );
}
