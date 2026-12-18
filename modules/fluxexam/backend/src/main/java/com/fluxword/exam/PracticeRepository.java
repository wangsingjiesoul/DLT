package com.fluxword.exam;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

import java.util.List;
import java.util.Map;

@Repository
public class PracticeRepository {
    private final JdbcTemplate db;

    public PracticeRepository(JdbcTemplate db) {
        this.db = db;
    }

    static final String VISIBLE = """
        FROM fluxexam_papers p
        JOIN fluxexam_sources s ON s.id=p.source_id
        JOIN fluxexam_paper_questions pq ON pq.paper_id=p.id
        JOIN fluxexam_questions q ON q.id=pq.question_id
        WHERE p.published AND (s.owner_id IS NULL OR s.owner_id=?)
        """;

    // Choose a visible paper for each question before joining personal history. A question
    // shared by several papers is counted once and still has a valid grading endpoint.
    private static final String CATALOG = """
        WITH visible AS (
            SELECT DISTINCT ON (q.id) q.id,q.category,q.knowledge_point,p.id AS paper_id,
                   p.exam_year,coalesce(pq.source_no,pq.position) AS source_position
        """ + VISIBLE + """
            AND (?='' OR p.province=?)
            ORDER BY q.id,p.exam_year DESC,p.id
        ), latest AS (
            SELECT DISTINCT ON (question_id) question_id,correct,elapsed_ms,created_at
            FROM fluxexam_attempts WHERE user_id=? ORDER BY question_id,id DESC
        ), practice AS (
            SELECT v.*,g.correct AS last_correct,g.elapsed_ms,g.created_at,f.user_id IS NOT NULL AS favorite
            FROM visible v
            LEFT JOIN latest g ON g.question_id=v.id
            LEFT JOIN fluxexam_favorites f ON f.question_id=v.id AND f.user_id=?
        )
        """;

    Map<String,Object> overview(long userId) {
        return db.queryForMap(CATALOG + """
            SELECT count(*) AS total, count(last_correct) AS done,
                   count(*) FILTER (WHERE last_correct=false) AS wrong,
                   count(*) FILTER (WHERE (created_at AT TIME ZONE 'Asia/Shanghai')::date =
                       (now() AT TIME ZONE 'Asia/Shanghai')::date) AS today
            FROM practice
            """, userId, "", "", userId, userId);
    }

    private static final String PROFILE = """
        , profile AS (
            SELECT category,knowledge_point,count(*) AS total,count(last_correct) AS done,
                   count(*) FILTER (WHERE last_correct=false) AS wrong,
                   count(*) FILTER (WHERE favorite) AS saved,
                   count(*) FILTER (WHERE last_correct AND elapsed_ms>90000) AS slow,
                   round(avg(elapsed_ms)/1000,1) AS seconds
            FROM practice GROUP BY category,knowledge_point
        )
        """;

    List<Map<String,Object>> catalog(long userId, String province) {
        return db.queryForList(CATALOG + PROFILE + """
            SELECT * FROM profile ORDER BY category,knowledge_point
            """, userId, province, province, userId, userId);
    }

    List<Map<String,Object>> adaptive(long userId, String province, int limit, boolean daily) {
        // Interleave errors, related new questions, slow answers and exploration.
        // A sparse bucket gives up its slots to the other buckets.
        return db.queryForList(CATALOG + PROFILE + """
            , candidates AS (
                SELECT v.*, (2.0*p.wrong+p.slow)/(p.done+2) AS priority,
                       CASE WHEN v.last_correct=false THEN 'retry'
                            WHEN v.last_correct IS NULL AND p.wrong+p.slow>0 THEN 'related'
                            WHEN v.elapsed_ms>90000 THEN 'speed'
                            WHEN v.last_correct IS NULL THEN 'new'
                            ELSE 'review' END AS reason
                FROM practice v JOIN profile p USING (category,knowledge_point)
                WHERE NOT ? OR v.created_at IS NULL
                   OR (v.created_at AT TIME ZONE 'Asia/Shanghai')::date < (now() AT TIME ZONE 'Asia/Shanghai')::date
            ), spread AS (
                SELECT *,row_number() OVER (
                    PARTITION BY reason,category ORDER BY priority DESC,created_at ASC,random()
                ) AS turn
                FROM candidates
            ), ranked AS (
                SELECT *,row_number() OVER (
                    PARTITION BY reason ORDER BY turn,priority DESC,random()
                ) AS slot
                FROM spread
            )
            SELECT id,paper_id,category,source_position,favorite,last_correct,reason
            FROM ranked
            ORDER BY CASE reason WHEN 'retry' THEN 3*(slot-1)
                                 WHEN 'related' THEN 3*(slot-1)+1
                                 WHEN 'speed' THEN 6*(slot-1)+2
                                 WHEN 'new' THEN 6*(slot-1)+5
                                 ELSE 1000+slot END
            LIMIT ?
            """, userId, province, province, userId, userId, daily, limit);
    }

    List<Map<String,Object>> questions(long userId, String province, String category, String point,
                                       String mode, long after, int limit) {
        String filter = switch (mode) {
            case "wrong" -> " AND v.last_correct=false ";
            case "saved" -> " AND v.favorite ";
            case "all" -> "";
            default -> throw new IllegalArgumentException("Invalid mode");
        };
        var items = db.queryForList(CATALOG + """
            , batch AS (
                SELECT v.* FROM practice v
                WHERE (?='' OR v.category=?) AND (?='' OR v.knowledge_point=?) AND v.id>?
            """ + filter + """
                ORDER BY v.id LIMIT ?
            )
            SELECT v.id,v.category,v.knowledge_point,v.paper_id,v.exam_year,v.source_position,
                   v.last_correct,v.favorite,q.stem,m.content AS material,
                   q.options->>0 AS a,q.options->>1 AS b,q.options->>2 AS c,q.options->>3 AS d
            FROM batch v JOIN fluxexam_questions q ON q.id=v.id
            LEFT JOIN fluxexam_materials m ON m.id=q.material_id
            ORDER BY v.id
            """, userId, province, province, userId, userId, category, category, point, point,
            after,limit+1);
        if (items.size()>limit) {
            items.removeLast();
            items.getLast().put("has_more",true);
        }
        return items;
    }
}
