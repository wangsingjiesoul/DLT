package com.fluxword.exam.catalog;

import com.fluxword.service.EmailVerification;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;
import java.util.Map;

@RestController
@RequestMapping("/api/exam/trial")
public class TrialController {
    private final JdbcTemplate db;
    private final EmailVerification mail;

    public TrialController(JdbcTemplate db, EmailVerification mail) {
        this.db = db;
        this.mail = mail;
    }

    @GetMapping
    public Map<String,Object> preview() {
        var questions = db.queryForList("""
            SELECT DISTINCT ON (id) paper_id,id,stem,options,material,category
            FROM fluxexam_trial_questions ORDER BY id,paper_id LIMIT 5
            """);
        var news = db.queryForList("SELECT body FROM fluxexam_announcements WHERE visible ORDER BY id DESC LIMIT 3");
        return Map.of("questions",questions,"mail",mail.enabled(),"news",news);
    }

    public record Answer(long paper, long question, String choice) {}

    @PostMapping
    public Map<String,Object> check(@RequestBody Answer input) {
        if (input.choice()==null || !input.choice().matches("[A-D]"))
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        return db.queryForList("""
            SELECT answer,explanation,answer=? AS correct FROM fluxexam_trial_questions WHERE paper_id=? AND id=?
            """,input.choice(),input.paper(),input.question()).stream().findFirst()
            .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND));
    }
}
