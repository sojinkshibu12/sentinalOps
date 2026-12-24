-- Keep resource-only samples out of the incident detector's three-window history.
CREATE TABLE partial_windows (
    tenant_id uuid NOT NULL,
    source_id uuid NOT NULL,
    event_id uuid NOT NULL,
    observed_at timestamptz NOT NULL,
    prediction jsonb NOT NULL,
    PRIMARY KEY (tenant_id, source_id, observed_at),
    UNIQUE (tenant_id, event_id),
    FOREIGN KEY (tenant_id, source_id) REFERENCES sources(tenant_id, id)
);
CREATE INDEX partial_recent ON partial_windows (tenant_id, observed_at DESC);
CREATE INDEX prediction_recent ON prediction_windows (tenant_id, observed_at DESC);
CREATE VIEW monitoring_windows AS
    SELECT tenant_id,source_id,observed_at,anomaly,score,prediction FROM prediction_windows
    UNION ALL
    SELECT tenant_id,source_id,observed_at,NULL::boolean,NULL::double precision,prediction
    FROM partial_windows;
