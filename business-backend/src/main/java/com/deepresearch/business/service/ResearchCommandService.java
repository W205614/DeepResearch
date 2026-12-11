package com.deepresearch.business.service;

import static com.deepresearch.business.security.WorkspaceAccess.now;
import static com.deepresearch.business.security.WorkspaceAccess.uid;

import java.time.Instant;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;
import java.util.Objects;

import com.deepresearch.business.api.Requests;
import com.deepresearch.business.config.DeepResearchProperties;
import com.deepresearch.business.security.WorkspaceAccess;
import com.deepresearch.business.security.WorkspaceIdentity;
import com.deepresearch.business.security.PlatformAccess;
import tools.jackson.core.JacksonException;
import tools.jackson.databind.ObjectMapper;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

@Service
public class ResearchCommandService {
    private final JdbcTemplate jdbc;
    private final ObjectMapper mapper;
    private final DeepResearchProperties properties;
    private final WorkspaceAccess access;
    private final RunViewService views;
    private final OutboxService outbox;
    private final PlatformAccess platform;

    public ResearchCommandService(JdbcTemplate jdbc, ObjectMapper mapper, DeepResearchProperties properties,
                                  WorkspaceAccess access, RunViewService views, OutboxService outbox, PlatformAccess platform) {
        this.jdbc = jdbc;
        this.mapper = mapper;
        this.properties = properties;
        this.access = access;
        this.views = views;
        this.outbox = outbox;
        this.platform = platform;
    }

    @Transactional
    public Map<String, Object> create(WorkspaceIdentity identity, Requests.Run request) {
        return create(identity, request, null);
    }

    private Map<String, Object> create(WorkspaceIdentity identity, Requests.Run request, SupplementBasis basis) {
        platform.lockCurrent(identity.subject(), identity.issuedAt());
        access.require(identity, "admin", "researcher");
        lockQueueAdmission(identity.workspaceId());
        if (request.getRelatedRunId() != null) views.visibleRun(request.getRelatedRunId(), identity);
        List<Map<String, Object>> previous = jdbc.queryForList(
            "SELECT * FROM runs WHERE user_id=? AND client_request_id=?", identity.workspaceId(), request.getClientRequestId());
        if (!previous.isEmpty()) {
            if (!identity.subject().equals(previous.getFirst().get("created_by")))
                throw new ResponseStatusException(HttpStatus.CONFLICT, "请求编号已被其他成员使用");
            verifyReplay(identity, request, previous.getFirst(), basis);
            return views.visibleRun(String.valueOf(previous.getFirst().get("id")), identity);
        }
        if (basis == null) ResearchIntakePolicy.requireConfirmed(jdbc, mapper, identity, request);
        if ("restricted".equals(request.getDataPolicy()) ||
            ("internal".equals(request.getDataPolicy()) && !properties.isAllowInternalModelProcessing())) {
            throw new ResponseStatusException(HttpStatus.UNPROCESSABLE_CONTENT,
                "内部资料尚未获准由已配置模型处理；敏感资料禁止外发");
        }
        requireQueueSlot(identity.workspaceId());
        validateAttachments(identity, request.getAttachmentIds());
        String threadId = request.getThreadId() == null || request.getThreadId().isBlank()
            ? createThread(identity, request.normalizedTopic()).get("id").toString()
            : visibleThread(identity, request.getThreadId()).get("id").toString();
        String runId = uid();
        if (jdbc.queryForList("SELECT id FROM threads WHERE id=? AND user_id=? FOR KEY SHARE", threadId, identity.workspaceId()).isEmpty())
            throw new ResponseStatusException(HttpStatus.CONFLICT, "会话已删除，请刷新后重新提交");
        String stamp = now();
        jdbc.update("""
            INSERT INTO runs(
            id,user_id,thread_id,topic,mode,status,created_at,updated_at,client_request_id,created_by,data_policy,deadline_at,
            related_run_id,supplement_requirement_id,supplement_url,supplement_basis,supplement_query)
            VALUES(?,?,?,?,?,'queued',?,?,?,?,?,?,?,?,?,?,?)""", runId, identity.workspaceId(), threadId, request.normalizedTopic(),
            request.getMode(), stamp, stamp, request.getClientRequestId(), identity.subject(), request.getDataPolicy(),
            Instant.now().getEpochSecond() + properties.getMaxRunTotalSeconds(), request.getRelatedRunId(),
            basis == null ? null : basis.requirementId(), basis == null ? null : basis.url(),
            basis == null ? null : basis.fingerprint(), basis == null ? null : basis.query());
        for (int index = 0; index < request.getAttachmentIds().size(); index++) {
            jdbc.update("UPDATE attachments SET run_id=?,position=? WHERE id=? AND run_id=''", runId, index,
                request.getAttachmentIds().get(index));
        }
        event(runId, "queued", Map.of("message", "研究任务已创建"));
        outbox.enqueue(runId, "research.schedule", commandPayload(false, 0));
        access.audit(identity, "research.create", "run", runId);
        return views.visibleRun(runId, identity);
    }

    @Transactional
    public Map<String, Object> supplement(WorkspaceIdentity identity, String parentId, Requests.Supplement request) {
        lockIntakeAdmission(identity);
        Map<String, Object> parent = views.visibleRun(parentId, identity);
        if (parent.get("publication") != null && jdbc.queryForList(
                "SELECT id FROM runs WHERE user_id=? AND client_request_id=? AND related_run_id=? AND supplement_requirement_id IS NOT NULL",
                identity.workspaceId(), request.client_request_id(), parentId).isEmpty())
            throw new ResponseStatusException(HttpStatus.CONFLICT, "请从当前正式版本的对应未答项发起补查");
        return createSupplement(identity, parent, request.requirement_id(), request.source_url(),
            request.query(), request.client_request_id());
    }

    public String supplementQuery(WorkspaceIdentity identity, String parentId, String requirementId) {
        access.require(identity, "admin", "researcher");
        var parent = views.visibleRun(parentId, identity);
        return SupplementQuery.suggest(String.valueOf(parent.get("topic")), supplementTarget(parent, requirementId));
    }

    Map<String, Object> createSupplement(WorkspaceIdentity identity, String parentId, String requirementId,
                                        String sourceUrl, String query, String clientRequestId) {
        return createSupplement(identity, views.visibleRun(parentId, identity), requirementId, sourceUrl, query, clientRequestId);
    }

    private static String supplementTarget(Map<String, Object> parent, String requirementId) {
        if (!List.of("completed", "insufficient").contains(parent.get("status")))
            throw new ResponseStatusException(HttpStatus.CONFLICT, "研究生成结果后才能补查");
        Map<?, ?> validation = (Map<?, ?>) parent.get("validation");
        if (validation.get("requirements") instanceof List<?> items) {
            for (Object item : items) {
                if (item instanceof Map<?, ?> row && requirementId.equals(row.get("id"))
                    && !"answered".equals(row.get("status")) && row.get("text") instanceof String text) {
                    return text;
                }
            }
        }
        throw new ResponseStatusException(HttpStatus.CONFLICT, "该未答项已变更，请刷新报告后再试");
    }

    private Map<String, Object> createSupplement(WorkspaceIdentity identity, Map<String, Object> parent, String requirementId,
                                        String sourceUrl, String query, String clientRequestId) {
        String target = supplementTarget(parent, requirementId);
        String edited = SupplementQuery.edited(query);
        String chosen = edited == null ? SupplementQuery.suggest(String.valueOf(parent.get("topic")), target) : edited;
        String url = supplementUrl(sourceUrl, parent.get("data_policy"));
        String parentId = String.valueOf(parent.get("id"));
        var stored = jdbc.queryForMap("SELECT report,sources,validation FROM runs WHERE id=? AND user_id=?",
            parentId, identity.workspaceId());
        String basis = sha256(stored.get("report") + "\n" + stored.get("sources") + "\n" + stored.get("validation"));
        var request = new Requests.Run();
        request.setRelatedRunId(parentId);
        request.setThreadId(String.valueOf(parent.get("thread_id")));
        request.setClientRequestId(clientRequestId);
        request.setTopic(String.valueOf(parent.get("topic")));
        request.setDataPolicy(String.valueOf(parent.get("data_policy")));
        request.setMode("deep");
        return create(identity, request, new SupplementBasis(requirementId, url, basis, chosen, edited == null));
    }

    static String supplementUrl(String value, Object policy) {
        if (value == null || value.isBlank()) return null;
        if (!"public".equals(policy)) throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "内部研究只能使用资料库");
        URI uri;
        try { uri = URI.create(value.strip()); }
        catch (IllegalArgumentException invalid) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "请输入有效的公开来源 URL");
        }
        if (!List.of("http", "https").contains(Objects.toString(uri.getScheme(), "")) ||
            uri.getHost() == null || uri.getRawUserInfo() != null)
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "请输入有效的公开来源 URL");
        return uri.toString();
    }

    private static String sha256(String value) {
        try {
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(value.getBytes(StandardCharsets.UTF_8)));
        } catch (NoSuchAlgorithmException error) {
            throw new IllegalStateException(error);
        }
    }

    private record SupplementBasis(String requirementId, String url, String fingerprint, String query, boolean defaultQuery) {}

    @Transactional
    public Map<String, Object> cancel(WorkspaceIdentity identity, String runId) {
        platform.lockCurrent(identity.subject(), identity.issuedAt());
        access.require(identity, "admin", "researcher");
        lockWorkspaceAdmission(identity.workspaceId());
        views.visibleRun(runId, identity);
        int changed = jdbc.update("""
            UPDATE runs SET status='cancelled',updated_at=? WHERE id=? AND user_id=?
            AND status IN ('queued','running','interrupted')""", now(), runId, identity.workspaceId());
        if (changed > 0) {
            event(runId, "cancelled", Map.of("message", "任务已停止"));
            outbox.enqueueAbort(runId);
            access.audit(identity, "research.cancel", "run", runId);
        }
        return views.visibleRun(runId, identity);
    }

    @Transactional
    public Map<String, Object> resume(WorkspaceIdentity identity, String runId) {
        platform.lockCurrent(identity.subject(), identity.issuedAt());
        access.require(identity, "admin", "researcher");
        lockQueueAdmission(identity.workspaceId());
        Map<String, Object> run = views.visibleRun(runId, identity);
        if (!Boolean.TRUE.equals(run.get("can_resume"))) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "该任务不可继续；请处理错误原因或缩小问题重新提交");
        }
        if (!"interrupted".equals(run.get("status"))) requireQueueSlot(identity.workspaceId());
        jdbc.update("UPDATE runs SET status='queued',updated_at=? WHERE id=? AND user_id=?", now(), runId, identity.workspaceId());
        event(runId, "queued", Map.of("message", "任务已提交恢复"));
        outbox.enqueue(runId, "research.resume", commandPayload(true, ((Number) run.get("attempt_count")).intValue()));
        access.audit(identity, "research.resume", "run", runId);
        return views.visibleRun(runId, identity);
    }

    @Transactional
    public Map<String, Object> createThread(WorkspaceIdentity identity, String title) {
        platform.lockCurrent(identity.subject(), identity.issuedAt());
        access.require(identity, "admin", "researcher");
        jdbc.query("SELECT pg_advisory_xact_lock(hashtext(?))", result -> null, "thread:" + identity.workspaceId());
        int index = 1;
        while (!jdbc.queryForList("SELECT id FROM threads WHERE user_id=? AND thread_key=?", identity.workspaceId(),
            "thread%02d".formatted(index)).isEmpty()) index++;
        Map<String, Object> thread = Map.of("id", uid(), "user_id", identity.workspaceId(),
            "title", title.strip().substring(0, Math.min(100, title.strip().length())),
            "thread_key", "thread%02d".formatted(index), "created_at", now());
        jdbc.update("INSERT INTO threads(id,user_id,title,thread_key,created_at,created_by) VALUES(?,?,?,?,?,?)",
            thread.get("id"), thread.get("user_id"), thread.get("title"), thread.get("thread_key"), thread.get("created_at"), identity.subject());
        return thread;
    }

    public Map<String, Object> resolveThread(String workspaceId, String reference) {
        List<Map<String, Object>> rows = jdbc.queryForList(
            "SELECT * FROM threads WHERE user_id=? AND (id=? OR thread_key=?)", workspaceId, reference, reference);
        if (rows.isEmpty()) throw new ResponseStatusException(HttpStatus.NOT_FOUND, "会话不存在");
        return rows.getFirst();
    }

    public Map<String, Object> visibleThread(WorkspaceIdentity identity, String reference) {
        Map<String, Object> thread = resolveThread(identity.workspaceId(), reference);
        if (!identity.hasRole("admin") && !identity.subject().equals(thread.get("created_by")))
            throw new ResponseStatusException(HttpStatus.NOT_FOUND, "会话不存在");
        return thread;
    }

    private void verifyReplay(WorkspaceIdentity identity, Requests.Run request, Map<String, Object> previous, SupplementBasis basis) {
        List<String> attachments = jdbc.queryForList(
            "SELECT id FROM attachments WHERE run_id=? AND status='ready' ORDER BY position", String.class, previous.get("id"));
        boolean threadMatches = true;
        if (request.getThreadId() != null && !request.getThreadId().isBlank()) {
            threadMatches = Objects.equals(visibleThread(identity, request.getThreadId()).get("id"), previous.get("thread_id"));
        }
        if (!Objects.equals(previous.get("topic"), request.normalizedTopic())
            || !Objects.equals(previous.get("mode"), request.getMode())
            || !Objects.equals(previous.get("data_policy"), request.getDataPolicy())
            || !Objects.equals(previous.get("related_run_id"), request.getRelatedRunId())
            || !Objects.equals(previous.get("supplement_requirement_id"), basis == null ? null : basis.requirementId())
            || !Objects.equals(previous.get("supplement_url"), basis == null ? null : basis.url())
            || !sameSupplementQuery(previous.get("supplement_query"), basis)
            || !attachments.equals(request.getAttachmentIds()) || !threadMatches) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "同一个请求编号不能提交不同内容");
        }
    }

    private static boolean sameSupplementQuery(Object stored, SupplementBasis basis) {
        return basis == null ? stored == null
            : Objects.equals(stored, basis.query()) || stored == null && basis.defaultQuery();
    }

    private void validateAttachments(WorkspaceIdentity identity, List<String> attachmentIds) {
        for (String id : attachmentIds) {
            List<Map<String, Object>> rows = jdbc.queryForList("""
                SELECT id FROM attachments WHERE id=? AND user_id=?
                AND owner_subject=? AND status='ready' AND run_id=''""", id, identity.workspaceId(), identity.subject());
            if (rows.isEmpty()) throw new ResponseStatusException(HttpStatus.UNPROCESSABLE_CONTENT, "图片不存在、已使用或不可访问");
        }
    }

    private void event(String runId, String type, Map<String, Object> data) {
        try {
            jdbc.update("INSERT INTO events(run_id,type,data,created_at) VALUES(?,?,?,?)",
                runId, type, mapper.writeValueAsString(data), now());
        } catch (JacksonException error) {
            throw new IllegalStateException(error);
        }
    }

    private void lockQueueAdmission(String workspaceId) {
        jdbc.query("SELECT pg_advisory_xact_lock(?)", result -> null,
            PlatformAccess.lockId("research-global-queue-admission"));
        lockWorkspaceAdmission(workspaceId);
    }

    private void requireQueueSlot(String workspaceId) {
        jdbc.query("""
            SELECT COUNT(*) AS total, COUNT(*) FILTER (WHERE user_id=?) AS workspace_total
            FROM runs WHERE status IN ('queued','interrupted')""", rows -> {
            rows.next();
            if (rows.getLong("total") >= properties.getMaxQueuedRuns()) {
                throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE, "平台待处理任务已满，请稍后重试");
            }
            if (rows.getLong("workspace_total") >= properties.getWorkspaceMaxQueuedRuns()) {
                throw new ResponseStatusException(HttpStatus.TOO_MANY_REQUESTS, "当前工作空间待处理任务已满，请稍后重试");
            }
            return null;
        }, workspaceId);
    }

    public void lockIntakeAdmission(WorkspaceIdentity identity) {
        // The caller owns a transaction; lock in the same order as direct create before the intake row.
        platform.lockCurrent(identity.subject(), identity.issuedAt());
        lockQueueAdmission(identity.workspaceId());
    }

    private void lockWorkspaceAdmission(String workspaceId) {
        jdbc.query("SELECT pg_advisory_xact_lock(?)", result -> null,
            PlatformAccess.lockId("workspace:" + workspaceId));
    }

    private String commandPayload(boolean resume, int attempt) {
        try {
            return mapper.writeValueAsString(ResearchCommandContract.schedule(resume, attempt));
        } catch (JacksonException error) {
            throw new IllegalStateException(error);
        }
    }
}
