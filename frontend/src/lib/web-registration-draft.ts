export type DraftMember = { first_name: string; last_name: string; phone: string };
export type RegistrationDraft = {
  version: 1;
  event_id: number;
  updated_at: number;
  request_id: string;
  self: DraftMember;
  companions: DraftMember[];
  owner_guest_id: number | null;
  phase: "editing" | "auth_pending" | "review";
};

export const DRAFT_TTL_MS = 30 * 60 * 1000;
export const registrationDraftKey = (eventId: number) => `hashti:webreg:v1:${eventId}`;

export function parseRegistrationDraft(raw: string | null, eventId: number,
  now = Date.now()): RegistrationDraft | null {
  if (!raw) return null;
  try {
    const data: unknown = JSON.parse(raw);
    if (!data || typeof data !== "object") return null;
    const draft = data as Partial<RegistrationDraft>;
    const validMember = (item: unknown): item is DraftMember => !!item && typeof item === "object" &&
      ["first_name", "last_name", "phone"].every((field) =>
        typeof (item as Record<string, unknown>)[field] === "string" &&
        ((item as Record<string, unknown>)[field] as string).length <= 120);
    if (draft.version !== 1 || draft.event_id !== eventId ||
        !Number.isFinite(draft.updated_at) || !draft.updated_at ||
        draft.updated_at > now || now - draft.updated_at > DRAFT_TTL_MS ||
        typeof draft.request_id !== "string" ||
        !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(draft.request_id) ||
        !validMember(draft.self) || !Array.isArray(draft.companions) ||
        draft.companions.length > 19 || !draft.companions.every(validMember) ||
        !["editing", "auth_pending", "review"].includes(draft.phase ?? "") ||
        (draft.owner_guest_id !== null && !Number.isSafeInteger(draft.owner_guest_id))) return null;
    const self = draft.self as DraftMember;
    return {
      version: 1, event_id: eventId, updated_at: draft.updated_at,
      request_id: draft.request_id,
      self: { first_name: self.first_name, last_name: self.last_name, phone: self.phone },
      companions: draft.companions.map((item) => ({
        first_name: item.first_name, last_name: item.last_name, phone: item.phone,
      })),
      owner_guest_id: draft.owner_guest_id,
      phase: draft.phase,
    } as RegistrationDraft;
  } catch { return null; }
}
