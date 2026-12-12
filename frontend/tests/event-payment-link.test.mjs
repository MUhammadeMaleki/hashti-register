import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const source = await readFile(new URL("../src/lib/event-return-path.ts", import.meta.url), "utf8");
const javascript = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
}).outputText;
const { eventPaymentPath, safeEventReturnPath } = await import(
  `data:text/javascript,${encodeURIComponent(javascript)}`
);

test("payment link returns to the same event while rejecting other redirects", () => {
  assert.equal(eventPaymentPath(12), "/events/12?payment=1");
  assert.equal(safeEventReturnPath("/events/12?payment=1"), "/events/12?payment=1");
  assert.equal(safeEventReturnPath("/events/12"), "/events/12");
  assert.equal(safeEventReturnPath("/events/12#registration"), "/events/12#registration");
  assert.equal(safeEventReturnPath("/events/12#registration?next=evil"), "/account");
  assert.equal(safeEventReturnPath("https://evil.example"), "/account");
  assert.equal(safeEventReturnPath("/events/12?payment=1&next=evil"), "/account");
});
