import { api } from "./data";
import { useState, useEffect } from "react";

type Counts = Record<string, number>;
type Run = {
  started: string;
  ended?: string;
  updated?: string;
  status?: string;
  target?: number;
  paused?: boolean;
  shopping?: number;
  metrics?: {
    requests_per_second: number;
    latency_ms: number;
    error_rate: number;
    cpu: number;
    memory: number;
  };
  totals: Counts;
  phases: { name: string; counts: Counts }[];
};

function validCounts(value: unknown): value is Counts {
  return (
    !!value &&
    typeof value === "object" &&
    !Array.isArray(value) &&
    Object.values(value).every((n) => Number.isSafeInteger(n) && n >= 0)
  );
}

function parseRun(text: string): Run {
  const data = JSON.parse(text);
  if (
    !Number.isFinite(Date.parse(data.started)) ||
    !Number.isFinite(Date.parse(data.ended ?? data.updated)) ||
    !validCounts(data.totals) ||
    !Array.isArray(data.phases) ||
    data.phases.length < 1 ||
    data.phases.length > 10 ||
    !data.phases.every(
      (p: Run["phases"][number]) =>
        typeof p.name === "string" && validCounts(p.counts),
    )
  )
    throw Error();
  return data;
}

export function ShopReport() {
  const [archive, show] = useState<Run | null>(null);
  const [live, update] = useState<Run | null>(null);
  const [offline, disconnect] = useState(false);
  const run = archive ?? live;
  useEffect(() => {
    if (archive) return;
    let active = true;
    let timer: number;
    async function poll() {
      try {
        const result = await api<Run | null>("demo/coffee-shop/live");
        if (active) {
          update(result ? parseRun(JSON.stringify(result)) : null);
          disconnect(false);
        }
      } catch {
        if (active) disconnect(true);
      } finally {
        if (active) timer = window.setTimeout(poll, 2000);
      }
    }
    void poll();
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [archive]);
  const stale =
    run?.status === "running" &&
    Date.now() - Date.parse(run.updated ?? "") > 12000;
  const [error, fail] = useState(false);
  return (
    <section className="panel box">
      <h3>Shopping simulation</h3>
      {archive ? (
        <button className="secondary" onClick={() => show(null)}>
          Return to live view
        </button>
      ) : offline ? (
        <p>
          Live feed unavailable. Check the local incident service and project
          connection.
        </p>
      ) : !run ? (
        <p>
          Start <code>./scripts/simulate-shop.sh</code> to see live shopping
          activity.
        </p>
      ) : null}
      {run && (
        <>
          <p role="status">
            {archive
              ? "Saved report"
              : offline || stale
                ? "Last reading"
                : run.paused
                  ? "Paused for system load"
                  : run.status === "running"
                    ? "Live · updates every 2 seconds"
                    : run.status === "stopped"
                      ? "Stopped"
                      : "Completed"}{" "}
            · {run.totals.visits ?? 0}
            {run.target ? " / " + run.target : ""} visitors ·{" "}
            {run.shopping ?? 0} shopping now · {run.totals.orders ?? 0} orders ·
            ${((run.totals.sales_cents ?? 0) / 100).toFixed(2)} demo sales
          </p>
          {run.target && (
            <progress
              aria-label="Visitors"
              style={{ width: "100%", accentColor: "#009e89" }}
              max={run.target}
              value={run.totals.visits ?? 0}
            />
          )}
          {run.metrics && (
            <p>
              Shop · last 30 seconds ·{" "}
              {run.metrics.requests_per_second.toFixed(2)} req/s ·{" "}
              {run.metrics.latency_ms.toFixed(1)} ms p95 ·{" "}
              {(run.metrics.error_rate * 100).toFixed(1)}% errors ·{" "}
              {(run.metrics.cpu * 100).toFixed(2)}% CPU ·{" "}
              {(run.metrics.memory * 100).toFixed(2)}% memory
            </p>
          )}
          <p>
            {run.totals.requests ?? 0} requests · {run.totals.comparisons ?? 0}{" "}
            comparisons · {run.totals.quantity_changes ?? 0} quantity changes ·{" "}
            {run.totals.removals ?? 0} removals · {run.totals.return_views ?? 0}{" "}
            return views
          </p>
        </>
      )}
      <details>
        <summary>Open a saved report</summary>
        <input
          type="file"
          accept=".json"
          aria-label="Shopping simulation report"
          onChange={async (e) => {
            const file = e.currentTarget.files?.[0];
            if (!file) return;
            try {
              if (file.size > 100000) throw Error();
              show(parseRun(await file.text()));
              fail(false);
            } catch {
              show(null);
              fail(true);
            }
          }}
        />
      </details>
      {error && (
        <p role="alert">Choose a valid coffee shop simulation report.</p>
      )}
      {run && (
        <>
          <p>
            {new Date(run.started).toLocaleString()} –{" "}
            {new Date(run.ended ?? run.updated ?? "").toLocaleTimeString()}{" "}
            (local)
          </p>
          <div className="scroll">
            <table aria-label="Simulated orders">
              <thead>
                <tr>
                  <th>Phase</th>
                  <th>Visits</th>
                  <th>Carts</th>
                  <th>Abandoned</th>
                  <th>Unfinished</th>
                  <th>Orders</th>
                  <th>Demo sales</th>
                  <th>Failed requests</th>
                </tr>
              </thead>
              <tbody>
                {[...run.phases, { name: "Total", counts: run.totals }].map(
                  ({ name, counts: c }, i) => (
                    <tr key={i}>
                      <td>{name}</td>
                      <td>{c.visits ?? 0}</td>
                      <td>{c.carts ?? 0}</td>
                      <td>{c.abandoned ?? 0}</td>
                      <td>{c.unfinished ?? 0}</td>
                      <td>{c.orders ?? 0}</td>
                      <td>
                        {((c.sales_cents ?? 0) / 100).toLocaleString("en-US", {
                          style: "currency",
                          currency: "USD",
                        })}
                      </td>
                      <td>{c.failed_requests ?? 0}</td>
                    </tr>
                  ),
                )}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}
