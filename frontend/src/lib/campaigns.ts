import { api } from "@/lib/api";

export type CampaignKind = "event_invite" | "general";
export type CampaignChannel = "telegram" | "bale" | "sms";
export type AttendanceHistoryFilter = "all" | "any" | "none";
export type FinanceFilter = "all" | "debtor" | "has_credit";
export type ChannelFilter = "all" | "telegram" | "bale" | "any_bot" | "sms_only";

export type CampaignEventChoice = {
  id: number;
  event_number: number;
  title: string;
  registration_status: string;
  has_poster: boolean;
  poster_url: string | null;
  entry_fee: number;
  time_summary: string;
};

export type CampaignDefaults = {
  enabled_channels: Record<CampaignChannel, boolean>;
  templates: {
    event_invite: string;
    event_invite_sms: string;
    general: string;
    general_sms: string;
  };
  tokens: { general: string[]; event_invite: string[] };
  limits: {
    max_recipients: number;
    poster_caption_max: number;
    text_max: number;
    sms_max: number;
  };
  events: CampaignEventChoice[];
  selected_event_id: number | null;
};

export type AudienceFilterParams = {
  q: string;
  interest_tag_ids: number[];
  attended_event_ids: number[];
  attendance_history: AttendanceHistoryFilter;
  finance_filter: FinanceFilter;
  channel_filter: ChannelFilter;
  age_min: number | null;
  age_max: number | null;
  gender: string | null;
  target_event_id: number | null;
  exclude_registered: boolean;
};

export type AudienceGuest = {
  guest_id: number;
  first_name: string;
  last_name: string;
  full_name: string;
  phone: string;
  attended_count: number;
  wallet_balance: number;
  total_debt: number;
  tags: { id: number; name: string }[];
  already_registered: boolean;
  channels: Record<CampaignChannel, boolean>;
};

export type CampaignSelection = { guest_id: number; channel: CampaignChannel };

export type CampaignPreviewResponse = {
  campaign_id: number;
  expires_at: string;
  recipient_count: number;
  delivery_count: number;
  channel_counts: Record<CampaignChannel, number>;
  sms_parts_total: number;
  include_poster: boolean;
  poster_url: string | null;
  include_register_buttons: boolean;
  sample_bot: { channel: CampaignChannel; guest_name: string; body_text: string } | null;
  sample_sms: { guest_name: string; body_text: string; parts: number } | null;
  warnings: {
    already_registered_count: number;
    recent_same_event_count: number;
    multi_channel_guest_count: number;
  };
  items: {
    guest_id: number;
    guest_name: string;
    channel: CampaignChannel;
    already_registered: boolean;
    recent_same_event: boolean;
  }[];
};

export type CampaignStats = {
  total: number;
  queued: number;
  processing: number;
  sent: number;
  delivered: number;
  failed: number;
  failed_retryable: number;
  failed_permanent: number;
  unknown: number;
  stale: number;
  cancelled: number;
  by_channel: Record<CampaignChannel, number>;
};

export type CampaignConversion = {
  invited_guests: number;
  bot_clicks: { total: number; telegram: number; bale: number };
  direct_registrations: { total: number; telegram: number; bale: number; sms: number };
  indirect_registrations: number;
  companion_registrations: number;
  total_invited_registered: number;
  total_seats: number;
};

export type CampaignListItem = {
  id: number;
  title: string;
  kind: CampaignKind;
  target_event: { id: number; event_number: number; title: string } | null;
  include_poster: boolean;
  status: "draft" | "sending" | "completed" | "cancelled";
  raw_status: string;
  created_by_name: string;
  created_at: string;
  confirmed_at: string | null;
  recipient_count: number;
  stats: CampaignStats;
  conversion: CampaignConversion | null;
};

export type CampaignDeliveryRow = {
  id: number;
  guest_id: number;
  guest_name: string;
  phone: string;
  channel: CampaignChannel;
  destination: string;
  body_text: string;
  status: string;
  failure_kind: "retryable" | "permanent" | null;
  attempt_count: number;
  last_error: string | null;
  clicked_at: string | null;
  sent_at: string | null;
  delivered_at: string | null;
  updated_at: string;
};

export type CampaignDetail = Omit<CampaignListItem, "target_event"> & {
  target_event: {
    id: number;
    event_number: number;
    title: string;
    is_cancelled: boolean;
    poster_url: string | null;
  } | null;
  include_register_buttons: boolean;
  message_template: string;
  sms_template: string | null;
  audience_filter: Record<string, unknown>;
  source_campaign_id: number | null;
  cancelled_at: string | null;
  retried_count?: number;
  deliveries: {
    total: number;
    limit: number;
    offset: number;
    items: CampaignDeliveryRow[];
  };
};

export const CAMPAIGN_CHANNELS: CampaignChannel[] = ["telegram", "bale", "sms"];

export const campaignChannelLabel: Record<CampaignChannel, string> = {
  telegram: "تلگرام",
  bale: "بله",
  sms: "پیامک",
};

export const campaignKindLabel: Record<CampaignKind, string> = {
  event_invite: "دعوت به هشتی",
  general: "پیام عمومی",
};

export const campaignStatusLabel: Record<string, string> = {
  draft: "پیش‌نویس",
  sending: "در حال ارسال",
  completed: "تکمیل‌شده",
  cancelled: "متوقف‌شده",
  queued: "در صف",
  processing: "در حال ارسال",
  sent: "ارسال‌شده",
  delivered: "تحویل‌شده",
  failed: "ناموفق",
  unknown: "نامشخص",
  stale: "منقضی",
};

export function stripBoldMarkdown(text: string): string {
  return text.replace(/\*\*([^*\n]+)\*\*/g, "$1");
}

export function estimateSmsParts(text: string): number {
  const cleaned = stripBoldMarkdown(text).trim();
  if (!cleaned) return 0;
  const isAscii = [...cleaned].every((ch) => ch.charCodeAt(0) < 128);
  if (isAscii) return cleaned.length <= 160 ? 1 : Math.ceil(cleaned.length / 153);
  return cleaned.length <= 70 ? 1 : Math.ceil(cleaned.length / 67);
}

export type SelectionMap = Record<number, CampaignChannel[]>;

export function toggleGuestChannel(
  current: SelectionMap,
  guestId: number,
  channel: CampaignChannel,
  checked: boolean,
): SelectionMap {
  const prev = current[guestId] ?? [];
  const nextList = checked
    ? (prev.includes(channel) ? prev : [...prev, channel])
    : prev.filter((ch) => ch !== channel);
  const next = { ...current };
  if (nextList.length === 0) delete next[guestId];
  else next[guestId] = nextList;
  return next;
}

export function mergeSelections(
  current: SelectionMap,
  items: CampaignSelection[],
): SelectionMap {
  const next: SelectionMap = { ...current };
  for (const item of items) {
    const prev = next[item.guest_id] ?? [];
    if (!prev.includes(item.channel)) next[item.guest_id] = [...prev, item.channel];
  }
  return next;
}

export function selectionMapToList(map: SelectionMap): CampaignSelection[] {
  const list: CampaignSelection[] = [];
  for (const [rawId, channels] of Object.entries(map)) {
    const guest_id = Number(rawId);
    for (const channel of channels) list.push({ guest_id, channel });
  }
  return list;
}

export function selectionSummary(map: SelectionMap): {
  recipients: number;
  deliveries: number;
  counts: Record<CampaignChannel, number>;
} {
  const counts: Record<CampaignChannel, number> = { telegram: 0, bale: 0, sms: 0 };
  let recipients = 0;
  let deliveries = 0;
  for (const channels of Object.values(map)) {
    if (channels.length > 0) recipients += 1;
    for (const ch of channels) {
      counts[ch] += 1;
      deliveries += 1;
    }
  }
  return { recipients, deliveries, counts };
}

function audienceQuery(filters: AudienceFilterParams, limit: number, offset: number): string {
  const params = new URLSearchParams();
  if (filters.q.trim()) params.set("q", filters.q.trim());
  for (const id of filters.interest_tag_ids) params.append("interest_tag_ids", String(id));
  for (const id of filters.attended_event_ids) params.append("attended_event_ids", String(id));
  if (filters.attendance_history !== "all") params.set("attendance_history", filters.attendance_history);
  if (filters.finance_filter !== "all") params.set("finance_filter", filters.finance_filter);
  if (filters.channel_filter !== "all") params.set("channel_filter", filters.channel_filter);
  if (filters.age_min !== null) params.set("age_min", String(filters.age_min));
  if (filters.age_max !== null) params.set("age_max", String(filters.age_max));
  if (filters.gender) params.set("gender", filters.gender);
  if (filters.target_event_id !== null) {
    params.set("target_event_id", String(filters.target_event_id));
    params.set("exclude_registered", String(filters.exclude_registered));
  }
  params.set("limit", String(limit));
  params.set("offset", String(offset));
  return params.toString();
}

export const campaignsApi = {
  defaults: (eventId?: number | null) =>
    api<CampaignDefaults>(
      `/admin/campaigns/defaults${eventId ? `?event_id=${eventId}` : ""}`,
    ),
  audience: (filters: AudienceFilterParams, limit = 30, offset = 0) =>
    api<{
      total: number;
      limit: number;
      offset: number;
      enabled_channels: Record<CampaignChannel, boolean>;
      items: AudienceGuest[];
    }>(`/admin/campaigns/audience?${audienceQuery(filters, limit, offset)}`),
  selectAudience: (
    filters: AudienceFilterParams,
    mode: "channel" | "smart",
    channel?: CampaignChannel,
  ) =>
    api<{
      total_matched: number;
      truncated: boolean;
      max_recipients: number;
      items: CampaignSelection[];
    }>("/admin/campaigns/audience/select", {
      method: "POST",
      body: JSON.stringify({ ...filters, mode, ...(channel ? { channel } : {}) }),
    }),
  preview: (body: {
    title: string;
    kind: CampaignKind;
    target_event_id: number | null;
    include_poster: boolean;
    include_register_buttons: boolean;
    message_template: string;
    sms_template: string | null;
    audience_filter: Record<string, unknown>;
    selections: CampaignSelection[];
    source_campaign_id?: number | null;
  }) =>
    api<CampaignPreviewResponse>("/admin/campaigns/previews", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  confirm: (campaignId: number) =>
    api<CampaignDetail>(`/admin/campaigns/${campaignId}/confirm`, { method: "POST" }),
  cancel: (campaignId: number) =>
    api<CampaignDetail>(`/admin/campaigns/${campaignId}/cancel`, { method: "POST" }),
  retry: (campaignId: number, deliveryIds: number[], acknowledgeUnknown = false) =>
    api<CampaignDetail>(`/admin/campaigns/${campaignId}/retry`, {
      method: "POST",
      body: JSON.stringify({ delivery_ids: deliveryIds, acknowledge_unknown: acknowledgeUnknown }),
    }),
  list: (limit = 30, offset = 0) =>
    api<{ total: number; limit: number; offset: number; items: CampaignListItem[] }>(
      `/admin/campaigns?limit=${limit}&offset=${offset}`,
    ),
  get: (
    campaignId: number,
    options: {
      status?: string;
      channel?: string;
      failure_kind?: string;
      limit?: number;
      offset?: number;
    } = {},
  ) => {
    const params = new URLSearchParams();
    if (options.status) params.set("status", options.status);
    if (options.channel) params.set("channel", options.channel);
    if (options.failure_kind) params.set("failure_kind", options.failure_kind);
    params.set("limit", String(options.limit ?? 50));
    params.set("offset", String(options.offset ?? 0));
    return api<CampaignDetail>(`/admin/campaigns/${campaignId}?${params.toString()}`);
  },
};
