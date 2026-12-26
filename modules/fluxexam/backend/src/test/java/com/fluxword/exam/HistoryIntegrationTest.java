package com.fluxword.exam;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDate;
import java.time.ZoneId;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;

@SpringBootTest(properties = {"app.jwt-secret=AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="})
@AutoConfigureMockMvc
@Transactional
class HistoryIntegrationTest {
    @Autowired JdbcTemplate db;
    @Autowired HistoryRepository history;

    private static final LocalDate DAY = LocalDate.of(2026, 12, 1);

    private long account() {
        return db.queryForObject("INSERT INTO fluxword_users(username,password) VALUES (?,'test') RETURNING id",
                Long.class, UUID.randomUUID().toString());
    }

    private long paper(long userId, int size) {
        return db.queryForObject("""
            SELECT fluxexam_import(
                '{"key":"history","title":"练习","province":"河南","year":2026,
                  "examType":"省考","level":"通用","source":"test","kind":"original"}'::jsonb
                || jsonb_build_object('questions',jsonb_agg(
                    '{"category":"数量","point":"计算","options":["1","2","3","4"],"answer":"B","explanation":"2"}'::jsonb
                    || jsonb_build_object('stem','测试题' || n) ORDER BY n)), ?)
            FROM generate_series(1,?) n
            """, Long.class, userId, size);
    }

    private void answer(long userId, long paper, int position, int seconds, boolean correct) {
        var time = DAY.atStartOfDay(ZoneId.of("Asia/Shanghai")).plusSeconds(seconds);
        db.update("""
            INSERT INTO fluxexam_attempts(user_id,event_id,paper_id,question_id,choice,correct,elapsed_ms,created_at)
            SELECT ?,?,paper_id,question_id,?,?,3000,? FROM fluxexam_paper_questions WHERE paper_id=? AND position=?
            """, userId, UUID.randomUUID(), correct ? "B" : "A", correct, time.toOffsetDateTime(), paper, position);
    }

    @Test void retriesUseBeijingDatesAndRespectCorrectionsAndVisibility() {
        long uid = account();
        long paper = paper(uid, 3);
        answer(uid, paper, 1, -1, false);
        answer(uid, paper, 2, 0, false);
        answer(uid, paper, 2, 1, false);
        answer(uid, paper, 3, 2, true);
        var page = history.page(uid, false, DAY, 0);
        assertThat(page.totals()).containsEntry("total", 3L).containsEntry("correct", 1L);
        assertThat(page.retry()).hasSize(1);
        assertThat(page.retry().getFirst()).containsEntry("source_position", 2)
                .doesNotContainKeys("answer", "explanation", "choice");
        assertThat(history.page(uid, true, DAY, 0).retry()).isEmpty();
        assertThat(history.page(account(), false, DAY, 0).retry()).isEmpty();
        answer(uid, paper, 2, 86400, true);
        answer(uid, paper, 2, 86401, false);
        assertThat(history.page(uid, false, DAY, 0).retry()).isEmpty();
        assertThat(history.page(uid, false, null, 0).retry()).hasSize(2);
        db.update("UPDATE fluxexam_papers SET published=false WHERE id=?", paper);
        assertThat(history.page(uid, false, null, 0).retry()).isEmpty();
    }

    @Test void retriesCoverAllPagesAndRotateAttemptedQuestions() {
        long uid = account();
        long paper = paper(uid, 32);
        for (int i = 1; i <= 32; i++) answer(uid, paper, i, i, false);
        var first = history.page(uid, false, DAY, 0);
        assertThat(first.more()).isTrue();
        assertThat(first.retry()).hasSize(20);
        assertThat(first.retry().getFirst()).containsEntry("source_position", 1);
        long cursor = (Long) first.rows().getLast().get("id");
        var next = history.page(uid, false, DAY, cursor);
        assertThat(next.rows()).hasSize(2);
        assertThat(next.retry()).isEmpty();
        answer(uid, paper, 1, 86400, false);
        assertThat(history.page(uid, false, DAY, 0).retry().getFirst()).containsEntry("source_position", 2);
    }
}
