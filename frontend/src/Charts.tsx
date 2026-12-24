import { useId, useState, type ReactNode } from "react";
import {
  AreaChart,
  Area,
  CartesianGrid,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
} from "recharts";
import { Activity, Server, TriangleAlert, Clock3 } from "lucide-react";
import type { Point, Snapshot } from "./data";

type Field =
  | "traffic"
  | "availability"
  | "cpu"
  | "memory"
  | "errors"
  | "latency"
  | "score";
export const fmt = (n: number | undefined | null, unit = "%") =>
  n == null
    ? "—"
    : unit === "%"
      ? (n * 100).toFixed(n < 0.1 ? 2 : 1) + "%"
      : Math.round(n) + unit;
const colors = {
  traffic: "#096a9b",
  availability: "#009e89",
  cpu: "#5464ed",
  memory: "#10b59d",
  latency: "#8a59e8",
  errors: "#ea6952",
  score: "#3979f3",
};
const names = {
  traffic: "Request rate",
  availability: "Successful checks",
  cpu: "CPU",
  memory: "Memory",
  latency: "Latency",
  errors: "Error rate",
  score: "Score",
};
function Spark({ points, color }: { points: number[]; color: string }) {
  const id = useId();
  if (points.length < 2) return null;
  const low = Math.min(...points),
    diff = Math.max(...points) - low || 1;
  const path = points
    .map((v, i) =>
      [(i * 88) / (points.length - 1), 31 - (25 * (v - low)) / diff].join(","),
    )
    .join(" ");
  return (
    <svg aria-hidden viewBox="0 0 88 36" className="spark">
      <defs>
        <linearGradient id={id} x1="0" y1="0" x2="0" y2="1">
          <stop stopColor={color} stopOpacity=".22" />
          <stop offset="1" stopColor={color} stopOpacity=".01" />
        </linearGradient>
      </defs>
      <polygon points={"0,36 " + path + " 88,36"} fill={"url(#" + id + ")"} />
      <polyline
        points={path}
        fill="none"
        stroke={color}
        strokeWidth="2"
        strokeLinejoin="round"
        strokeLinecap="round"
      />
    </svg>
  );
}
export function Card({
  label,
  value,
  icon,
  color,
  points,
}: {
  label: string;
  value: ReactNode;
  icon: ReactNode;
  color: string;
  points?: number[];
}) {
  return (
    <div className="panel stat">
      <div className="statLabel">
        <i style={{ backgroundColor: color + "14", color }}>{icon}</i>
        {label}
      </div>
      <div className="between">
        <strong>{value}</strong>
        {points && <Spark points={points} color={color} />}
      </div>
    </div>
  );
}
export function Stats({ data }: { data: Snapshot }) {
  const { series, services, counts, incidents } = data;
  const k = series.slice(-22);
  const current = counts.open + counts.acknowledged;
  const lat = series.flatMap((p) => (p.latency == null ? [] : [p.latency]));
  return (
    <div className="stats">
      <Card
        label="Monitored services"
        icon={<Server />}
        color="#4265ed"
        value={services.length}
        points={k.map((p) => p.samples)}
      />
      <Card
        label="Active incidents"
        icon={<TriangleAlert />}
        color="#e65256"
        value={current}
        points={k.map(
          (p) =>
            incidents.filter(
              (i) =>
                Date.parse(i.openedAt) <= p.time && i.status !== "RESOLVED",
            ).length,
        )}
      />
      <Card
        label="Flagged checks"
        icon={<Activity />}
        color="#9350e9"
        value={series.reduce((n, p) => n + p.anomalies, 0)}
        points={k.map((p) => p.anomalies)}
      />
      <Card
        label="Avg. latency"
        icon={<Clock3 />}
        color="#009e89"
        value={
          lat.length ? (
            <>
              {Math.round(lat.reduce((a, b) => a + b) / lat.length)}{" "}
              <small>ms</small>
            </>
          ) : (
            "—"
          )
        }
        points={lat.slice(-22)}
      />
    </div>
  );
}
export function Plot({
  series,
  fields,
  utc,
}: {
  series: Point[];
  fields: Field[];
  utc: boolean;
}) {
  const id = useId();
  const clock = (v: number) =>
    new Date(v).toLocaleTimeString("en-GB", {
      hour: "2-digit",
      minute: "2-digit",
      timeZone: utc ? "UTC" : undefined,
    });
  const unit =
    fields[0] === "traffic" ? " req/s" : fields[0] === "latency" ? "ms" : "%";
  if (!series.some((p) => fields.some((f) => p[f] != null)))
    return <div className="empty graph">No measurements in this range</div>;
  return (
    <div className="graph">
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart
          data={series}
          margin={{ top: 8, right: 17, left: 0, bottom: 0 }}
        >
          <defs>
            {fields.map((key) => (
              <linearGradient
                key={key}
                id={id + key}
                x1="0"
                y1="0"
                x2="0"
                y2="1"
              >
                <stop offset="0" stopColor={colors[key]} stopOpacity=".22" />
                <stop offset="1" stopColor={colors[key]} stopOpacity=".015" />
              </linearGradient>
            ))}
          </defs>
          <CartesianGrid
            vertical={false}
            stroke="#e5e9f1"
            strokeDasharray="4 4"
          />
          <XAxis
            dataKey="time"
            tickFormatter={clock}
            axisLine={false}
            tickLine={false}
            tickMargin={10}
            tick={{ fontSize: 11, fill: "#7c879b" }}
            minTickGap={30}
            interval="preserveStartEnd"
          />
          <YAxis
            axisLine={false}
            tickLine={false}
            tick={{ fontSize: 11, fill: "#7c879b" }}
            width={54}
            tickMargin={8}
            domain={
              ["cpu", "score", "availability"].includes(fields[0])
                ? [0, 1]
                : [0, "auto"]
            }
            tickFormatter={(n) =>
              unit !== "%" ? n + "" : +(n * 100).toFixed(2) + "%"
            }
          />
          <Tooltip
            labelFormatter={(v) => clock(Number(v))}
            formatter={(n, key) => [
              key === "traffic"
                ? Number(n).toFixed(2) + " req/s"
                : fmt(Number(n), unit),
              names[key as Field],
            ]}
            contentStyle={{
              borderRadius: 10,
              borderColor: "#e3e7ef",
              boxShadow: "0 3px 18px #14275415",
              fontSize: 12,
            }}
          />
          {fields.map((key) => (
            <Area
              key={key}
              type="monotone"
              dataKey={key}
              stroke={colors[key]}
              strokeWidth={2.2}
              dot={series.filter((p) => p[key] != null).length === 1}
              fill={"url(#" + id + key + ")"}
              isAnimationActive={false}
            />
          ))}
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}
export function Charts({ series, utc }: { series: Point[]; utc: boolean }) {
  const [field, setField] = useState<"latency" | "errors">("latency");
  const httpOnly =
    series.some((p) => p.availability != null) &&
    !series.some((p) => p.cpu != null || p.memory != null);
  return (
    <div className="charts">
      {httpOnly ? (
        <section className="panel">
          <div className="chartHead">
            <h3>Successful HTTP checks</h3>
            <span className="legend">2xx responses</span>
          </div>
          <Plot series={series} fields={["availability"]} utc={utc} />
        </section>
      ) : (
        <section className="panel">
          <div className="chartHead">
            <h3>Resource usage</h3>
            <span className="legend">
              <b style={{ background: colors.cpu }} />
              CPU <b style={{ background: colors.memory }} />
              Memory
            </span>
          </div>
          <Plot series={series} fields={["cpu", "memory"]} utc={utc} />
        </section>
      )}
      <section className="panel">
        <div className="chartHead">
          <h3>
            {field === "latency" ? "Request latency" : "Error rate"}{" "}
            <small>{field === "latency" ? "(ms)" : "(%)"}</small>
          </h3>
          <div className="tabs">
            {(["latency", "errors"] as const).map((f) => (
              <button
                key={f}
                aria-pressed={f === field}
                onClick={() => setField(f)}
              >
                {f === "latency" ? "Latency" : "Errors"}
              </button>
            ))}
          </div>
        </div>
        <Plot series={series} fields={[field]} utc={utc} />
      </section>
    </div>
  );
}

export function TrafficHistory({
  series,
  utc,
}: {
  series: Point[];
  utc: boolean;
}) {
  const measured = series.filter((p) => p.traffic != null);
  if (!measured.length) return null;
  const peak = Math.max(...measured.map((p) => p.traffic!));
  return (
    <section className="panel">
      <div className="chartHead">
        <h3>Request rate</h3>
        <span className="legend">Peak {peak.toFixed(2)} req/s</span>
      </div>
      <Plot series={series} fields={["traffic"]} utc={utc} />
      <div className="scroll">
        <table aria-label="Recent service readings">
          <thead>
            <tr>
              <th>Window start {utc ? "(UTC)" : "(local)"}</th>
              <th>Requests/s</th>
              <th>Latency</th>
              <th>Error rate</th>
              <th>Flagged checks</th>
            </tr>
          </thead>
          <tbody>
            {series
              .slice(-10)
              .reverse()
              .map((p) => (
                <tr key={p.time}>
                  <td>
                    {new Date(p.time).toLocaleTimeString("en-GB", {
                      timeZone: utc ? "UTC" : undefined,
                    })}
                  </td>
                  <td>{p.traffic?.toFixed(2) ?? "—"}</td>
                  <td>
                    {p.latency == null ? "—" : p.latency.toFixed(2) + " ms"}
                  </td>
                  <td>{fmt(p.errors)}</td>
                  <td>{p.samples ? p.anomalies : "—"}</td>
                </tr>
              ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
