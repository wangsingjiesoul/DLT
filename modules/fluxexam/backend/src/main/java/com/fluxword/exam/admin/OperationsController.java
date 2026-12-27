package com.fluxword.exam.admin;

import com.fluxword.entity.User;
import com.fasterxml.jackson.databind.JsonNode;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;
import java.util.*;

@RestController
@RequestMapping("/api/exam/admin")
public class OperationsController {
    private final JdbcTemplate db;
    private final Publications publications;
    private final Set<String> operators;

    public OperationsController(JdbcTemplate db, Publications publications, @Value("${FLUXEXAM_ADMIN_IDS:}") String ids) {
        this.db = db;
        this.publications = publications;
        this.operators = Set.copyOf(Arrays.asList(ids.split(",")));
    }

    private void authorize(User user) {
        if (!operators.contains(user.getId().toString())) throw new ResponseStatusException(HttpStatus.FORBIDDEN);
    }

    @GetMapping("/access")
    public Map<String,Boolean> access(@RequestAttribute("user") User user) {
        return Map.of("admin",operators.contains(user.getId().toString()));
    }

    @GetMapping
    public Map<String,Object> overview(@RequestAttribute("user") User user, @RequestParam(defaultValue="") String search,
                                       @RequestParam(defaultValue="0") long before) {
        authorize(user);
        if (search.length()>80 || before<0) throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        var stats = db.queryForMap("""
            WITH dates AS (SELECT (now() AT TIME ZONE 'Asia/Shanghai')::date AS today),
            activity AS (
                SELECT user_id,(created_at AT TIME ZONE 'Asia/Shanghai')::date AS day FROM fluxexam_attempts
                WHERE created_at>=now()-interval '8 days'
                UNION ALL
                SELECT user_id,(created_at AT TIME ZONE 'Asia/Shanghai')::date FROM fluxexam_essay_attempts
                WHERE created_at>=now()-interval '8 days'
            ), active AS (SELECT DISTINCT user_id FROM activity,dates WHERE day=today)
            SELECT (SELECT count(*) FROM fluxword_users) AS accounts,
                (SELECT count(*) FROM active) AS active,
                (SELECT count(*) FROM activity,dates WHERE day=today) AS answers,
                (SELECT count(DISTINCT user_id) FROM activity,dates WHERE day=today-7) AS cohort,
                (SELECT count(DISTINCT user_id) FROM activity JOIN active USING(user_id), dates WHERE day=today-7) AS returning,
                (SELECT count(*) FROM fluxexam_review_quotas,dates WHERE usage_day=today) AS reviews,
                (SELECT coalesce(sum(cost_cents),0) FROM fluxexam_review_quotas,dates WHERE usage_day=today) AS reserved
            """);
        return Map.of("stats",stats,
            "accounts",db.queryForList("""
                SELECT id,username,suspended FROM fluxword_users
                WHERE strpos(lower(username),lower(?))>0 AND (?=0 OR id<?) ORDER BY id DESC LIMIT 30
                """,search,before,before),
            "news",db.queryForList("SELECT id,body FROM fluxexam_announcements WHERE visible ORDER BY id DESC LIMIT 20"),
            "feedback",db.queryForList("""
                SELECT id,subject,question_id,body FROM fluxexam_feedback WHERE response IS NULL ORDER BY id LIMIT 50
                """),
            "papers",db.queryForList("""
                SELECT id,subject,document->>'title' AS title,status,version,trial,permission_note FROM fluxexam_publications
                WHERE (?=0 OR id<?) ORDER BY id DESC LIMIT 30
                """,before,before),
            "logs",db.queryForList("SELECT actor,action,target,created_at FROM fluxexam_admin_logs ORDER BY id DESC LIMIT 30"));
    }

    @GetMapping("/document/{id}")
    public Map<String,Object> document(@RequestAttribute("user") User user,@PathVariable long id) {
        authorize(user);
        return db.queryForList("""
            SELECT document::text AS content,subject,permission_note,trial,status,version FROM fluxexam_publications WHERE id=?
            """,id).stream().findFirst().orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND));
    }

    public record Change(String action, long id, long version, String text, String subject, JsonNode document, boolean trial) {}

    @Transactional
    @PostMapping
    public Map<String,Long> change(@RequestAttribute("user") User user,@RequestBody Change change) {
        authorize(user);
        String text = Objects.toString(change.text(),"").strip();
        if (text.length()>1500 || change.action()==null) throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        long id = change.id();
        switch (change.action()) {
            case "suspend","restore" -> {
                if (operators.contains(Long.toString(id))) throw new ResponseStatusException(HttpStatus.FORBIDDEN);
                require(db.update("UPDATE fluxword_users SET suspended=?,session_version=session_version+1 WHERE id=?",
                    change.action().equals("suspend"),id));
            }
            case "announce" -> {
                if (text.isBlank()) throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
                id = db.queryForObject("INSERT INTO fluxexam_announcements(body) VALUES (?) RETURNING id",Long.class,text);
            }
            case "withdraw" -> require(db.update("UPDATE fluxexam_announcements SET visible=false WHERE id=? AND visible",id));
            case "reply" -> {
                if (text.isBlank()) throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
                require(db.update("UPDATE fluxexam_feedback SET response=? WHERE id=? AND response IS NULL",text,id));
            }
            case "draft","submit","publish","retire","return" -> id = publications.update(change,text);
            default -> throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        }
        db.update("INSERT INTO fluxexam_admin_logs(actor,action,target) VALUES (?,?,?)",user.getId(),change.action(),id);
        return Map.of("id",id);
    }

    static void require(int rows) {
        if (rows!=1) throw new ResponseStatusException(HttpStatus.CONFLICT);
    }
}
