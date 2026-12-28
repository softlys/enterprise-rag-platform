import test from "node:test";
import assert from "node:assert/strict";
import { readAnswer } from "../lib/stream.ts";
import { fileSize, locationLabel, parseMetadata, initialLetters } from "../lib/format.ts";
import { allowedPath, trustedRequest } from "../lib/policy.ts";

test("rejects proxy traversal, protocol fragments and dot segments", () => {
  for (const bad of ["..", "%2e%2e", "foo/../../", "//example.org", "\\", "?x", "a:b", ""])
    assert.equal(allowedPath(["bases", bad]), false);
  assert.ok(allowedPath(["bases", "base-42", "documents"]));
});
test("rejects cross-origin and unmarked writes", () => {
  assert.equal(trustedRequest("POST", new Headers()), false);
  const headers = new Headers({ "x-folio-request": "1", "sec-fetch-site": "cross-site" });
  assert.equal(trustedRequest("PATCH", headers), false);
  headers.set("sec-fetch-site", "same-origin");
  assert.ok(trustedRequest("PUT", headers));
});
test("only accepts text-valued metadata objects", () => {
  assert.deepEqual(parseMetadata('{"team":"release"}'), { team: "release" });
  for (const bad of ["null", "[]", "{}{}", '{"nested":{"bad":1}}', '{"n":1}'])
    assert.throws(() => parseMetadata(bad));
});
test("shows file sizes, source location and initials", () => {
  assert.equal(fileSize(1600), "1.6 KB");
  assert.equal(fileSize(2 ** 20), "1.0 MB");
  assert.equal(locationLabel({ page: null, location: "Escalation" }), "Escalation");
  assert.equal(locationLabel({ page: 1, location: "Page 1" }), "Page 1");
  assert.equal(initialLetters("demo.admin@example.test"), "DA");
});
function fragments(input: string) {
  return new ReadableStream<Uint8Array>({
    start(controller) {
      for (const byte of new TextEncoder().encode(input)) controller.enqueue(Uint8Array.of(byte));
      controller.close();
    },
  });
}
test("handles SSE comments, split UTF-8 bytes and a final frame without a newline", async () => {
  let content = "";
  const result = await readAnswer(
    fragments(
      ': keep-alive\r\n\r\ndata: {"delta":"café " }\r\n\r\ndata: {"delta":"水"}\n\ndata: {"result":{"id":"a"}}',
    ),
    (part) => (content += part),
  );
  assert.equal(content, "café 水");
  assert.equal(result.id, "a");
});
test("rejects incomplete or failed generation even when a partial answer was visible", async () => {
  await assert.rejects(
    readAnswer(fragments('data: {"delta":"start"}\n'), () => {}),
    /ended before/,
  );
  await assert.rejects(
    readAnswer(fragments('data: {"error":"failure"}\n'), () => {}),
    /failure/,
  );
});
