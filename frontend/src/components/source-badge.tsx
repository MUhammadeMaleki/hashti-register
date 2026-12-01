import { paymentSourceLabel, registrationSourceLabel } from "@/lib/bot-links";
import styles from "./source-badge.module.css";

export function SourceBadge({
  kind,
  source,
}: {
  kind: "registration" | "payment";
  source?: string | null;
}) {
  if (!source) return null;
  const label =
    kind === "registration" ? registrationSourceLabel(source) : paymentSourceLabel(source);
  const variant =
    source === "telegram"
      ? styles.telegram
      : source === "bale"
        ? styles.bale
        : source === "admin"
          ? styles.admin
          : "";
  return <span className={`${styles.badge} ${variant}`}>{label}</span>;
}
