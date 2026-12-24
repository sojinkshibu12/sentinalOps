CREATE TABLE endpoint_monitors (
    tenant_id uuid NOT NULL,
    source_id uuid NOT NULL,
    kind text NOT NULL CHECK(kind IN ('http','json','resources')),
    url text,
    enabled boolean NOT NULL DEFAULT true,
    train_requested boolean NOT NULL DEFAULT false,
    version int NOT NULL DEFAULT 0,
    PRIMARY KEY(tenant_id,source_id),
    UNIQUE(tenant_id,url),
    FOREIGN KEY(tenant_id,source_id) REFERENCES sources(tenant_id,id),
    CHECK ((kind='resources') = (url IS NULL))
);
CREATE TABLE endpoint_samples (
    seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL,
    source_id uuid NOT NULL,
    observed_at timestamptz NOT NULL,
    healthy boolean NOT NULL,
    outcome text NOT NULL,
    payload jsonb NOT NULL,
    published boolean NOT NULL DEFAULT false,
    FOREIGN KEY(tenant_id,source_id) REFERENCES endpoint_monitors(tenant_id,source_id)
);
CREATE INDEX endpoint_history ON endpoint_samples(tenant_id,source_id,seq DESC);
CREATE INDEX endpoint_pending ON endpoint_samples(seq) WHERE NOT published;
CREATE TABLE endpoint_models (
    tenant_id uuid NOT NULL,
    source_id uuid NOT NULL,
    version int NOT NULL,
    trained_at timestamptz NOT NULL DEFAULT now(),
    last_seq bigint NOT NULL,
    threshold double precision NOT NULL,
    features jsonb NOT NULL,
    baseline jsonb NOT NULL,
    PRIMARY KEY(tenant_id,source_id,version),
    FOREIGN KEY(tenant_id,source_id) REFERENCES endpoint_monitors(tenant_id,source_id)
);
