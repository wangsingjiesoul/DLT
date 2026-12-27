package com.fluxword.exam.mock;

import com.fluxword.entity.User;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.EnableScheduling;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.*;

@RestController
@EnableScheduling
@RequestMapping("/api/exam/mock")
public class MockController {
    private final JdbcTemplate db;
    private static final ZoneId BEIJING=ZoneId.of("Asia/Shanghai");

    public MockController(JdbcTemplate db) { this.db=db; }

    public record Start(boolean challenge, long paper, int minutes) {}
    public record Save(int version, int position, String choice, boolean marked, int elapsedMs, boolean finish) {}

    private static ResponseStatusException missing() {
        return new ResponseStatusException(HttpStatus.NOT_FOUND);
    }

    private void finishStale(long uid) {
        // Release an expired or withdrawn paper before looking for a resumable session.
        var stale=db.queryForList("""
            SELECT s.id FROM fluxexam_mock_sessions s
            WHERE s.user_id=? AND s.finished_at IS NULL AND (s.deadline<=clock_timestamp() OR NOT EXISTS (
                SELECT FROM fluxexam_mock_answers a JOIN fluxexam_papers p ON p.id=a.paper_id
                JOIN fluxexam_sources src ON p.source_id=src.id
                WHERE a.session_id=s.id AND p.published AND (src.owner_id IS NULL OR src.owner_id=s.user_id)))
            ORDER BY s.id FOR UPDATE
            """,Long.class,uid);
        stale.forEach(this::finish);
    }

    @Transactional
    @GetMapping
    public List<Map<String,Object>> recent(@RequestAttribute("user") User user,
                                            @RequestParam(required=false) Boolean challenge) {
        finishStale(user.getId());
        return db.queryForList("""
            SELECT s.id,s.title,s.challenge_day,s.finished_at,s.started_at,s.deadline,
                count(*) AS total,count(a.choice) AS answered,
                CASE WHEN s.finished_at IS NOT NULL THEN count(*) FILTER(WHERE a.choice=q.answer) END AS correct
            FROM fluxexam_mock_sessions s JOIN fluxexam_mock_answers a ON a.session_id=s.id
            JOIN fluxexam_questions q ON q.id=a.question_id
            JOIN fluxexam_papers p ON a.paper_id=p.id JOIN fluxexam_sources src ON src.id=p.source_id
            WHERE s.user_id=? AND p.published AND (src.owner_id IS NULL OR src.owner_id=s.user_id)
              AND (?::boolean IS NULL OR (s.challenge_day IS NOT NULL)=?)
            GROUP BY s.id ORDER BY s.finished_at DESC NULLS FIRST,s.id DESC LIMIT 20
            """,user.getId(),challenge,challenge);
    }

    @Transactional
    @PostMapping
    public Map<String,Object> start(@RequestAttribute("user") User user,@RequestBody Start options) {
        long uid=user.getId();
        db.queryForList("SELECT pg_advisory_xact_lock(hashtextextended('mock:'||?::text,0))",uid);
        LocalDate day=options.challenge() ? LocalDate.now(BEIJING) : null;
        finishStale(uid);
        var existing=db.queryForList("""
            SELECT id FROM fluxexam_mock_sessions WHERE user_id=? AND challenge_day IS NOT DISTINCT FROM ?::date
            AND (challenge_day IS NOT NULL OR finished_at IS NULL) FOR UPDATE
            """,Long.class,uid,day);
        if (!existing.isEmpty()) return read(user,existing.getFirst());
        int minutes=options.challenge() ? 15 : options.minutes();
        if (minutes<1 || minutes>240) throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        String title;
        if (options.challenge()) {
            title=day+" 每日挑战";
            prepareChallenge(day);
        } else {
            title=db.queryForList("""
                SELECT p.title FROM fluxexam_papers p JOIN fluxexam_sources s ON s.id=p.source_id
                WHERE p.id=? AND p.published AND (s.owner_id IS NULL OR s.owner_id=?)
                """,String.class,options.paper(),uid).stream().findFirst().orElseThrow(MockController::missing);
        }
        long id=db.queryForObject("""
            INSERT INTO fluxexam_mock_sessions(user_id,challenge_day,title,deadline)
            VALUES (?,?,?,now()+?*interval '1 minute') RETURNING id
            """,Long.class,uid,day,title,minutes);
        int count=options.challenge() ? db.update("""
            INSERT INTO fluxexam_mock_answers(session_id,position,paper_id,question_id)
            SELECT ?,d.position,d.paper_id,d.question_id FROM fluxexam_daily_challenges d
            JOIN fluxexam_trial_questions t ON t.paper_id=d.paper_id AND t.id=d.question_id WHERE d.day=?
            """,id,day) : db.update("""
            INSERT INTO fluxexam_mock_answers(session_id,position,paper_id,question_id)
            SELECT ?,position,paper_id,question_id FROM fluxexam_paper_questions WHERE paper_id=?
            """,id,options.paper());
        if (count==0) throw missing();
        return read(user,id);
    }

    private void prepareChallenge(LocalDate day) {
        db.queryForList("SELECT pg_advisory_xact_lock(6872451284)");
        db.update("""
            INSERT INTO fluxexam_daily_challenges(day,position,paper_id,question_id)
            SELECT ?,row_number() OVER (ORDER BY rank,id),paper_id,id FROM (
                SELECT id,min(paper_id) AS paper_id,md5(?::text||':'||id::text) AS rank
                FROM fluxexam_trial_questions
                WHERE NOT EXISTS(SELECT 1 FROM fluxexam_daily_challenges WHERE day=?)
                GROUP BY id ORDER BY rank,id LIMIT 10
            ) candidates
            """,day,day,day);
    }

    private Map<String,Object> lock(long uid,long id) {
        return db.queryForList("""
            SELECT id,title,version,challenge_day,finished_at,started_at,deadline,
                greatest(0,extract(epoch FROM deadline-clock_timestamp())*1000)::bigint AS remaining
            FROM fluxexam_mock_sessions WHERE id=? AND user_id=? FOR UPDATE
            """,id,uid).stream().findFirst().orElseThrow(MockController::missing);
    }

    @Transactional
    @GetMapping("/{id}")
    public Map<String,Object> read(@RequestAttribute("user") User user,@PathVariable long id) {
        var session=lock(user.getId(),id);
        if (session.get("finished_at")==null && (long)session.get("remaining")==0) {
            finish(id);
            session=lock(user.getId(),id);
        }
        var rows=db.queryForList("""
            SELECT a.position,a.paper_id,a.question_id AS id,a.choice,a.marked,a.elapsed_ms,
                q.stem,q.category,q.options::text AS options,m.content AS material,
                CASE WHEN s.finished_at IS NOT NULL THEN q.answer END AS answer,
                CASE WHEN s.finished_at IS NOT NULL THEN q.explanation END AS explanation
            FROM fluxexam_mock_sessions s JOIN fluxexam_mock_answers a ON a.session_id=s.id
            JOIN fluxexam_questions q ON a.question_id=q.id
            JOIN fluxexam_papers p ON a.paper_id=p.id JOIN fluxexam_sources src ON src.id=p.source_id
            LEFT JOIN fluxexam_materials m ON m.id=q.material_id
            WHERE s.id=? AND s.user_id=? AND p.published AND (src.owner_id IS NULL OR src.owner_id=s.user_id)
            ORDER BY a.position
            """,id,user.getId());
        if (rows.isEmpty()) throw missing();
        session.put("rows",rows);
        return session;
    }

    @Transactional
    @PostMapping("/{id}")
    public Map<String,Object> save(@RequestAttribute("user") User user,@PathVariable long id,@RequestBody Save input) {
        var session=lock(user.getId(),id);
        if (session.get("finished_at")!=null) return Map.of("done",true);
        if ((long)session.get("remaining")==0) {
            finish(id);
            return Map.of("done",true);
        }
        if ((int)session.get("version")!=input.version()) throw new ResponseStatusException(HttpStatus.CONFLICT);
        if (input.position()>0) {
            if (input.elapsedMs()<0 || input.elapsedMs()>86400000 ||
                input.choice()!=null && !input.choice().matches("[A-D]")) throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
            int changed=db.update("""
                UPDATE fluxexam_mock_answers a SET choice=?,marked=?,elapsed_ms=greatest(a.elapsed_ms,?)
                FROM fluxexam_papers p JOIN fluxexam_sources src ON src.id=p.source_id
                WHERE a.session_id=? AND a.position=? AND a.paper_id=p.id AND p.published
                AND (src.owner_id IS NULL OR src.owner_id=?)
                """,input.choice(),input.marked(),input.elapsedMs(),id,input.position(),user.getId());
            if (changed==0) throw missing();
        }
        db.update("UPDATE fluxexam_mock_sessions SET version=version+1 WHERE id=?",id);
        if (input.finish()) finish(id);
        return Map.of("version",input.version()+1,"done",input.finish(),"remaining",session.get("remaining"));
    }

    // The row lock and transition guard make timed and manual submission mutually exclusive.
    private void finish(long id) {
        if (db.update("""
            UPDATE fluxexam_mock_sessions SET finished_at=least(clock_timestamp(),deadline)
            WHERE id=? AND finished_at IS NULL
            """,id)==0) return;
        db.update("""
            INSERT INTO fluxexam_attempts(user_id,event_id,paper_id,question_id,choice,correct,elapsed_ms,created_at)
            SELECT s.user_id,gen_random_uuid(),a.paper_id,a.question_id,a.choice,a.choice=q.answer,a.elapsed_ms,s.finished_at
            FROM fluxexam_mock_sessions s JOIN fluxexam_mock_answers a ON a.session_id=s.id
            JOIN fluxexam_questions q ON q.id=a.question_id
            JOIN fluxexam_papers p ON p.id=a.paper_id JOIN fluxexam_sources src ON src.id=p.source_id
            WHERE s.id=? AND a.choice IS NOT NULL AND p.published AND (src.owner_id IS NULL OR src.owner_id=s.user_id)
            """,id);
    }

    @Scheduled(fixedDelay=15000,initialDelay=15000)
    @Transactional
    public void expire() {
        var ids=db.queryForList("""
            SELECT id FROM fluxexam_mock_sessions WHERE finished_at IS NULL AND deadline<=now()
            ORDER BY deadline LIMIT 100 FOR UPDATE SKIP LOCKED
            """,Long.class);
        ids.forEach(this::finish);
    }
}
