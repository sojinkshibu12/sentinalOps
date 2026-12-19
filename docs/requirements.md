# Requirements

Each organization owns its monitored sources. Incident and source requests are scoped to the tenant in the authenticated token. An agent sends normalized metrics. Admins manage sources and users. Engineers investigate and resolve incidents. Viewers can read reports and dashboards. The first vertical slice covers CPU saturation. Logs, traces, paging, automated tenant provisioning, learned baselines and infrastructure changes are outside the first release.

## Functional acceptance criteria

| ID | Capability | Acceptance test |
|---|---|---|
| F1 | Accept timestamped CPU utilization per resource | Accept a valid sample durably. Reject values outside 0–100, invalid IDs and malformed timestamps. A retry with the same sample ID and content returns the original receipt. A conflicting reuse returns 409. |
| F2 | Detect sustained anomalies | Three successive readings at or above 90% with gaps of 45–75 seconds trigger one finding. Two spikes, a normal intervening sample or a longer gap cannot trigger it. |
| F3 | Correlate findings | Maintain at most one active incident per resource and rule. A fresh breach during investigation appends evidence. A fresh breach after resolution opens a new incident. |
| F4 | Explain the alert | Show the rule revision, threshold, resource, timestamps, observed values and sample IDs. Describe CPU saturation as a symptom. Do not infer a root cause. |
| F5 | Guide response | Return versioned, read-only investigation steps with each report. An unknown rule displays a manual escalation instruction. No shell execution, cloud write access or automated remediation. |
| F6 | Manage incidents | Filter by resource and status, inspect history, acknowledge and resolve with a note. Reject invalid transitions and stale updates. Record actor and time from the authenticated request and server clock. |

## Non-functional targets

These are proposed tests for the implementation. All latency measurements use a warmed local deployment with a healthy broker and database.

| ID | Target | Verification |
|---|---|---|
| N1 | 100 samples/s for 15 minutes, p95 ingestion under 200 ms and p95 incident detail under 300 ms | Load test with 6,000 resources at one reading/minute and 10 concurrent readers. |
| N2 | p95 under 10 s from acceptance of the triggering sample to visible incident | Trace sample IDs through both topics and poll the API. Exclude the observation window. |
| N3 | Zero lost accepted samples across a process restart and zero duplicate incidents on replay | Stop each worker after database commit and before offset commit. Restart and compare persisted IDs and counts. |
| N4 | Recover from a 5-minute broker outage within 10 minutes of restoration at N1 input rate | Track oldest pending message and consumer lag until both return to steady state. |
| N5 | Only authorized users can read or transition incidents | Test missing, expired and wrong-role tokens on every route. Use TLS outside localhost, validate signature, issuer, audience and expiry, and exclude tokens and notes from logs. |
| N6 | Fit the demo on 4 CPUs and 8 GiB RAM with no paid dependencies | Measure peak memory and disk growth during N1. Keep raw data 24 hours, Kafka records 24 hours and resolved incidents with evidence and audit for 90 days. |
| N7 | Diagnose a stalled pipeline in under 5 minutes | Expose ingestion errors, late readings, oldest outbox age, lag, quarantine count and end-to-end latency. Alert on pending age above 60 s or any quarantined event. Use trace IDs in logs, never resource IDs as metric labels. |

Single-node development tolerates worker restarts. Disk loss and host failure require separate backup and replication planning before production use.
