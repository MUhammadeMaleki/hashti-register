import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/lib/web-registration-draft.ts", import.meta.url), "utf8");
const javascript = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
}).outputText;
const { parseRegistrationDraft, registrationDraftKey, DRAFT_TTL_MS } = await import(
  `data:text/javascript,${encodeURIComponent(javascript)}`
);

test("registration draft is event-scoped, expires, and rejects malformed data", () => {
  const now = 1_000_000_000;
  const draft = { version: 1, event_id: 7, updated_at: now,
    request_id: "8f490a7e-149d-4c8f-a155-292ed9309301",
    self: { first_name: "محمد", last_name: "نمونه", phone: "۰۹۱۲۰۰۰۰۰۰۰" },
    companions: [], owner_guest_id: null, phase: "auth_pending" };
  assert.equal(registrationDraftKey(7), "hashti:webreg:v1:7");
  assert.deepEqual(parseRegistrationDraft(JSON.stringify(draft), 7, now + 1000), draft);
  assert.equal(parseRegistrationDraft(JSON.stringify(draft), 8, now), null);
  assert.equal(parseRegistrationDraft(JSON.stringify(draft), 7, now + DRAFT_TTL_MS + 1), null);
  assert.equal(parseRegistrationDraft("not json", 7, now), null);
  assert.equal(parseRegistrationDraft(JSON.stringify({ ...draft, companions: Array(20).fill(draft.self) }), 7, now), null);
  const withExtra = { ...draft, self: { ...draft.self, token: "must-not-survive" } };
  assert.equal("token" in parseRegistrationDraft(JSON.stringify(withExtra), 7, now).self, false);
});
