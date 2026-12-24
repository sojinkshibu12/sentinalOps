INSERT INTO tenants(id, name) VALUES ('00000000-0000-4000-8000-000000000001', 'Local development')
ON CONFLICT (id) DO NOTHING;
INSERT INTO tenants(id, name) VALUES ('00000000-0000-4000-8000-000000000002', 'Local isolation lab')
ON CONFLICT (id) DO NOTHING;

-- Built-in sources belong only to the local development tenant.
WITH registered AS (
    INSERT INTO sources(tenant_id,resource_id,name)
    SELECT '00000000-0000-4000-8000-000000000001'::uuid, resource, display_name
    FROM (VALUES
        ('grafana','Grafana'), ('postgresql','PostgreSQL'), ('kafka','Kafka'),
        ('prometheus','Prometheus'), ('keycloak','Keycloak'),
        ('anomaly-detection','Anomaly detection'), ('rca-service','RCA service'),
        ('metrics-collector','Metrics collector'), ('incident-service','Incident service'),
        ('postgres-exporter','PostgreSQL exporter'), ('kafka-exporter','Kafka exporter'),
        ('frontend','Frontend'), ('mlflow','MLflow')
    ) AS builtins(resource,display_name)
    ON CONFLICT (tenant_id,resource_id) DO NOTHING RETURNING tenant_id,id
)
INSERT INTO audit_logs(tenant_id,source_id,actor,action)
SELECT tenant_id,id,'local-setup','SOURCE_CREATED' FROM registered;

INSERT INTO endpoint_monitors(tenant_id,source_id,kind)
SELECT tenant_id,id,'resources' FROM sources
WHERE tenant_id='00000000-0000-4000-8000-000000000001'
AND resource_id IN ('postgresql','kafka','prometheus','keycloak','anomaly-detection',
'rca-service','metrics-collector','incident-service','postgres-exporter','kafka-exporter','frontend','mlflow')
ON CONFLICT DO NOTHING;
