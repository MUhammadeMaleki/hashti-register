import { api } from "@/lib/api";

export type MessageChannel = "sms" | "telegram" | "bale";
export type MessageKind = "bill" | "survey" | "combined" | "custom";
export type MessageFilter = "all" | "debt" | "unsent" | "failed" | "changed";
export type FilterKind = "bill" | "survey";
export type MessageText = { greeting: string; introduction: string; closing: string };
export type MessageTemplates = Record<"bill" | "survey" | "combined", MessageText>;
export type MessageTemplateDefaults = MessageTemplates & { shared: Record<"bill" | "survey" | "combined", string> };
export type MessageOption = {
  registration_id: number; bill_available: boolean; survey_available: boolean;
  channels: Record<MessageChannel, boolean>;
};
export type MessageOptions = {
  survey_url: string | null; survey_domain: string | null; items: MessageOption[];
};
export type MessageSelection = {
  registration_id: number; kind: MessageKind; channel: MessageChannel;
};
export type MessagePreviewItem = MessageSelection & {
  guest_name: string; finance: { charges: number; discounts: number;
    settlements: number; debt: number } | null;
  survey_url: string | null; body_text: string;
  sms_segments_estimate: number | null; sms_multipart_warning: boolean;
};
export type MessagePreview = {
  batch_id: number; expires_at: string; items: MessagePreviewItem[];
  channel_counts: Record<MessageChannel, number>;
};
export type MessageAttempt = {
  attempt_number: number; outcome: string; started_at: string;
  finished_at: string | null; provider_message_id: string | null;
  error_code: string | null;
};
export type MessageDelivery = MessageSelection & {
  id: number; batch_id: number; sms_destination: string | null; status: string;
  body_text: string; finance_snapshot: MessagePreviewItem["finance"];
  survey_url_snapshot: string | null; provider_status: string | null;
  provider_message_id: string | null; attempt_count: number;
  last_error: string | null; created_at: string; sent_at: string | null;
  delivered_at: string | null; attempts: MessageAttempt[];
};
export type MessageBatch = {
  batch_id: number; event_id: number; status: string; created_at: string;
  expires_at: string; confirmed_at: string | null; deliveries: MessageDelivery[];
};

export const channelLabel: Record<MessageChannel, string> = {
  sms: "پیامک", telegram: "تلگرام", bale: "بله",
};
export const kindLabel: Record<MessageKind, string> = {
  bill: "صورتحساب", survey: "نظرسنجی", combined: "صورتحساب و نظرسنجی",
  custom: "پیام آزاد",
};
export const statusLabel: Record<string, string> = {
  queued: "در صف", processing: "در حال ارسال", sent: "ارسال‌شده",
  delivered: "تحویل‌شده", failed: "ناموفق", unknown: "نامشخص",
  stale: "نیازمند پیش‌نمایش تازه",
};

export function availableKinds(option: MessageOption): MessageKind[] {
  const kinds: MessageKind[] = [];
  if (option.bill_available) kinds.push("bill");
  if (option.survey_available) kinds.push("survey");
  if (option.bill_available && option.survey_available) kinds.push("combined");
  return kinds;
}

export function availableChannels(option: MessageOption): MessageChannel[] {
  return (["telegram", "bale", "sms"] as const).filter((channel) => option.channels[channel]);
}

export function defaultSelection(option: MessageOption, filterKind: FilterKind): MessageSelection | null {
  const channel = availableChannels(option)[0];
  const kind = filterKind === "survey" && option.survey_available ? "survey" :
    option.bill_available ? "bill" : option.survey_available ? "survey" : null;
  return channel && kind ? { registration_id: option.registration_id, channel, kind } : null;
}

export const eventMessagesApi = {
  options: (eventId: number, ids: number[]) => {
    const query = new URLSearchParams();
    ids.forEach((id) => query.append("registration_ids", String(id)));
    return api<MessageOptions>(`/admin/events/${eventId}/message-options?${query}`);
  },
  templates: (eventId: number) => api<MessageTemplateDefaults>(
    `/admin/events/${eventId}/message-templates`),
  surveyLink: (eventId: number) => api<{ survey_url: string | null }>(
    `/admin/events/${eventId}/survey-link`),
  updateSurveyLink: (eventId: number, surveyUrl: string | null) =>
    api<{ survey_url: string | null }>(`/admin/events/${eventId}/survey-link`, {
      method: "PATCH", body: JSON.stringify({ survey_url: surveyUrl }),
    }),
  preview: (eventId: number, items: MessageSelection[], templates: MessageTemplates,
    templateText?: string) =>
    api<MessagePreview>(`/admin/events/${eventId}/message-previews`, {
      method: "POST", body: JSON.stringify({
        items, templates: {
          bill: templates.bill, survey: templates.survey, combined: templates.combined,
        }, template_text: templateText,
      }),
    }),
  previewEditable: (eventId: number, items: MessageSelection[], editableText: string) =>
    api<MessagePreview>(`/admin/events/${eventId}/message-previews`, {
      method: "POST", body: JSON.stringify({ items, editable_text: editableText }),
    }),
  confirm: (eventId: number, batchId: number) =>
    api<MessageBatch>(`/admin/events/${eventId}/message-batches/${batchId}/confirm`, {
      method: "POST",
    }),
  batch: (eventId: number, batchId: number) =>
    api<MessageBatch>(`/admin/events/${eventId}/message-batches/${batchId}`),
  history: (eventId: number, registrationId: number, offset = 0) =>
    api<{ registration_id: number; items: MessageDelivery[] }>(
      `/admin/events/${eventId}/registrations/${registrationId}/message-history?offset=${offset}&limit=50`),
};
