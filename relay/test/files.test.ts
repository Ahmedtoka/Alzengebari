import { mkdtempSync, readdirSync, rmSync, utimesSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, expect, it } from "vitest";
import { MAX_FILE_BYTES } from "../src/routes/files.js";
import { AGENT, pairDevice, setup } from "./helpers.js";

let cleanup: Array<() => unknown> = [];
afterEach(async () => {
  for (const c of cleanup.reverse()) await c();
  cleanup = [];
});

async function app(dataDir = mkdtempSync(join(tmpdir(), "relay-files-"))) {
  const b = await setup({ dataDir });
  cleanup.push(() => rmSync(dataDir, { recursive: true, force: true }), () => b.app.close());
  return { ...b, dataDir };
}
const BIN = { "content-type": "application/octet-stream" };

it("carries a file from the phone to the agent and back", async () => {
  const b = await app();
  const phone = await pairDevice(b);
  const data = Buffer.from([0, 1, 2, 255]);
  const up = await b.app.inject({
    method: "POST", url: "/v1/files", payload: data,
    headers: { ...phone.headers, ...BIN, "x-file-name": encodeURIComponent("../فاتورة\n\u202e.pdf") },
  });
  expect(up.statusCode).toBe(201);
  const { file_id, name, size, from } = up.json();
  expect({ name, size, from }).toEqual({ name: "..فاتورة.pdf", size: 4, from: "user" });
  const down = await b.app.inject({ url: `/v1/files/${file_id}`, headers: AGENT });
  expect(down.rawPayload.equals(data)).toBe(true);
  expect(down.headers["content-disposition"]).toBe("attachment");
  expect(decodeURIComponent(String(down.headers["x-file-name"]))).toBe(name);
});

it("needs credentials, a known id and a sane size", async () => {
  const b = await app();
  const phone = await pairDevice(b);
  const post = (headers: object, payload: Buffer) => b.app.inject({ method: "POST", url: "/v1/files", headers: { ...BIN, ...headers }, payload });
  expect((await post({}, Buffer.from("x"))).statusCode).toBe(401);
  expect((await post(AGENT, Buffer.alloc(0))).statusCode).toBe(400);
  expect((await post(AGENT, Buffer.alloc(MAX_FILE_BYTES + 1))).statusCode).toBe(413);
  const { file_id } = (await post(AGENT, Buffer.from("x"))).json();
  expect((await b.app.inject({ url: `/v1/files/${file_id}` })).statusCode).toBe(401);
  for (const id of ["file_nope", "..%2Frelay.db", `${file_id}.json`])
    expect((await b.app.inject({ url: `/v1/files/${id}`, headers: AGENT })).statusCode).toBe(404);
  await b.app.inject({ method: "DELETE", url: `/v1/devices/${phone.device_id}`, headers: AGENT });
  expect((await b.app.inject({ url: `/v1/files/${file_id}`, headers: phone.headers })).statusCode).toBe(401);
});

it("removes files after a week", async () => {
  const b = await app();
  const post = () => b.app.inject({ method: "POST", url: "/v1/files", headers: { ...AGENT, ...BIN }, payload: Buffer.from("x") });
  const old = (await post()).json().file_id;
  const dir = join(b.dataDir, "files");
  for (const n of readdirSync(dir)) utimesSync(join(dir, n), 1, 1);
  const fresh = (await post()).json().file_id;
  expect(readdirSync(dir).sort()).toEqual([fresh, `${fresh}.json`]);
  expect((await b.app.inject({ url: `/v1/files/${old}`, headers: AGENT })).statusCode).toBe(404);
});
