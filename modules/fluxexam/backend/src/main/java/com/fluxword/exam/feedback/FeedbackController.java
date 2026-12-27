package com.fluxword.exam.feedback;

import com.fluxword.entity.User;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;
import java.util.*;

@RestController
@RequestMapping("/api/exam/feedback")
public class FeedbackController {
    private final JdbcTemplate db;
    public FeedbackController(JdbcTemplate db) { this.db=db; }

    public record Report(String subject, Long question, String body) {}

    @GetMapping
    public List<Map<String,Object>> mine(@RequestAttribute("user") User user) {
        return db.queryForList("""
            SELECT subject,question_id,body,response,created_at FROM fluxexam_feedback
            WHERE user_id=? ORDER BY id DESC LIMIT 20
            """,user.getId());
    }

    @PostMapping
    @Transactional
    public Map<String,Boolean> send(@RequestAttribute("user") User user,@RequestBody Report report) {
        if (report.subject()==null || report.body()==null || report.body().isBlank() || report.body().length()>1500)
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        long uid=user.getId();
        boolean visible=switch (report.subject()) {
            case "site" -> report.question()==null;
            case "choice" -> db.queryForObject("""
                SELECT EXISTS(SELECT FROM fluxexam_paper_questions pq JOIN fluxexam_papers p ON pq.paper_id=p.id
                    JOIN fluxexam_sources s ON s.id=p.source_id
                    WHERE pq.question_id=? AND p.published AND (s.owner_id IS NULL OR s.owner_id=?))
                """,Boolean.class,report.question(),uid);
            case "essay" -> db.queryForObject("""
                SELECT EXISTS(SELECT FROM fluxexam_essay_questions q JOIN fluxexam_essay_papers p ON q.paper_id=p.id
                    WHERE q.id=? AND p.published AND (p.owner_id IS NULL OR p.owner_id=?))
                """,Boolean.class,report.question(),uid);
            default -> false;
        };
        if (!visible) throw new ResponseStatusException(HttpStatus.NOT_FOUND);
        db.queryForList("SELECT pg_advisory_xact_lock(hashtextextended('feedback:'||?::text,0))",uid);
        if (db.queryForObject("SELECT count(*) FROM fluxexam_feedback WHERE user_id=? AND created_at>now()-interval '1 day'",
            Long.class,uid)>=20) throw new ResponseStatusException(HttpStatus.TOO_MANY_REQUESTS);
        db.update("INSERT INTO fluxexam_feedback(user_id,subject,question_id,body) VALUES (?,?,?,?)",
            uid,report.subject(),report.question(),report.body().strip());
        return Map.of("submitted",true);
    }
}
