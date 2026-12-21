ALTER TABLE outbox_events
    ADD COLUMN trace_id uuid NOT NULL DEFAULT gen_random_uuid(),
    ADD COLUMN attempts integer NOT NULL DEFAULT 0,
    ADD COLUMN available_at timestamptz NOT NULL DEFAULT now();

CREATE INDEX outbox_key_order ON outbox_events (tenant_id, aggregate_id, sequence_id)
    WHERE published_at IS NULL;
