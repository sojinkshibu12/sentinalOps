import type { Reading, Report, Service } from "./data";

type Guide = { label: string; check: string; verify: string };
const guides: Record<string, Guide> = {
  "high-error-rate": {
    label: "Requests are failing",
    check:
      "Find the failing URL and HTTP status in the request logs. Check whether the failures started after a release or a dependency outage.",
    verify:
      "Retry a read-only request and confirm the error rate returns to its usual range.",
  },
  latency: {
    label: "Slow responses",
    check:
      "Open a slow request trace. Compare time spent in the application, database and downstream services.",
    verify:
      "Repeat the same request and check that response times stay near their usual level.",
  },
  "high-cpu": {
    label: "High CPU usage",
    check:
      "Compare request volume with CPU at the same time. If traffic stayed steady, identify the busiest process or background job.",
    verify:
      "Check that CPU falls as work completes and requests respond on time.",
  },
  "high-memory": {
    label: "High memory usage",
    check:
      "Compare memory before and after the traffic peak. If usage keeps climbing, inspect retained objects and cache growth.",
    verify:
      "Check that memory stabilizes under similar traffic without repeated restarts.",
  },
  "database-latency": {
    label: "Database delays",
    check:
      "Compare slow queries, lock waits and available connections at the incident time. Look for requests waiting for a connection.",
    verify:
      "Confirm that queries finish on time and requests can obtain connections again.",
  },
  "kafka-consumer-lag": {
    label: "Messages are waiting",
    check:
      "Find the partitions with the largest backlog. Compare incoming messages per second with the number processed.",
    verify:
      "Check that the backlog shrinks while new messages continue arriving.",
  },
  "pod-restarts": {
    label: "Containers restarted",
    check:
      "Check the previous container logs and termination reason. Look for memory limits or failed health checks.",
    verify:
      "Confirm the restart count stops increasing and the service passes its health check.",
  },
  unclassified: {
    label: "Unusual behavior",
    check:
      "Compare traffic, errors, response time, CPU and memory with a healthy period. Check recent releases and scheduled jobs before deciding whether users were affected.",
    verify:
      "Confirm the service works and later readings return to their usual range.",
  },
};
export function guide(key: string): Guide {
  return (
    guides[key] ?? { ...guides.unclassified, label: key.replaceAll("-", " ") }
  );
}
const percent = (n: number) => Number((n * 100).toFixed(2)) + "%";
const number = (n: number) => Number(n.toFixed(2)).toLocaleString();
const isRule = (w: Reading) =>
  w.model_version === "rules-v1" ||
  !!(w.model_version?.startsWith("endpoint-v") && w.problems?.length);
export function detector(model?: string) {
  if (model === "rules-v1") return "Fixed rules";
  if (model?.startsWith("endpoint-v"))
    return "Isolation Forest " + model.slice(9);
  return model === "v1" ? "Isolation Forest v1" : (model ?? "Waiting for data");
}
function measurements(w: Reading) {
  const fields: Record<string, string | undefined> = {
    "high-error-rate":
      w.error_rate != null ? "Errors " + percent(w.error_rate) : undefined,
    latency:
      w.latency_ms != null
        ? "Response time " + number(w.latency_ms) + " ms"
        : undefined,
    "high-cpu": w.cpu != null ? "CPU " + percent(w.cpu) : undefined,
    "high-memory": w.memory != null ? "Memory " + percent(w.memory) : undefined,
    traffic:
      w.requests_per_second != null
        ? number(w.requests_per_second) + " requests/s"
        : undefined,
  };
  return Array.from(new Set([...(w.problems ?? []), ...Object.keys(fields)]))
    .map((k) => fields[k])
    .filter(Boolean)
    .join(" · ");
}
export function scoreText(w: Reading) {
  if (isRule(w))
    return w.anomaly ? "Fixed rule triggered" : "Within fixed limits";
  if (!w.model_version) return "Score " + w.score.toFixed(3);
  if (w.threshold == null) return "Score " + w.score.toFixed(3);
  const decimals = w.score.toFixed(3) === w.threshold.toFixed(3) ? 6 : 3;
  return (
    "Score " +
    w.score.toFixed(decimals) +
    " · Alert threshold " +
    w.threshold.toFixed(decimals)
  );
}
export function latest(s: Service): Reading {
  return {
    score: s.score ?? 0,
    threshold: s.threshold,
    anomaly: !!s.anomaly,
    observed_at: s.observed ?? "",
    model_version: s.model,
    problems: s.signals?.split(",") ?? [],
    cpu: s.cpu,
    memory: s.memory,
    error_rate: s.errors,
    latency_ms: s.latency,
    requests_per_second: s.traffic,
  };
}
export function DetectionSummary({ service: s }: { service: Service }) {
  const w = latest(s);
  const message =
    s.enabled === false
      ? "Monitoring is paused."
      : !s.observed
        ? "Waiting for the first check."
        : Date.now() - Date.parse(s.observed) > 120000
          ? "No recent checks. Verify that the collector can reach this service."
          : s.anomaly == null
            ? "Some measurements are missing. This check does not count toward an incident."
            : null;
  const problem = w.problems?.[0];
  return (
    <section className="panel box detection">
      <h3>
        {message
          ? "Monitoring status"
          : s.anomaly
            ? "Latest check needs attention"
            : "Latest check was normal"}
      </h3>
      {message ? (
        <p>{message}</p>
      ) : (
        <>
          <p>
            {detector(w.model_version)} · {scoreText(w)}
          </p>
          {s.anomaly && (
            <>
              <strong>
                {problem
                  ? guide(problem).label
                  : isRule(w)
                    ? "A metric crossed a fixed limit"
                    : "The readings differ from the learned pattern."}
              </strong>
              <p>{guide(problem ?? "unclassified").check}</p>
            </>
          )}
          <p className="hint">
            One unusual check is a warning. SentinelOps opens an incident when
            at least two of the last three valid checks are unusual.
          </p>
        </>
      )}
    </section>
  );
}
export function WhyFlagged({ report }: { report: Report }) {
  const windows = report.evidence
    .flatMap((e) => e.windows ?? [])
    .sort((a, b) => Date.parse(a.observed_at) - Date.parse(b.observed_at));
  const flagged = windows.filter((w) => w.anomaly);
  const signals = [...new Set(flagged.flatMap((w) => w.problems ?? []))];
  const modelOnly = flagged.some((w) => w.model_version && !isRule(w));
  return (
    <>
      <div className="detectionReason">
        <strong>Why this incident opened</strong>
        <p>
          {windows.length === 3 && report.ruleId === "persistent-anomaly"
            ? `${flagged.length} of the last 3 valid checks were unusual. Two are enough to open an incident.`
            : report.explanation}
        </p>
        {signals.length > 0 && (
          <p>
            <b>Observed signs</b> ·{" "}
            {signals.map((k) => guide(k).label).join(" · ")}
          </p>
        )}
        {modelOnly && (
          <p>
            The model flagged a pattern that differed from its training data. A
            score at or above the threshold triggers a warning. The score
            measures how unusual the reading is, not the chance of failure.
          </p>
        )}
      </div>
      {windows.length > 0 && (
        <>
          <h3>Readings at the time</h3>
          {windows.map((w) => (
            <div
              key={w.observed_at}
              className={"reading" + (w.anomaly ? " flagged" : "")}
            >
              <div className="between">
                <time dateTime={w.observed_at}>
                  {new Date(w.observed_at).toLocaleString()}
                </time>
                <b>{w.anomaly ? "Flagged" : "Normal"}</b>
              </div>
              <div>{measurements(w)}</div>
              <small>{scoreText(w)}</small>
            </div>
          ))}
        </>
      )}
    </>
  );
}
