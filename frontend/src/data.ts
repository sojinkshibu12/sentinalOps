import Keycloak from "keycloak-js";
import { fetchEventSource } from "@microsoft/fetch-event-source";

export type Point = {
  time: number;
  availability?: number;
  cpu?: number;
  memory?: number;
  traffic?: number;
  errors?: number;
  latency?: number;
  anomalies: number;
  samples: number;
  score?: number;
};
export type Service = Partial<Point> & {
  resource: string;
  name: string;
  observed?: string;
  anomaly?: boolean;
  model?: string;
  threshold?: number;
  signals?: string;
  kind?: string;
  enabled?: boolean;
  version?: number;
};
export type Incident = {
  incidentId: string;
  resourceId: string;
  severity: string;
  status: string;
  ruleId: string;
  openedAt: string;
  version: number;
  title?: string;
};
export type Advice = { problem: string; investigation: string };
export type Reading = {
  score: number;
  observed_at: string;
  anomaly: boolean;
  threshold?: number;
  model_version?: string;
  problems?: string[];
  error_rate?: number;
  latency_ms?: number;
  cpu?: number;
  memory?: number;
  requests_per_second?: number;
};
export type Report = Incident & {
  explanation: string;
  guidance: { steps: string[]; recommendations?: Advice[] };
  history: {
    action: string;
    actor: string;
    recordedAt: string;
    note?: string;
    helpful?: boolean;
    problem?: string;
  }[];
  evidence: {
    type: string;
    hypothesis?: string;
    ranking?: {
      source: string;
      path: string[];
      leadSeconds: number;
      score: number;
    }[];
    windows?: Reading[];
  }[];
};
export type Snapshot = {
  services: Service[];
  series: Point[];
  incidents: Incident[];
  counts: { open: number; acknowledged: number; resolved: number };
};
export const empty: Snapshot = {
  services: [],
  series: [],
  incidents: [],
  counts: { open: 0, acknowledged: 0, resolved: 0 },
};
const realm =
  sessionStorage.getItem("realm") === "sentinelops-lab"
    ? "sentinelops-lab"
    : "sentinelops";
export const kc = new Keycloak({
  url: import.meta.env.VITE_KEYCLOAK_URL || "http://127.0.0.1:8180",
  realm,
  clientId: "sentinelops-web",
});
const redirectUri = location.origin + "/";
export function login(selected: string) {
  sessionStorage.setItem("realm", selected);
  location.assign("/?signin");
}
export async function init() {
  if (!sessionStorage.getItem("realm")) return;
  const ok = await kc.init({
    pkceMethod: "S256",
    checkLoginIframe: false,
    redirectUri,
    responseMode: "query",
  });
  if (!ok) await kc.login({ redirectUri });
  if (ok) history.replaceState(null, "", redirectUri);
}
export function logout() {
  sessionStorage.removeItem("realm");
  if (kc.authenticated) void kc.logout({ redirectUri });
  else location.assign("/");
}
async function auth() {
  try {
    await kc.updateToken(30);
  } catch {
    throw Error("Session expired. Sign out and sign in again.");
  }
  return { Authorization: "Bearer " + kc.token };
}
export async function api<T>(path: string, body?: unknown): Promise<T> {
  const res = await fetch("/api/v1/" + path, {
    headers: { ...(await auth()), "Content-Type": "application/json" },
    method: body ? "POST" : "GET",
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok)
    throw Error(
      res.status === 409
        ? "Record changed or already exists. Refresh and try again."
        : res.status === 403
          ? "Your role cannot perform this action."
          : "Request failed (" +
            res.status +
            "). Check the API and your session.",
    );
  return res.json();
}
export async function pages<T>(path: string) {
  const items: T[] = [];
  let cursor: string | undefined;
  do {
    const page: { items: T[]; nextCursor?: string } = await api(
      path +
        "?limit=100" +
        (cursor ? "&cursor=" + encodeURIComponent(cursor) : ""),
    );
    items.push(...page.items);
    cursor = page.nextCursor;
  } while (cursor);
  return items;
}
export async function snapshot(
  hours: number,
  resource: string,
  adminOnly: boolean,
  projects: boolean,
): Promise<Snapshot> {
  if (adminOnly) {
    const sources = await pages<{ name: string; resourceId: string }>(
      "sources",
    );
    const connected = projects
      ? new Set(
          (
            await api<{ items: { resource: string; kind: string }[] }>(
              "monitors",
            )
          ).items
            .filter((m) => m.kind !== "resources")
            .map((m) => m.resource),
        )
      : null;
    return {
      ...empty,
      services: sources
        .filter((s) => !connected || connected.has(s.resourceId))
        .map((s) => ({ resource: s.resourceId, name: s.name })),
    };
  }
  const [metrics, rows] = await Promise.all([
    api<Pick<Snapshot, "services" | "series"> & { scope?: string }>(
      "monitoring?scope=" +
        (projects ? "projects" : "all") +
        "&hours=" +
        hours +
        "&resource=" +
        encodeURIComponent(resource),
    ),
    pages<Incident>("incidents"),
  ]);
  if (projects && metrics.scope !== "projects")
    throw Error(
      "Restart the incident service to enable project monitoring. All services is still available.",
    );
  const visible = new Set(metrics.services.map((s) => s.resource));
  const incidents = rows.filter((i) => visible.has(i.resourceId));
  const counts = {
    open: incidents.filter((i) => i.status === "OPEN").length,
    acknowledged: incidents.filter((i) => i.status === "ACKNOWLEDGED").length,
    resolved: incidents.filter((i) => i.status === "RESOLVED").length,
  };
  return { ...metrics, incidents, counts };
}
export async function watch(
  signal: AbortSignal,
  refresh: () => void,
  state: (s: string) => void,
) {
  let revision = "";
  while (!signal.aborted) {
    try {
      await fetchEventSource("/api/v1/events", {
        signal,
        headers: await auth(),
        openWhenHidden: true,
        async onopen(response) {
          if (
            !response.ok ||
            !response.headers
              .get("content-type")
              ?.startsWith("text/event-stream")
          )
            throw Error();
          state("Live");
        },
        onmessage(message) {
          if (message.event === "revision" && message.data !== revision) {
            revision = message.data;
            refresh();
          }
        },
        onerror(err) {
          throw err;
        },
      });
    } catch {
      if (signal.aborted) return;
      state("Reconnecting");
      await new Promise((resolve) => setTimeout(resolve, 5000));
    }
  }
}
