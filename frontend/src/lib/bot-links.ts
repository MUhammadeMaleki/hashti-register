import { api } from "@/lib/api";

export type BotPlatform = "telegram" | "bale";

export type BotLinkStatus = {
  platform: BotPlatform;
  linked: boolean;
  bot_enabled: boolean;
  bot_username: string | null;
  linked_via: string | null;
  linked_at: string | null;
};

export type IssuedBotToken = {
  platform: BotPlatform;
  token: string;
  deep_link: string | null;
  is_short_code: boolean;
  expires_at: string;
};

export function platformLabel(platform: BotPlatform | string): string {
  if (platform === "telegram") return "تلگرام";
  if (platform === "bale") return "بله";
  return platform;
}

export function linkedViaLabel(via: string | null): string {
  if (via === "share_contact") return "ارسال شماره تماس";
  if (via === "web_token") return "لینک/کد وب";
  if (via === "admin_token") return "لینک/کد دبیر یا مدیر";
  return "متصل";
}

export function registrationSourceLabel(source?: string | null): string {
  if (source === "public") return "فرم وب";
  if (source === "admin") return "پنل مدیریت";
  if (source === "telegram") return "ربات تلگرام";
  if (source === "bale") return "ربات بله";
  return source || "نامشخص";
}

export function paymentSourceLabel(source?: string | null): string {
  if (source === "web") return "وب";
  if (source === "telegram") return "ربات تلگرام";
  if (source === "bale") return "ربات بله";
  return source || "نامشخص";
}

function tokenPayload(platform: BotPlatform): string {
  return JSON.stringify(
    platform === "bale" ? { platform: "bale", short_code: true } : { platform: "telegram" }
  );
}

export const botLinksApi = {
  myLinks: () => api<{ links: BotLinkStatus[] }>("/me/bot-links"),
  issueMyToken: (platform: BotPlatform) =>
    api<IssuedBotToken>("/me/bot-links/tokens", {
      method: "POST",
      body: tokenPayload(platform),
    }),
  unlinkMine: (platform: BotPlatform) =>
    api<void>(`/me/bot-links/${platform}`, { method: "DELETE" }),

  adminMyLinks: () => api<{ links: BotLinkStatus[] }>("/admin/me/bot-links"),
  issueAdminMyToken: (platform: BotPlatform) =>
    api<IssuedBotToken>("/admin/me/bot-links/tokens", {
      method: "POST",
      body: tokenPayload(platform),
    }),
  unlinkAdminMine: (platform: BotPlatform) =>
    api<void>(`/admin/me/bot-links/${platform}`, { method: "DELETE" }),

  guestLinks: (guestId: number) =>
    api<{ guest_id: number; links: BotLinkStatus[] }>(`/admin/guests/${guestId}/bot-links`),
  issueGuestToken: (guestId: number, platform: BotPlatform) =>
    api<IssuedBotToken>(`/admin/guests/${guestId}/bot-link-tokens`, {
      method: "POST",
      body: tokenPayload(platform),
    }),
  revokeGuestLink: (guestId: number, platform: BotPlatform) =>
    api<void>(`/admin/guests/${guestId}/bot-links/${platform}`, { method: "DELETE" }),
};
