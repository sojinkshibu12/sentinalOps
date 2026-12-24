package io.sentinelops.incident.infrastructure;

import io.sentinelops.incident.domain.Actor;
import io.sentinelops.incident.exception.IncidentConflict;
import io.sentinelops.incident.repository.EndpointRepository;
import java.net.URI;
import java.util.*;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;
import org.springframework.transaction.annotation.Transactional;

@Repository
class JdbcEndpoints implements EndpointRepository {
    private final JdbcClient db;
    private final io.sentinelops.incident.repository.SourceRepository sources;
    JdbcEndpoints(JdbcClient db, io.sentinelops.incident.repository.SourceRepository sources) {
        this.db=db;
        this.sources=sources;
    }

    @Transactional
    public UUID connect(Actor actor, String name, String resource, String kind, String url) {
        UUID id=sources.create(actor,name.strip(),resource).sourceId();
        configure(actor,id,kind,url);
        return id;
    }

    public List<Map<String,Object>> monitors(UUID tenant) {
        return db.sql("""
          SELECT s.id AS id,s.resource_id AS resource,m.kind,m.url,m.enabled,m.version,
                 m.train_requested AS requested,model.trained_at AS trained,model.threshold,
                 latest.payload->>'score' AS score,latest.payload->>'anomaly' AS anomaly,latest.outcome,latest.observed_at AS observed,latest.payload->>'latency_ms' AS latency,
                 latest.payload->>'cpu' AS cpu,latest.payload->>'memory' AS memory,
                 (SELECT count(*) FROM (SELECT seq FROM endpoint_samples h
                   WHERE h.tenant_id=m.tenant_id AND h.source_id=m.source_id AND h.healthy
                   AND h.seq>coalesce(model.last_seq,0) LIMIT 1000) recent) AS fresh
          FROM endpoint_monitors m JOIN sources s ON s.id=m.source_id AND s.tenant_id=m.tenant_id
          LEFT JOIN endpoint_models model ON model.tenant_id=m.tenant_id AND model.source_id=m.source_id AND model.version=m.version
          LEFT JOIN LATERAL (SELECT * FROM endpoint_samples e WHERE e.tenant_id=m.tenant_id
                 AND e.source_id=m.source_id ORDER BY seq DESC LIMIT 1) latest ON true
          WHERE m.tenant_id=? ORDER BY m.kind,s.resource_id
          """)
              .param(tenant).query().listOfRows();
    }

    @Transactional
    public void configure(Actor actor, UUID source, String kind, String url) {
        URI uri=URI.create(url);
        if (!Set.of("http","json").contains(kind) || uri.getHost()==null || uri.getUserInfo()!=null
                || uri.getFragment()!=null || uri.getQuery()!=null || !Set.of("https","http").contains(uri.getScheme()))
            throw new IllegalArgumentException("Invalid URL");
        String origin=uri.getScheme()+"://"+uri.getRawAuthority();
        boolean publicSite = Boolean.parseBoolean(System.getenv("MONITOR_PUBLIC_HTTPS"))
                && "https".equals(uri.getScheme()) && (uri.getPort()==-1 || uri.getPort()==443)
                && uri.getHost().matches("(?i)[a-z0-9.-]+[.][a-z]{2,63}");
        if (!publicSite && !Arrays.asList(System.getenv().getOrDefault("MONITOR_ORIGINS","").split(",")).contains(origin))
            throw new IllegalArgumentException("Origin not enabled");
        int inserted=db.sql("""
            INSERT INTO endpoint_monitors(tenant_id,source_id,kind,url)
            SELECT tenant_id,id,?,? FROM sources WHERE tenant_id=? AND id=? AND resource_id<>'grafana'
            ON CONFLICT DO NOTHING
            """).params(kind,url,actor.tenantId(),source).update();
        if(inserted!=1) throw new IncidentConflict("Source or endpoint unavailable");
        audit(actor,source,"CONFIGURED");
    }

    @Transactional
    public void command(Actor actor, UUID source, String action) {
        String change=switch(action) {
            case "pause" -> "enabled=false,train_requested=false";
            case "resume" -> "enabled=true";
            case "train" -> "train_requested=true";
            default -> throw new IllegalArgumentException("Unknown action");
        };
        if (db.sql("UPDATE endpoint_monitors SET "+change+" WHERE tenant_id=? AND source_id=?")
                .params(actor.tenantId(),source).update()!=1) throw new NoSuchElementException();
        audit(actor,source,action.toUpperCase(Locale.ROOT));
    }

    private void audit(Actor actor, UUID source, String action) {
        db.sql("INSERT INTO audit_logs(tenant_id,source_id,actor,action) VALUES (?,?,?,?)")
                .params(actor.tenantId(),source,actor.subject(),"MONITOR_"+action).update();
    }
}
