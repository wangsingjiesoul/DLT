package com.fluxword.exam;

import com.fluxword.entity.User;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;
import java.util.List;
import java.util.UUID;

import static org.assertj.core.api.Assertions.*;

@SpringBootTest(properties = {"app.jwt-secret=AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="})
@AutoConfigureMockMvc
@Transactional
class SharedEssayIntegrationTest {
    @Autowired JdbcTemplate db;
    @Autowired TrainingController training;
    @Autowired StudyPlanService plans;

    private User account() {
        User user = new User();
        user.setId(db.queryForObject("INSERT INTO fluxword_users(username,password) VALUES (?,'test') RETURNING id",
            Long.class, UUID.randomUUID().toString()));
        return user;
    }

    @Test void sharedPaperHasIndependentDraftsAttemptsAndProgress() throws Exception {
        var first = account();
        var other = account();
        long id = db.queryForObject("""
            WITH p AS (
                INSERT INTO fluxexam_essay_papers(permission_note,source_path,source_sha,title,province,exam_year,level,materials,published)
                VALUES ('原创','example',repeat('b',64),'共享卷','河南',2026,'通用','["材料"]',true) RETURNING id
            )
            INSERT INTO fluxexam_essay_questions(paper_id,position,category,prompt,reference_text)
            SELECT id,1,'归纳概括','概括','答案' FROM p RETURNING id
            """,Long.class);
        training.save(first,id,new TrainingController.Writing("草稿",List.of(),100,0L,null));
        assertThat(training.essay(other,id).get("body")).isEqualTo("");
        assertThat(training.essay(first,id).get("body")).isEqualTo("草稿");
        var result = training.save(first,id,new TrainingController.Writing("提交",List.of(),200,1L,UUID.randomUUID()));
        long attempt = (long) result.get("attempt");
        assertThat(training.detail(first,"essay",attempt).get("body")).isEqualTo("提交");
        assertThatThrownBy(() -> training.detail(other,"essay",attempt)).isInstanceOf(ResponseStatusException.class);
        assertThat(plans.read(first.getId()).essays()).isOne();
        assertThat(plans.read(other.getId()).essays()).isZero();
        assertThat(training.essays(other)).anyMatch(row -> row.get("id").equals(id) && row.get("done").equals(false));
        db.update("UPDATE fluxexam_essay_papers SET published=false WHERE source_path='example'");
        assertThatThrownBy(() -> training.essay(other,id)).isInstanceOf(ResponseStatusException.class);
    }
}
