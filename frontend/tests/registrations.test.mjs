import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/lib/registrations.ts", import.meta.url), "utf8");
globalThis.__registrationApiMock = async (path) => path;
const javascript = ts.transpileModule(
  source.replace('import { api } from "@/lib/api";',
    "const api = globalThis.__registrationApiMock;"),
  { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } },
).outputText;
const { registrationsApi } = await import(`data:text/javascript,${encodeURIComponent(javascript)}`);

test("attendance and finance tables use separate paged endpoints", async () => {
  assert.equal(await registrationsApi.eventList(12, 50),
    "/admin/events/12/registrations?offset=50&limit=50");
  assert.equal(await registrationsApi.financialList(12, 50),
    "/admin/events/12/financial-registrations?offset=50&limit=50");
  assert.equal(await registrationsApi.financialList(12, 0, "changed", "survey"),
    "/admin/events/12/financial-registrations?offset=0&limit=50&filter=changed&message_kind=survey");
});
