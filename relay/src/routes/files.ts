import { createReadStream } from "node:fs";
import { mkdir, readdir, readFile, rename, rm, stat, writeFile } from "node:fs/promises";
import { join } from "node:path";
import type { FastifyInstance } from "fastify";
import { partyOf } from "../auth.js";
import { type Ctx, principal, requireAuth } from "../context.js";
import { ApiError, notFound } from "../errors.js";
import { newId, wellFormed } from "../ids.js";
import { maxInFlight } from "../rate-limit.js";

export const MAX_FILE_BYTES = 25 * 1024 * 1024;
export const MAX_TOTAL_BYTES = 1024 * 1024 * 1024;
export const FILE_DAYS = 7;
const CLEAN_EVERY_MS = 60 * 60_000;
const FILE_ID = /^file_[0-9A-HJKMNP-TV-Z]{26}$/;

interface Meta {
  file_id: string;
  name: string;
  size: number;
  from: string;
  created_at: number;
}

/** A display name only: it never becomes a path here. */
function fileName(header: unknown): string {
  let name = "";
  try {
    name = decodeURIComponent(String(header ?? ""));
  } catch {
    /* not percent-encoded */
  }
  name = wellFormed(name).replace(/[\p{Cc}\p{Cf}\u2028\u2029/\\]/gu, "").trim();
  return name.slice(0, 120) || "file";
}

/**
 * Files passed between the phone and the agent. They live next to the database for
 * FILE_DAYS and a message refers to them by id. Self-hosted relays only: a hub's
 * tenants have no storage quota.
 */
export function fileRoutes(app: FastifyInstance, ctx: Ctx, limits = { total: MAX_TOTAL_BYTES }): void {
  if (ctx.hosted || ctx.cfg.dataDir === ":memory:") return;
  const dir = join(ctx.cfg.dataDir, "files");
  const auth = requireAuth(ctx, "agent", "device");

  async function clean(now = Date.now()): Promise<number> {
    let total = 0;
    for (const n of await readdir(dir).catch(() => [])) {
      const s = await stat(join(dir, n)).catch(() => undefined);
      if (!s) continue;
      if (s.mtimeMs < now - FILE_DAYS * 86_400_000) await rm(join(dir, n), { force: true });
      else total += s.size;
    }
    return total;
  }
  const quietly = () => void clean().catch((err: unknown) => app.log.warn({ err }, "cleaning files failed"));
  quietly();
  const timer = setInterval(quietly, CLEAN_EVERY_MS);
  timer.unref();
  app.addHook("onClose", async () => clearInterval(timer));

  void app.register(async (scope) => {
    scope.addContentTypeParser("application/octet-stream", { parseAs: "buffer" }, (_req, body, done) => done(null, body));

    // Checked before the body is read, so only paired phones and the agent can make us hold one.
    scope.post("/v1/files", { onRequest: [auth, maxInFlight(3)], bodyLimit: MAX_FILE_BYTES }, async (req, reply) => {
      const body = req.body;
      if (!Buffer.isBuffer(body) || body.length === 0) throw new ApiError(400, "invalid_request", "Send the file as application/octet-stream");
      await mkdir(dir, { recursive: true, mode: 0o700 });
      if ((await clean()) + body.length > limits.total) throw new ApiError(507, "quota_exceeded", "File storage is full");
      const meta: Meta = {
        file_id: newId("file"),
        name: fileName(req.headers["x-file-name"]),
        size: body.length,
        from: partyOf(principal(req)),
        created_at: Date.now(),
      };
      const path = join(dir, meta.file_id);
      await writeFile(`${path}.json`, JSON.stringify(meta), { mode: 0o600 });
      await writeFile(`${path}.part`, body, { mode: 0o600 });
      await rename(`${path}.part`, path);
      return reply.code(201).send(meta);
    });

    scope.get<{ Params: { file_id: string } }>("/v1/files/:file_id", { onRequest: auth }, async (req, reply) => {
      const id = req.params.file_id;
      if (!FILE_ID.test(id)) throw notFound("File");
      const path = join(dir, id);
      const size = await stat(path).then((s) => s.size, () => undefined);
      const meta = await readFile(`${path}.json`, "utf8").then((t) => JSON.parse(t) as Meta, () => undefined);
      if (size === undefined || !meta) throw notFound("File");
      return reply
        .header("content-type", "application/octet-stream")
        .header("content-length", size)
        .header("content-disposition", "attachment")
        .header("x-content-type-options", "nosniff")
        .header("x-file-name", encodeURIComponent(meta.name))
        .send(createReadStream(path));
    });
  });
}
