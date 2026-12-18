package com.fluxword;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.http.MediaType;
import java.util.*;
import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@SpringBootTest(properties = {"app.jwt-secret=AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="})
@AutoConfigureMockMvc
class LearningIntegrationTest {
    @Autowired MockMvc mvc;
    @Autowired ObjectMapper mapper;
    @Test void practiceEventConflictsRejectEveryChangedFieldAndRollBackTheBatch() throws Exception {
        String token=register();long now=System.currentTimeMillis()-10000;String word="conflict-"+UUID.randomUUID(),otherWord="other-"+UUID.randomUUID();
        for(String value:List.of(word,otherWord)){Map<String,Object> original=new HashMap<>(entry(now,0));original.put("word",value);sync(token,List.of(original));}
        UUID id=UUID.randomUUID();Map<String,Object> original=Map.of("event_id",id,"word",word,"kind","spelling","correct",false,"answer","wrong","error_position",1,"occurred_at_ms",now);
        mvc.perform(post("/api/learning/practice-events").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content(mapper.writeValueAsString(List.of(original)))).andExpect(status().isOk());
        for(var change:Map.<String,Object>of("word",otherWord,"kind","meaning","correct",true,"answer","different","error_position",2,"occurred_at_ms",now+1).entrySet()){
            Map<String,Object> changed=new HashMap<>(original);changed.put(change.getKey(),change.getValue());if(change.getKey().equals("kind"))changed.remove("error_position");
            UUID fresh=UUID.randomUUID();Map<String,Object> freshEvent=new HashMap<>(original);freshEvent.put("event_id",fresh);
            mvc.perform(post("/api/learning/practice-events").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content(mapper.writeValueAsString(List.of(freshEvent,changed)))).andExpect(status().isConflict());
            assertThat(db.queryForObject("SELECT count(*) FROM fluxword_user_practice_events WHERE event_id=?",Long.class,fresh)).isZero();
        }
        Map<String,Object> equivalent=new HashMap<>(original);equivalent.put("word","  "+word.toUpperCase(Locale.ROOT)+"  ");
        mvc.perform(post("/api/learning/practice-events").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content(mapper.writeValueAsString(List.of(equivalent,original)))).andExpect(status().isOk());
        assertThat(db.queryForObject("SELECT count(*) FROM fluxword_user_practice_events WHERE event_id=?",Long.class,id)).isEqualTo(1);
    }
    @Test void conflictingUuidWithinOneBatchIsAtomicAndIdenticalRetriesStayIdempotent() throws Exception {
        String token=register();long now=System.currentTimeMillis()-10000;String word="same-batch-"+UUID.randomUUID();Map<String,Object> entry=new HashMap<>(entry(now,0));entry.put("word",word);sync(token,List.of(entry));
        UUID id=UUID.randomUUID();Map<String,Object> original=Map.of("event_id",id,"word",word,"kind","meaning","correct",true,"occurred_at_ms",now);
        Map<String,Object> changed=new HashMap<>(original);changed.put("correct",false);
        mvc.perform(post("/api/learning/practice-events").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content(mapper.writeValueAsString(List.of(original,changed)))).andExpect(status().isConflict());
        assertThat(db.queryForObject("SELECT count(*) FROM fluxword_user_practice_events WHERE event_id=?",Long.class,id)).isZero();
        for(int i=0;i<2;i++)mvc.perform(post("/api/learning/practice-events").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content(mapper.writeValueAsString(List.of(original,original)))).andExpect(status().isOk()).andExpect(jsonPath("$.skills[0].repetitions").value(1));
    }
    @Test void meaningAndSpellingHaveIndependentDueQueuesAndLegacyProgressIsRetained() throws Exception {
        String token=register(),other=register(),word="independent-"+UUID.randomUUID();long now=System.currentTimeMillis()-10000;
        Map<String,Object> original=new HashMap<>(entry(now,5));original.put("word",word);sync(token,List.of(original));
        String body=mapper.writeValueAsString(List.of(Map.of("event_id",UUID.randomUUID(),"word",word,"kind","meaning","correct",true,"occurred_at_ms",now)));
        mvc.perform(post("/api/learning/practice-events").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content(body)).andExpect(status().isOk());
        mvc.perform(post("/api/learning/round").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content("{\"mode\":\"choice\",\"scope\":\"due\"}")).andExpect(content().json("[]"));
        mvc.perform(post("/api/learning/round").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content("{\"mode\":\"spelling\",\"scope\":\"due\"}")).andExpect(status().isOk()).andExpect(jsonPath("$[0].word").value(word)).andExpect(jsonPath("$[0].skills[0].kind").value("meaning"));
        mvc.perform(post("/api/learning/skill-progress").header("Authorization","Bearer "+other).contentType(MediaType.APPLICATION_JSON).content(mapper.writeValueAsString(Map.of("words",List.of(word))))).andExpect(content().json("[]"));
        assertThat(sync(token,List.of()).get(0).get("repetitions").asInt()).isEqualTo(5);
    }
    @Test void skillProjectionReplaysLateEventsAndDuplicateDeliveryDeterministically() throws Exception {
        String token=register(),word="replay-"+UUID.randomUUID();long now=System.currentTimeMillis()-50000;
        Map<String,Object> original=new HashMap<>(entry(now,2));original.put("word",word);sync(token,List.of(original));
        Map<String,Object> early=Map.of("event_id",UUID.randomUUID(),"word",word,"kind","spelling","correct",true,"occurred_at_ms",now);
        Map<String,Object> late=Map.of("event_id",UUID.randomUUID(),"word",word,"kind","spelling","correct",true,"occurred_at_ms",now+10000);
        for(var events:List.of(List.of(late),List.of(early),List.of(early,late)))mvc.perform(post("/api/learning/practice-events").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content(mapper.writeValueAsString(events))).andExpect(status().isOk());
        mvc.perform(post("/api/learning/skill-progress").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content(mapper.writeValueAsString(Map.of("words",List.of(word))))).andExpect(jsonPath("$[0].repetitions").value(2)).andExpect(jsonPath("$[0].interval").value(6)).andExpect(jsonPath("$[0].next_review_time").value(now+10000+6*86400000L));
        mvc.perform(post("/api/learning/practice-events").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content(mapper.writeValueAsString(List.of(Map.of("event_id",UUID.randomUUID(),"word",word,"kind","spelling","correct",false,"occurred_at_ms",now+20000))))).andExpect(status().isOk()).andExpect(jsonPath("$.skills[0].repetitions").value(0)).andExpect(jsonPath("$.skills[0].next_review_time").value(now+20000+600000));
    }
    @Test void targetWordComesFirstAndCannotEscapeAccountOrMistakeScope() throws Exception {
        String token=register(),other=register();long now=System.currentTimeMillis()-10000;String first="target-a-"+UUID.randomUUID(),target="target-z-"+UUID.randomUUID();
        for(String word:List.of(first,target)){Map<String,Object> original=new HashMap<>(entry(now,0));original.put("word",word);sync(token,List.of(original));mvc.perform(post("/api/learning/practice-events").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content(mapper.writeValueAsString(List.of(Map.of("event_id",UUID.randomUUID(),"word",word,"kind","meaning","correct",false,"occurred_at_ms",now))))).andExpect(status().isOk());}
        String body=mapper.writeValueAsString(Map.of("scope","mistakes","mode","choice","limit",1,"focusWord",target));
        mvc.perform(post("/api/learning/round").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content(body)).andExpect(status().isOk()).andExpect(jsonPath("$[0].word").value(target));
        mvc.perform(post("/api/learning/round").header("Authorization","Bearer "+other).contentType(MediaType.APPLICATION_JSON).content(body)).andExpect(status().isNotFound());
        mvc.perform(post("/api/learning/round").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content(mapper.writeValueAsString(Map.of("scope","mistakes","mode","spelling","focusWord",target)))).andExpect(status().isNotFound());
    }
    @Test void privateNotesAreVersionedIsolatedAndCanRestoreUnderlyingData() throws Exception {
        String token=register(),other=register();String word="notes-"+UUID.randomUUID();long now=System.currentTimeMillis();Map<String,Object> original=new HashMap<>(entry(now,2));original.put("word",word);original.put("meaning","n. 原释义");sync(token,List.of(original));
        mvc.perform(get("/api/learning/word-notes").param("word",word).header("Authorization","Bearer "+other)).andExpect(status().isNotFound());
        Map<String,Object> notes=new HashMap<>(Map.of("word",word,"meaning","n. 私人释义","example","My private example.","example_translation","我的私人例句。","favorite",true,"removed",false,"version",0));
        mvc.perform(put("/api/learning/word-notes").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content(mapper.writeValueAsString(notes))).andExpect(status().isOk()).andExpect(jsonPath("$.version").value(1));
        mvc.perform(put("/api/learning/word-notes").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content(mapper.writeValueAsString(notes))).andExpect(status().isConflict());
        original.put("meaning","n. 私人释义");original.put("example","My private example.");original.put("example_translation","我的私人例句。");original.put("updated_at_ms",now+1);sync(token,List.of(original));
        mvc.perform(get("/api/learning/word").param("word",word).header("Authorization","Bearer "+token)).andExpect(status().isOk()).andExpect(jsonPath("$.meaning").value("n. 私人释义"));
        notes.put("version",1);notes.put("meaning",null);notes.put("example",null);notes.put("example_translation",null);
        mvc.perform(put("/api/learning/word-notes").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content(mapper.writeValueAsString(notes))).andExpect(status().isOk());
        mvc.perform(get("/api/learning/word").param("word",word).header("Authorization","Bearer "+token)).andExpect(status().isOk()).andExpect(jsonPath("$.meaning").value("n. 原释义"));
        mvc.perform(get("/api/learning/managed-words?filter=favorites").header("Authorization","Bearer "+token)).andExpect(status().isOk()).andExpect(jsonPath("$.total").value(1));
        mvc.perform(get("/api/learning/managed-words?filter=favorites").header("Authorization","Bearer "+other)).andExpect(status().isOk()).andExpect(jsonPath("$.total").value(0));
    }
    @Test void removingAndRestoringAWordPreservesProgressAndPreventsStaleClientResurrection() throws Exception {
        String token=register();String word="remove-"+UUID.randomUUID();Map<String,Object> original=new HashMap<>(entry(System.currentTimeMillis(),3));original.put("word",word);sync(token,List.of(original));
        Map<String,Object> notes=new HashMap<>(Map.of("word",word,"favorite",false,"removed",true,"version",0));
        mvc.perform(put("/api/learning/word-notes").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content(mapper.writeValueAsString(notes))).andExpect(status().isOk());
        mvc.perform(get("/api/learning/words").header("Authorization","Bearer "+token)).andExpect(status().isOk()).andExpect(jsonPath("$.total").value(0));
        mvc.perform(post("/api/learning/round").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content("{\"limit\":10,\"scope\":\"all\"}")).andExpect(status().isOk()).andExpect(content().json("[]"));
        assertThat(sync(token,List.of(original)).get(0).get("removed").asBoolean()).isTrue();
        assertThat(sync(token,List.of()).get(0).get("repetitions").asInt()).isEqualTo(3);
        mvc.perform(get("/api/learning/word").param("word",word).header("Authorization","Bearer "+token)).andExpect(status().isOk());
        mvc.perform(get("/api/learning/managed-words?filter=removed").header("Authorization","Bearer "+token)).andExpect(status().isOk()).andExpect(jsonPath("$.total").value(1));
        notes.put("removed",false);notes.put("version",1);
        mvc.perform(put("/api/learning/word-notes").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content(mapper.writeValueAsString(notes))).andExpect(status().isOk());
        mvc.perform(get("/api/learning/words").header("Authorization","Bearer "+token)).andExpect(status().isOk()).andExpect(jsonPath("$.total").value(1));
    }
    @Test void feedbackIsDeduplicatedPrivateAndNeverModifiesPublicData() throws Exception {
        String token=register(),other=register();String word="feedback-"+UUID.randomUUID();Map<String,Object> original=new HashMap<>(entry(System.currentTimeMillis(),0));original.put("word",word);sync(token,List.of(original));
        Map<String,Object> feedback=new HashMap<>(Map.of("event_id",UUID.randomUUID(),"word",word,"category","translation","message","译文与例句不匹配"));
        String body=mapper.writeValueAsString(feedback);
        for(int i=0;i<2;i++)mvc.perform(post("/api/learning/feedback").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content(body)).andExpect(status().isOk()).andExpect(jsonPath("$.status").value("pending"));
        mvc.perform(get("/api/learning/feedback").header("Authorization","Bearer "+token)).andExpect(status().isOk()).andExpect(jsonPath("$.length()").value(1));
        mvc.perform(get("/api/learning/feedback").header("Authorization","Bearer "+other)).andExpect(status().isOk()).andExpect(content().json("[]"));
        feedback.put("message","不同内容");mvc.perform(post("/api/learning/feedback").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content(mapper.writeValueAsString(feedback))).andExpect(status().isConflict());
        assertThat(sync(token,List.of()).get(0).get("meaning").asText()).isEqualTo("你好");
    }
    @Test void csvExportIsPrivateAndQuotesFormulaCells() throws Exception {
        String token=register(),other=register();Map<String,Object> original=new HashMap<>(entry(System.currentTimeMillis(),1));original.put("word","export-"+UUID.randomUUID());original.put("meaning","=SUM(1,2)");sync(token,List.of(original));
        String csv=mvc.perform(get("/api/learning/export").header("Authorization","Bearer "+token)).andExpect(status().isOk()).andExpect(header().string("Cache-Control","no-store")).andReturn().getResponse().getContentAsString(java.nio.charset.StandardCharsets.UTF_8);
        assertThat(csv).contains("\"'=SUM(1,2)\"");
        String otherCsv=mvc.perform(get("/api/learning/export").header("Authorization","Bearer "+other)).andExpect(status().isOk()).andReturn().getResponse().getContentAsString(java.nio.charset.StandardCharsets.UTF_8);assertThat(otherCsv).doesNotContain("SUM");
        mvc.perform(get("/api/learning/export")).andExpect(status().isUnauthorized());
    }
    @Test void recentStatisticsUseRealEventsAndDoNotInventAccuracy() throws Exception {
        String token=register(),other=register();Map<String,Object> original=new HashMap<>(entry(System.currentTimeMillis(),1));String word="stats-"+UUID.randomUUID();original.put("word",word);sync(token,List.of(original));long now=System.currentTimeMillis();
        var events=List.of(Map.of("event_id",UUID.randomUUID(),"word",word,"kind","meaning","correct",true,"occurred_at_ms",now),Map.of("event_id",UUID.randomUUID(),"word",word,"kind","spelling","correct",false,"occurred_at_ms",now));
        mvc.perform(post("/api/learning/practice-events").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content(mapper.writeValueAsString(events))).andExpect(status().isOk());
        mvc.perform(get("/api/learning/statistics?days=14&timezone=Asia/Shanghai").header("Authorization","Bearer "+token)).andExpect(status().isOk()).andExpect(jsonPath("$.totals.length()").value(2)).andExpect(jsonPath("$.weaknesses[0].kind").value("spelling")).andExpect(jsonPath("$.timeline.length()").value(2));
        mvc.perform(get("/api/learning/statistics").header("Authorization","Bearer "+other)).andExpect(status().isOk()).andExpect(jsonPath("$.totals.length()").value(0));
        mvc.perform(get("/api/learning/statistics?timezone=wrong-zone").header("Authorization","Bearer "+token)).andExpect(status().isBadRequest());
        mvc.perform(get("/api/speech/capabilities").header("Authorization","Bearer "+token)).andExpect(status().isOk()).andExpect(jsonPath("$.cloud").value(false));
        mvc.perform(post("/api/speech/audio").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content("{\"text\":\"hello\",\"accent\":\"en-US\",\"rate\":0.9}")).andExpect(status().isServiceUnavailable());
        mvc.perform(get("/api/health")).andExpect(status().isOk()).andExpect(jsonPath("$.database").value("ok"));
    }
    String register() throws Exception {
        String name = "user" + UUID.randomUUID().toString().replace("-", "");
        String body = mapper.writeValueAsString(Map.of("username", name, "password", "test-password", "email", name + "@example.test"));
        mvc.perform(post("/api/auth/register").contentType(MediaType.APPLICATION_JSON).content(body))
            .andExpect(status().isOk()).andExpect(jsonPath("$.password").doesNotExist());
        String login = mvc.perform(post("/api/auth/login").contentType(MediaType.APPLICATION_JSON).content(body))
            .andExpect(status().isOk()).andExpect(jsonPath("$.user.id").isNumber())
            .andExpect(jsonPath("$.user.password").doesNotExist()).andReturn().getResponse().getContentAsString(java.nio.charset.StandardCharsets.UTF_8);
        return mapper.readTree(login).get("token").asText();
    }
    Map<String, Object> entry(long time, int repetitions) {
        return Map.of("word", "hello", "meaning", "你好", "interval", 6, "ease_factor", 2.5,
            "repetitions", repetitions, "next_review_time", 100000, "updated_at_ms", time);
    }
    JsonNode sync(String token, List<?> entries) throws Exception {
        return mapper.readTree(mvc.perform(post("/api/learning/sync").header("Authorization", "Bearer " + token)
            .contentType(MediaType.APPLICATION_JSON).content(mapper.writeValueAsString(entries)))
            .andExpect(status().isOk()).andReturn().getResponse().getContentAsString(java.nio.charset.StandardCharsets.UTF_8));
    }
    @Test void twoClientsShareWordsAndNewerProgressWithoutDuplicates() throws Exception {
        String token = register(); long now = System.currentTimeMillis();
        sync(token, List.of(entry(now, 3)));
        JsonNode second = sync(token, List.of());
        assertThat(second.size()).isEqualTo(1); assertThat(second.get(0).get("repetitions").asInt()).isEqualTo(3);
        JsonNode stale = sync(token, List.of(entry(now - 1, 1), entry(now, 3)));
        assertThat(stale.size()).isEqualTo(1); assertThat(stale.get(0).get("repetitions").asInt()).isEqualTo(3);
        assertThat(sync(token, List.of(entry(now + 1, 4))).get(0).get("repetitions").asInt()).isEqualTo(4);
    }
    @Test void dataIsIsolatedByAuthenticatedAccount() throws Exception {
        String first = register(), second = register();
        sync(first, List.of(entry(System.currentTimeMillis(), 2)));
        assertThat(sync(second, List.of()).size()).isZero();
        mvc.perform(get("/api/account").header("Authorization", "Bearer " + first))
            .andExpect(status().isOk()).andExpect(jsonPath("$.password").doesNotExist());
    }
    @Test void unauthenticatedRequestsAndBadTokensAreRejected() throws Exception {
        mvc.perform(post("/api/learning/sync").contentType(MediaType.APPLICATION_JSON).content("[]")).andExpect(status().isUnauthorized());
        mvc.perform(get("/api/account").header("Authorization", "Bearer invalid")).andExpect(status().isUnauthorized());
    }
    @Test void invalidBatchRollsBackInsteadOfPartiallyWriting() throws Exception {
        String token = register();
        Map<String, Object> invalid = new HashMap<>(entry(0, 0)); invalid.put("word", "");
        mvc.perform(post("/api/learning/sync").header("Authorization", "Bearer " + token).contentType(MediaType.APPLICATION_JSON)
            .content(mapper.writeValueAsString(List.of(entry(0, 0), invalid)))).andExpect(status().isBadRequest());
        assertThat(sync(token, List.of()).size()).isZero();
    }
    @Autowired org.springframework.jdbc.core.JdbcTemplate db;
    @Test void preferencesAreVersionedValidatedAndAccountScoped() throws Exception {
        String first=register(),second=register();
        mvc.perform(get("/api/account/preferences").header("Authorization","Bearer "+first))
            .andExpect(status().isOk()).andExpect(jsonPath("$.version").value(0));
        Map<String,Object> preferences=new HashMap<>(Map.of("dailyGoal",50,"accent","en-GB","rate",0.7,"locale","en",
            "avatarIndex",4,"customAvatar","","version",0));
        mvc.perform(put("/api/account/preferences").header("Authorization","Bearer "+first).contentType(MediaType.APPLICATION_JSON)
            .content(mapper.writeValueAsString(preferences))).andExpect(status().isOk()).andExpect(jsonPath("$.version").value(1));
        mvc.perform(put("/api/account/preferences").header("Authorization","Bearer "+first).contentType(MediaType.APPLICATION_JSON)
            .content(mapper.writeValueAsString(preferences))).andExpect(status().isConflict());
        mvc.perform(get("/api/account/preferences").header("Authorization","Bearer "+second))
            .andExpect(status().isOk()).andExpect(jsonPath("$.dailyGoal").value(30));
        preferences.put("version",1);preferences.put("customAvatar","https://example.test/track");
        mvc.perform(put("/api/account/preferences").header("Authorization","Bearer "+first).contentType(MediaType.APPLICATION_JSON)
            .content(mapper.writeValueAsString(preferences))).andExpect(status().isBadRequest());
        preferences.put("customAvatar","");preferences.put("activeBookId",99999);
        mvc.perform(put("/api/account/preferences").header("Authorization","Bearer "+first).contentType(MediaType.APPLICATION_JSON)
            .content(mapper.writeValueAsString(preferences))).andExpect(status().isBadRequest());
        mvc.perform(get("/api/account/preferences")).andExpect(status().isUnauthorized());
    }
    @Test void spellingShortcutSyncsPreservesLegacyClientsAndRejectsInvalidKeys() throws Exception {
        String first=register(),second=register();
        mvc.perform(get("/api/account/preferences").header("Authorization","Bearer "+first))
            .andExpect(status().isOk()).andExpect(jsonPath("$.spellingShortcut").value("Alt+S"));
        Map<String,Object> preferences=new HashMap<>(Map.of("dailyGoal",30,"accent","en-US","rate",0.9,"locale","zh",
            "avatarIndex",0,"customAvatar","","version",0,"spellingShortcut","F2"));
        mvc.perform(put("/api/account/preferences").header("Authorization","Bearer "+first).contentType(MediaType.APPLICATION_JSON)
            .content(mapper.writeValueAsString(preferences))).andExpect(status().isOk()).andExpect(jsonPath("$.spellingShortcut").value("F2"));
        preferences.put("version",1);preferences.remove("spellingShortcut");
        mvc.perform(put("/api/account/preferences").header("Authorization","Bearer "+first).contentType(MediaType.APPLICATION_JSON)
            .content(mapper.writeValueAsString(preferences))).andExpect(status().isOk()).andExpect(jsonPath("$.spellingShortcut").value("F2"));
        mvc.perform(get("/api/account/preferences").header("Authorization","Bearer "+second))
            .andExpect(status().isOk()).andExpect(jsonPath("$.spellingShortcut").value("Alt+S"));
        preferences.put("version",2);preferences.put("spellingShortcut","Ctrl+R");
        mvc.perform(put("/api/account/preferences").header("Authorization","Bearer "+first).contentType(MediaType.APPLICATION_JSON)
            .content(mapper.writeValueAsString(preferences))).andExpect(status().isBadRequest());
        preferences.put("spellingShortcut","");
        mvc.perform(put("/api/account/preferences").header("Authorization","Bearer "+first).contentType(MediaType.APPLICATION_JSON)
            .content(mapper.writeValueAsString(preferences))).andExpect(status().isOk()).andExpect(jsonPath("$.spellingShortcut").value(""));
    }
    @Test void customOpeningClosingAndNavigationShortcutsPersistAndOldClientsPreserveThem() throws Exception {
        String token=register();
        Map<String,Object> p=new HashMap<>(Map.of("dailyGoal",30,"accent","en-US","rate",0.9,"locale","zh","avatarIndex",0,"customAvatar","","version",0));
        p.put("spellingShortcut","Space");p.put("spellingCloseShortcut","Space");p.put("previousWordShortcut","Ctrl+Alt+P");p.put("nextWordShortcut","Ctrl+Alt+N");
        mvc.perform(put("/api/account/preferences").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content(mapper.writeValueAsString(p)))
            .andExpect(status().isOk()).andExpect(jsonPath("$.spellingCloseShortcut").value("Space")).andExpect(jsonPath("$.previousWordShortcut").value("Ctrl+Alt+P"));
        p.put("version",1);for(String key:List.of("spellingShortcut","spellingCloseShortcut","previousWordShortcut","nextWordShortcut"))p.remove(key);
        mvc.perform(put("/api/account/preferences").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content(mapper.writeValueAsString(p)))
            .andExpect(status().isOk()).andExpect(jsonPath("$.spellingShortcut").value("Space")).andExpect(jsonPath("$.spellingCloseShortcut").value("Space")).andExpect(jsonPath("$.nextWordShortcut").value("Ctrl+Alt+N"));
        p.put("version",2);
        for(String invalid:List.of("Ctrl+R","Alt+F4","Ctrl+","Alt+Ctrl+Q")){
            p.put("spellingCloseShortcut",invalid);
            mvc.perform(put("/api/account/preferences").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content(mapper.writeValueAsString(p))).andExpect(status().isBadRequest());
            assertThat(db.queryForObject("SELECT fluxword_valid_shortcut(?)",Boolean.class,invalid)).isFalse();
        }
        for(String valid:List.of("","Space","Ctrl+Alt+Q","F8","ArrowLeft"))assertThat(db.queryForObject("SELECT fluxword_valid_shortcut(?)",Boolean.class,valid)).isTrue();
        mvc.perform(get("/api/account/preferences").header("Authorization","Bearer "+register())).andExpect(status().isOk())
            .andExpect(jsonPath("$.spellingCloseShortcut").value("Escape")).andExpect(jsonPath("$.previousWordShortcut").value("ArrowLeft"));
    }
    @Test void dictionaryDetailsAndBookMembershipSurviveSyncWithoutLosingPersonalDetails() throws Exception {
        seedBook();String token=register();
        db.update("UPDATE fluxword_dictionary_words SET phonetic='/hello/',example='Hello, how are you today?',example_source='Tatoeba #1 · CC0' WHERE normalized_word='hello'");
        mvc.perform(post("/api/books/900/subscribe").header("Authorization","Bearer "+token)).andExpect(status().isOk());
        JsonNode result=sync(token,List.of(entry(System.currentTimeMillis(),3))).get(0);
        assertThat(result.get("phonetic").asText()).isEqualTo("/hello/");
        assertThat(result.get("example").asText()).isEqualTo("Hello, how are you today?");
        assertThat(result.get("book_ids").get(0).asLong()).isEqualTo(900);
        mvc.perform(get("/api/books").header("Authorization","Bearer "+token))
            .andExpect(status().isOk()).andExpect(jsonPath("$[0].learned_count").value(1));
        Map<String,Object> personal=new HashMap<>(entry(System.currentTimeMillis(),1));
        personal.put("word","my-private-expression");personal.put("phonetic","/personal/");personal.put("example","This is my own personal example.");
        sync(token,List.of(personal));
        JsonNode personalResult=sync(token,List.of()).get(1);
        assertThat(personalResult.get("example").asText()).isEqualTo("This is my own personal example.");
        personal.remove("phonetic");personal.remove("example");personal.put("updated_at_ms",System.currentTimeMillis()+10);
        sync(token,List.of(personal));
        assertThat(sync(token,List.of()).get(1).get("phonetic").asText()).isEqualTo("/personal/");
        assertThat(sync(register(),List.of()).size()).isZero();
    }
    void seedBook() {
        db.update("""
            INSERT INTO fluxword_dictionary_sources(id,repository,version,license,file_name,file_sha256)
            VALUES (900,'test','1','test','test',repeat('1',64)) ON CONFLICT DO NOTHING
            """);
        db.update("""
            INSERT INTO fluxword_dictionary_words(id,word,normalized_word,meaning_zh,source_id)
            VALUES (900,'hello','hello','公共释义',900) ON CONFLICT DO NOTHING
            """);
        db.update("""
            INSERT INTO fluxword_vocabulary_books(id,code,title,source_id,version,status)
            VALUES (900,'test-book','测试词书',900,'1','published') ON CONFLICT DO NOTHING
            """);
        db.update("INSERT INTO fluxword_vocabulary_book_words SELECT 900,id,1,'本书释义' FROM fluxword_dictionary_words WHERE normalized_word='hello' ON CONFLICT DO NOTHING");
    }
    @Test void booksArePagedAndSubscriptionDoesNotCloneProgress() throws Exception {
        seedBook(); String token=register();
        mvc.perform(get("/api/books").header("Authorization","Bearer "+token))
            .andExpect(status().isOk()).andExpect(jsonPath("$[0].word_count").value(1));
        mvc.perform(get("/api/books/900/words?page=1&pageSize=1").header("Authorization","Bearer "+token))
            .andExpect(status().isOk()).andExpect(jsonPath("$.items[0].meaning").value("本书释义"));
        mvc.perform(post("/api/books/900/subscribe").header("Authorization","Bearer "+token)).andExpect(status().isOk());
        assertThat(sync(token,List.of()).size()).isZero();
        mvc.perform(get("/api/books/900/words?pageSize=201").header("Authorization","Bearer "+token)).andExpect(status().isBadRequest());
        mvc.perform(post("/api/books/999/subscribe").header("Authorization","Bearer "+token)).andExpect(status().isNotFound());
    }
    @Test void bookWordDetailsAreOnDemandScopedReadOnlyAndIncludePublicReferences() throws Exception {
        seedBook();String token=register();
        db.update("INSERT INTO fluxword_vocabulary_books(id,code,title,source_id,version,status) VALUES (990,'detail-book','详情测试',900,'1','published')");
        long wordId=db.queryForObject("INSERT INTO fluxword_dictionary_words(word,normalized_word,meaning_zh,source_id,phonetic,example,example_translation,example_source) VALUES ('preview-reader','preview-reader','公共释义',900,'/reader/','I am a reader.','我是一名读者。','Tatoeba #1 · CC0') RETURNING id",Long.class);
        db.update("INSERT INTO fluxword_vocabulary_book_words(book_id,word_id,sort_order,book_meaning) VALUES (990,?,1,'本书读者释义')",wordId);
        db.update("INSERT INTO fluxword_morphemes(key,form,kind,meaning_zh,source_name,source_url,license) VALUES ('base:detail-preview','preview-read','base','阅读','detail-fixture','https://susoul.lddcc.cn/flux-word/','CC BY-SA 3.0'),('suffix:detail-er','-er','suffix','做某事的人','detail-fixture','https://susoul.lddcc.cn/flux-word/','CC BY-SA 3.0')");
        db.update("INSERT INTO fluxword_word_morphology(word_id,parts,steps,note_zh,analysis_type,source_name,source_url,license,source_version) VALUES (?,'[{\"key\":\"base:detail-preview\",\"surface\":\"preview-read\"},{\"key\":\"suffix:detail-er\",\"surface\":\"er\"}]'::jsonb,'[]'::jsonb,'读者的构词','derivation','detail-fixture','https://susoul.lddcc.cn/flux-word/','CC BY-SA 3.0','1')",wordId);
        long subscriptions=db.queryForObject("SELECT count(*) FROM fluxword_user_books",Long.class);
        long progress=db.queryForObject("SELECT count(*) FROM fluxword_user_learning_progress",Long.class);
        try {
            String endpoint="/api/books/990/words/"+wordId;
            mvc.perform(get(endpoint)).andExpect(status().isUnauthorized());
            mvc.perform(get(endpoint).header("Authorization","Bearer "+token))
                .andExpect(status().isOk()).andExpect(jsonPath("$.id").value(wordId))
                .andExpect(jsonPath("$.meaning").value("本书读者释义"))
                .andExpect(jsonPath("$.phonetic").value("/reader/"))
                .andExpect(jsonPath("$.example_translation").value("我是一名读者。"))
                .andExpect(jsonPath("$.example_source").value("Tatoeba #1 · CC0"))
                .andExpect(jsonPath("$.morphology.parts[1].meaning_zh").value("做某事的人"))
                .andExpect(jsonPath("$.repetitions").doesNotExist()).andExpect(jsonPath("$.user_id").doesNotExist());
            mvc.perform(get("/api/books/900/words/"+wordId).header("Authorization","Bearer "+token)).andExpect(status().isNotFound());
            mvc.perform(get("/api/books/990/words/99999999").header("Authorization","Bearer "+token)).andExpect(status().isNotFound());
            mvc.perform(get("/api/books/99999999/words/"+wordId).header("Authorization","Bearer "+token)).andExpect(status().isNotFound());
            db.update("UPDATE fluxword_morphemes SET review_status='hidden' WHERE key='suffix:detail-er'");
            db.update("UPDATE fluxword_dictionary_words SET phonetic=NULL,example=NULL,example_translation=NULL WHERE id=?",wordId);
            mvc.perform(get(endpoint).header("Authorization","Bearer "+token)).andExpect(status().isOk())
                .andExpect(jsonPath("$.morphology").isEmpty()).andExpect(jsonPath("$.example").isEmpty());
            db.update("UPDATE fluxword_vocabulary_books SET status='archived' WHERE id=990");
            mvc.perform(get(endpoint).header("Authorization","Bearer "+token)).andExpect(status().isNotFound());
            assertThat(db.queryForObject("SELECT count(*) FROM fluxword_user_books",Long.class)).isEqualTo(subscriptions);
            assertThat(db.queryForObject("SELECT count(*) FROM fluxword_user_learning_progress",Long.class)).isEqualTo(progress);
            assertThat(sync(token,List.of()).size()).isZero();
        } finally {
            db.update("DELETE FROM fluxword_word_morphology WHERE word_id=?",wordId);
            db.update("DELETE FROM fluxword_morphemes WHERE source_name='detail-fixture'");
            db.update("DELETE FROM fluxword_vocabulary_book_words WHERE book_id=990");
            db.update("DELETE FROM fluxword_vocabulary_books WHERE id=990");
            db.update("DELETE FROM fluxword_dictionary_words WHERE id=?",wordId);
        }
    }
    @Test void unifiedWordDetailsRespectCatalogAndPersonalOwnership() throws Exception {
        seedBook();String token=register(),other=register();
        mvc.perform(get("/api/learning/word?word=hello").header("Authorization","Bearer "+token)).andExpect(status().isNotFound());
        mvc.perform(post("/api/books/900/subscribe").header("Authorization","Bearer "+token)).andExpect(status().isOk());
        mvc.perform(get("/api/learning/word?word=HELLO").header("Authorization","Bearer "+token))
            .andExpect(status().isOk()).andExpect(jsonPath("$.word").value("hello"));
        assertThat(sync(token,List.of()).size()).isZero();
        Map<String,Object> personal=new HashMap<>(entry(System.currentTimeMillis(),1));
        personal.put("word","private-detail-test");personal.put("meaning","我的私人详情");personal.put("example","A private example.");
        sync(token,List.of(personal));
        mvc.perform(get("/api/learning/word?word=private-detail-test").header("Authorization","Bearer "+token))
            .andExpect(status().isOk()).andExpect(jsonPath("$.meaning").value("我的私人详情")).andExpect(jsonPath("$.example").value("A private example."));
        mvc.perform(get("/api/learning/word?word=private-detail-test").header("Authorization","Bearer "+other)).andExpect(status().isNotFound());
        mvc.perform(get("/api/learning/word?word=").header("Authorization","Bearer "+token)).andExpect(status().isBadRequest());
        mvc.perform(get("/api/learning/word?word=hello")).andExpect(status().isUnauthorized());
    }
    @Test void classifiedPracticeIsIdempotentOrderedPrivateAndDoesNotChangeReviewProgress() throws Exception {
        seedBook();String token=register(),other=register();long now=System.currentTimeMillis();
        mvc.perform(post("/api/books/900/subscribe").header("Authorization","Bearer "+token)).andExpect(status().isOk());
        UUID first=UUID.randomUUID(),second=UUID.randomUUID();
        Map<String,Object> wrong=Map.of("event_id",first,"word","hello","kind","spelling","correct",false,"answer","hexlo","error_position",3,"occurred_at_ms",now);
        Map<String,Object> meaning=Map.of("event_id",second,"word","hello","kind","meaning","correct",false,"occurred_at_ms",now+1);
        String body=mapper.writeValueAsString(List.of(wrong,meaning));
        for(int i=0;i<2;i++) mvc.perform(post("/api/learning/practice-events").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content(body))
            .andExpect(status().isOk()).andExpect(jsonPath("$.acknowledged.length()").value(2));
        assertThat(db.queryForObject("SELECT count(*) FROM fluxword_user_practice_events WHERE event_id IN (?,?)",Long.class,first,second)).isEqualTo(2);
        mvc.perform(get("/api/learning/difficulties").header("Authorization","Bearer "+token)).andExpect(status().isOk()).andExpect(jsonPath("$.length()").value(2));
        mvc.perform(get("/api/learning/difficulties").header("Authorization","Bearer "+other)).andExpect(status().isOk()).andExpect(jsonPath("$.length()").value(0));
        mvc.perform(post("/api/learning/round").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content("{\"bookId\":900,\"scope\":\"mistakes\",\"mode\":\"spelling\",\"limit\":1}"))
            .andExpect(status().isOk()).andExpect(jsonPath("$.length()").value(1));
        Map<String,Object> correct=Map.of("event_id",UUID.randomUUID(),"word","hello","kind","spelling","correct",true,"occurred_at_ms",now+100);
        Map<String,Object> stale=Map.of("event_id",UUID.randomUUID(),"word","hello","kind","spelling","correct",false,"occurred_at_ms",now-100);
        mvc.perform(post("/api/learning/practice-events").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content(mapper.writeValueAsString(List.of(correct,stale))))
            .andExpect(status().isOk());
        mvc.perform(get("/api/learning/difficulties").header("Authorization","Bearer "+token)).andExpect(status().isOk()).andExpect(jsonPath("$.length()").value(1)).andExpect(jsonPath("$[0].kind").value("meaning"));
        mvc.perform(post("/api/learning/round").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content("{\"bookId\":900,\"scope\":\"mistakes\",\"mode\":\"spelling\"}"))
            .andExpect(status().isOk()).andExpect(jsonPath("$.length()").value(0));
        mvc.perform(post("/api/learning/round").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content("{\"bookId\":900,\"scope\":\"mistakes\",\"mode\":\"choice\"}"))
            .andExpect(status().isOk()).andExpect(jsonPath("$.length()").value(1));
        assertThat(sync(token,List.of()).size()).isZero();
        mvc.perform(post("/api/learning/practice-events").contentType(MediaType.APPLICATION_JSON).content(body)).andExpect(status().isUnauthorized());
        mvc.perform(post("/api/learning/practice-events").header("Authorization","Bearer "+other).contentType(MediaType.APPLICATION_JSON).content(body)).andExpect(status().isNotFound());
        Map<String,Object> invalid=new HashMap<>(wrong);invalid.put("event_id",UUID.randomUUID());invalid.put("error_position",0);
        mvc.perform(post("/api/learning/practice-events").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content(mapper.writeValueAsString(List.of(invalid)))).andExpect(status().isBadRequest());
        mvc.perform(post("/api/learning/round").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content("{\"scope\":\"mistakes\"}")).andExpect(status().isBadRequest());
    }
    @Test void personalMeaningsNeverReplaceSharedMeaningsAndRepeatDoesNotIncrementVersion() throws Exception {
        seedBook(); String a=register(),b=register();long now=System.currentTimeMillis();
        sync(a,List.of(entry(now,2)));
        String version=db.queryForObject("SELECT version FROM fluxword_user_learning_progress ORDER BY created_at DESC LIMIT 1",String.class);
        sync(a,List.of(entry(now,2)));
        assertThat(db.queryForObject("SELECT version FROM fluxword_user_learning_progress ORDER BY created_at DESC LIMIT 1",String.class)).isEqualTo(version);
        assertThat(db.queryForObject("SELECT meaning_zh FROM fluxword_dictionary_words WHERE normalized_word='hello'",String.class)).isNotEqualTo("你好");
        assertThat(sync(b,List.of()).size()).isZero();
    }
    @Test void desktopOriginHasCorsAccessButOtherOriginsDoNot() throws Exception {
        mvc.perform(options("/api/learning/sync").header("Origin", "app://fluxword")
            .header("Access-Control-Request-Method", "POST").header("Access-Control-Request-Headers", "authorization,content-type"))
            .andExpect(status().isOk()).andExpect(header().string("Access-Control-Allow-Origin", "app://fluxword"));
        mvc.perform(options("/api/learning/sync").header("Origin", "https://invalid.example")
            .header("Access-Control-Request-Method", "POST")).andExpect(status().isForbidden());
    }

    @Test void roundsRespectLimitAndNeverMaterializeAnEntireBook() throws Exception {
        seedBook();
        db.update("INSERT INTO fluxword_vocabulary_books(id,code,title,source_id,version,status) VALUES (901,'round-book','分页词书',900,'1','published') ON CONFLICT DO NOTHING");
        db.update("INSERT INTO fluxword_vocabulary_book_words SELECT 901,id,1,'本书释义' FROM fluxword_dictionary_words WHERE normalized_word='hello' ON CONFLICT DO NOTHING");
        String token=register(),other=register();
        mvc.perform(post("/api/books/901/subscribe").header("Authorization","Bearer "+token)).andExpect(status().isOk());
        for (int i=0;i<40;i++) {
            db.update("INSERT INTO fluxword_dictionary_words(word,normalized_word,meaning_zh,source_id) VALUES (?,?,?,900) ON CONFLICT DO NOTHING","round"+i,"round"+i,"分页测试");
            db.update("INSERT INTO fluxword_vocabulary_book_words SELECT 901,id,?,'分页释义' FROM fluxword_dictionary_words WHERE normalized_word=? ON CONFLICT DO NOTHING",i+2,"round"+i);
        }
        String body="{\"bookId\":901,\"limit\":10,\"scope\":\"due\"}";
        JsonNode round=mapper.readTree(mvc.perform(post("/api/learning/round").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content(body))
            .andExpect(status().isOk()).andReturn().getResponse().getContentAsString(java.nio.charset.StandardCharsets.UTF_8));
        assertThat(round.size()).isEqualTo(10);assertThat(round.get(0).get("book_ids").get(0).asInt()).isEqualTo(901);
        assertThat(sync(token,List.of()).size()).isZero();
        mvc.perform(post("/api/learning/round").header("Authorization","Bearer "+other).contentType(MediaType.APPLICATION_JSON).content(body)).andExpect(status().isNotFound());
        mvc.perform(post("/api/learning/round").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content("{\"limit\":101}")).andExpect(status().isBadRequest());
        long now=System.currentTimeMillis();Map<String,Object> learned=new HashMap<>(entry(now,3));learned.put("next_review_time",now+86400000);
        sync(token,List.of(learned));
        JsonNode next=mapper.readTree(mvc.perform(post("/api/learning/round").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content(body))
            .andExpect(status().isOk()).andReturn().getResponse().getContentAsString(java.nio.charset.StandardCharsets.UTF_8));
        assertThat(next.toString()).doesNotContain("\"word\":\"hello\"");
        mvc.perform(get("/api/learning/words?pageSize=10").header("Authorization","Bearer "+token))
            .andExpect(status().isOk()).andExpect(jsonPath("$.total").value(41)).andExpect(jsonPath("$.items.length()").value(10));
        long day=now-now%86400000;
        mvc.perform(get("/api/learning/summary?dayStart="+day+"&tomorrow="+(day+86400000)+"&dayAfter="+(day+172800000)).header("Authorization","Bearer "+token))
            .andExpect(status().isOk()).andExpect(jsonPath("$.total").value(41)).andExpect(jsonPath("$.learned").value(1));
    }

    @Test void morphologyIsSourcedReadOnlyGoalSizedAndWithdrawable() throws Exception {
        seedBook();String token=register();
        db.update("INSERT INTO fluxword_morphemes(key,form,kind,meaning_zh,source_name,source_url,license) VALUES ('base:hello','hello','base','你好','fixture','https://susoul.lddcc.cn/flux-word/','CC BY-SA 3.0'),('suffix:test','-test','suffix','测试后缀','fixture','https://susoul.lddcc.cn/flux-word/','CC BY-SA 3.0') ON CONFLICT DO NOTHING");
        db.update("INSERT INTO fluxword_word_morphology(word_id,parts,steps,note_zh,analysis_type,source_name,source_url,license,source_version) SELECT id,'[{\"key\":\"base:hello\",\"surface\":\"hello\"},{\"key\":\"suffix:test\",\"surface\":\"test\"}]'::jsonb,'[]'::jsonb,'测试资料','derivation','fixture','https://susoul.lddcc.cn/flux-word/','CC BY-SA 3.0','1' FROM fluxword_dictionary_words WHERE normalized_word='hello' ON CONFLICT(word_id) DO UPDATE SET review_status='source_based'");
        try {
            mvc.perform(post("/api/books/900/subscribe").header("Authorization","Bearer "+token)).andExpect(status().isOk());
            mvc.perform(post("/api/learning/round").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content("{\"bookId\":900,\"limit\":1}"))
                .andExpect(status().isOk()).andExpect(jsonPath("$.length()").value(1)).andExpect(jsonPath("$[0].morphology.parts[1].meaning_zh").value("测试后缀"));
            assertThat(sync(token,List.of()).size()).isZero();
            Map<String,Object> forged=new HashMap<>(entry(System.currentTimeMillis(),1));
            forged.put("morphology",Map.of("note_zh","伪造公共资料"));
            JsonNode result=sync(token,List.of(forged)).get(0);
            assertThat(result.get("morphology").get("note_zh").asText()).isEqualTo("测试资料");
            db.update("UPDATE fluxword_morphemes SET review_status='hidden' WHERE key='suffix:test'");
            assertThat(sync(token,List.of()).get(0).get("morphology").isNull()).isTrue();
        } finally {
            db.update("DELETE FROM fluxword_word_morphology WHERE source_name='fixture'");
            db.update("DELETE FROM fluxword_morphemes WHERE key IN ('base:hello','suffix:test')");
        }
    }

    @Test void choiceRoundsUsePublicDistinctOptionsWithoutAddingLearningRecords() throws Exception {
        seedBook();String token=register(),other=register();
        try {
        for(int i=0;i<6;i++) {
            db.update("INSERT INTO fluxword_dictionary_words(word,normalized_word,meaning_zh,source_id) VALUES (?,?,?,900) ON CONFLICT DO NOTHING","choice-public-"+i,"choice-public-"+i,"n. 测试释义"+(char)('甲'+i));
            db.update("INSERT INTO fluxword_vocabulary_book_words SELECT 900,id,?,'测试' FROM fluxword_dictionary_words WHERE normalized_word=? ON CONFLICT DO NOTHING",i+50,"choice-public-"+i);
        }
        Map<String,Object> privateWord=new HashMap<>(entry(System.currentTimeMillis(),1));privateWord.put("word","private-other-account-choice");privateWord.put("meaning","绝不能泄露的私人释义");sync(other,List.of(privateWord));
        mvc.perform(post("/api/books/900/subscribe").header("Authorization","Bearer "+token)).andExpect(status().isOk());
        JsonNode round=mapper.readTree(mvc.perform(post("/api/learning/round").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON)
            .content("{\"bookId\":900,\"limit\":1,\"mode\":\"choice\"}")).andExpect(status().isOk()).andReturn().getResponse().getContentAsString(java.nio.charset.StandardCharsets.UTF_8));
        assertThat(round.size()).isEqualTo(1);JsonNode choices=round.get(0).get("choice_options");assertThat(choices.size()).isEqualTo(4);
        Set<String> labels=new HashSet<>();int correct=0;
        for(JsonNode choice:choices) { labels.add(choice.get("meaning").asText());if(choice.get("word").asText().equals(round.get(0).get("word").asText())) correct++; }
        assertThat(labels.size()).isEqualTo(4);assertThat(correct).isEqualTo(1);assertThat(round.toString()).doesNotContain("绝不能泄露").doesNotContain("private-other-account-choice");
        assertThat(sync(token,List.of()).size()).isZero();
        mvc.perform(post("/api/learning/round").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content("{\"bookId\":900,\"limit\":1,\"mode\":\"spelling\"}"))
            .andExpect(status().isOk()).andExpect(jsonPath("$[0].choice_options").doesNotExist());
        mvc.perform(post("/api/learning/round").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content("{\"mode\":\"bad\"}"))
            .andExpect(status().isBadRequest());
        mvc.perform(post("/api/learning/round").contentType(MediaType.APPLICATION_JSON).content("{\"mode\":\"choice\"}"))
            .andExpect(status().isUnauthorized());
        } finally {
            db.update("DELETE FROM fluxword_vocabulary_book_words WHERE word_id IN (SELECT id FROM fluxword_dictionary_words WHERE normalized_word LIKE 'choice-public-%')");
            db.update("DELETE FROM fluxword_dictionary_words WHERE normalized_word LIKE 'choice-public-%'");
        }
    }

    @Test void compactSyncReturnsOnlyAcknowledgedWordsAndTranslationsRemainPaired() throws Exception {
        String token=register();long now=System.currentTimeMillis();
        Map<String,Object> first=new HashMap<>(entry(now,2));first.put("word","private-pair");first.put("example","I have a private sentence.");first.put("example_translation","我有一个私人例句。");
        sync(token,List.of(first));sync(token,List.of(entry(now,1)));
        JsonNode compact=mapper.readTree(mvc.perform(post("/api/learning/sync?compact=true").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content(mapper.writeValueAsString(List.of(first))))
            .andExpect(status().isOk()).andReturn().getResponse().getContentAsString(java.nio.charset.StandardCharsets.UTF_8));
        assertThat(compact.size()).isEqualTo(1);assertThat(compact.get(0).get("example_translation").asText()).isEqualTo("我有一个私人例句。");
        mvc.perform(post("/api/learning/sync?compact=true").header("Authorization","Bearer "+token).contentType(MediaType.APPLICATION_JSON).content("[]"))
            .andExpect(status().isOk()).andExpect(content().json("[]"));
        first.remove("example_translation");first.put("updated_at_ms",now+1);first.put("example","I changed the English sentence.");
        JsonNode changed=sync(token,List.of(first));
        assertThat(changed.get(1).get("example_translation").isNull()).isTrue();
    }
}
