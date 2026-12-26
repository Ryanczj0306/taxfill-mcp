import { readFileSync } from "node:fs";
import { createServer } from "node:http";
import type { AddressInfo } from "node:net";
import { join, normalize } from "node:path";
import backend from "../tests/backend.fixture.json" with { type: "json" };
import { FakeReturn } from "../tests/fake-return";

const STATIC = join(import.meta.dirname, "../../src/taxfill_web/static");
const PRACTICE = readFileSync(join(import.meta.dirname, "../tests/practice.fixture.json"), "utf8");
const TYPES: Record<string, string> = { html: "text/html", js: "text/javascript", css: "text/css", svg: "image/svg+xml" };
// The same line as CSP in taxfill_web/security.py.
const CSP =
  "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; font-src 'self'; " +
  "connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'";

type Row = { id: string; year: number; return_id: string; kind: string; stage: string; documents: number; updated: string | null };

/** The contract's routes in memory, with its headers and its refusals. Synthetic data only. */
export async function startMock({ rows = [] as Row[], language = null as string | null, returns = {} as Record<string, FakeReturn>, history = [] as unknown[] } = {}) {
  const token = "mock-token_1";
  let tokenUsed = false;
  let made = 0;
  const server = createServer(async (request, response) => {
    const send = (status: number, body?: unknown, extra: Record<string, string> = {}, type = "application/json") => {
      response.writeHead(status, {
        "Content-Security-Policy": CSP,
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "X-Frame-Options": "DENY",
        "Cross-Origin-Resource-Policy": "same-origin",
        "Content-Type": type,
        ...extra,
      });
      response.end(body === undefined ? undefined : typeof body === "string" || Buffer.isBuffer(body) ? body : JSON.stringify(body));
    };
    const refuse = (status: number, code: string) => send(status, { error: { code, params: {} } });
    const chunks: Buffer[] = [];
    for await (const chunk of request) chunks.push(chunk as Buffer);
    // A PDF is sent as a form, and no route here reads one.
    const json = request.headers["content-type"]?.startsWith("application/json");
    const body = chunks.length && json ? JSON.parse(Buffer.concat(chunks).toString()) : undefined;
    const path = new URL(request.url ?? "/", "http://x").pathname;
    const route = `${request.method} ${path}`;

    if (!path.startsWith("/api/")) {
      const file = path === "/" ? "index.html" : normalize(path).replace(/^\/+/, "");
      try {
        return send(200, readFileSync(join(STATIC, file)), {}, TYPES[file.split(".").pop() ?? ""]);
      } catch {
        return refuse(404, "not_found");
      }
    }
    if (request.method !== "GET") {
      if (request.headers.origin !== `http://${request.headers.host}`) return refuse(403, "origin_forbidden");
      if (request.headers["x-taxfill"] !== "1") return refuse(403, "header_required");
    }
    if (route === "POST /api/session") {
      if (tokenUsed || body.token !== token) return refuse(401, "token_invalid");
      tokenUsed = true;
      return send(200, { key: "mock-key" }, { "Set-Cookie": "taxfill_session_mock=yes; HttpOnly; SameSite=Strict; Path=/" });
    }
    if (!request.headers.cookie?.includes("taxfill_session_mock=yes") || request.headers["x-taxfill-key"] !== "mock-key")
      return refuse(401, "session_required");
    if (route === "GET /api/app")
      return send(200, {
        version: "0.1.0",
        workspace: "~/taxfill-workspace",
        years: [
          { year: 2026, status: "planning_only", checkup: false, goal: "estimate" },
          ...[2025, 2024, 2023].map((year) => ({ year, status: "filing", checkup: year === 2025, goal: year === 2025 ? "file" : null })),
        ],
      });
    if (route === "GET /api/settings") return send(200, { language });
    if (route === "PUT /api/settings") {
      language = body.language;
      return send(200, { language });
    }
    if (route === "GET /api/notices") return send(200, { text: "## react - 19 (MIT)\n\nMIT License" });
    if (route === "DELETE /api/data") {
      rows = [];
      return send(204);
    }
    if (route === "GET /api/practice") return send(200, PRACTICE);
    if (route === "GET /api/returns") return send(200, rows);
    if (route === "POST /api/returns") {
      made += 1;
      const n = rows.filter((r) => r.year === body.year && r.kind === body.kind).length + 1;
      const row: Row = {
        id: `r_made${made}`,
        year: body.year,
        return_id: body.kind === "new" && n === 1 ? "default" : `${body.kind}-${n}`,
        kind: body.kind,
        stage: "empty",
        documents: 0,
        updated: "2026-12-21T10:00:00-05:00",
      };
      rows = [row, ...rows];
      return send(201, row);
    }
    if (route === "GET /api/history") return send(200, history);
    if (route === "POST /api/blanks") return send(204);
    if (route === "GET /api/document-kinds") return send(200, backend.document_kinds);
    const inside = /^\/api\/returns\/([^/]+)(\/.+)$/.exec(path);
    const owner = rows.find((r) => r.id === inside?.[1]);
    if (inside && owner) {
      const reply = (returns[owner.id] ??= new FakeReturn(owner.year)).handle(request.method!, inside[2]!, body);
      return reply ? send(reply.status, reply.body, reply.headers, reply.type) : refuse(404, "not_found");
    }
    if (request.method === "DELETE") {
      const id = path.split("/").pop();
      if (!rows.some((r) => r.id === id)) return refuse(404, "not_found");
      rows = rows.filter((r) => r.id !== id);
      return send(204);
    }
    return refuse(404, "not_found");
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  const origin = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
  return {
    origin,
    returns,
    launch: `${origin}/#t=${token}`,
    stop: () =>
      new Promise<void>((resolve) => {
        server.close(() => resolve());
        server.closeAllConnections();
      }),
  };
}

export const SAMPLE_ROWS: Row[] = [
  { id: "r_a", year: 2025, return_id: "checkup-1", kind: "checkup", stage: "documents", documents: 2, updated: "2026-12-20T09:00:00-05:00" },
  { id: "r_b", year: 2026, return_id: "default", kind: "new", stage: "empty", documents: 0, updated: "2026-12-18T09:00:00-05:00" },
  { id: "r_c", year: 2023, return_id: "amend-1", kind: "amend", stage: "drafts", documents: 2, updated: null },
];
