"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { AppShell } from "@/components/app-shell";
import { Button } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import {
  campaignKindLabel,
  campaignsApi,
  campaignStatusLabel,
  type CampaignListItem,
} from "@/lib/campaigns";
import { persianDigits } from "@/lib/format";
import styles from "@/components/campaigns/campaigns.module.css";

const PAGE_SIZE = 30;

function statusPillClass(status: string) {
  if (status === "completed") return `${styles.pill} ${styles.pillOk}`;
  if (status === "sending") return `${styles.pill} ${styles.pillWarn}`;
  if (status === "cancelled") return `${styles.pill} ${styles.pillMuted}`;
  return styles.pill;
}

export default function CampaignsListPage() {
  const [items, setItems] = useState<CampaignListItem[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");
    campaignsApi.list(PAGE_SIZE, offset)
      .then((res) => {
        if (!active) return;
        setItems(res.items);
        setTotal(res.total);
      })
      .catch((caught) => { if (active) setError(errorMessage(caught)); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [offset]);

  return (
    <AppShell kind="user">
      <div className={styles.pageStack}>
        <section className={styles.introBanner}>
          <div>
            <span className={styles.kicker}>ارتباط هدفمند با هشتی‌نشین‌ها</span>
            <h2>کمپین‌ها و دعوت به هشتی</h2>
            <p>ارسال پیام گروهی در تلگرام، بله و پیامک برای مخاطبان منتخب و ردیابی ثبت‌نام‌های پس از دعوت.</p>
          </div>
          <div className={styles.introActions}>
            <Link href="/panel/campaigns/new" className="button primary">
              + کمپین جدید
            </Link>
          </div>
        </section>

        {error && <p className="alert error" role="alert">{error}</p>}

        <section className={styles.sectionCard}>
          <div className={styles.tableWrap}>
            <table className={styles.matrixTable}>
              <thead>
                <tr>
                  <th>عنوان و نوع</th>
                  <th>وضعیت</th>
                  <th>تحویل</th>
                  <th>ثبت‌نام پس از دعوت</th>
                  <th>اقدام</th>
                </tr>
              </thead>
              <tbody>
                {loading ? (
                  <tr>
                    <td colSpan={5} style={{ textAlign: "center", padding: "1.5rem" }}>
                      در حال دریافت کمپین‌ها…
                    </td>
                  </tr>
                ) : items.length === 0 ? (
                  <tr>
                    <td colSpan={5} style={{ textAlign: "center", padding: "1.5rem", color: "#587184" }}>
                      هنوز کمپینی ثبت نشده است. با دکمهٔ «کمپین جدید» اولین کمپین را بسازید.
                    </td>
                  </tr>
                ) : (
                  items.map((item) => {
                    const deliveredOk = item.stats.sent + item.stats.delivered;
                    return (
                      <tr key={item.id}>
                        <td>
                          <strong>{item.title}</strong>
                          <div className={styles.guestMeta}>
                            <span className={styles.pill}>{campaignKindLabel[item.kind]}</span>
                            {item.target_event && (
                              <span>
                                هشتی {persianDigits(item.target_event.event_number)} —{" "}
                                {item.target_event.title}
                              </span>
                            )}
                            <span>·</span>
                            <span>{item.created_by_name}</span>
                            <span>·</span>
                            <span>{new Date(item.created_at).toLocaleString("fa-IR")}</span>
                          </div>
                        </td>
                        <td>
                          <span className={statusPillClass(item.status)}>
                            {campaignStatusLabel[item.status] ?? item.status}
                          </span>
                        </td>
                        <td>
                          <strong>
                            {persianDigits(deliveredOk)} / {persianDigits(item.stats.total)}
                          </strong>
                          <div className={styles.guestMeta}>
                            <span>{persianDigits(item.recipient_count)} مخاطب</span>
                            {item.stats.failed > 0 && (
                              <span className={`${styles.pill} ${styles.pillDanger}`}>
                                {persianDigits(item.stats.failed)} ناموفق
                              </span>
                            )}
                            {item.stats.queued > 0 && (
                              <span className={`${styles.pill} ${styles.pillWarn}`}>
                                {persianDigits(item.stats.queued)} در صف
                              </span>
                            )}
                          </div>
                        </td>
                        <td>
                          {item.conversion ? (
                            <div>
                              <strong>
                                {persianDigits(item.conversion.total_invited_registered)} نفر
                              </strong>
                              <div className={styles.guestMeta}>
                                <span>
                                  مستقیم: {persianDigits(item.conversion.direct_registrations.total)}
                                </span>
                                {item.conversion.indirect_registrations > 0 && (
                                  <span>
                                    · غیرمستقیم: {persianDigits(item.conversion.indirect_registrations)}
                                  </span>
                                )}
                                {item.conversion.companion_registrations > 0 && (
                                  <span>
                                    · +{persianDigits(item.conversion.companion_registrations)} همراه
                                  </span>
                                )}
                              </div>
                            </div>
                          ) : (
                            <span style={{ color: "#607789" }}>—</span>
                          )}
                        </td>
                        <td>
                          <div className={styles.actionsRow} style={{ justifyContent: "flex-start" }}>
                            <Link href={`/panel/campaigns/${item.id}`} className="button secondary">
                              گزارش
                            </Link>
                            <Link href={`/panel/campaigns/new?copy=${item.id}`} className="button secondary">
                              کپی
                            </Link>
                          </div>
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>

          {total > PAGE_SIZE && (
            <div className={styles.pager}>
              <span>
                {persianDigits(offset + 1)} تا {persianDigits(Math.min(offset + PAGE_SIZE, total))} از{" "}
                {persianDigits(total)} کمپین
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
                  disabled={offset + PAGE_SIZE >= total}
                  onClick={() => setOffset(offset + PAGE_SIZE)}
                >
                  بعدی
                </Button>
              </div>
            </div>
          )}
        </section>
      </div>
    </AppShell>
  );
}
