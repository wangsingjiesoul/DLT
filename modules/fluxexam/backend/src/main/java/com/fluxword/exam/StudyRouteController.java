package com.fluxword.exam;

import com.fluxword.entity.User;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

import java.time.LocalDate;
import java.util.List;
import java.util.Map;

@RestController
@RequestMapping("/api/exam/report")
public class StudyRouteController {
    private final JdbcTemplate db;
    private final StudyPlanService plans;

    public StudyRouteController(JdbcTemplate db, StudyPlanService plans) {
        this.db = db;
        this.plans = plans;
    }

    public record Profile(String direction, String region, int minutes, String foundation) {}
    public record Goals(int choiceGoal, int essayGoal) {}
    public record Route(String direction, String region, int minutes, String foundation,
                        LocalDate examDate, Long version, Goals preview) {}
    public record Capacity(int choices, boolean hasEssay) {}
    public record Rules(int essayThreshold, int essayMinutes, int maxChoices, Map<String,Integer> minutesPerChoice) {}
    public record Editor(Profile profile, StudyPlanService.Settings settings, Capacity capacity, Rules rules) {}

    private static final Rules RULES = new Rules(45, 25, 200, Map.of("入门", 3, "进阶", 2, "冲刺", 2));

    private Profile profile(long userId) {
        return db.query("""
            SELECT direction,region,minutes,foundation FROM fluxexam_profiles WHERE user_id=?
            """, (row, i) -> new Profile(row.getString("direction"), row.getString("region"),
                row.getInt("minutes"), row.getString("foundation")), userId).stream().findFirst().orElse(null);
    }

    private Capacity capacity(long userId) {
        return db.queryForObject("""
            SELECT count(DISTINCT q.id) AS choices, EXISTS (
                SELECT 1 FROM fluxexam_essay_papers ep JOIN fluxexam_essay_questions eq ON eq.paper_id=ep.id
                WHERE ep.published AND (ep.owner_id IS NULL OR ep.owner_id=?)
            ) AS has_essay
            """ + PracticeRepository.VISIBLE,
            (row, i) -> new Capacity(row.getInt("choices"), row.getBoolean("has_essay")), userId, userId);
    }

    @GetMapping("/route")
    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public Editor editor(@RequestAttribute("user") User user) {
        long uid = user.getId();
        return new Editor(profile(uid), plans.settings(uid), capacity(uid), RULES);
    }

    static Goals recommend(int minutes, String foundation, Capacity capacity) {
        int essays = capacity.hasEssay() && minutes >= RULES.essayThreshold() ? 1 : 0;
        int choices = (minutes - essays * RULES.essayMinutes()) / RULES.minutesPerChoice().get(foundation);
        return new Goals(Math.min(choices, Math.min(RULES.maxChoices(), capacity.choices())), essays);
    }

    @Transactional
    @PostMapping
    public StudyPlanService.Plan route(@RequestAttribute("user") User user, @RequestBody Route input) {
        if (input.direction() == null || !List.of("国考", "省考", "其他").contains(input.direction())
                || input.foundation() == null || !RULES.minutesPerChoice().containsKey(input.foundation())
                || input.version() == null || input.version() < 0 || input.minutes() < 5 || input.minutes() > 480
                || input.region() == null || input.region().length() > 30
                || input.examDate() != null && (input.examDate().getYear() < 1 || input.examDate().getYear() > 9999)) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        }
        long uid = user.getId();
        Goals goals = recommend(input.minutes(), input.foundation(), capacity(uid));
        if (input.preview() != null && !goals.equals(input.preview())) {
            throw new ResponseStatusException(HttpStatus.CONFLICT);
        }
        var settings = new StudyPlanService.Settings(input.examDate(), goals.choiceGoal(), goals.essayGoal(), input.version());
        if (plans.updateSettings(uid, settings)) {
            db.update("""
                INSERT INTO fluxexam_profiles(user_id,direction,region,minutes,foundation) VALUES (?,?,?,?,?)
                ON CONFLICT(user_id) DO UPDATE SET direction=excluded.direction,region=excluded.region,
                    minutes=excluded.minutes,foundation=excluded.foundation,updated_at=now()
                """, uid, input.direction(), input.region(), input.minutes(), input.foundation());
        } else if (!new Profile(input.direction(), input.region(), input.minutes(), input.foundation()).equals(profile(uid))) {
            throw new ResponseStatusException(HttpStatus.CONFLICT);
        }
        return plans.read(uid);
    }
}
