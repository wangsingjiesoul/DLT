package com.fluxword.exam;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fluxword.entity.User;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestAttribute;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import java.util.List;
import java.util.Map;
import java.util.UUID;

@RestController
@RequestMapping("/api/exam")
public class ChoiceRoundController {
    static final int MAX_QUESTIONS = 200;
    private static final int BATCH_SIZE = 20;
    private final NamedParameterJdbcTemplate db;
    private final ObjectMapper mapper;

    public ChoiceRoundController(NamedParameterJdbcTemplate db, ObjectMapper mapper) {
        this.db = db;
        this.mapper = mapper;
    }

    public record ChoiceRef(long id, long paper_id, UUID eventId) {}
    public record Round(List<ChoiceRef> questions) {}
    public record Feedback(UUID eventId, String choice, int elapsedMs, boolean correct, String answer,
                           String explanation) {}
    public record Progress(long id, long paper_id, String category, int source_position, boolean favorite,
                           Boolean last_correct, boolean answeredToday, Feedback result) {}

    private static final String VISIBLE_REFS = """
        FROM jsonb_to_recordset(CAST(:refs AS jsonb)) AS r(id bigint,paper_id bigint,"eventId" uuid)
        JOIN fluxexam_papers p ON p.id=r.paper_id AND p.published
        JOIN fluxexam_sources s ON s.id=p.source_id AND (s.owner_id IS NULL OR s.owner_id=:uid)
        JOIN fluxexam_paper_questions pq ON pq.paper_id=p.id AND pq.question_id=r.id
        JOIN fluxexam_questions q ON q.id=pq.question_id
        """;

    private Map<String,Object> parameters(User user, Round round, int limit) throws JsonProcessingException {
        var refs = round.questions();
        if (refs == null || refs.isEmpty() || refs.size() > limit ||
                refs.stream().anyMatch(r -> r == null || r.id() <= 0 || r.paper_id() <= 0) ||
                refs.stream().map(ChoiceRef::id).distinct().count() != refs.size()) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        }
        return Map.of("uid", user.getId(), "refs", mapper.writeValueAsString(refs));
    }

    @PostMapping("/random/batch")
    public List<Map<String,Object>> randomBatch(@RequestAttribute("user") User user,
                                               @RequestBody Round batch) throws JsonProcessingException {
        var rows = db.queryForList("""
            SELECT q.id,p.id AS paper_id,q.stem,q.knowledge_point,q.options->>0 AS a,q.options->>1 AS b,
                   q.options->>2 AS c,q.options->>3 AS d,m.content AS material
            """ + VISIBLE_REFS + """
            LEFT JOIN fluxexam_materials m ON m.id=q.material_id
            """, parameters(user, batch, BATCH_SIZE));
        if (rows.size() != batch.questions().size()) throw new ResponseStatusException(HttpStatus.NOT_FOUND);
        return rows;
    }

    @PostMapping("/round/resume")
    public List<Progress> resume(@RequestAttribute("user") User user,
                                 @RequestBody Round round) throws JsonProcessingException {
        // A previous attempt on the same question is not proof of an answer in this round.
        return db.query("""
            SELECT q.id,p.id AS paper_id,q.category,coalesce(pq.source_no,pq.position) AS source_position,
                   f.user_id IS NOT NULL AS favorite,g.correct AS last_correct,
                   (g.created_at AT TIME ZONE 'Asia/Shanghai')::date =
                       (now() AT TIME ZONE 'Asia/Shanghai')::date AS answered_today,
                   a.event_id,a.choice,a.elapsed_ms,a.correct,
                   CASE WHEN a.id IS NOT NULL THEN q.answer END AS answer,
                   CASE WHEN a.id IS NOT NULL THEN q.explanation END AS explanation
            """ + VISIBLE_REFS + """
            LEFT JOIN fluxexam_favorites f ON f.question_id=q.id AND f.user_id=:uid
            LEFT JOIN fluxexam_progress g ON g.question_id=q.id AND g.user_id=:uid
            LEFT JOIN fluxexam_attempts a ON a.user_id=:uid AND a.event_id=r."eventId"
                AND a.question_id=q.id AND a.paper_id=p.id
            """, parameters(user, round, MAX_QUESTIONS), (row, i) -> {
                UUID event = row.getObject("event_id", UUID.class);
                Feedback result = event == null ? null : new Feedback(event, row.getString("choice"),
                        row.getInt("elapsed_ms"), row.getBoolean("correct"), row.getString("answer"),
                        row.getString("explanation"));
                return new Progress(row.getLong("id"), row.getLong("paper_id"), row.getString("category"),
                        row.getInt("source_position"), row.getBoolean("favorite"),
                        row.getObject("last_correct", Boolean.class), row.getBoolean("answered_today"), result);
            });
    }
}
