import { readFile } from "node:fs/promises";
import { totalmem } from "node:os";
import { resolve } from "node:path";
import type { Connect } from "vite";

// Local demo only. Let Spring authenticate the bearer token and authorize project access.
export const shopLive: Connect.NextHandleFunction = async (req, res, next) => {
  const usage = req.url === "/api/v1/demo/coffee-shop/usage";
  if (!usage && req.url !== "/api/v1/demo/coffee-shop/live") return next();
  res.setHeader("Cache-Control", "no-store");
  res.setHeader("Content-Type", "application/json");
  const finish = (status: number, data = "{}") => {
    res.statusCode = status;
    res.end(data);
  };
  if (req.method !== "GET") return finish(405);
  const authorization = req.headers.authorization;
  if (!authorization?.startsWith("Bearer ")) return finish(401);
  try {
    const check = await fetch(
      (process.env.INCIDENT_API || "http://127.0.0.1:8080") +
        "/api/v1/monitoring?scope=projects&resource=fieldwork-coffee&hours=1",
      {
        headers: { authorization },
        redirect: "error",
        signal: AbortSignal.timeout(4000),
      },
    );
    if (!check.ok) return finish(check.status);
    const claims = JSON.parse(
      Buffer.from(authorization.split(".")[1], "base64url").toString(),
    );
    const snapshot = await check.json();
    if (
      claims.tenant_id !== "00000000-0000-4000-8000-000000000001" ||
      snapshot.scope !== "projects" ||
      !snapshot.services.some(
        (s: { resource: string; enabled: boolean; kind: string }) =>
          s.resource === "fieldwork-coffee" && s.enabled && s.kind === "json",
      )
    )
      return finish(403);
    if (usage) {
      const response = await fetch("http://127.0.0.1:3105/metrics.json", {
        redirect: "error",
        signal: AbortSignal.timeout(2000),
      });
      if (!response.ok) return finish(503);
      const {
        cpu,
        memory,
        requests_per_second: rate,
        latency_ms: latency,
        error_rate: errors,
      } = await response.json();
      if (
        ![cpu, memory, rate, latency, errors].every(
          (n) => Number.isFinite(n) && n >= 0,
        ) ||
        Math.max(cpu, memory, errors) > 1
      )
        return finish(502);
      return finish(
        200,
        JSON.stringify({
          cpu,
          memory,
          rate,
          latency,
          errors,
          rss: (memory * totalmem()) / 1048576,
          time: Date.now(),
        }),
      );
    }
    const report = await readFile(
      resolve("../reports/coffee-shop/live.json"),
      "utf8",
    );
    finish(200, report);
  } catch (e) {
    if ((e as NodeJS.ErrnoException).code === "ENOENT")
      return finish(200, "null");
    finish(503);
  }
};
