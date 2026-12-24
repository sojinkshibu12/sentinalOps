import { useEffect, useState } from "react";
import { api, pages } from "./data";

type Monitor = {
  id: string;
  resource: string;
  kind: string;
  url?: string;
  enabled: boolean;
  version: number;
  requested: boolean;
  fresh: number;
  observed?: string;
  outcome?: string;
  latency?: string;
  cpu?: string;
  memory?: string;
  score?: string;
  threshold?: number;
  anomaly?: string;
};
type Source = { sourceId: string; resourceId: string };
type List = { items: Monitor[]; origins: string; publicHttps: boolean };
const pct = (value?: string) =>
  value == null ? "—" : (Number(value) * 100).toFixed(1) + "%";

export function Endpoints({
  tick,
  projects,
  onConnected,
}: {
  tick: number;
  projects: boolean;
  onConnected: () => void;
}) {
  const [list, setList] = useState<List>(),
    [sources, setSources] = useState<Source[]>([]);
  const [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [revision, refresh] = useState(0);
  const [source, setSource] = useState(""),
    [notice, setNotice] = useState("");
  const [kind, setKind] = useState("http");
  useEffect(() => {
    let active = true;
    const load = () =>
      api<List>("monitors")
        .then((data) => {
          if (active) setList(data);
        })
        .catch((e) => {
          if (active) setError(e.message);
        });
    void pages<Source>("sources")
      .then((data) => {
        if (active) setSources(data);
      })
      .catch((e) => {
        if (active) setError(e.message);
      });
    void load();
    const timer = setInterval(load, 15000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [tick, revision]);
  async function send(path: string, body: unknown = {}) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await api("monitors" + path, body);
      if (!path || path === "/projects") {
        setNotice(
          "Connected. The first check should appear within 30 seconds.",
        );
        setSource("");
        onConnected();
      }
      refresh((n) => n + 1);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const available = sources.filter(
    (s) =>
      s.resourceId !== "grafana" &&
      !list?.items.some((m) => m.id === s.sourceId),
  );
  const displayed =
    list?.items.filter((m) => !projects || m.kind !== "resources") ?? [];
  return (
    <section className="panel box monitors">
      <h2>Endpoint monitoring</h2>
      <p>
        Connect a live storefront, API or application you have permission to
        monitor. Use a read-only URL that returns a successful response without
        signing in.
      </p>
      {list && (
        <>
          <form
            className="inline"
            key={revision}
            onSubmit={(e) => {
              e.preventDefault();
              const values = Object.fromEntries(new FormData(e.currentTarget));
              const url = String(values.url).trim();
              const publicSite =
                list.publicHttps &&
                /^https:\/\/[a-zA-Z0-9.-]+[.][a-zA-Z]{2,63}(:443)?(\/|$)/.test(
                  url,
                );
              if (
                (!publicSite &&
                  !list.origins
                    .split(",")
                    .includes(url.match(/^https?:\/\/[^/?#]+/)?.[0] ?? "")) ||
                /[?#@\\]/.test(url)
              ) {
                setError(
                  "Use a supported origin without credentials, query or fragment. See allowed origins below.",
                );
                return;
              }
              if (source) {
                void send("", { sourceId: source, kind, url });
                return;
              }
              const name = String(values.name).trim();
              const resourceId = name
                .toLowerCase()
                .replace(/[^a-z0-9]+/g, "-")
                .replace(/^-|-$/g, "");
              if (!resourceId) {
                setError(
                  "Use a project name that includes letters A–Z or numbers.",
                );
                return;
              }
              void send("/projects", {
                source: { name, resourceId },
                kind,
                url,
              });
            }}
          >
            <select
              aria-label="Registered service"
              value={source}
              onChange={(e) => setSource(e.target.value)}
            >
              <option value="">New project</option>
              {available.map((s) => (
                <option key={s.sourceId} value={s.sourceId}>
                  {s.resourceId}
                </option>
              ))}
            </select>
            {!source && (
              <input
                aria-label="Project name"
                name="name"
                required
                maxLength={120}
                placeholder="Project name, e.g. Acme Shop"
              />
            )}
            <select
              name="kind"
              aria-label="Measurement type"
              value={kind}
              onChange={(e) => setKind(e.target.value)}
            >
              <option value="http">HTTP health</option>
              <option value="json">JSON metrics</option>
            </select>
            <input
              name="url"
              type="url"
              aria-label="Endpoint URL"
              required
              maxLength={1024}
              placeholder="https://shop.example.com/health"
            />
            <button className="primary" disabled={busy}>
              Connect
            </button>
          </form>
          <p>
            {kind === "http"
              ? "Checks availability and response time every 30 seconds. Use the final URL after redirects. Only 2xx responses succeed."
              : "Return numeric cpu, memory and error_rate (0–1), latency_ms and requests_per_second."}
          </p>
          <details>
            <summary>Allowed origins</summary>
            <p>
              {list.publicHttps &&
                "Public HTTPS domains on port 443 with an IPv4 address. "}
              Additional origins include {list.origins || "none"}.
            </p>
            Set MONITOR_ORIGINS before starting the incident service for private
            endpoints.
          </details>
          <p>
            Rules run immediately. Each service learns its own baseline after 60
            healthy readings. Retraining needs 10 new healthy readings.
          </p>
        </>
      )}
      {notice && <p role="status">{notice}</p>}
      {error && <p role="alert">{error}</p>}
      {displayed.length > 0 && (
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Service</th>
                <th>Last check</th>
                <th>CPU / memory</th>
                <th>Latency</th>
                <th>Model</th>
                <th>New healthy</th>
                <th>Controls</th>
              </tr>
            </thead>
            <tbody>
              {displayed.map((m) => (
                <tr key={m.id}>
                  <td>
                    {m.resource}
                    <small>{m.url || "Local resources"}</small>
                  </td>
                  <td>
                    {!m.enabled
                      ? "Paused"
                      : m.observed &&
                          Date.now() - Date.parse(m.observed) > 120000
                        ? "Stale"
                        : m.outcome || "Waiting"}
                    {m.anomaly === "true" && " · Anomaly"}
                    <small>
                      {m.observed && new Date(m.observed).toLocaleTimeString()}
                    </small>
                  </td>
                  <td>
                    {pct(m.cpu)} / {pct(m.memory)}
                  </td>
                  <td>
                    {m.latency == null
                      ? "—"
                      : Math.round(Number(m.latency)) + " ms"}
                  </td>
                  <td>
                    {m.version ? "Forest v" + m.version : "Rules"}
                    {m.version > 0 && m.threshold != null && (
                      <small>
                        Score{" "}
                        {m.score == null ? "—" : Number(m.score).toFixed(3)} ·
                        Cutoff {m.threshold.toFixed(3)}
                      </small>
                    )}
                  </td>
                  <td>
                    {m.fresh} / {m.version ? 10 : 60}
                  </td>
                  <td>
                    <div className="inline">
                      <button
                        className="secondary"
                        disabled={busy}
                        onClick={() =>
                          send("/" + m.id + (m.enabled ? "/pause" : "/resume"))
                        }
                      >
                        {m.enabled ? "Pause" : "Resume"}
                      </button>
                      {m.version > 0 && (
                        <button
                          className="secondary"
                          disabled={
                            !m.enabled || busy || m.requested || m.fresh < 10
                          }
                          onClick={() => send("/" + m.id + "/train")}
                        >
                          {m.requested ? "Queued" : "Retrain"}
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
