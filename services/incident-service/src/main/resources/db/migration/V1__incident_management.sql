CREATE TABLE tenants (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name text NOT NULL CHECK (btrim(name) <> ''),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE sources (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES tenants(id),
    name varchar(120) NOT NULL CHECK (btrim(name) <> ''),
    resource_id varchar(128) NOT NULL CHECK (resource_id ~ '^[a-z0-9][a-z0-9._-]{0,127}$'),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, resource_id),
    UNIQUE (tenant_id, id)
);
CREATE INDEX sources_page ON sources (tenant_id, created_at DESC, id DESC);

CREATE TABLE incidents (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL,
    source_id uuid NOT NULL,
    rule_id text NOT NULL,
    severity text NOT NULL DEFAULT 'HIGH' CHECK (severity IN ('LOW','MEDIUM','HIGH','CRITICAL')),
    status text NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN','ACKNOWLEDGED','RESOLVED')),
    version integer NOT NULL DEFAULT 1 CHECK (version > 0),
    explanation text NOT NULL,
    guidance jsonb NOT NULL CHECK (jsonb_typeof(guidance) = 'object'),
    opened_at timestamptz NOT NULL DEFAULT now(),
    acknowledged_at timestamptz,
    resolved_at timestamptz,
    FOREIGN KEY (tenant_id, source_id) REFERENCES sources(tenant_id, id),
    UNIQUE (tenant_id, id),
    CHECK ((status = 'OPEN') = (acknowledged_at IS NULL)),
    CHECK ((status = 'RESOLVED') = (resolved_at IS NOT NULL))
);
CREATE UNIQUE INDEX incidents_active ON incidents (tenant_id, source_id, rule_id) WHERE status <> 'RESOLVED';
CREATE INDEX incidents_page ON incidents (tenant_id, opened_at DESC, id DESC);
CREATE INDEX incidents_status_page ON incidents (tenant_id, status, opened_at DESC, id DESC);
CREATE INDEX incidents_source_page ON incidents (tenant_id, source_id, opened_at DESC, id DESC);

CREATE TABLE incident_evidence (
    tenant_id uuid NOT NULL,
    incident_id uuid NOT NULL,
    finding_id uuid NOT NULL,
    finding jsonb NOT NULL CHECK (jsonb_typeof(finding) = 'object'),
    recorded_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, finding_id),
    FOREIGN KEY (tenant_id, incident_id) REFERENCES incidents(tenant_id, id)
);
CREATE INDEX evidence_history ON incident_evidence (tenant_id, incident_id, recorded_at, finding_id);

CREATE TABLE audit_logs (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL,
    source_id uuid,
    incident_id uuid,
    version integer,
    actor text NOT NULL CHECK (btrim(actor) <> ''),
    action text NOT NULL,
    note text CHECK (length(note) BETWEEN 1 AND 2000),
    recorded_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (tenant_id, incident_id) REFERENCES incidents(tenant_id, id),
    FOREIGN KEY (tenant_id, source_id) REFERENCES sources(tenant_id, id),
    CHECK (num_nonnulls(incident_id, source_id) = 1),
    CHECK ((incident_id IS NULL) = (version IS NULL)),
    CHECK (action <> 'RESOLVED' OR (note IS NOT NULL AND btrim(note) <> '')),
    UNIQUE (tenant_id, incident_id, version)
);
CREATE INDEX audit_source ON audit_logs (tenant_id, source_id, recorded_at) WHERE source_id IS NOT NULL;

CREATE TABLE outbox_events (
    event_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    sequence_id bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
    tenant_id uuid NOT NULL REFERENCES tenants(id),
    aggregate_id uuid NOT NULL,
    event_type text NOT NULL,
    payload jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    published_at timestamptz
);
CREATE INDEX outbox_pending ON outbox_events (sequence_id) WHERE published_at IS NULL;

CREATE TABLE processed_events (
    tenant_id uuid NOT NULL REFERENCES tenants(id),
    consumer text NOT NULL,
    event_id uuid NOT NULL,
    processed_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, consumer, event_id)
);
CREATE INDEX processed_retention ON processed_events (processed_at);
