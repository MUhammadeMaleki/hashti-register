"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/app-shell";
import { CampaignRetryDialog } from "@/components/campaigns/campaign-retry-dialog";
import { Button } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import {
  campaignChannelLabel,
  campaignKindLabel,
  campaignsApi,
  campaignStatusLabel,
  type CampaignDetail,
} from "@/lib/campaigns";
import { persianDigits } from "@/lib/format";
import styles from "@/components/campaigns/campaigns.module.css";

const PAGE_SIZE = 50;

function deliveryPill(status: string) {
  if (status === "delivered" || status === "sent") return `${styles.pill} ${styles.pillOk}`;
  if (status === "failed") return `${styles.pill} ${styles.pillDanger}`;
  if (status === "queued" || status === "processing" || status === "unknown") {
    return `${styles.pill} ${styles.pillWarn}`;
  }
  return `${styles.pill} ${styles.pillMuted}`;
}

export default function CampaignDetailPage() {
  const params = useParams<{ id: string }>();
  const campaignId = Number(params.id);

  const [detail, setDetail] = useState<CampaignDetail | null>(null);
  const [statusFilter, setStatusFilter] = useState("");
  const [channelFilter, setChannelFilter] = useState("");
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [retryOpen, setRetryOpen] = useState(false);
  const [retryError, setRetryError] = useState("");

  const load = useCallback(async (silent = false) => {
    if (!Number.isSafeInteger(campaignId) || campaignId < 1) return;
    if (!silent) setLoading(true);
    try {
      const data = await campaignsApi.get(campaignId, {
        status: statusFilter || undefined,
        channel: channelFilter || undefined,
        limit: PAGE_SIZE,
        offset,
      });
      setDetail(data);
      setError("");
    } catch (caught) {
      if (!silent) setError(errorMessage(caught));
    } finally {
      if (!silent) setLoading(false);
    }
  }, [campaignId, statusFilter, channelFilter, offset]);

  useEffect(() => { load(false); }, [load]);

  useEffect(() => {
    if (!detail || detail.status !== "sending") return;
    const timer = window.setInterval(() => { load(true); }, 5000);
    return () => window.clearInterval(timer);
  }, [detail?.status, load]);

  async function stopQueue() {
    if (!detail) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const updated = await campaignsApi.cancel(detail.id);
      setDetail(updated);
      setNotice("ردیف‌های در صف متوقف شدند. پیام‌های ارسال‌شده تغییری نکردند.");
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  async function handleRetry(deliveryIds: number[], acknowledgeUnknown: boolean) {
    if (!detail) return;
    setBusy(true);
    setRetryError("");
    try {
      const updated = await campaignsApi.retry(detail.id, deliveryIds, acknowledgeUnknown);
      setDetail(updated);
      setRetryOpen(false);
      setNotice(`${persianDigits(updated.retried_count ?? deliveryIds.length)} ردیف دوباره وارد صف ارسال شدند.`);
    } catch (caught) {
      setRetryError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <AppShell kind="user">
      <div className={styles.pageStack}>
        <section className={styles.introBanner}>
          <div>
            <span className={styles.kicker}>
              {detail
                ? `کمپین #${persianDigits(detail.id)} · ${campaignStatusLabel[detail.status] ?? detail.status}`
                : "گزارش کمپین"}
            </span>
            <h2>{detail ? detail.title : "گزارش کمپین"}</h2>
            {detail && (
              <p>
                {campaignKindLabel[detail.kind]}
                {detail.target_event
                  ? ` · هشتی ${persianDigits(detail.target_event.event_number)} (${detail.target_event.title})`
                  : ""}
                {" · "}سازنده: {detail.created_by_name}
              </p>
            )}
          </div>
          <div className={styles.introActions}>
            <Button type="button" className="secondary" disabled={loading} onClick={() => load(false)}>
              تازه‌سازی
            </Button>
            {detail && detail.stats.queued > 0 && (
              <Button type="button" className="secondary" disabled={busy} onClick={stopQueue}>
                توقف صف ({persianDigits(detail.stats.queued)})
              </Button>
            )}
            {detail && (detail.stats.failed > 0 || detail.stats.unknown > 0) && (
              <Button type="button" className="primary" onClick={() => { setRetryError(""); setRetryOpen(true); }}>
                ارسال مجدد ناموفق‌ها ({persianDigits(detail.stats.failed + detail.stats.unknown)})
              </Button>
            )}
            {detail && detail.stats.failed > 0 && (
              <Link href={`/panel/campaigns/new?fallback_from=${detail.id}`} className="button secondary">
                پیگیری از کانال جایگزین
              </Link>
            )}
            <Link href="/panel/campaigns" className="button secondary">
              فهرست کمپین‌ها
            </Link>
          </div>
        </section>

        {error && <p className="alert error" role="alert">{error}</p>}
        {notice && <p className="alert success" role="status">{notice}</p>}

        {loading && !detail ? (
          <p role="status">در حال دریافت گزارش کمپین…</p>
        ) : detail && (
          <>
            <section className={styles.sectionCard}>
              <div className={styles.sectionHead}>
                <div>
                  <h3>وضعیت تحویل ارسال‌ها</h3>
                  <p>
                    وضعیت کلی: <strong>{campaignStatusLabel[detail.status] ?? detail.status}</strong> ·{" "}
                    {persianDigits(detail.recipient_count)} مخاطب یکتا ·{" "}
                    تلگرام: {persianDigits(detail.stats.by_channel.telegram)} ·{" "}
                    بله: {persianDigits(detail.stats.by_channel.bale)} ·{" "}
                    پیامک: {persianDigits(detail.stats.by_channel.sms)}
                  </p>
                </div>
              </div>
              <div className={styles.statGrid}>
                <div className={styles.statBox}>
                  <span>کل ارسال‌ها</span>
                  <strong>{persianDigits(detail.stats.total)}</strong>
                </div>
                <div className={styles.statBox}>
                  <span>در صف / در حال ارسال</span>
                  <strong>{persianDigits(detail.stats.queued + detail.stats.processing)}</strong>
                </div>
                <div className={styles.statBox}>
                  <span>ارسال / تحویل‌شده</span>
                  <strong>{persianDigits(detail.stats.sent + detail.stats.delivered)}</strong>
                  {detail.stats.delivered > 0 && (
                    <small>تحویل نهایی پیامک: {persianDigits(detail.stats.delivered)}</small>
                  )}
                </div>
                <div className={styles.statBox}>
                  <span>ناموفق</span>
                  <strong>{persianDigits(detail.stats.failed)}</strong>
                  {detail.stats.failed > 0 && (
                    <small>
                      قابل تلاش مجدد: {persianDigits(detail.stats.failed_retryable)} · دائمی:{" "}
                      {persianDigits(detail.stats.failed_permanent)}
                    </small>
                  )}
                </div>
                <div className={styles.statBox}>
                  <span>نامشخص / منقضی / لغو</span>
                  <strong>
                    {persianDigits(detail.stats.unknown + detail.stats.stale + detail.stats.cancelled)}
                  </strong>
                </div>
              </div>
            </section>

            {detail.conversion && (
              <section className={styles.sectionCard}>
                <div className={styles.sectionHead}>
                  <div>
                    <h3>اثربخشی و ثبت‌نام‌های پس از دعوت</h3>
                    <p>
                      تفکیک ثبت‌نام‌های مستقیم (دکمهٔ ربات و لینک `?c={persianDigits(detail.id)}` پیامک) از ثبت‌نام‌های غیرمستقیم پس از ارسال کمپین.
                    </p>
                  </div>
                </div>
                <div className={styles.statGrid}>
                  <div className={`${styles.statBox} ${styles.statBoxHighlight}`}>
                    <span>کل دعوت‌شده‌های ثبت‌نام‌شده</span>
                    <strong>{persianDigits(detail.conversion.total_invited_registered)} نفر</strong>
                    <small>
                      از {persianDigits(detail.conversion.invited_guests)} مخاطب ارسال‌شده
                      {detail.conversion.invited_guests > 0
                        ? ` (${persianDigits(Math.round((detail.conversion.total_invited_registered / detail.conversion.invited_guests) * 100))}٪)`
                        : ""}
                    </small>
                  </div>
                  <div className={styles.statBox}>
                    <span>مستقیم از دکمهٔ ربات</span>
                    <strong>
                      {persianDigits(
                        detail.conversion.direct_registrations.telegram +
                        detail.conversion.direct_registrations.bale,
                      )}
                    </strong>
                    <small>
                      کلیک دکمه: {persianDigits(detail.conversion.bot_clicks.total)} (تلگرام{" "}
                      {persianDigits(detail.conversion.bot_clicks.telegram)} · بله{" "}
                      {persianDigits(detail.conversion.bot_clicks.bale)})
                    </small>
                  </div>
                  <div className={styles.statBox}>
                    <span>مستقیم از لینک پیامک</span>
                    <strong>{persianDigits(detail.conversion.direct_registrations.sms)}</strong>
                  </div>
                  <div className={styles.statBox}>
                    <span>غیرمستقیم پس از ارسال</span>
                    <strong>{persianDigits(detail.conversion.indirect_registrations)}</strong>
                    <small>ورود مستقل به سایت یا ربات</small>
                  </div>
                  <div className={styles.statBox}>
                    <span>کل صندلی جذب‌شده</span>
                    <strong>{persianDigits(detail.conversion.total_seats)}</strong>
                    <small>شامل {persianDigits(detail.conversion.companion_registrations)} همراه</small>
                  </div>
                </div>
              </section>
            )}

            <section className={styles.sectionCard}>
              <div className={styles.sectionHead}>
                <div>
                  <span className={styles.kicker}>گزارش ردیف‌به‌ردیف</span>
                  <h3>جزئیات ردیف‌های ارسال</h3>
                </div>
                <span className={styles.countBadge}>
                  {persianDigits(detail.deliveries.total)} ردیف
                </span>
              </div>

              <div className={styles.reportFilterBar}>
                <div className={styles.segmented} role="tablist" aria-label="فیلتر بستر ارسال">
                  {[
                    { value: "", label: "همهٔ بسترها" },
                    { value: "telegram", label: "تلگرام" },
                    { value: "bale", label: "بله" },
                    { value: "sms", label: "پیامک" },
                  ].map((opt) => (
                    <button
                      key={opt.value || "all"}
                      type="button"
                      role="tab"
                      aria-selected={channelFilter === opt.value}
                      className={`${styles.segBtn} ${channelFilter === opt.value ? styles.segBtnActive : ""}`}
                      onClick={() => { setChannelFilter(opt.value); setOffset(0); }}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>

                <div className={styles.reportStatusWrap}>
                  <label htmlFor="report-status-filter" className={styles.fieldLabel}>
                    وضعیت:
                  </label>
                  <select
                    id="report-status-filter"
                    aria-label="فیلتر وضعیت"
                    className={styles.reportStatusSelect}
                    value={statusFilter}
                    onChange={(e) => { setStatusFilter(e.target.value); setOffset(0); }}
                  >
                    <option value="">همهٔ وضعیت‌ها</option>
                    <option value="queued">در صف</option>
                    <option value="sent">ارسال‌شده</option>
                    <option value="delivered">تحویل‌شده</option>
                    <option value="failed">ناموفق</option>
                    <option value="unknown">نامشخص</option>
                    <option value="stale">منقضی</option>
                    <option value="cancelled">لغوشده</option>
                  </select>

                  {(channelFilter !== "" || statusFilter !== "") && (
                    <button
                      type="button"
                      className={styles.resetFilterBtn}
                      onClick={() => {
                        setChannelFilter("");
                        setStatusFilter("");
                        setOffset(0);
                      }}
                    >
                      پاک‌کردن فیلترها
                    </button>
                  )}
                </div>
              </div>

              <div className={styles.tableWrap}>
                <table className={styles.matrixTable}>
                  <thead>
                    <tr>
                      <th>هشتی‌نشین</th>
                      <th>شماره تماس</th>
                      <th>بستر</th>
                      <th>وضعیت</th>
                      <th>تلاش / کلیک</th>
                      <th>زمان / خطا</th>
                    </tr>
                  </thead>
                  <tbody>
                    {detail.deliveries.items.length === 0 ? (
                      <tr>
                        <td colSpan={6} style={{ textAlign: "center", padding: "1.5rem", color: "#587185" }}>
                          ردیفی با این فیلتر پیدا نشد.
                        </td>
                      </tr>
                    ) : (
                      detail.deliveries.items.map((row) => (
                        <tr key={row.id}>
                          <td>
                            <Link href={`/panel/guests/${row.guest_id}`} className={styles.guestLink}>
                              {row.guest_name}
                            </Link>
                          </td>
                          <td className={styles.phoneCell}>
                            <span dir="ltr">{persianDigits(row.phone)}</span>
                          </td>
                          <td>{campaignChannelLabel[row.channel]}</td>
                          <td>
                            <span className={deliveryPill(row.status)}>
                              {campaignStatusLabel[row.status] ?? row.status}
                              {row.failure_kind === "permanent" ? " (دائمی)" : ""}
                            </span>
                          </td>
                          <td>
                            <span>{persianDigits(row.attempt_count)} تلاش</span>
                            {row.clicked_at && (
                              <div className={styles.guestMeta}>
                                <span className={`${styles.pill} ${styles.pillOk}`}>کلیک روی دکمه</span>
                              </div>
                            )}
                          </td>
                          <td>
                            <div>
                              {row.delivered_at
                                ? new Date(row.delivered_at).toLocaleString("fa-IR")
                                : row.sent_at
                                  ? new Date(row.sent_at).toLocaleString("fa-IR")
                                  : new Date(row.updated_at).toLocaleString("fa-IR")}
                            </div>
                            {row.last_error && (
                              <div className={styles.guestMeta}>
                                <span dir="ltr">{row.last_error}</span>
                              </div>
                            )}
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>

              {detail.deliveries.total > PAGE_SIZE && (
                <div className={styles.pager}>
                  <span>
                    {persianDigits(offset + 1)} تا{" "}
                    {persianDigits(Math.min(offset + PAGE_SIZE, detail.deliveries.total))} از{" "}
                    {persianDigits(detail.deliveries.total)}
                  </span>
                  <div className={styles.actionsRow}>
                    <Button
                      type="button"
                      className="secondary"
                      disabled={offset === 0}
                      onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
                    >
                      قبلی
                    </Button>
                    <Button
                      type="button"
                      className="secondary"
                      disabled={offset + PAGE_SIZE >= detail.deliveries.total}
                      onClick={() => setOffset(offset + PAGE_SIZE)}
                    >
                      بعدی
                    </Button>
                  </div>
                </div>
              )}
            </section>
          </>
        )}

        {retryOpen && detail && (
          <CampaignRetryDialog
            deliveries={detail.deliveries.items}
            busy={busy}
            error={retryError}
            onSubmit={handleRetry}
            onClose={() => setRetryOpen(false)}
          />
        )}
      </div>
    </AppShell>
  );
}
