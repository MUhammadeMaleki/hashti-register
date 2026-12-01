"use client";

import { useCallback, useEffect, useState } from "react";
import { Button } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import {
  botLinksApi,
  linkedViaLabel,
  platformLabel,
  type BotLinkStatus,
  type BotPlatform,
  type IssuedBotToken,
} from "@/lib/bot-links";
import { formatJalali } from "@/lib/format";
import styles from "./bot-links-card.module.css";

type BotLinksCardProps =
  | { mode: "guest" | "staff"; guestId?: undefined }
  | { mode: "admin-guest"; guestId: number };

const copyText = async (value: string): Promise<boolean> => {
  if (typeof navigator !== "undefined" && navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(value);
      return true;
    } catch {
      return false;
    }
  }
  return false;
};

export function BotLinksCard(props: BotLinksCardProps) {
  const { mode } = props;
  const guestId = props.mode === "admin-guest" ? props.guestId : null;
  const [links, setLinks] = useState<BotLinkStatus[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyPlatform, setBusyPlatform] = useState<BotPlatform | null>(null);
  const [issued, setIssued] = useState<IssuedBotToken | null>(null);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const loadLinks = useCallback(async () => {
    const result =
      mode === "guest"
        ? await botLinksApi.myLinks()
        : mode === "staff"
          ? await botLinksApi.adminMyLinks()
          : await botLinksApi.guestLinks(guestId as number);
    setLinks(result.links);
  }, [mode, guestId]);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setIssued(null);
    setError("");
    loadLinks()
      .catch((caught) => {
        if (active) setError(errorMessage(caught));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [loadLinks]);

  async function issueToken(platform: BotPlatform) {
    if (busyPlatform !== null) return;
    setBusyPlatform(platform);
    setError("");
    setNotice("");
    setCopied(false);
    try {
      const token =
        mode === "guest"
          ? await botLinksApi.issueMyToken(platform)
          : mode === "staff"
            ? await botLinksApi.issueAdminMyToken(platform)
            : await botLinksApi.issueGuestToken(guestId as number, platform);
      setIssued(token);
      setNotice(
        token.is_short_code
          ? `کد اتصال یک‌بارمصرف ${platformLabel(platform)} صادر شد.`
          : `لینک اتصال یک‌بارمصرف ${platformLabel(platform)} صادر شد.`
      );
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusyPlatform(null);
    }
  }

  async function disconnect(platform: BotPlatform) {
    if (busyPlatform !== null) return;
    const label = platformLabel(platform);
    const confirmText =
      mode === "admin-guest"
        ? `اتصال ربات ${label} این هشتی‌نشین فوراً قطع شود؟`
        : `اتصال حساب شما به ربات ${label} قطع شود؟`;
    if (!window.confirm(confirmText)) return;
    setBusyPlatform(platform);
    setError("");
    setNotice("");
    try {
      if (mode === "guest") {
        await botLinksApi.unlinkMine(platform);
      } else if (mode === "staff") {
        await botLinksApi.unlinkAdminMine(platform);
      } else {
        await botLinksApi.revokeGuestLink(guestId as number, platform);
      }
      await loadLinks();
      if (issued?.platform === platform) setIssued(null);
      setNotice(`اتصال ربات ${label} با موفقیت قطع شد.`);
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusyPlatform(null);
    }
  }

  async function handleCopy(value: string) {
    const ok = await copyText(value);
    setCopied(ok);
    if (!ok) setError("کپی خودکار ممکن نشد؛ لطفاً مقدار را به‌صورت دستی انتخاب و کپی کنید.");
  }

  const heading =
    mode === "guest"
      ? {
          eyebrow: "اتصال پیام‌رسان‌ها",
          title: "اتصال به ربات بله و تلگرام",
          description:
            "برای ثبت رسید، مشاهدهٔ وضعیت مالی و تسویه از داخل پیام‌رسان، حساب خود را یک‌بار متصل کنید.",
          ttlLabel: "۱۰ دقیقه",
        }
      : mode === "staff"
        ? {
            eyebrow: "اعلان و بررسی رسید در ربات",
            title: "اتصال حساب دبیر/مدیر به ربات بله و تلگرام",
            description:
              "پس از اتصال، اعلان ثبت‌نام‌های جدید و رسیدهای رویدادها را دریافت و در ربات بررسی کنید.",
            ttlLabel: "۱۰ دقیقه",
          }
        : {
            eyebrow: "مدیریت اتصال ربات هشتی‌نشین",
            title: "اتصال بله و تلگرام مهمان",
            description:
              "صدور لینک یا کد یک‌بارمصرف ۲۴ ساعته برای مهمان (یا قطع فوری اتصال فعال در صورت نیاز).",
            ttlLabel: "۲۴ ساعت",
          };

  const copyTarget = issued
    ? issued.is_short_code
      ? issued.token
      : issued.deep_link || `/start ${issued.token}`
    : "";

  return (
    <div className={styles.card}>
      <div className={styles.header}>
        <div>
          <span className={styles.eyebrow}>{heading.eyebrow}</span>
          <h3 className={styles.title}>{heading.title}</h3>
          <p className={styles.description}>{heading.description}</p>
        </div>
      </div>

      {error && (
        <p className="alert error" role="alert">
          {error}
        </p>
      )}
      {notice && (
        <p className="alert success" role="status">
          {notice}
        </p>
      )}

      {loading ? (
        <p role="status" className="muted">
          در حال دریافت وضعیت اتصال ربات…
        </p>
      ) : (
        <div className={styles.grid}>
          {links.map((item) => {
            const label = platformLabel(item.platform);
            const isBusy = busyPlatform === item.platform;
            const actionLabel = item.linked
              ? mode === "admin-guest"
                ? `صدور لینک/کد جایگزین ${label}`
                : `جایگزینی اتصال ${label}`
              : mode === "admin-guest"
                ? `صدور لینک/کد اتصال ${label}`
                : `اتصال به ربات ${label}`;

            return (
              <div className={styles.platformCard} key={item.platform}>
                <div>
                  <div className={styles.platformHead}>
                    <span className={styles.platformName}>ربات {label}</span>
                    <span className={item.linked ? styles.statusLinked : styles.statusUnlinked}>
                      {item.linked ? "متصل" : "متصل نیست"}
                    </span>
                  </div>
                  <div className={styles.meta}>
                    {item.linked ? (
                      <>
                        <span>روش اتصال: {linkedViaLabel(item.linked_via)}</span>
                        {item.linked_at && <span>زمان اتصال: {formatJalali(item.linked_at)}</span>}
                      </>
                    ) : (
                      <span>
                        {item.platform === "bale"
                          ? "اتصال با کد یک‌بارمصرف ۸ کاراکتری در چت خصوصی ربات بله."
                          : "اتصال با لینک یک‌بارمصرف در چت خصوصی ربات تلگرام."}
                      </span>
                    )}
                    {item.bot_username && (
                      <span>
                        شناسهٔ ربات: <bdi dir="ltr">@{item.bot_username.replace(/^@/, "")}</bdi>
                      </span>
                    )}
                    {!item.bot_enabled && (
                      <small className="muted">
                        ربات {label} در تنظیمات فعلی سرور غیرفعال است (صدور کد/لینک همچنان ممکن است).
                      </small>
                    )}
                  </div>
                </div>
                <div className={styles.actions}>
                  <Button
                    type="button"
                    className={item.linked ? "secondary" : ""}
                    disabled={busyPlatform !== null}
                    onClick={() => issueToken(item.platform)}
                  >
                    {isBusy ? "در حال صدور…" : actionLabel}
                  </Button>
                  {item.linked && (
                    <Button
                      type="button"
                      className="danger-button"
                      disabled={busyPlatform !== null}
                      onClick={() => disconnect(item.platform)}
                    >
                      قطع اتصال ربات
                    </Button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {issued && (
        <div className={styles.issuedBox} role="status" aria-live="polite">
          <div className={styles.issuedHead}>
            <strong>
              {issued.is_short_code
                ? `کد اتصال یک‌بارمصرف ${platformLabel(issued.platform)}`
                : `لینک اتصال یک‌بارمصرف ${platformLabel(issued.platform)}`}
            </strong>
            <small>
              فقط همین یک‌بار نمایش داده می‌شود · اعتبار: {heading.ttlLabel} (تا{" "}
              {formatJalali(issued.expires_at)})
            </small>
          </div>

          {issued.is_short_code ? (
            <>
              <p className="muted">
                در چت خصوصی ربات بله گزینهٔ «اتصال حساب ← ورود کد اتصال یک‌بارمصرف» را انتخاب و این
                کد را وارد کنید:
              </p>
              <code className={styles.issuedCode} dir="ltr">
                {issued.token}
              </code>
            </>
          ) : issued.deep_link ? (
            <>
              <p className="muted">
                روی دکمهٔ زیر بزنید یا لینک را در چت خصوصی ربات {platformLabel(issued.platform)} باز
                کنید:
              </p>
              <code className={styles.issuedCode} dir="ltr">
                {issued.deep_link}
              </code>
            </>
          ) : (
            <>
              <p className="muted">
                نام کاربری ربات در سرور تنظیم نشده است؛ دستور زیر را در چت خصوصی ربات ارسال کنید:
              </p>
              <code className={styles.issuedCode} dir="ltr">
                /start {issued.token}
              </code>
            </>
          )}

          <div className={styles.issuedActions}>
            {!issued.is_short_code && issued.deep_link && (
              <a
                className={styles.openLink}
                href={issued.deep_link}
                target="_blank"
                rel="noopener noreferrer"
              >
                باز کردن در {platformLabel(issued.platform)} ←
              </a>
            )}
            <Button type="button" className="secondary" onClick={() => handleCopy(copyTarget)}>
              {copied ? "کپی شد ✓" : issued.is_short_code ? "کپی کد" : "کپی لینک"}
            </Button>
            <Button type="button" className="secondary" onClick={() => setIssued(null)}>
              پنهان کردن
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
