package com.fluxword.exam;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDate;
import java.time.ZoneId;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

@Repository
@Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
public class HistoryRepository {
    private static final int PAGE_SIZE = 30;
    private static final int RETRY_SIZE = 20;
    private static final ZoneId BEIJING = ZoneId.of("Asia/Shanghai");
    private final JdbcTemplate db;

    public HistoryRepository(JdbcTemplate db) {
        this.db = db;
    }

    public record Topic(String category, String point, long mistakes, long questions, long pending) {}
    public record Page(List<Map<String,Object>> rows, Map<String,Object> totals, boolean more,
                       List<Map<String,Object>> retry, List<Topic> topics) {}

    private static final String CHOICE_HISTORY = """
        FROM fluxexam_attempts a JOIN fluxexam_questions q ON q.id=a.question_id
        JOIN fluxexam_papers p ON p.id=a.paper_id JOIN fluxexam_sources s ON s.id=p.source_id
        JOIN fluxexam_paper_questions pq ON pq.paper_id=p.id AND pq.question_id=q.id
        LEFT JOIN fluxexam_materials m ON m.id=q.material_id
        WHERE a.user_id=? AND (s.owner_id IS NULL OR s.owner_id=a.user_id) AND p.published
        """;
    private static final String ESSAY_HISTORY = """
        FROM fluxexam_essay_attempts a JOIN fluxexam_essay_questions q ON q.id=a.question_id
        JOIN fluxexam_essay_papers p ON p.id=q.paper_id
        WHERE a.user_id=? AND p.owner_id=a.user_id AND p.published
        """;

    public Page page(long userId, boolean essay, LocalDate day, long before) {
        return page(userId, essay, day, before, "", "");
    }

    public Page page(long userId, boolean essay, LocalDate day, long before, String category, String point) {
        List<Object> args = new ArrayList<>();
        args.add(userId);
        String from = essay ? ESSAY_HISTORY : CHOICE_HISTORY;
        if (day != null) {
            var start = day.atStartOfDay(BEIJING);
            from += " AND a.created_at>=? AND a.created_at<? ";
            args.add(start.toOffsetDateTime());
            args.add(start.plusDays(1).toOffsetDateTime());
        }
        // Keep the other topics available when the user drills into one of them.
        List<Topic> topics = !essay && before == 0 ? mistakeTopics(from, args) : List.of();
        if (!essay && !point.isEmpty()) {
            from += " AND q.category=? AND q.knowledge_point=? ";
            args.add(category);
            args.add(point);
        }
        String score = essay ? "" : ", count(*) FILTER (WHERE a.correct) AS correct ";
        var totals = db.queryForMap("SELECT count(*) AS total, coalesce(sum(a.elapsed_ms),0) AS duration "
                + score + from, args.toArray());
        List<Map<String,Object>> retry = List.of();
        if (!essay && before == 0 && !totals.get("total").equals(totals.get("correct"))) {
            retry = pendingMistakes(from, args);
        }
        if (before > 0) {
            from += " AND a.id<? ";
            args.add(before);
        }
        String fields = essay ? "q.position,NULL::boolean AS correct,left(q.prompt,75)"
                : "coalesce(pq.source_no,pq.position) AS position,a.correct,q.knowledge_point,left(q.stem,75)";
        args.add(PAGE_SIZE + 1);
        var rows = db.queryForList("""
            SELECT a.id,a.elapsed_ms,p.title,p.province,q.category,
                   to_char(a.created_at AT TIME ZONE 'Asia/Shanghai','YYYY-MM-DD HH24:MI:SS') AS submitted,
            """ + fields + " AS preview " + from + " ORDER BY a.id DESC LIMIT ?", args.toArray());
        boolean more = rows.size() > PAGE_SIZE;
        if (more) rows.removeLast();
        return new Page(rows, totals, more, retry, topics);
    }

    // The date selects mistakes. A correction on any later day retires that mistake.
    private static final String UNCORRECTED = """
        NOT EXISTS (
            SELECT 1 FROM fluxexam_attempts c
            WHERE c.user_id=m.user_id AND c.question_id=m.id AND c.id>m.attempt AND c.correct
        )
        """;

    private List<Topic> mistakeTopics(String from, List<Object> args) {
        return db.query("""
            WITH missed AS (
                SELECT q.id,a.user_id,q.category,q.knowledge_point,max(a.id) AS attempt,count(*) AS mistakes
            """ + from + """
                AND NOT a.correct GROUP BY q.id,a.user_id
            )
            SELECT m.category,m.knowledge_point,sum(m.mistakes) AS mistakes,count(*) AS questions,
                   count(*) FILTER (WHERE
            """ + UNCORRECTED + """
                   ) AS pending
            FROM missed m GROUP BY m.category,m.knowledge_point
            ORDER BY pending DESC,mistakes DESC,questions DESC,m.category,m.knowledge_point
            """, (row, i) -> new Topic(row.getString("category"), row.getString("knowledge_point"),
                row.getLong("mistakes"), row.getLong("questions"), row.getLong("pending")), args.toArray());
    }

    private List<Map<String,Object>> pendingMistakes(String from, List<Object> args) {
        var params = new ArrayList<>(args);
        params.add(RETRY_SIZE);
        return db.queryForList("""
            WITH missed AS (
                SELECT DISTINCT ON (q.id) q.id,a.user_id,a.id AS attempt,p.id AS paper_id,q.category,
                       coalesce(pq.source_no,pq.position) AS source_position,p.title AS paper_title,s.kind
            """ + from + """
                AND NOT a.correct ORDER BY q.id,a.id DESC
            )
            SELECT m.id,m.paper_id,m.category,m.source_position,m.paper_title,m.kind,
                   f.user_id IS NOT NULL AS favorite
            FROM missed m
            LEFT JOIN fluxexam_favorites f ON f.user_id=m.user_id AND f.question_id=m.id
            WHERE
            """ + UNCORRECTED + """
            ORDER BY (SELECT max(t.id) FROM fluxexam_attempts t
                      WHERE t.user_id=m.user_id AND t.question_id=m.id)
            LIMIT ?
            """, params.toArray());
    }

    List<Map<String,Object>> detail(long userId, boolean essay, long id) {
        String query = essay ? """
            SELECT q.id,p.title,q.prompt,a.body,q.reference_text,a.elapsed_ms
            """ + ESSAY_HISTORY : """
            SELECT q.id,p.id AS paper_id,p.title,m.content AS material,q.stem,q.options::text AS options,
                   a.choice,q.answer,q.explanation,a.elapsed_ms
            """ + CHOICE_HISTORY;
        return db.queryForList(query + " AND a.id=?", userId, id);
    }
}
