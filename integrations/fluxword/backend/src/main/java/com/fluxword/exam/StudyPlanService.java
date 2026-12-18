package com.fluxword.exam;

import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.time.LocalDate;
import java.time.ZoneId;
import java.time.temporal.ChronoUnit;

@Service
public class StudyPlanService {
    private static final ZoneId BEIJING = ZoneId.of("Asia/Shanghai");
    private final JdbcTemplate db;

    public record Settings(LocalDate examDate, Integer choiceGoal, Integer essayGoal, Long version) {}
    public record Essay(long id, int position, String category) {}
    public record Plan(Settings settings, LocalDate today, Long daysLeft, int choices, int essays, Essay nextEssay) {}

    public StudyPlanService(JdbcTemplate db) {
        this.db = db;
    }

    private Settings settings(long userId) {
        return db.query("""
            SELECT exam_date, choice_goal, essay_goal, version
            FROM fluxexam_study_plans WHERE user_id=?
            """, (row, i) -> new Settings(row.getObject("exam_date", LocalDate.class),
                row.getInt("choice_goal"), row.getInt("essay_goal"), row.getLong("version")), userId)
            .stream().findFirst().orElse(new Settings(null, 0, 0, 0L));
    }

    @Transactional(readOnly = true)
    public Plan read(long userId) {
        Settings settings = settings(userId);
        LocalDate today = LocalDate.now(BEIJING);
        var start = today.atStartOfDay(BEIJING).toOffsetDateTime();
        var end = today.plusDays(1).atStartOfDay(BEIJING).toOffsetDateTime();
        Long daysLeft = settings.examDate() == null ? null : ChronoUnit.DAYS.between(today, settings.examDate());
        // A shared question can remain visible through another edition after a paper is retired.
        int choices = db.queryForObject("""
            SELECT count(DISTINCT a.question_id)
            FROM fluxexam_attempts a
            WHERE a.user_id=? AND a.created_at>=? AND a.created_at<? AND EXISTS (
                SELECT 1 FROM fluxexam_paper_questions pq
                JOIN fluxexam_papers p ON p.id=pq.paper_id
                JOIN fluxexam_sources s ON s.id=p.source_id
                WHERE pq.question_id=a.question_id AND p.published
                  AND (s.owner_id IS NULL OR s.owner_id=a.user_id)
            )
            """, Integer.class, userId, start, end);
        int essays = db.queryForObject("""
            SELECT count(DISTINCT a.question_id)
            FROM fluxexam_essay_attempts a
            JOIN fluxexam_essay_questions q ON q.id=a.question_id
            JOIN fluxexam_essay_papers p ON p.id=q.paper_id
            WHERE a.user_id=? AND p.owner_id=a.user_id AND p.published
              AND a.created_at>=? AND a.created_at<?
            """, Integer.class, userId, start, end);
        Essay next = null;
        if (essays < settings.essayGoal()) {
            next = db.query("""
                SELECT q.id,q.position,q.category
                FROM fluxexam_essay_papers p JOIN fluxexam_essay_questions q ON q.paper_id=p.id
                LEFT JOIN fluxexam_essay_drafts d ON d.question_id=q.id AND d.user_id=p.owner_id AND d.body<>''
                LEFT JOIN LATERAL (
                    SELECT max(a.created_at) AS submitted FROM fluxexam_essay_attempts a
                    WHERE a.user_id=p.owner_id AND a.question_id=q.id
                ) history ON true
                WHERE p.owner_id=? AND p.published AND (submitted IS NULL OR submitted<?)
                ORDER BY d.updated_at DESC NULLS LAST, submitted ASC NULLS FIRST, p.exam_year DESC, q.id
                LIMIT 1
                """, (row, i) -> new Essay(row.getLong("id"), row.getInt("position"), row.getString("category")),
                userId, start).stream().findFirst().orElse(null);
        }
        return new Plan(settings, today, daysLeft, choices, essays, next);
    }

    @Transactional
    public Plan save(long userId, Settings input) {
        int changed;
        if (input.version() == 0) {
            changed = db.update("""
                INSERT INTO fluxexam_study_plans(user_id,exam_date,choice_goal,essay_goal,version)
                VALUES (?,?,?,?,1) ON CONFLICT (user_id) DO NOTHING
                """, userId, input.examDate(), input.choiceGoal(), input.essayGoal());
        } else {
            changed = db.update("""
                UPDATE fluxexam_study_plans SET exam_date=?, choice_goal=?, essay_goal=?, version=version+1
                WHERE user_id=? AND version=?
                """, input.examDate(), input.choiceGoal(), input.essayGoal(), userId, input.version());
        }
        if (changed == 0) {
            // Accept an exact retry after a lost acknowledgement, never overwrite another edit.
            Settings expected = new Settings(input.examDate(), input.choiceGoal(), input.essayGoal(), input.version()+1);
            if (!expected.equals(settings(userId))) throw new ResponseStatusException(HttpStatus.CONFLICT);
        }
        return read(userId);
    }
}
