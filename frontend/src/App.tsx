import { DetectionSummary, detector, latest, scoreText } from "./Detection";
import { ShopUsage } from "./ShopUsage";
import { Endpoints } from "./Endpoints";
import { useEffect, useRef, useState } from "react";
import {
  LayoutDashboard,
  Boxes,
  TriangleAlert,
  BrainCircuit,
  Settings,
  PanelLeft,
  Search,
  Bell,
  RefreshCw,
  Clock3,
  ChevronDown,
  ArrowRight,
  Activity,
  LogOut,
  X,
  Radio,
  Target,
  ScanLine,
  ChartNoAxesCombined,
  Timer,
  LockKeyhole,
  ChevronRight,
  Plus,
  ShieldCheck,
  Layers3,
} from "lucide-react";
import {
  api,
  empty,
  kc,
  login,
  logout,
  snapshot,
  watch,
  type Incident,
  type Snapshot,
} from "./data";
import { demoData, demoIncidents } from "./demo";
import { Card, Charts, fmt, Plot, Stats, TrafficHistory } from "./Charts";
import { age, Detail, IncidentList, Tag, title } from "./Incidents";

declare const __EVALUATION__: {
  metrics: Record<string, number>;
  threshold: number;
  test: { windows: number };
  passed: Record<string, boolean>;
};
const evaluation = __EVALUATION__,
  metrics = evaluation.metrics;
const sections = [
  ["Overview", LayoutDashboard, "System overview"],
  ["Services", Boxes, "Monitored services"],
  ["Incidents", TriangleAlert, "Incident management"],
  ["AI model", BrainCircuit, "AI model statistics"],
  ["Settings", Settings, "Settings"],
] as const;

function Brand() {
  return (
    <div className="brand">
      <svg viewBox="0 0 36 38" width="34" fill="none" aria-hidden>
        <path
          fill="#536afa"
          d="M18 1 34 7v11c0 9-8 15-16 19C10 33 2 27 2 18V7Z"
        />
        <path fill="#768aff" d="M18 1 2 7v11c0 9 8 15 16 19Z" />
        <path
          d="M6 19h6l3-8 5 15 3-9 2 2h5"
          stroke="white"
          strokeWidth="2.6"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
      SentinelOps
    </div>
  );
}
function Login({ error }: { error: boolean }) {
  const [tenant, choose] = useState("sentinelops");
  return (
    <main className="login">
      <Brand />
      <section className="panel">
        <LockKeyhole size={30} color="#5162ef" />
        <h1>Sign in to SentinelOps</h1>
        <p>Use your organization's Keycloak account.</p>
        {error && (
          <p role="alert">
            Unable to sign in. Check your Keycloak connection and try again.
          </p>
        )}
        <label>
          Workspace
          <select value={tenant} onChange={(e) => choose(e.target.value)}>
            <option value="sentinelops">SentinelOps</option>
            <option value="sentinelops-lab">SentinelOps Lab</option>
          </select>
        </label>
        <button className="primary" onClick={() => login(tenant)}>
          Continue with Keycloak <ArrowRight />
        </button>
        <a href="#overview">Explore demo workspace</a>
      </section>
    </main>
  );
}
function useRoute() {
  const [route, set] = useState(location.hash);
  useEffect(() => {
    const go = () => set(location.hash);
    window.addEventListener("hashchange", go);
    return () => window.removeEventListener("hashchange", go);
  }, []);
  return route;
}
function App({ authFailed = false }: { authFailed?: boolean }) {
  const route = useRoute();
  const demo = !kc.authenticated,
    admin = kc.hasRealmRole("Admin"),
    adminOnly =
      admin && !kc.hasRealmRole("Engineer") && !kc.hasRealmRole("Viewer");
  const canWrite = demo || kc.hasRealmRole("Engineer");
  const [projects, setProjects] = useState(true);
  const [hours, range] = useState(1),
    [resource, filter] = useState(""),
    [collapsed, collapse] = useState(false),
    [mobile, menu] = useState(false);
  const [utc, timezone] = useState(localStorage.getItem("utc") === "true");
  const [query, search] = useState(""),
    [severity, level] = useState("All"),
    [status, stage] = useState("All");
  const [data, setData] = useState<Snapshot>(empty),
    [demoRows, setDemo] = useState(demoIncidents);
  const [tick, bump] = useState(0),
    [busy, loading] = useState(false),
    [error, fail] = useState(""),
    [connection, state] = useState("Connecting");
  const [selected, select] = useState<Incident | null>(null),
    [notify, show] = useState(false),
    [register, add] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const index = sections.findIndex(
    ([name]) => "#" + name.toLowerCase().replace(" ", "-") === route,
  );
  const page = adminOnly && index !== 4 ? 1 : Math.max(index, 0);
  function go(n: number) {
    location.hash = sections[n][0].toLowerCase().replace(" ", "-");
    menu(false);
    show(false);
    search("");
    stage("All");
    level("All");
    filter("");
  }
  const refresh = () => bump((t) => t + 1);
  useEffect(() => {
    const stop = new AbortController();
    if (!demo && !adminOnly) void watch(stop.signal, refresh, state);
    return () => stop.abort();
  }, [demo, adminOnly]);
  useEffect(() => {
    let active = true;
    loading(true);
    const req = demo
      ? Promise.resolve(demoData(hours, resource, demoRows))
      : snapshot(hours, resource, adminOnly, projects);
    req
      .then((next) => {
        if (active) {
          setData(next);
          fail("");
        }
      })
      .catch((e) => {
        if (active) fail(e.message);
      })
      .finally(() => {
        if (active) loading(false);
      });
    return () => {
      active = false;
    };
  }, [demo, demoRows, adminOnly, hours, resource, tick, projects]);
  useEffect(() => {
    const keyboard = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key === "k") {
        e.preventDefault();
        input.current?.focus();
      }
      if (e.key === "Escape") {
        search("");
        show(false);
        menu(false);
      }
    };
    window.addEventListener("keydown", keyboard);
    return () => window.removeEventListener("keydown", keyboard);
  }, []);
  if (demo && (route === "#login" || (!route && authFailed)))
    return <Login error={authFailed} />;
  const active = data.incidents.filter((i) => i.status !== "RESOLVED");
  const matches = (s: string) =>
    s.toLowerCase().includes(query.trim().toLowerCase());
  const hits = data.incidents.filter((i) =>
    matches(title(i) + " " + i.resourceId + " " + i.incidentId),
  );
  const services = data.services.filter((s) =>
    matches(s.name + " " + s.resource),
  );
  const filtered = data.incidents.filter(
    (i) =>
      (severity === "All" || i.severity === severity) &&
      (status === "All" ||
        status === i.status ||
        (status === "Active" && i.status !== "RESOLVED")) &&
      (!resource || i.resourceId === resource),
  );
  const open = (i: Incident) => {
    select(i);
    show(false);
    search("");
  };
  const role = demo
    ? "Demo workspace"
    : adminOnly
      ? "Administrator"
      : canWrite
        ? "Engineer"
        : "Viewer";
  const username = demo
    ? "Demo user"
    : (kc.tokenParsed?.preferred_username ?? role);
  const pick = (
    <select
      aria-label="Filter by service"
      value={resource}
      onChange={(e) => filter(e.target.value)}
    >
      <option value="">All services</option>
      {data.services.map((s) => (
        <option key={s.resource}>{s.resource}</option>
      ))}
    </select>
  );
  const live = connection === "Live" && !error;
  const servicesWithData = data.services.filter((s) => s.observed);
  return (
    <div
      className={
        "shell " + (collapsed ? "collapsed " : "") + (mobile ? "mobile" : "")
      }
    >
      {mobile && (
        <button
          className="shade"
          aria-label="Close navigation"
          onClick={() => menu(false)}
        />
      )}
      <aside>
        <Brand />
        <div className="navLabel">Workspace</div>
        <nav>
          {sections.map(
            ([label, Icon], i) =>
              (!adminOnly || i === 1 || i === 4) && (
                <button
                  key={label}
                  className={page === i ? "chosen" : ""}
                  onClick={() => go(i)}
                  title={label}
                >
                  <Icon />
                  <span>{label}</span>
                  {i === 2 && active.length > 0 && <em>{active.length}</em>}
                </button>
              ),
          )}
        </nav>
        <div className="spacer" />
        <div className="workspace">
          <i>
            <Layers3 />
          </i>
          <div>
            <strong>{demo ? "Demo workspace" : kc.realm}</strong>
            <small>{demo ? "Sample data" : role}</small>
          </div>
        </div>
        <button
          className="profile"
          onClick={() => {
            if (demo) location.hash = "login";
            else go(4);
          }}
        >
          <span className="avatar">{username.slice(0, 2).toUpperCase()}</span>
          <div>
            <strong>{username}</strong>
            <small>{demo ? "Sign in to connect" : role}</small>
          </div>
          <ChevronRight size={16} />
        </button>
      </aside>
      <main className="work">
        <header>
          <button
            className="icon side"
            aria-label="Toggle navigation"
            onClick={() =>
              window.innerWidth <= 900 ? menu(!mobile) : collapse(!collapsed)
            }
          >
            <PanelLeft />
          </button>
          <div className="divider" />
          <div className="search">
            <Search size={18} />
            <input
              ref={input}
              value={query}
              placeholder="Search services, incidents…"
              onChange={(e) => {
                search(e.target.value);
                show(false);
              }}
              aria-label="Search services and incidents"
            />
            {query ? (
              <button
                className="icon"
                aria-label="Clear search"
                onClick={() => search("")}
              >
                <X />
              </button>
            ) : (
              <kbd>Ctrl K</kbd>
            )}
            {query.trim() && (
              <div className="popover">
                <h4>Search results</h4>
                {!hits.length && !services.length && <p>No results</p>}
                {services.slice(0, 5).map((s) => (
                  <button
                    key={s.resource}
                    onClick={() => {
                      go(1);
                      filter(s.resource);
                    }}
                  >
                    <Boxes />
                    {s.resource}
                  </button>
                ))}
                {hits.slice(0, 5).map((i) => (
                  <button key={i.incidentId} onClick={() => open(i)}>
                    <TriangleAlert />
                    {title(i)}
                  </button>
                ))}
              </div>
            )}
          </div>
          <div className="spacer" />
          <span className={"connection " + (!demo && live ? "green" : "")}>
            <b />
            {demo ? "Demo data" : adminOnly ? "Admin" : connection}
          </span>
          {!adminOnly && (
            <div className="notify">
              <button
                aria-label="Notifications"
                onClick={() => {
                  show(!notify);
                  search("");
                }}
                className="icon"
              >
                <Bell />
                {active.length > 0 && <b />}
              </button>
              {notify && (
                <div className="popover">
                  <h4>Active incidents</h4>
                  {active.slice(0, 6).map((i) => (
                    <button key={i.incidentId} onClick={() => open(i)}>
                      <Tag label={i.severity} />
                      {title(i)}
                    </button>
                  ))}
                  {!active.length && <p>No active incidents</p>}
                </div>
              )}
            </div>
          )}
          {demo ? (
            <a className="primary signin" href="#login">
              Sign in <ArrowRight />
            </a>
          ) : (
            <button
              className="icon"
              onClick={logout}
              title="Sign out"
              aria-label="Sign out"
            >
              <LogOut />
            </button>
          )}
        </header>
        <div className="content">
          {!demo && page !== 4 && (
            <div className="inline scope">
              <label htmlFor="monitoring-scope">Showing</label>
              <select
                id="monitoring-scope"
                value={projects ? "projects" : "all"}
                onChange={(e) => {
                  setProjects(e.target.value === "projects");
                  setData(empty);
                  filter("");
                  search("");
                  add(false);
                  select(null);
                  show(false);
                }}
              >
                <option value="projects">My projects</option>
                <option value="all">All services including SentinelOps</option>
              </select>
            </div>
          )}
          <div className="headline">
            <h1>{sections[page][2]}</h1>
            <div className="inline">
              {(page === 0 || page === 3) && (
                <label className="period">
                  <Clock3 />
                  <select
                    value={hours}
                    onChange={(e) => range(+e.target.value)}
                    aria-label="Time range"
                  >
                    <option value={1}>Last hour</option>
                    <option value={6}>Last 6 hours</option>
                    <option value={24}>Last 24 hours</option>
                  </select>
                  <ChevronDown />
                </label>
              )}
              {page === 1 && admin && !projects && (
                <button className="primary" onClick={() => add(!register)}>
                  <Plus />
                  Register service
                </button>
              )}
              {page !== 4 && (
                <button
                  className="secondary refresh"
                  disabled={busy}
                  onClick={refresh}
                  title="Refresh data"
                >
                  <RefreshCw className={busy ? "spin" : ""} />
                  Refresh
                </button>
              )}
            </div>
          </div>
          {error && (
            <p role="alert">
              {error} <button onClick={refresh}>Retry</button>
            </p>
          )}
          {!demo &&
            projects &&
            !admin &&
            !busy &&
            !error &&
            !data.services.length &&
            page !== 4 && (
              <section className="panel box">
                <h3>No projects connected</h3>
                <p>
                  Ask an Admin to connect your storefront, API or metrics URL in
                  Services. Choose All services to see SentinelOps itself.
                </p>
              </section>
            )}
          {page === 0 && (
            <>
              <Stats data={data} />
              {import.meta.env.DEV && !demo &&
                data.services.some(
                  (s) =>
                    s.resource === "fieldwork-coffee" &&
                    s.enabled &&
                    s.kind === "json",
                ) && <ShopUsage />}
              <Charts series={data.series} utc={utc} />
              <IncidentList
                rows={active}
                open={open}
                view={() => {
                  go(2);
                  stage("Active");
                }}
              />
            </>
          )}
          {page === 1 && (
            <>
              {admin && !demo && !register && (
                <Endpoints
                  tick={tick}
                  projects={projects}
                  onConnected={refresh}
                />
              )}
              {register && (
                <form
                  className="panel box inline"
                  onSubmit={async (e) => {
                    e.preventDefault();
                    try {
                      await api(
                        "sources",
                        Object.fromEntries(new FormData(e.currentTarget)),
                      );
                      add(false);
                      refresh();
                    } catch (err) {
                      fail((err as Error).message);
                    }
                  }}
                >
                  <input
                    name="name"
                    placeholder="Service name"
                    required
                    maxLength={120}
                  />
                  <input
                    name="resourceId"
                    placeholder="Resource ID"
                    pattern="[a-z0-9][a-z0-9._\-]{0,127}"
                    required
                  />
                  <button className="primary">Register</button>
                </form>
              )}
              {resource && (
                <div className="inline">
                  {pick}
                  <button className="link" onClick={() => filter("")}>
                    Clear filter
                  </button>
                </div>
              )}
              <section className="panel table scroll">
                {!data.services.length ? (
                  <div className="empty">
                    {projects && !demo
                      ? "No connected projects"
                      : "No registered services"}
                  </div>
                ) : (
                  <table>
                    <thead>
                      <tr>
                        <th>Service</th>
                        {adminOnly ? (
                          <th>Resource ID</th>
                        ) : (
                          <>
                            <th>Latest window</th>
                            <th>CPU</th>
                            <th>Memory</th>
                            <th>Req/s</th>
                            <th>Latency</th>
                            <th>Errors</th>
                            <th>Observed</th>
                          </>
                        )}
                      </tr>
                    </thead>
                    <tbody>
                      {data.services
                        .filter((s) => !resource || s.resource === resource)
                        .map((s) => (
                          <tr
                            key={s.resource}
                            onClick={() => filter(s.resource)}
                          >
                            <td>
                              <button className="rowtitle">{s.name}</button>
                            </td>
                            {adminOnly ? (
                              <td>{s.resource}</td>
                            ) : (
                              <>
                                <td>
                                  <Tag
                                    label={
                                      s.enabled === false
                                        ? "PAUSED"
                                        : !s.observed
                                          ? "NO DATA"
                                          : Date.now() -
                                                Date.parse(s.observed) >
                                              120000
                                            ? "STALE"
                                            : s.anomaly == null
                                              ? "PARTIAL"
                                              : s.anomaly
                                                ? "ANOMALY"
                                                : "NORMAL"
                                    }
                                  />
                                </td>
                                <td>{fmt(s.cpu)}</td>
                                <td>{fmt(s.memory)}</td>
                                <td>
                                  {s.traffic == null
                                    ? "—"
                                    : s.traffic.toFixed(2)}
                                </td>
                                <td>{fmt(s.latency, " ms")}</td>
                                <td>{fmt(s.errors)}</td>
                                <td>{s.observed ? age(s.observed) : "—"}</td>
                              </>
                            )}
                          </tr>
                        ))}
                    </tbody>
                  </table>
                )}
              </section>
              {resource && !adminOnly && (
                <>
                  {import.meta.env.DEV && !demo &&
                    resource === "fieldwork-coffee" &&
                    data.services.some(
                      (s) =>
                        s.resource === resource &&
                        s.enabled &&
                        s.kind === "json",
                    ) && <ShopUsage />}
                  {!demo &&
                    data.services
                      .filter((s) => s.resource === resource)
                      .map((s) => (
                        <DetectionSummary key={s.resource} service={s} />
                      ))}
                  <Charts series={data.series} utc={utc} />
                  <TrafficHistory series={data.series} utc={utc} />
                  <IncidentList
                    rows={active.filter((i) => i.resourceId === resource)}
                    open={open}
                    view={() => {
                      go(2);
                      filter(resource);
                    }}
                  />
                </>
              )}
            </>
          )}
          {page === 2 && (
            <>
              <div className="filters">
                {pick}
                <select
                  aria-label="Filter status"
                  value={status}
                  onChange={(e) => stage(e.target.value)}
                >
                  {["All", "Active", "OPEN", "ACKNOWLEDGED", "RESOLVED"].map(
                    (s) => (
                      <option key={s} value={s}>
                        {s === "All" ? "All statuses" : s}
                      </option>
                    ),
                  )}
                </select>
                <select
                  aria-label="Filter severity"
                  value={severity}
                  onChange={(e) => level(e.target.value)}
                >
                  {["All", "CRITICAL", "HIGH", "MEDIUM", "LOW"].map((s) => (
                    <option key={s} value={s}>
                      {s === "All" ? "All severities" : s}
                    </option>
                  ))}
                </select>
              </div>
              <IncidentList rows={filtered} open={open} />
            </>
          )}
          {page === 3 && projects && !demo && (
            <>
              <section className="panel">
                <div className="chartHead">
                  <h3>Average detection score</h3>
                  {pick}
                </div>
                <Plot series={data.series} fields={["score"]} utc={utc} />
              </section>
              <section className="panel box">
                <h3>Project models</h3>
                <p>
                  Fixed rules can flag problems immediately. After 60 healthy
                  checks, the model learns what is usual for this service. A
                  score at or above its threshold flags a check. A score of 0.8
                  does not mean an 80% chance of failure.
                </p>
                <div className="scroll">
                  <table>
                    <thead>
                      <tr>
                        <th>Project</th>
                        <th>Checks</th>
                        <th>Trained model</th>
                        <th>Latest check</th>
                        <th>Why</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.services
                        .filter((s) => !resource || resource === s.resource)
                        .map((s) => (
                          <tr key={s.resource}>
                            <td>{s.name}</td>
                            <td>
                              {s.enabled === false
                                ? "Paused"
                                : s.kind === "http"
                                  ? "HTTP"
                                  : "JSON"}
                            </td>
                            <td>
                              {s.version
                                ? "Isolation Forest v" + s.version
                                : "Collecting readings"}
                            </td>
                            <td>
                              {s.enabled === false
                                ? "Paused"
                                : !s.observed
                                  ? "Waiting"
                                  : s.anomaly == null
                                    ? "Incomplete"
                                    : s.anomaly
                                      ? "Flagged"
                                      : "Normal"}
                            </td>
                            <td>
                              {s.score == null ? (
                                "—"
                              ) : (
                                <>
                                  {detector(s.model)} · {scoreText(latest(s))}
                                </>
                              )}
                            </td>
                          </tr>
                        ))}
                    </tbody>
                  </table>
                </div>
              </section>
            </>
          )}
          {page === 3 && (demo || !projects) && (
            <>
              <div className="between">
                <h3>Local Isolation Forest · v1</h3>
                <span>Offline test · {evaluation.test.windows} windows</span>
              </div>
              <div className="stats">
                <Card
                  icon={<Target />}
                  color="#4265ed"
                  label="Precision"
                  value={fmt(metrics.precision)}
                />
                <Card
                  icon={<ScanLine />}
                  color="#009e89"
                  label="Recall"
                  value={fmt(metrics.recall)}
                />
                <Card
                  icon={<ChartNoAxesCombined />}
                  color="#9350e9"
                  label="F1 score"
                  value={fmt(metrics.f1)}
                />
                <Card
                  icon={<Timer />}
                  color="#e65256"
                  label="Inference p95"
                  value={fmt(metrics.latency_p95_ms, " ms")}
                />
              </div>
              <div className="charts">
                <section className="panel">
                  <div className="chartHead">
                    <h3>Average detection score</h3>
                    {pick}
                  </div>
                  <Plot series={data.series} fields={["score"]} utc={utc} />
                </section>
                <section className="panel box">
                  <h3>
                    <Activity />
                    Detection quality
                  </h3>
                  <p>Threshold · {evaluation.threshold.toFixed(4)}</p>
                  <p>False alarm rate · {fmt(metrics.false_alarm_rate)}</p>
                  <p>
                    90s detection target ·{" "}
                    {evaluation.passed.detection_delay_s ? "Passed" : "Missed"}
                  </p>
                  <p>
                    {demo
                      ? "Demo measurements"
                      : servicesWithData.length + " reporting services"}{" "}
                    · {data.series.reduce((a, p) => a + p.samples, 0)} windows
                  </p>
                </section>
              </div>
              <section className="panel box">
                <h3>Interpretation</h3>
                <p>
                  The quality metrics describe the original lab model on
                  half-second windows. Each custom endpoint has a separate
                  baseline and needs labeled incidents to measure its accuracy.
                  Live measurements arrive every 30 seconds. Scores measure
                  unusual behavior, not failure probability. Verify availability
                  separately.
                </p>
              </section>
            </>
          )}
          {page === 4 && (
            <section className="panel box settings">
              <h3>Workspace</h3>
              <p>
                {demo
                  ? "Sample data · Changes reset on reload"
                  : kc.realm + " · " + role}
              </p>
              <label>
                Chart time zone
                <select
                  value={utc ? "utc" : "local"}
                  onChange={(e) => {
                    timezone(e.target.value === "utc");
                    localStorage.setItem(
                      "utc",
                      String(e.target.value === "utc"),
                    );
                  }}
                >
                  <option value="local">Browser time</option>
                  <option value="utc">UTC</option>
                </select>
              </label>
              <p>
                <Radio />
                {demo
                  ? "Preview mode"
                  : adminOnly
                    ? "Source administration"
                    : connection}
              </p>
              <button
                className="secondary"
                onClick={() => (demo ? (location.hash = "login") : logout())}
              >
                {demo ? <ShieldCheck /> : <LogOut />}
                {demo ? "Sign in with Keycloak" : "Sign out"}
              </button>
            </section>
          )}
          {busy && (
            <div className="loading" role="status">
              Refreshing…
            </div>
          )}
        </div>
      </main>
      {selected && (
        <Detail
          key={selected.incidentId}
          item={
            data.incidents.find((i) => i.incidentId === selected.incidentId) ??
            selected
          }
          demo={demo}
          write={canWrite}
          close={() => select(null)}
          refresh={refresh}
          change={(updated) =>
            setDemo((rows) =>
              rows.map((i) =>
                i.incidentId === updated.incidentId ? updated : i,
              ),
            )
          }
        />
      )}
    </div>
  );
}
export default App;
