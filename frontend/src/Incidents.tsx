import { WhyFlagged, guide } from "./Detection";
import { useEffect, useRef, useState } from "react";
import {
  ArrowRight,
  ChevronRight,
  X,
  GitFork,
  ListChecks,
  History,
  ThumbsUp,
  ThumbsDown,
  Check,
  ShieldCheck,
} from "lucide-react";
import { api, type Incident, type Report } from "./data";
import { sampleReport } from "./demo";

export const title = (i: Incident) =>
  i.title ??
  (i.ruleId === "cpu-high"
    ? "High CPU utilization"
    : i.ruleId === "persistent-anomaly"
      ? "Repeated unusual readings"
      : i.ruleId.replaceAll("-", " "));
export function age(iso: string) {
  const minutes = Math.floor((Date.now() - Date.parse(iso)) / 60000);
  return minutes < 1
    ? "Just now"
    : minutes < 60
      ? minutes + " min ago"
      : minutes < 1440
        ? Math.floor(minutes / 60) + " hr ago"
        : Math.floor(minutes / 1440) + " days ago";
}
export function Tag({ label }: { label: string }) {
  return (
    <span className={"tag " + label}>
      <b />
      {label.charAt(0) + label.slice(1).toLowerCase()}
    </span>
  );
}
export function IncidentList({
  rows,
  open,
  view,
}: {
  rows: Incident[];
  open: (i: Incident) => void;
  view?: () => void;
}) {
  return (
    <section className="panel table">
      {view && (
        <div className="chartHead">
          <h3>
            Active incidents <span className="count">{rows.length}</span>
          </h3>
          <button className="link" onClick={view}>
            View all <ArrowRight size={15} />
          </button>
        </div>
      )}
      {rows.length ? (
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Incident</th>
                <th>Service</th>
                <th>Severity</th>
                <th>Status</th>
                <th>Opened</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {rows.slice(0, view ? 5 : undefined).map((i) => (
                <tr key={i.incidentId} onClick={() => open(i)}>
                  <td>
                    <button className="rowtitle">{title(i)}</button>
                  </td>
                  <td>
                    <code>{i.resourceId}</code>
                  </td>
                  <td>
                    <Tag label={i.severity} />
                  </td>
                  <td>
                    <Tag label={i.status} />
                  </td>
                  <td title={i.openedAt}>{age(i.openedAt)}</td>
                  <td>
                    <ChevronRight size={16} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="empty">No matching incidents</div>
      )}
    </section>
  );
}
type Props = {
  item: Incident;
  demo: boolean;
  write: boolean;
  close: () => void;
  refresh: () => void;
  change: (i: Incident) => void;
};
export function Detail({ item, demo, write, close, refresh, change }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [report, set] = useState<Report | null>(
    demo ? sampleReport(item) : null,
  );
  const [busy, setBusy] = useState(false),
    [note, setNote] = useState(""),
    [error, setError] = useState(""),
    [retry, reload] = useState(0);
  const path = "incidents/" + item.incidentId;
  useEffect(() => {
    const el = dialog.current!;
    el.showModal();
    return () => el.close();
  }, []);
  useEffect(() => {
    let active = true;
    if (!demo)
      api<Report>(path)
        .then((r) => {
          if (active) set(r);
        })
        .catch((e) => {
          if (active) setError(e.message);
        });
    return () => {
      active = false;
    };
  }, [demo, item.version, retry, path]);
  async function submit(
    action: "ack" | "resolve" | "feedback",
    problem?: string,
    helpful?: boolean,
  ) {
    if (!report || busy) return;
    setBusy(true);
    setError("");
    try {
      if (demo) {
        const status =
          action === "ack"
            ? "ACKNOWLEDGED"
            : action === "resolve"
              ? "RESOLVED"
              : report.status;
        const next = {
          ...report,
          status,
          version: report.version + 1,
          history: [
            ...report.history,
            {
              action: action === "feedback" ? "FEEDBACK" : status,
              recordedAt: new Date().toISOString(),
              actor: "Demo operator",
              note,
              helpful,
              problem,
            },
          ],
        };
        set(next);
        change(next);
      } else {
        await api(path + "/" + action, {
          expectedVersion: report.version,
          note: action === "resolve" ? note.trim() : undefined,
          problem,
          helpful,
        });
        set(await api<Report>(path));
        refresh();
      }
      if (action === "resolve") setNote("");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const rca = report?.evidence.find((e) => e.type === "rca.result.v1");
  return (
    <dialog
      className="drawer"
      ref={dialog}
      onCancel={close}
      onClick={(e) => {
        if (e.target === dialog.current) close();
      }}
    >
      <div className="detail">
        <div className="between">
          <span className="eyebrow">
            Incident · {item.incidentId.slice(0, 8)}
          </span>
          <button aria-label="Close incident" className="icon" onClick={close}>
            <X />
          </button>
        </div>
        <h2>{title(item)}</h2>
        <div className="inline">
          <Tag label={item.severity} />
          <Tag label={report?.status ?? item.status} />
          <code>{item.resourceId}</code>
        </div>
        {error && (
          <p role="alert">
            {error}{" "}
            <button
              className="link"
              onClick={() => {
                reload((n) => n + 1);
                setError("");
              }}
            >
              Reload
            </button>
          </p>
        )}
        {report ? (
          <>
            <WhyFlagged report={report} />
            <h3>
              <GitFork />
              Root cause analysis
            </h3>
            <p>
              {rca?.hypothesis ??
                "No dependency analysis is available yet. Start with the recorded readings and checks below."}
            </p>
            {!!rca?.ranking?.length && (
              <p className="hint">
                These are possible causes, ranked by timing and service
                connections. Confirm the cause in logs or traces.
              </p>
            )}
            {rca?.ranking?.map((entry, i) => (
              <div key={entry.source} className="rank">
                <strong>
                  {i + 1}. {entry.source}
                </strong>
                <p>
                  {entry.leadSeconds === 0
                    ? "Flagged at the same time as the affected service."
                    : `Flagged ${Math.abs(entry.leadSeconds)} seconds ${entry.leadSeconds > 0 ? "before" : "after"} the affected service.`}
                </p>
                {entry.path.length > 1 && (
                  <p>Dependency path · {entry.path.join(" → ")}</p>
                )}
              </div>
            ))}
            <h3>
              <ListChecks />
              Recommendations
            </h3>
            {report.guidance.recommendations?.map((a) => (
              <div className="rank" key={a.problem}>
                <strong>{guide(a.problem).label}</strong>
                <p>
                  <b>Check first</b> · {guide(a.problem).check}
                </p>
                <p>
                  <b>Verify recovery</b> · {guide(a.problem).verify}
                </p>
                <details>
                  <summary>Original recommendation</summary>
                  <p>{a.investigation}</p>
                </details>
                {write && (
                  <div className="inline feedback">
                    Helpful?{" "}
                    {[true, false].map((y) => (
                      <button
                        key={String(y)}
                        disabled={busy}
                        aria-label={y ? "Helpful" : "Not helpful"}
                        onClick={() => submit("feedback", a.problem, y)}
                      >
                        {y ? <ThumbsUp /> : <ThumbsDown />}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )) ?? report.guidance.steps.map((s) => <p key={s}>{s}</p>)}
            <p className="hint">
              These are suggested checks. No changes run automatically. Confirm
              recovery before resolving the incident.
            </p>
            <h3>
              <History />
              History
            </h3>
            {report.history.map((h, i) => (
              <p key={i} className="event">
                {h.action === "RCA_ADDED"
                  ? "Dependency analysis added"
                  : h.action.replaceAll("_", " ")}{" "}
                {h.problem && " · " + guide(h.problem).label}
                {h.helpful != null &&
                  (h.helpful ? "· Helpful" : "· Not helpful")}
                <small>
                  {new Date(h.recordedAt).toLocaleString()} · {h.actor}
                </small>
                {h.note}
              </p>
            ))}
            <div className="actions">
              {!write ? (
                <span>Read-only access</span>
              ) : report.status === "OPEN" ? (
                <button
                  className="primary"
                  disabled={busy}
                  onClick={() => submit("ack")}
                >
                  <ShieldCheck />
                  Acknowledge incident
                </button>
              ) : report.status === "ACKNOWLEDGED" ? (
                <>
                  <textarea
                    aria-label="Resolution note"
                    value={note}
                    onChange={(e) => setNote(e.target.value)}
                    placeholder="Describe how recovery was verified"
                    maxLength={2000}
                  />
                  <button
                    className="primary"
                    disabled={busy || !note.trim()}
                    onClick={() => submit("resolve")}
                  >
                    <Check />
                    Resolve incident
                  </button>
                </>
              ) : (
                <Tag label="RESOLVED" />
              )}
            </div>
          </>
        ) : (
          !error && <p>Loading evidence…</p>
        )}
      </div>
    </dialog>
  );
}
