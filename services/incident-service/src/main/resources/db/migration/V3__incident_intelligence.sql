CREATE TABLE prediction_windows (
    tenant_id uuid NOT NULL,
    source_id uuid NOT NULL,
    event_id uuid NOT NULL,
    observed_at timestamptz NOT NULL,
    anomaly boolean NOT NULL,
    score double precision NOT NULL CHECK (score BETWEEN 0 AND 1),
    prediction jsonb NOT NULL,
    PRIMARY KEY (tenant_id, source_id, observed_at),
    UNIQUE (tenant_id, event_id),
    FOREIGN KEY (tenant_id, source_id) REFERENCES sources(tenant_id, id)
);
CREATE INDEX anomaly_time ON prediction_windows (tenant_id, observed_at DESC) WHERE anomaly;

CREATE TABLE recommendation_templates (
    problem text PRIMARY KEY,
    revision int NOT NULL DEFAULT 1,
    investigation text NOT NULL
);
INSERT INTO recommendation_templates(problem, investigation) VALUES
 ('high-cpu','Inspect expensive operations, traffic and scaling limits.'),
 ('high-memory','Investigate memory leaks, heap growth and recent changes.'),
 ('database-latency','Inspect slow queries, locks and connection pool saturation.'),
 ('kafka-consumer-lag','Compare consumer throughput with incoming events and inspect partition lag.'),
 ('pod-restarts','Check previous container logs and termination reasons.'),
 ('high-error-rate','Inspect downstream dependencies and recent deployments.'),
 ('latency','Compare request latency with downstream timings and traffic.'),
 ('unclassified','Compare recent metrics with baseline and check recent deployments.');

-- Each incident retains the exact approved template text that was suggested.
CREATE TABLE recommendation_feedback (
    tenant_id uuid NOT NULL,
    incident_id uuid NOT NULL,
    version integer NOT NULL,
    problem text NOT NULL REFERENCES recommendation_templates(problem),
    helpful boolean NOT NULL,
    PRIMARY KEY (tenant_id, incident_id, version),
    FOREIGN KEY (tenant_id,incident_id,version) REFERENCES audit_logs(tenant_id,incident_id,version)
);
