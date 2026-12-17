import { api } from "@/lib/api";
import type { FilterKind, MessageFilter } from "@/lib/event-messages";

export type RegistrationMember = { first_name: string; last_name: string; phone: string };
export type RegistrationResult = { index: number; status: "created" | "error";
  registration_id?: number; code?: string };
export type WebRegistrationResult = {
  self: { status: "created" | "already_registered"; registration_id: number };
  companions: { index: number; status: "created" | "already_registered";
    registration_id: number }[];
};
export type Attendance = "pending" | "present" | "absent_kept" | "absent_forfeited";
export type EventRegistration = {
  id: number; guest_id: number; first_name: string; last_name: string; phone: string;
  status: "active" | "cancelled"; attendance: Attendance; source?: string;
  active_charge_total: number; active_settlements: number;
  active_discounts: number;
  debt: number; wallet_balance: number;
  event_payments: { id: number; amount: number;
    status: "pending" | "approved" | "rejected"; created_at: string }[];
};
export type EventMessageSummary = {
  id: number; kind: "bill" | "survey" | "combined" | "custom";
  channel: "sms" | "telegram" | "bale";
  status: string; created_at: string; sent_at: string | null;
  snapshot_value: number | string | null; value_changed: boolean;
};
export type FinancialRegistration = EventRegistration & {
  last_message: EventMessageSummary | null;
  last_bill_message: EventMessageSummary | null;
  last_survey_message: EventMessageSummary | null;
};
export type Charge = { id: number; type: "entry" | "order"; description: string;
  amount: number; is_cancelled: boolean };

export const registrationsApi = {
  publicGroup: (
    eventId: number,
    companions: RegistrationMember[],
    requestId: string,
    campaignId?: number | null,
  ) =>
    api<WebRegistrationResult>(`/public/events/${eventId}/register`, {
      method: "POST",
      body: JSON.stringify({
        request_id: requestId,
        companions,
        ...(campaignId ? { campaign_id: campaignId } : {}),
      }),
    }),
  adminAdd: (eventId: number, body: { guest_id: number } | RegistrationMember) =>
    api<{ id: number; event_id: number; status: string; attendance: string }>(
      `/admin/events/${eventId}/registrations`, {
        method: "POST", body: JSON.stringify(body),
      }),
  eventList: (eventId: number, offset = 0) =>
    api<{ items: EventRegistration[]; total: number; limit: number; offset: number }>(
      `/admin/events/${eventId}/registrations?offset=${offset}&limit=50`),
  financialList: (eventId: number, offset = 0, filter: MessageFilter = "all",
    messageKind: FilterKind = "bill") =>
    api<{ items: FinancialRegistration[]; total: number; limit: number; offset: number }>(
      `/admin/events/${eventId}/financial-registrations?offset=${offset}&limit=50` +
      (filter !== "all" || messageKind !== "bill"
        ? `&filter=${filter}&message_kind=${messageKind}` : "")),
  setAttendance: (registrationId: number, attendance: Attendance, key: string) =>
    api<{ registration_id: number; attendance: Attendance; changed: boolean;
      debt: number; wallet_balance: number }>(
      `/admin/registrations/${registrationId}/attendance`, {
        method: "POST", headers: { "Idempotency-Key": key },
        body: JSON.stringify({ attendance }),
      }),
  cancel: (registrationId: number) => api<{ registration_id: number; changed: boolean;
    refunded_total: number }>(`/admin/registrations/${registrationId}/cancel`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
    }),
  reactivate: (registrationId: number) => api<{ registration_id: number; changed: boolean;
    attendance: Attendance }>(`/admin/registrations/${registrationId}/reactivate`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
    }),
  charges: (registrationId: number) =>
    api<Charge[]>(`/admin/registrations/${registrationId}/charges`),
  createOrder: (registrationId: number, description: string, amount: number) =>
    api<{ id: number }>(`/admin/registrations/${registrationId}/orders`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify({ description, amount }),
    }),
  updateOrder: (registrationId: number, chargeId: number, description: string, amount: number) =>
    api<{ id: number }>(`/admin/registrations/${registrationId}/orders/${chargeId}`, {
      method: "PATCH", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify({ description, amount }),
    }),
  cancelOrder: (registrationId: number, chargeId: number) =>
    api<{ id: number }>(`/admin/registrations/${registrationId}/orders/${chargeId}`, {
      method: "DELETE", headers: { "Idempotency-Key": crypto.randomUUID() },
    }),
};
