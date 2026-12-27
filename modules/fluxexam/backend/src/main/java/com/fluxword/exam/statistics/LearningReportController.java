package com.fluxword.exam.statistics;

import com.fluxword.entity.User;
import com.fluxword.exam.StudyPlanService;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;
import java.time.*;
import java.util.*;

@RestController
@RequestMapping("/api/exam/report")
public class LearningReportController {
    private final JdbcTemplate db;
    private final StudyPlanService plans;
    private static final ZoneId ZONE=ZoneId.of("Asia/Shanghai");

    public LearningReportController(JdbcTemplate db,StudyPlanService plans) {
        this.db=db;
        this.plans=plans;
    }

    public record Profile(String direction,String region,int minutes,String foundation,LocalDate examDate,long version) {}

    @Transactional
    @PostMapping
    public StudyPlanService.Plan route(@RequestAttribute("user") User user,@RequestBody Profile profile) {
        if (profile.direction()==null || !List.of("国考","省考","其他").contains(profile.direction())
            || profile.foundation()==null || !List.of("入门","进阶","冲刺").contains(profile.foundation())
            || profile.version()<0 || profile.minutes()<5 || profile.minutes()>480 || profile.region()==null || profile.region().length()>30
            || profile.examDate()!=null && (profile.examDate().getYear()<1 || profile.examDate().getYear()>9999))
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        int essays=profile.minutes()>=45 ? 1 : 0;
        int minutes=profile.minutes()-essays*25;
        int choices=Math.min(200,minutes/(profile.foundation().equals("入门") ? 3 : 2));
        db.update("""
            INSERT INTO fluxexam_profiles(user_id,direction,region,minutes,foundation) VALUES (?,?,?,?,?)
            ON CONFLICT(user_id) DO UPDATE SET direction=excluded.direction,region=excluded.region,
                minutes=excluded.minutes,foundation=excluded.foundation,updated_at=now()
            """,user.getId(),profile.direction(),profile.region(),profile.minutes(),profile.foundation());
        return plans.save(user.getId(),new StudyPlanService.Settings(profile.examDate(),choices,essays,profile.version()));
    }

    @GetMapping
    public Map<String,Object> report(@RequestAttribute("user") User user) {
        long uid=user.getId();
        var today=LocalDate.now(ZONE);
        var week=today.minusDays(6).atStartOfDay(ZONE).toOffsetDateTime();
        var profile=db.queryForList("SELECT direction,region,minutes,foundation FROM fluxexam_profiles WHERE user_id=?",uid);
        var topics=db.queryForList("""
            SELECT q.category,count(*) AS total,count(*) FILTER(WHERE a.correct) AS correct
            FROM fluxexam_progress a JOIN fluxexam_questions q ON q.id=a.question_id
            WHERE a.user_id=? AND EXISTS (
                SELECT FROM fluxexam_paper_questions pq JOIN fluxexam_papers p ON p.id=pq.paper_id
                JOIN fluxexam_sources s ON s.id=p.source_id
                WHERE pq.question_id=q.id AND p.published AND (s.owner_id IS NULL OR s.owner_id=a.user_id))
            GROUP BY q.category ORDER BY avg(a.correct::int),q.category
            """,uid);
        var summary=db.queryForMap("""
            WITH history AS (
                SELECT a.created_at,a.correct,a.elapsed_ms FROM fluxexam_attempts a
                WHERE a.user_id=? AND EXISTS (
                    SELECT FROM fluxexam_paper_questions pq JOIN fluxexam_papers p ON p.id=pq.paper_id
                    JOIN fluxexam_sources s ON s.id=p.source_id WHERE pq.question_id=a.question_id
                    AND p.published AND (s.owner_id IS NULL OR s.owner_id=a.user_id))
                UNION ALL
                SELECT a.created_at,NULL,a.elapsed_ms FROM fluxexam_essay_attempts a
                JOIN fluxexam_essay_questions q ON q.id=a.question_id JOIN fluxexam_essay_papers p ON p.id=q.paper_id
                WHERE a.user_id=? AND p.published AND (p.owner_id IS NULL OR p.owner_id=a.user_id)
            ), days AS (
                SELECT DISTINCT (created_at AT TIME ZONE 'Asia/Shanghai')::date AS day FROM history
            ), sequences AS (
                SELECT day,day+(row_number() OVER(ORDER BY day DESC))::int AS last_day FROM days
            ), periods AS (
                SELECT *,created_at>=? AS current_week FROM history WHERE created_at>=?
            )
            SELECT (SELECT count(*) FROM sequences WHERE last_day=(
                SELECT max(day)+1 FROM days HAVING max(day)>=?::date-1)) AS streak,
                   count(correct) FILTER(WHERE current_week) AS choices,
                count(*) FILTER(WHERE current_week AND correct IS NULL) AS essays,
                round(avg(correct::int) FILTER(WHERE current_week)*100,1) AS rate,
                round(avg(correct::int) FILTER(WHERE NOT current_week)*100,1) AS previous,
                coalesce(sum(elapsed_ms) FILTER(WHERE current_week),0) AS duration,
                count(DISTINCT (created_at AT TIME ZONE 'Asia/Shanghai')::date) FILTER(WHERE current_week) AS days
            FROM periods
            """,uid,uid,week,week.minusDays(7),today);
        var streak = summary.remove("streak");
        return Map.of("topics",topics,"summary",summary,"streak",streak,"profiles",profile,"today",today);
    }
}
