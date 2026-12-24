import { type Incident, type Report, type Snapshot } from "./data";
const names = [
  "payment-service",
  "api-gateway",
  "order-service",
  "inventory-service",
  "postgresql",
  "frontend",
  "auth-service",
  "notification-service",
  "redis",
  "kafka",
  "search-service",
  "checkout-service",
];
export const demoIncidents: Incident[] = [
  ["Database connection exhaustion", 4, "CRITICAL", 3],
  ["Elevated request latency", 1, "HIGH", 12],
  ["High memory utilization", 3, "MEDIUM", 26],
  ["Increased HTTP error rate", 0, "HIGH", 48],
  ["CPU saturation", 2, "MEDIUM", 86],
  ["Request latency spike", 5, "LOW", 155],
].map(([title, i, severity, age], index) => ({
  title: String(title),
  resourceId: names[+i],
  severity: String(severity),
  openedAt: new Date(Date.now() - Number(age) * 60000).toISOString(),
  status: index >= 4 ? "RESOLVED" : index === 2 ? "ACKNOWLEDGED" : "OPEN",
  version: 1,
  incidentId: "INC-" + (1048 - index),
  ruleId: "persistent-anomaly",
}));
export function demoData(
  hours: number,
  resource: string,
  incidents: Incident[],
): Snapshot {
  const last = Math.floor(Date.now() / 60000) * 60000;
  let seed = 241 + hours + names.indexOf(resource);
  const rand = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const series = Array.from({ length: 91 }, (_, i) => {
    const pulse = (center: number, width: number) =>
      Math.exp(-((i - center) ** 2) / width);
    const cpu =
      0.27 +
      0.06 * Math.sin(i / 4) +
      rand() * 0.12 +
      0.3 * pulse(24, 13) +
      0.16 * pulse(48, 16) +
      0.38 * pulse(69, 9) +
      0.12 * pulse(83, 23);
    const memory =
      0.54 +
      0.03 * Math.cos(i / 6) +
      rand() * 0.065 +
      0.1 * pulse(24, 36) +
      0.09 * pulse(44, 40) +
      0.13 * pulse(71, 28);
    const latency =
      78 +
      rand() * 36 +
      15 * Math.sin(i / 4) +
      94 * pulse(30, 8) +
      155 * pulse(68, 4) +
      46 * pulse(78, 25);
    return {
      time: last - (90 - i) * hours * 40000,
      cpu,
      memory,
      latency,
      traffic: 170 + rand() * 40,
      errors: rand() * 0.005 + 0.015 * pulse(69, 5),
      score: cpu * 0.9,
      anomalies: cpu > 0.47 ? 1 : 0,
      samples: resource ? 1 : 12,
    };
  });
  const services = names.map((name, i) => ({
    ...series.at(-i * 6 - 1)!,
    resource: name,
    name,
    model: "v1",
    observed: new Date(last).toISOString(),
    anomaly: incidents.some(
      (a) => a.resourceId === name && a.status !== "RESOLVED",
    ),
  }));
  return {
    series,
    services,
    incidents,
    counts: {
      open: incidents.filter((i) => i.status === "OPEN").length,
      acknowledged: incidents.filter((i) => i.status === "ACKNOWLEDGED").length,
      resolved: incidents.filter((i) => i.status === "RESOLVED").length,
    },
  };
}
export function sampleReport(i: Incident): Report {
  if ("history" in i) return i as Report;
  const db = i.resourceId === "postgresql";
  const advice = db
    ? "Inspect slow queries and connection pool saturation."
    : "Check resource usage, downstream response times and recent deployments.";
  return {
    ...i,
    explanation: "Two of the last three valid windows were anomalous.",
    guidance: {
      steps: [advice],
      recommendations: [
        {
          problem: db ? "database-latency" : "unclassified",
          investigation: advice,
        },
      ],
    },
    history: [{ action: "OPENED", recordedAt: i.openedAt, actor: "system" }],
    evidence: [
      {
        type: "rca.result.v1",
        hypothesis: db
          ? "The database became abnormal first. Verify whether long-running queries are holding connections."
          : "The first anomaly appeared on " +
            i.resourceId +
            ". Compare with downstream timings.",
        ranking: [
          {
            source: i.resourceId,
            path: [i.resourceId],
            leadSeconds: 0,
            score: 0.83,
          },
        ],
      },
    ],
  };
}
