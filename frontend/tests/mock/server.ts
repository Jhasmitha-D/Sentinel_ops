import { createServer } from "node:http";
import { Readable } from "node:stream";
import { createMockApi } from "./handler.ts";

// Serves the mock API on port 8000 for `npm run dev` and the end-to-end tests.
const handle = createMockApi();
const port = Number(process.env.MOCK_PORT ?? 8000);
createServer(async (req, res) => {
  res.setHeader("Access-Control-Allow-Origin", process.env.ALLOWED_ORIGIN ?? "http://localhost:3000");
  res.setHeader("Access-Control-Allow-Credentials", "true");
  res.setHeader("Access-Control-Allow-Headers", "Content-Type, X-CSRF-Token");
  res.setHeader("Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, DELETE");
  res.setHeader("Access-Control-Expose-Headers", "Content-Disposition");
  if (req.method === "OPTIONS") { res.writeHead(204).end(); return; }
  const chunks: Buffer[] = [];
  for await (const chunk of req) chunks.push(chunk as Buffer);
  const response = await handle(new Request(`http://localhost:${port}${req.url}`, {
    method: req.method,
    headers: req.headers as Record<string, string>,
    body: chunks.length ? Buffer.concat(chunks) : undefined,
  }));
  response.headers.forEach((value, key) => { if (key !== "set-cookie") res.setHeader(key, value); });
  const cookies = response.headers.getSetCookie();
  if (cookies.length) res.setHeader("Set-Cookie", cookies);
  res.writeHead(response.status);
  if (response.body) Readable.fromWeb(response.body as Parameters<typeof Readable.fromWeb>[0]).pipe(res);
  else res.end();
}).listen(port, () => console.log(`Mock API on http://localhost:${port}`));
