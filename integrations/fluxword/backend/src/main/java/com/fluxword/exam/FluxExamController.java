package com.fluxword.exam;

import com.fluxword.entity.User;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

import java.util.List;
import java.util.Map;
import java.util.UUID;

@RestController
@RequestMapping("/api/exam")
public class FluxExamController {
    private final JdbcTemplate db;

    public FluxExamController(JdbcTemplate db) {
        this.db = db;
    }

    // Write errors directly: forwarding to /error re-enters the site's authentication chain.
    @ExceptionHandler(ResponseStatusException.class)
    public ResponseEntity<Void> status(ResponseStatusException e) {
        return ResponseEntity.status(e.getStatusCode()).build();
    }

    @ExceptionHandler(HttpMessageNotReadableException.class)
    public ResponseEntity<Void> malformed() {
        return ResponseEntity.badRequest().build();
    }

    private static final String VISIBLE = """
        FROM fluxexam_papers p
        JOIN fluxexam_sources s ON s.id=p.source_id
        JOIN fluxexam_paper_questions pq ON pq.paper_id=p.id
        JOIN fluxexam_questions q ON q.id=pq.question_id
        WHERE p.published AND (s.owner_id IS NULL OR s.owner_id=?)
        """;

    @GetMapping("/papers")
    public List<Map<String,Object>> papers(@RequestAttribute("user") User user) {
        return db.queryForList("""
            SELECT p.id,p.title,p.exam_year,p.province,p.level,p.exam_type,s.kind,s.label,
                   s.owner_id IS NOT NULL AS personal,count(*) AS total
            """ + VISIBLE + """
            GROUP BY p.id,s.id ORDER BY (p.province='河南') DESC,p.exam_year DESC,p.id
            """, user.getId());
    }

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

    @GetMapping("/overview")
    public Map<String,Object> overview(@RequestAttribute("user") User user) {
        return db.queryForMap(CATALOG + """
            SELECT count(*) AS total, count(last_correct) AS done,
                   count(*) FILTER (WHERE last_correct=false) AS wrong,
                   count(*) FILTER (WHERE (created_at AT TIME ZONE 'Asia/Shanghai')::date =
                       (now() AT TIME ZONE 'Asia/Shanghai')::date) AS today
            FROM practice
            """, user.getId(), "", "", user.getId(), user.getId());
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

    @GetMapping("/catalog")
    public List<Map<String,Object>> catalog(@RequestAttribute("user") User user,
                                           @RequestParam(defaultValue="") String province) {
        return db.queryForList(CATALOG + PROFILE + """
            SELECT * FROM profile ORDER BY category,knowledge_point
            """, user.getId(), province, province, user.getId(), user.getId());
    }

    @GetMapping("/adaptive")
    public List<Map<String,Object>> adaptive(@RequestAttribute("user") User user,
            @RequestParam(defaultValue="") String province, @RequestParam(defaultValue="10") int limit) {
        if (limit < 1 || limit > 20) throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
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
            """, user.getId(), province, province, user.getId(), user.getId(), limit);
    }

    @GetMapping("/practice")
    public List<Map<String,Object>> practice(@RequestAttribute("user") User user,
            @RequestParam(defaultValue="") String province, @RequestParam(defaultValue="") String category,
            @RequestParam(defaultValue="") String point, @RequestParam(defaultValue="all") String mode,
            @RequestParam(defaultValue="0") long after, @RequestParam(defaultValue="50") int limit) {
        if (after < 0 || limit < 1 || limit > 50) throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        String filter = switch (mode) {
            case "wrong" -> " AND v.last_correct=false ";
            case "saved" -> " AND v.favorite ";
            case "all" -> "";
            default -> throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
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
            """, user.getId(), province, province, user.getId(), user.getId(), category, category, point, point,
            after,limit+1);
        if (items.size()>limit) {
            items.removeLast();
            items.getLast().put("has_more",true);
        }
        return items;
    }

    @GetMapping("/papers/{paper}")
    public List<Map<String,Object>> questions(@RequestAttribute("user") User user, @PathVariable long paper) {
        var items = db.queryForList("""
            WITH visible AS (
                SELECT coalesce(pq.source_no,pq.position) AS position,q.id,q.category,q.knowledge_point,q.stem,q.material_id,
                       q.options->>0 AS a,q.options->>1 AS b,q.options->>2 AS c,q.options->>3 AS d
            """ + VISIBLE + """
                AND p.id=?
            )
            SELECT v.*,m.content AS material,g.correct AS last_correct,f.user_id IS NOT NULL AS favorite
            FROM visible v
            LEFT JOIN fluxexam_materials m ON m.id=v.material_id
            LEFT JOIN fluxexam_progress g ON g.question_id=v.id AND g.user_id=?
            LEFT JOIN fluxexam_favorites f ON f.question_id=v.id AND f.user_id=?
            ORDER BY v.position
            """, user.getId(), paper, user.getId(), user.getId());
        if (items.isEmpty()) throw new ResponseStatusException(HttpStatus.NOT_FOUND);
        return items;
    }

    @GetMapping("/papers/{paper}/{question}/assets/{digest}")
    public ResponseEntity<byte[]> image(@RequestAttribute("user") User user, @PathVariable long paper,
                                        @PathVariable long question, @PathVariable String digest) {
        if (!digest.matches("[a-f0-9]{64}")) throw new ResponseStatusException(HttpStatus.NOT_FOUND);
        String tag = "[[img:" + digest + "]]";
        var images = db.query("""
            SELECT a.content FROM fluxexam_assets a WHERE a.digest=? AND EXISTS (
              SELECT 1
            """ + VISIBLE + """
              AND p.id=? AND q.id=? AND (
                strpos(q.stem,?)>0 OR strpos(q.options::text,?)>0 OR
                EXISTS (SELECT FROM fluxexam_materials m WHERE m.id=q.material_id AND strpos(m.content,?)>0)
                OR (strpos(q.explanation,?)>0 AND EXISTS (
                    SELECT FROM fluxexam_attempts e WHERE e.user_id=? AND e.question_id=q.id))
              )
            )
            """, (rs,n)->rs.getBytes(1),digest,user.getId(),paper,question,tag,tag,tag,tag,user.getId());
        if (images.isEmpty()) throw new ResponseStatusException(HttpStatus.NOT_FOUND);
        byte[] bytes = images.getFirst();
        return ResponseEntity.ok().header("Cache-Control","private, no-store")
            .header("Content-Type", bytes[0]==(byte)0x89 ? "image/png" : "image/jpeg").body(bytes);
    }

    private Map<String,Object> accessible(long user, long paper, long question) {
        var rows = db.queryForList("SELECT q.answer,q.explanation " + VISIBLE +
            " AND p.id=? AND q.id=? FOR SHARE OF p,s,pq,q", user, paper, question);
        if (rows.isEmpty()) throw new ResponseStatusException(HttpStatus.NOT_FOUND);
        return rows.getFirst();
    }

    public record Attempt(UUID eventId, String choice, Integer elapsedMs) {}

    @PostMapping("/papers/{paper}/{question}/answer")
    @Transactional
    public Map<String,Object> answer(@RequestAttribute("user") User user, @PathVariable long paper,
                                     @PathVariable long question, @RequestBody Attempt attempt) {
        if (attempt.eventId()==null || attempt.choice()==null || !attempt.choice().matches("[A-D]")
                || attempt.elapsedMs()==null || attempt.elapsedMs()<0 || attempt.elapsedMs()>86400000) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        }
        var key = accessible(user.getId(), paper, question);
        boolean correct = attempt.choice().equals(key.get("answer"));
        int inserted = db.update("""
            INSERT INTO fluxexam_attempts(user_id,event_id,paper_id,question_id,choice,elapsed_ms,correct)
            VALUES (?,?,?,?,?,?,?) ON CONFLICT (user_id,event_id) DO NOTHING
            """, user.getId(), attempt.eventId(), paper, question, attempt.choice(), attempt.elapsedMs(), correct);
        if (inserted == 0) {
            // A lost response may be retried, but an event cannot be reused for another answer.
            boolean same = Boolean.TRUE.equals(db.queryForObject("""
                SELECT paper_id=? AND question_id=? AND choice=? AND elapsed_ms=?
                FROM fluxexam_attempts WHERE user_id=? AND event_id=?
                """, Boolean.class, paper, question, attempt.choice(), attempt.elapsedMs(),
                user.getId(), attempt.eventId()));
            if (!same) throw new ResponseStatusException(HttpStatus.CONFLICT);
        }
        return Map.of("correct",correct,"answer",key.get("answer"),"explanation",key.get("explanation"));
    }

    public record Bookmark(Boolean favorite) {}

    @PutMapping("/papers/{paper}/{question}/favorite")
    @Transactional
    public Bookmark favorite(@RequestAttribute("user") User user, @PathVariable long paper,
                             @PathVariable long question, @RequestBody Bookmark bookmark) {
        if (bookmark.favorite()==null) throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        accessible(user.getId(), paper, question);
        if (bookmark.favorite()) {
            db.update("INSERT INTO fluxexam_favorites(user_id,question_id) VALUES (?,?) ON CONFLICT DO NOTHING",
                      user.getId(), question);
        } else {
            db.update("DELETE FROM fluxexam_favorites WHERE user_id=? AND question_id=?", user.getId(), question);
        }
        return bookmark;
    }
}
