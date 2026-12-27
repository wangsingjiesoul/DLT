package com.fluxword.exam;

import com.fluxword.entity.User;
import com.fluxword.exam.StudyRouteController.Capacity;
import com.fluxword.exam.StudyRouteController.Goals;
import com.fluxword.exam.StudyRouteController.Route;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.time.LocalDate;
import java.time.ZoneId;
import java.util.List;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

@SpringBootTest(properties = {"app.jwt-secret=AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="})
@AutoConfigureMockMvc
@Transactional
class StudyPlanIntegrationTest {
    @Autowired JdbcTemplate db;
    @Autowired PracticeRepository practice;
    @Autowired StudyPlanService plans;
    @Autowired StudyRouteController routes;

    private static final ZoneId BEIJING = ZoneId.of("Asia/Shanghai");

    private long account() {
        return db.queryForObject("INSERT INTO fluxword_users(username,password) VALUES (?,'test') RETURNING id",
                Long.class, UUID.randomUUID().toString());
    }

    @Test void routeBudgetOnlyReservesTimeForAvailableEssays() {
        var full = new Capacity(500, true);
        assertThat(StudyRouteController.recommend(44, "入门", full)).isEqualTo(new Goals(14, 0));
        assertThat(StudyRouteController.recommend(45, "入门", full)).isEqualTo(new Goals(6, 1));
        assertThat(StudyRouteController.recommend(60, "进阶", full)).isEqualTo(new Goals(17, 1));
        assertThat(StudyRouteController.recommend(480, "冲刺", full)).isEqualTo(new Goals(200, 1));
        assertThat(StudyRouteController.recommend(60, "进阶", new Capacity(50, false))).isEqualTo(new Goals(30, 0));
        assertThat(StudyRouteController.recommend(90, "入门", new Capacity(12, true))).isEqualTo(new Goals(12, 1));
    }

    @Test void sameGoalsCannotOverwriteAnotherRouteAndExactRetriesKeepTheVersion() {
        var user = new User();
        user.setId(account());
        var request = new Route("省考", "河南", 60, "入门", null, 0L, null);
        var saved = routes.route(user, request);
        assertThat(routes.route(user, request).settings()).isEqualTo(saved.settings());
        var stale = new Route("国考", "", 60, "入门", null, 0L, null);
        assertThatThrownBy(() -> routes.route(user, stale))
                .isInstanceOf(ResponseStatusException.class).hasMessageContaining("409");
        var editor = routes.editor(user);
        assertThat(editor.profile().region()).isEqualTo("河南");
        assertThat(editor.settings().version()).isOne();
    }

    @Test void changedQuestionSupplyRequiresANewPreview() {
        var user = new User();
        user.setId(account());
        var request = new Route("省考", "", 5, "入门", null, 0L, new Goals(2, 0));
        assertThatThrownBy(() -> routes.route(user, request))
                .isInstanceOf(ResponseStatusException.class).hasMessageContaining("409");
        assertThat(routes.editor(user).settings().version()).isZero();
        assertThat(routes.editor(user).profile()).isNull();
    }

    @Test void countdownHandlesExamDayAndPastDates() {
        long uid = account();
        LocalDate today = LocalDate.now(BEIJING);
        long version = 0;
        for (int offset : new int[]{3,0,-1}) {
            var settings = new StudyPlanService.Settings(today.plusDays(offset), 20, 1, version++);
            assertThat(plans.save(uid, settings).daysLeft()).isEqualTo((long) offset);
            assertThat(plans.save(uid, settings).settings().version()).isEqualTo(version);
        }
        assertThat(plans.save(uid, new StudyPlanService.Settings(null,0,0,version)).daysLeft()).isNull();
    }

    @Test void anotherAccountAndStaleWritesCannotChangeThePlan() {
        long uid = account();
        plans.save(uid, new StudyPlanService.Settings(null,10,1,0L));
        assertThat(plans.read(account()).settings().version()).isZero();
        assertThatThrownBy(() -> plans.save(uid, new StudyPlanService.Settings(null,20,1,0L)))
                .isInstanceOf(ResponseStatusException.class)
                .hasMessageContaining("409");
        assertThat(plans.read(uid).settings().choiceGoal()).isEqualTo(10);
    }

    @Test void localDraftHintsRespectVisibilityAndReceiptsRemainAccessibleAfterCompletion() {
        long uid = account();
        long other = account();
        long paper = db.queryForObject("""
            INSERT INTO fluxexam_essay_papers(owner_id,source_path,source_sha,title,province,exam_year,level,materials,published)
            VALUES (?,'drafts',repeat('a',64),'练习','河南',2026,'测试','["材料"]',true) RETURNING id
            """, Long.class, uid);
        var ids = db.queryForList("""
            INSERT INTO fluxexam_essay_questions(paper_id,position,category,prompt,reference_text)
            SELECT ?,n,'归纳概括','题干'||n,'参考' FROM generate_series(1,3) n RETURNING id
            """, Long.class, paper);
        var cloud = ids.getFirst();
        var local = ids.getLast();
        db.update("INSERT INTO fluxexam_essay_drafts(user_id,question_id,body) VALUES (?,?,'草稿')", uid, cloud);
        var settings = new StudyPlanService.Settings(null, 0, 1, 0L);
        assertThat(plans.save(uid, settings).nextEssay().id()).isEqualTo(cloud);
        var preferred = List.of(local, cloud);
        var plan = plans.read(uid, List.of(), preferred);
        assertThat(plan.nextEssay().id()).isEqualTo(local);
        assertThat(plan.nextEssay().draft()).isTrue();
        assertThat(plan.essays()).isZero();

        plans.save(other, settings);
        var privatePlan = plans.read(other, preferred, preferred);
        assertThat(privatePlan.pendingEssay()).isNull();
        assertThat(privatePlan.nextEssay()).isNull();

        db.update("""
            INSERT INTO fluxexam_essay_attempts(user_id,question_id,event_id,body,elapsed_ms)
            VALUES (?,?,?,'已交卷',1000)
            """, uid, local, UUID.randomUUID());
        var completed = plans.read(uid, preferred, preferred);
        assertThat(completed.essays()).isOne();
        assertThat(completed.pendingEssay().id()).isEqualTo(local);
        assertThat(completed.nextEssay()).isNull();
        plans.save(uid, new StudyPlanService.Settings(null, 0, 2, 1L));
        assertThat(plans.read(uid, List.of(), preferred).nextEssay().id()).isEqualTo(cloud);
        db.update("UPDATE fluxexam_essay_papers SET published=false WHERE id=?", paper);
        var retired = plans.read(uid, preferred, preferred);
        assertThat(retired.pendingEssay()).isNull();
        assertThat(retired.nextEssay()).isNull();
    }

    @Test void dailyCountsRespectBeijingMidnightAndExcludeDraftsAndDuplicates() {
        long uid = account();
        plans.save(uid, new StudyPlanService.Settings(null,10,1,0L));
        long paper = db.queryForObject("""
            SELECT fluxexam_import('{"key":"plan","title":"练习","province":"河南","year":2026,
            "examType":"省考","level":"通用","source":"test","kind":"original","questions":[
            {"category":"数量","point":"计算","stem":"1+1","options":["1","2","3","4"],"answer":"B","explanation":"2"}]}'::jsonb,?)
            """, Long.class, uid);
        long essay = db.queryForObject("""
            WITH paper AS (
                INSERT INTO fluxexam_essay_papers(owner_id,source_path,source_sha,title,province,exam_year,level,materials,published)
                VALUES (?,'fixture',repeat('a',64),'测试','河南',2026,'测试','["材料"]',true) RETURNING id
            )
            INSERT INTO fluxexam_essay_questions(paper_id,position,category,prompt,reference_text)
            SELECT id,1,'归纳概括','题干','参考' FROM paper RETURNING id
            """, Long.class, uid);
        var owner = new User();
        owner.setId(uid);
        var other = new User();
        other.setId(account());
        assertThat(routes.editor(owner).capacity()).isEqualTo(new Capacity(1, true));
        assertThat(routes.editor(other).capacity()).isEqualTo(new Capacity(0, false));
        assertThat(plans.read(uid).availableChoices()).isOne();
        assertThat(plans.save(other.getId(), new StudyPlanService.Settings(null, 10, 0, 0L))
                .availableChoices()).isZero();
        db.update("INSERT INTO fluxexam_essay_drafts(user_id,question_id,body) VALUES (?,?,'草稿')",uid,essay);
        assertThat(plans.read(uid).essays()).isZero();
        assertThat(plans.read(uid).nextEssay().id()).isEqualTo(essay);
        var midnight = LocalDate.now(BEIJING).atStartOfDay(BEIJING).toOffsetDateTime();
        for (int seconds : new int[]{-6*86400-1, -6*86400, -1, 0, 1, 86400}) {
            db.update("""
                INSERT INTO fluxexam_attempts(user_id,event_id,paper_id,question_id,choice,correct,elapsed_ms,created_at)
                SELECT ?,?,paper_id,question_id,'A',false,3000,? FROM fluxexam_paper_questions WHERE paper_id=?
                """,uid,UUID.randomUUID(),midnight.plusSeconds(seconds),paper);
            db.update("""
                INSERT INTO fluxexam_essay_attempts(user_id,question_id,event_id,body,elapsed_ms,created_at)
                VALUES (?,?,?,'答卷',12000,?)
                """,uid,essay,UUID.randomUUID(),midnight.plusSeconds(seconds));
            var plan = plans.read(uid);
            assertThat(plan.choices()).isEqualTo(seconds < 0 ? 0 : 1);
            assertThat(plan.essays()).isEqualTo(plan.choices());
            assertThat(plan.availableChoices()).isEqualTo(seconds < 0 ? 1 : 0);
            assertThat(practice.adaptive(uid, "河南", 20, true)).hasSize(seconds < 0 ? 1 : 0);
        }
        assertThat(plans.read(uid).nextEssay()).isNull();
        assertThat(practice.adaptive(uid, "河南", 20, false)).hasSize(1);
        var today = midnight.toLocalDate();
        var recent = plans.read(uid).recent();
        assertThat(recent).extracting(StudyPlanService.DailyActivity::day)
                .containsExactlyElementsOf(today.minusDays(6).datesUntil(today.plusDays(1)).toList());
        assertThat(recent).extracting(StudyPlanService.DailyActivity::choices).containsExactly(1,0,0,0,0,1,1);
        assertThat(recent).extracting(StudyPlanService.DailyActivity::essays).containsExactly(1,0,0,0,0,1,1);
        assertThat(plans.read(account()).recent()).allMatch(day -> day.choices()==0 && day.essays()==0);
        db.update("UPDATE fluxexam_papers SET published=false WHERE id=?", paper);
        assertThat(routes.editor(owner).capacity()).isEqualTo(new Capacity(0, true));
        assertThat(plans.read(uid).availableChoices()).isZero();
        assertThat(plans.read(uid).recent()).allMatch(day -> day.choices()==0);
        assertThat(plans.read(uid).essays()).isOne();
    }
}
