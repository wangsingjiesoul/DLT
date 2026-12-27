package com.fluxword.exam;

import com.fluxword.entity.User;
import com.fluxword.exam.mock.MockController;
import com.fluxword.exam.statistics.LearningReportController;
import org.springframework.web.server.ResponseStatusException;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.time.ZoneId;
import java.util.List;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

@SpringBootTest(properties = {"app.jwt-secret=AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="})
@AutoConfigureMockMvc
@Transactional
class HistoryIntegrationTest {
    @Autowired JdbcTemplate db;
    @Autowired HistoryRepository history;
    @Autowired ChoiceRoundController rounds;
    @Autowired PracticeRepository practice;
    @Autowired MockController mocks;
    @Autowired LearningReportController reports;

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
        answerAt(userId, paper, position, time.toOffsetDateTime(), correct);
    }

    private void answerAt(long userId, long paper, int position, OffsetDateTime time, boolean correct) {
        db.update("""
            INSERT INTO fluxexam_attempts(user_id,event_id,paper_id,question_id,choice,correct,elapsed_ms,created_at)
            SELECT ?,?,paper_id,question_id,?,?,3000,? FROM fluxexam_paper_questions WHERE paper_id=? AND position=?
            """, userId, UUID.randomUUID(), correct ? "B" : "A", correct, time, paper, position);
    }

    @Test void expiredMockCountsTheLastSavedAnswerExactlyOnce() {
        var owner = new User();
        owner.setId(account());
        var other = new User();
        other.setId(account());
        var paper = paper(owner.getId(), 2);
        var start = new MockController.Start(false, paper, 15);
        var session = mocks.start(owner, start);
        long id = (long) session.get("id");
        assertThat(mocks.start(owner, start)).containsEntry("id", id);
        assertThat(mocks.recent(other, null)).isEmpty();
        var first = (java.util.Map<?, ?>) ((List<?>) session.get("rows")).getFirst();
        assertThat(first.get("answer")).isNull();
        assertThat(first.get("explanation")).isNull();

        var save = new MockController.Save(0, 1, "B", true, 1500, false);
        assertThat(mocks.save(owner, id, save)).containsEntry("version", 1);
        assertThatThrownBy(() -> mocks.save(owner, id, save))
                .isInstanceOf(ResponseStatusException.class).hasMessageContaining("409");
        assertThatThrownBy(() -> mocks.read(other, id))
                .isInstanceOf(ResponseStatusException.class).hasMessageContaining("404");
        db.update("UPDATE fluxexam_mock_sessions SET deadline=now() WHERE id=?", id);
        assertThat(mocks.recent(owner, false).getFirst()).containsEntry("correct", 1L);
        mocks.expire();
        var late = new MockController.Save(1, 1, "A", false, 2000, true);
        assertThat(mocks.save(owner, id, late)).containsEntry("done", true);
        assertThat(mocks.recent(owner, null).getFirst()).containsEntry("correct", 1L).containsEntry("total", 2L);
        var report = reports.report(owner);
        var summary = (java.util.Map<?, ?>) report.get("summary");
        assertThat(summary.get("choices")).isEqualTo(1L);
        assertThat(report.get("streak")).isEqualTo(1L);
    }

    @Test void dailyResultRemainsVisibleAfterTwentyFullMocks() {
        var owner = new User();
        owner.setId(account());
        long paper = paper(owner.getId(), 1);
        var options = new MockController.Start(false, paper, 15);
        var finish = new MockController.Save(0, 1, "B", false, 900, true);
        long challenge = (long) mocks.start(owner, options).get("id");
        db.update("UPDATE fluxexam_mock_sessions SET challenge_day=current_date WHERE id=?", challenge);
        mocks.save(owner, challenge, finish);
        for (int i = 0; i < 20; i++) {
            long id = (long) mocks.start(owner, options).get("id");
            mocks.save(owner, id, finish);
        }
        assertThat(mocks.recent(owner, null)).hasSize(20);
        assertThat(mocks.recent(owner, false)).hasSize(20).allSatisfy(row -> assertThat(row.get("challenge_day")).isNull());
        assertThat(mocks.recent(owner, true)).singleElement().satisfies(row ->
            assertThat(row).containsEntry("id", challenge).containsEntry("correct", 1L));
    }

    @Test void earlyRepeatsDoNotAdvanceTheReviewCalendar() {
        var dates = new java.util.ArrayList<LocalDate>();
        dates.add(DAY);
        for (int offset : List.of(1, 3, 7, 15, 30)) {
            dates.add(DAY.plusDays(offset - 1));
            assertThat(nextReview(dates)).isEqualTo(DAY.plusDays(offset));
            dates.add(DAY.plusDays(offset));
        }
        assertThat(nextReview(dates)).isNull();
    }

    private LocalDate nextReview(List<LocalDate> days) {
        return db.queryForObject("SELECT fluxexam_next_review(?::date[])", LocalDate.class,
                "{" + String.join(",", days.stream().map(LocalDate::toString).toList()) + "}");
    }

    @Test void correctionsNeedAnotherCorrectDayAndRestartAfterAMistake() {
        long uid = account();
        long paper = paper(uid, 4);
        var midnight = db.queryForObject("SELECT date_trunc('day',now(),'Asia/Shanghai')", OffsetDateTime.class);
        answerAt(uid, paper, 1, midnight.minusSeconds(5), false);
        answerAt(uid, paper, 1, midnight.minusSeconds(2), true);
        answerAt(uid, paper, 1, midnight.minusSeconds(1), true);
        answerAt(uid, paper, 2, midnight.minusDays(2), false);
        answerAt(uid, paper, 2, midnight, true);
        answerAt(uid, paper, 3, midnight.minusDays(3), false);
        answerAt(uid, paper, 3, midnight.minusDays(2), true);
        answerAt(uid, paper, 3, midnight.minusDays(1), true);
        answerAt(uid, paper, 4, midnight.minusDays(1), true);
        assertThat(practice.catalog(uid, "河南").getFirst()).containsEntry("due", 1L)
                .containsEntry("tomorrow", 2L).containsEntry("wrong", 0L);
        assertThat(practice.consolidation(uid, "")).singleElement().satisfies(row ->
                assertThat(row).containsEntry("source_position", 1).containsEntry("reason", "consolidate")
                        .doesNotContainKeys("answer", "choice", "explanation", "stem"));
        assertThat(practice.consolidation(uid, "国考")).isEmpty();
        assertThat(practice.consolidation(account(), "")).isEmpty();
        assertThat(practice.adaptive(uid, "", 1, true).getFirst()).containsEntry("reason", "consolidate");
        answerAt(uid, paper, 1, midnight, false);
        assertThat(practice.consolidation(uid, "")).isEmpty();
        assertThat(practice.catalog(uid, "").getFirst()).containsEntry("wrong", 1L);
        answerAt(uid, paper, 1, midnight, true);
        assertThat(practice.catalog(uid, "").getFirst()).containsEntry("tomorrow", 3L);
    }

    @Test void consolidationUsesOldestCorrectionsOncePerVisibleQuestion() {
        long uid = account();
        long first = paper(uid, 21);
        long second = paper(account(), 21);
        db.update("UPDATE fluxexam_sources SET owner_id=NULL,permission_note='测试' " +
                "WHERE id=(SELECT source_id FROM fluxexam_papers WHERE id=?)", second);
        var yesterday = OffsetDateTime.now().minusDays(1);
        for (int i = 1; i <= 21; i++) {
            answerAt(uid, first, i, yesterday.minusDays(1), false);
            answerAt(uid, first, i, yesterday.minusMinutes(i), true);
        }
        assertThat(practice.catalog(uid, "").getFirst()).containsEntry("due", 21L);
        var batch = practice.consolidation(uid, "");
        assertThat(batch).hasSize(20);
        assertThat(batch.getFirst()).containsEntry("source_position", 21);
        assertThat(batch.getLast()).containsEntry("source_position", 2);
        db.update("UPDATE fluxexam_papers SET published=false WHERE id=?", first);
        assertThat(practice.consolidation(uid, "")).hasSize(20).allMatch(row -> row.get("paper_id").equals(second));
        db.update("UPDATE fluxexam_papers SET published=false WHERE id=?", second);
        assertThat(practice.consolidation(uid, "")).isEmpty();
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

    @Test void rangeCountsFirstAttemptsWithinInclusiveBeijingDatesAndRetiresLaterCorrections() {
        long uid = account();
        long paper = paper(uid, 4);
        answer(uid, paper, 1, -1, true);
        answer(uid, paper, 1, 0, false);
        answer(uid, paper, 1, 86400, true);
        answer(uid, paper, 2, 86401, true);
        answer(uid, paper, 2, 86402, false);
        answer(uid, paper, 3, 7 * 86400 - 1, false);
        answer(uid, paper, 4, 7 * 86400, false);
        answer(uid, paper, 3, 7 * 86400 + 1, true);
        var week = history.page(uid, false, DAY, DAY.plusDays(6), 0, "数量", "计算");
        assertThat(week.totals()).containsEntry("total", 5L).containsEntry("correct", 2L)
                .containsEntry("questions", 3L).containsEntry("first_correct", 1L)
                .containsEntry("duration", 15000L);
        assertThat(week.topics()).containsExactly(new HistoryRepository.Topic("数量", "计算", 3, 3, 1));
        assertThat(week.retry()).singleElement().satisfies(row -> assertThat(row).containsEntry("source_position", 2));
        assertThat(week.rows()).hasSize(5);
        assertThat(history.page(uid, false, DAY.plusDays(1), 0).totals())
                .containsEntry("questions", 2L).containsEntry("first_correct", 2L);
    }

    @Test void mistakeTopicsCountRepeatedErrorsAndFilterByCategoryAcrossPages() {
        long uid = account();
        long paper = paper(uid, 3);
        db.update("""
            UPDATE fluxexam_questions SET category='资料'
            WHERE id=(SELECT question_id FROM fluxexam_paper_questions WHERE paper_id=? AND position=3)
            """, paper);
        answer(uid, paper, 1, -1, false);
        for (int i = 0; i < 31; i++) answer(uid, paper, 1, i, false);
        answer(uid, paper, 2, 31, false);
        answer(uid, paper, 2, 32, true);
        answer(uid, paper, 3, 33, false);
        var page = history.page(uid, false, DAY, DAY, 0, "数量", "计算");
        assertThat(page.topics()).containsExactly(
                new HistoryRepository.Topic("数量", "计算", 32, 2, 1),
                new HistoryRepository.Topic("资料", "计算", 1, 1, 1));
        assertThat(page.totals()).containsEntry("total", 33L).containsEntry("correct", 1L)
                .containsEntry("duration", 99000L);
        assertThat(page.rows()).hasSize(30).allMatch(row -> "数量".equals(row.get("category")));
        assertThat(page.retry()).singleElement().satisfies(row -> assertThat(row).containsEntry("source_position", 1));
        long cursor = (Long) page.rows().getLast().get("id");
        var next = history.page(uid, false, DAY, DAY, cursor, "数量", "计算");
        assertThat(next.totals()).isEqualTo(page.totals());
        assertThat(next.rows()).hasSize(3);
        assertThat(next.topics()).isEmpty();
        answer(uid, paper, 1, 86400, true);
        var corrected = history.page(uid, false, DAY, DAY, 0, "数量", "计算");
        assertThat(corrected.topics().getLast()).isEqualTo(new HistoryRepository.Topic("数量", "计算", 32, 2, 0));
        assertThat(corrected.retry()).isEmpty();
        assertThat(history.page(uid, false, null, 0).topics().getLast().mistakes()).isEqualTo(33);
        assertThat(history.page(uid, true, DAY, 0).topics()).isEmpty();
        assertThat(history.page(account(), false, DAY, 0).topics()).isEmpty();
        db.update("UPDATE fluxexam_papers SET published=false WHERE id=?", paper);
        assertThat(history.page(uid, false, DAY, 0).topics()).isEmpty();
    }

    @Test void retriesCoverAllPagesAndRotateAttemptedQuestions() {
        long uid = account();
        long paper = paper(uid, 32);
        for (int i = 1; i <= 32; i++) answer(uid, paper, i, i, false);
        var first = history.page(uid, false, DAY, 0);
        assertThat(first.more()).isTrue();
        assertThat(first.retry()).hasSize(20);
        assertThat(first.topics().getFirst().pending()).isEqualTo(32);
        assertThat(first.retry().getFirst()).containsEntry("source_position", 1);
        long cursor = (Long) first.rows().getLast().get("id");
        var next = history.page(uid, false, DAY, cursor);
        assertThat(next.rows()).hasSize(2);
        assertThat(next.retry()).isEmpty();
        answer(uid, paper, 1, 86400, false);
        assertThat(history.page(uid, false, DAY, 0).retry().getFirst()).containsEntry("source_position", 2);
    }

    @Test void resumeDistinguishesTodaysOtherPracticeFromThisRound() throws Exception {
        var user = new User();
        user.setId(account());
        long paper = paper(user.getId(), 2);
        var ids = db.queryForList("SELECT question_id FROM fluxexam_paper_questions WHERE paper_id=? ORDER BY position",
                Long.class, paper);
        db.update("""
            INSERT INTO fluxexam_attempts(user_id,event_id,paper_id,question_id,choice,correct,elapsed_ms,created_at)
            SELECT ?,gen_random_uuid(),paper_id,question_id,'B',true,3000,
                   date_trunc('day',now(),'Asia/Shanghai') - (position-1) * interval '1 second'
            FROM fluxexam_paper_questions WHERE paper_id=?
            """, user.getId(), paper);
        var refs = ids.stream().map(id -> new ChoiceRoundController.ChoiceRef(id, paper, null)).toList();
        var rows = rounds.resume(user, new ChoiceRoundController.Round(refs));
        assertThat(rows).hasSize(2).allMatch(row -> row.result() == null);
        assertThat(rows).filteredOn(ChoiceRoundController.Progress::answeredToday)
                .extracting(ChoiceRoundController.Progress::id).containsExactly(ids.getFirst());
    }

    @Test void resumeRequiresTheExactAccountPaperQuestionAndEvent() throws Exception {
        var owner = new User();
        owner.setId(account());
        long paper = paper(owner.getId(), 2);
        answer(owner.getId(), paper, 1, 0, false);
        UUID event = db.queryForObject("SELECT event_id FROM fluxexam_attempts WHERE user_id=?",
                UUID.class, owner.getId());
        answer(owner.getId(), paper, 1, 1, true);
        var ids = db.queryForList("SELECT question_id FROM fluxexam_paper_questions WHERE paper_id=? ORDER BY position",
                Long.class, paper);
        var first = new ChoiceRoundController.ChoiceRef(ids.getFirst(), paper, event);
        var second = new ChoiceRoundController.ChoiceRef(ids.getLast(), paper, event);
        var round = new ChoiceRoundController.Round(List.of(first, second));
        var restored = rounds.resume(owner, round);
        assertThat(restored).hasSize(2);
        var answered = restored.stream().filter(row -> row.id() == first.id()).findFirst().orElseThrow();
        assertThat(answered.last_correct()).isTrue();
        assertThat(answered.result()).isEqualTo(new ChoiceRoundController.Feedback(event, "A", 3000, false, "B", "2"));
        assertThat(restored).filteredOn(row -> row.id() == second.id()).allMatch(row -> row.result() == null);
        var unknown = new ChoiceRoundController.ChoiceRef(first.id(), paper, UUID.randomUUID());
        assertThat(rounds.resume(owner, new ChoiceRoundController.Round(List.of(unknown))).getFirst().result()).isNull();
        var other = new User();
        other.setId(account());
        assertThat(rounds.resume(other, round)).isEmpty();
        long edition = paper(other.getId(), 2);
        db.update("""
            UPDATE fluxexam_sources SET owner_id=NULL,permission_note='测试'
            WHERE id IN (SELECT source_id FROM fluxexam_papers WHERE id IN (?,?))
            """, paper, edition);
        assertThat(rounds.resume(other, round)).hasSize(2).allMatch(row -> row.result() == null);
        var alternate = new ChoiceRoundController.ChoiceRef(first.id(), edition, event);
        assertThat(rounds.resume(owner, new ChoiceRoundController.Round(List.of(alternate))).getFirst().result()).isNull();
        db.update("UPDATE fluxexam_papers SET published=false WHERE id=?", paper);
        assertThat(rounds.resume(owner, round)).isEmpty();
    }
}
