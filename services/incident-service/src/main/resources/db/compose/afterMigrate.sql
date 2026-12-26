INSERT INTO tenants(id, name) VALUES ('00000000-0000-4000-8000-000000000001', 'Local development')
ON CONFLICT (id) DO NOTHING;
INSERT INTO tenants(id, name) VALUES ('00000000-0000-4000-8000-000000000002', 'Local isolation lab')
ON CONFLICT (id) DO NOTHING;

WITH registered AS (
    INSERT INTO sources(tenant_id,resource_id,name)
    VALUES ('00000000-0000-4000-8000-000000000001','grafana','Grafana')
    ON CONFLICT (tenant_id,resource_id) DO NOTHING RETURNING tenant_id,id
)
INSERT INTO audit_logs(tenant_id,source_id,actor,action)
SELECT tenant_id,id,'compose-setup','SOURCE_CREATED' FROM registered;
