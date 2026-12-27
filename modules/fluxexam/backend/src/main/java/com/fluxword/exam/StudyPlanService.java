package com.fluxword.exam;

import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.support.SqlArrayValue;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.time.LocalDate;
import java.time.ZoneId;
import java.time.temporal.ChronoUnit;
import java.util.List;

@Service
public class StudyPlanService {
    private static final ZoneId BEIJING = ZoneId.of("Asia/Shanghai");
    private final JdbcTemplate db;

    public record Settings(LocalDate examDate, Integer choiceGoal, Integer essayGoal, Long version) {}
    public record Essay(long id, int position, String category, boolean draft) {}
    public record DailyActivity(LocalDate day, int choices, int essays) {}
    public record Plan(Settings settings, LocalDate today, Long daysLeft, int choices, int essays,
                       int availableChoices, Essay nextEssay, Essay pendingEssay, List<DailyActivity> recent) {}

    public StudyPlanService(JdbcTemplate db) {
        this.db = db;
    }

    Settings settings(long userId) {
        return db.query("""
            SELECT exam_date, choice_goal, essay_goal, version
            FROM fluxexam_study_plans WHERE user_id=?
            """, (row, i) -> new Settings(row.getObject("exam_date", LocalDate.class),
                row.getInt("choice_goal"), row.getInt("essay_goal"), row.getLong("version")), userId)
            .stream().findFirst().orElse(new Settings(null, 0, 0, 0L));
    }

    private List<DailyActivity> recentActivity(long userId, LocalDate today) {
        LocalDate first = today.minusDays(6);
        var start = first.atStartOfDay(BEIJING).toOffsetDateTime();
        var end = today.plusDays(1).atStartOfDay(BEIJING).toOffsetDateTime();
        // A shared question can remain visible through another edition after a paper is retired.
        return db.query("""
            WITH days AS (
                SELECT ?::date + n AS day FROM generate_series(0,6) AS n
            ), choices AS (
                SELECT (a.created_at AT TIME ZONE 'Asia/Shanghai')::date AS day, count(DISTINCT a.question_id) AS total
                FROM fluxexam_attempts a
                WHERE a.user_id=? AND a.created_at>=? AND a.created_at<? AND EXISTS (
                    SELECT 1 FROM fluxexam_paper_questions pq
                    JOIN fluxexam_papers p ON p.id=pq.paper_id
                    JOIN fluxexam_sources s ON s.id=p.source_id
                    WHERE pq.question_id=a.question_id AND p.published
                      AND (s.owner_id IS NULL OR s.owner_id=a.user_id)
                )
                GROUP BY 1
            ), essays AS (
                SELECT (a.created_at AT TIME ZONE 'Asia/Shanghai')::date AS day, count(DISTINCT a.question_id) AS total
                FROM fluxexam_essay_attempts a
                JOIN fluxexam_essay_questions q ON q.id=a.question_id
                JOIN fluxexam_essay_papers p ON p.id=q.paper_id
                WHERE a.user_id=? AND (p.owner_id IS NULL OR p.owner_id=a.user_id) AND p.published
                  AND a.created_at>=? AND a.created_at<?
                GROUP BY 1
            )
            SELECT day, coalesce(choices.total,0) AS choices, coalesce(essays.total,0) AS essays
            FROM days LEFT JOIN choices USING(day) LEFT JOIN essays USING(day) ORDER BY day
            """, (row, i) -> new DailyActivity(row.getObject("day", LocalDate.class),
                row.getInt("choices"), row.getInt("essays")), first, userId, start, end, userId, start, end);
    }

    // The goal and today's progress both count distinct questions across all visible papers.
    private int availableChoices(long userId, int goal, int done) {
        if (done >= goal) return 0;
        int capacity = db.queryForObject("""
            SELECT count(*) FROM (
                SELECT DISTINCT q.id
            """ + PracticeRepository.VISIBLE + """
                LIMIT ?
            ) available
            """, Integer.class, userId, goal);
        return Math.max(0, capacity - done);
    }

    // A missing receipt may belong to a question already counted towards today's goal.
    private Essay pendingEssay(long userId, List<Long> pending) {
        if (pending.isEmpty()) return null;
        return db.query("""
            SELECT q.id,q.position,q.category
            FROM unnest(?::bigint[]) WITH ORDINALITY AS requested(id,priority)
            JOIN fluxexam_essay_questions q ON q.id=requested.id
            JOIN fluxexam_essay_papers p ON p.id=q.paper_id
            WHERE (p.owner_id IS NULL OR p.owner_id=?) AND p.published
            ORDER BY requested.priority LIMIT 1
            """, (row, i) -> new Essay(row.getLong("id"), row.getInt("position"), row.getString("category"), false),
            new SqlArrayValue("bigint", pending.toArray()), userId).stream().findFirst().orElse(null);
    }

    @Transactional(readOnly = true)
    public Plan read(long userId) {
        return read(userId, List.of(), List.of());
    }

    @Transactional(readOnly = true)
    public Plan read(long userId, List<Long> pending, List<Long> drafts) {
        Settings settings = settings(userId);
        LocalDate today = LocalDate.now(BEIJING);
        Long daysLeft = settings.examDate() == null ? null : ChronoUnit.DAYS.between(today, settings.examDate());
        List<DailyActivity> recent = recentActivity(userId, today);
        DailyActivity progress = recent.getLast();
        Essay next = null;
        if (progress.essays() < settings.essayGoal()) {
            var start = today.atStartOfDay(BEIJING).toOffsetDateTime();
            next = db.query("""
                SELECT q.id,q.position,q.category, (d.question_id IS NOT NULL OR local_draft.id IS NOT NULL) AS draft
                FROM fluxexam_essay_papers p JOIN fluxexam_essay_questions q ON q.paper_id=p.id
                LEFT JOIN unnest(?::bigint[]) WITH ORDINALITY AS local_draft(id,priority) ON local_draft.id=q.id
                LEFT JOIN fluxexam_essay_drafts d ON d.question_id=q.id AND d.user_id=? AND d.body<>''
                LEFT JOIN LATERAL (
                    SELECT max(a.created_at) AS submitted FROM fluxexam_essay_attempts a
                    WHERE a.user_id=? AND a.question_id=q.id
                ) history ON true
                WHERE (p.owner_id IS NULL OR p.owner_id=?) AND p.published AND (submitted IS NULL OR submitted<?)
                ORDER BY local_draft.priority NULLS LAST, d.updated_at DESC NULLS LAST,
                         submitted ASC NULLS FIRST, p.exam_year DESC, q.id
                LIMIT 1
                """, (row, i) -> new Essay(row.getLong("id"), row.getInt("position"), row.getString("category"),
                    row.getBoolean("draft")), new SqlArrayValue("bigint", drafts.toArray()),
                userId, userId, userId, start).stream().findFirst().orElse(null);
        }
        int available = availableChoices(userId, settings.choiceGoal(), progress.choices());
        Essay receipt = settings.essayGoal() > 0 ? pendingEssay(userId, pending) : null;
        return new Plan(settings, today, daysLeft, progress.choices(), progress.essays(), available, next, receipt, recent);
    }

    @Transactional
    public Plan save(long userId, Settings input) {
        updateSettings(userId, input);
        return read(userId);
    }

    // The route editor shares this version with manual edits. Only a new version may write a profile.
    boolean updateSettings(long userId, Settings input) {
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
        return changed == 1;
    }
}
