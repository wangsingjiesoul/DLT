package com.fluxword.controller;

import com.fluxword.entity.User;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.*;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;
import java.time.*;
import java.util.*;

@RestController @RequestMapping("/api/learning")
public class PracticeStatisticsController {
    private final JdbcTemplate db;
    public PracticeStatisticsController(JdbcTemplate db){this.db=db;}
    @GetMapping("/statistics")
    public Map<String,Object> statistics(@RequestAttribute("user") User user,@RequestParam(defaultValue="14") int days,@RequestParam(defaultValue="Asia/Shanghai") String timezone){
        if(days<1 || days>90 || timezone.length()>80)throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        ZoneId zone;try{zone=ZoneId.of(timezone);}catch(DateTimeException e){throw new ResponseStatusException(HttpStatus.BAD_REQUEST,"时区无效");}
        LocalDate today=LocalDate.now(zone);long start=today.minusDays(days-1).atStartOfDay(zone).toInstant().toEpochMilli(),end=today.plusDays(1).atStartOfDay(zone).toInstant().toEpochMilli();
        List<Map<String,Object>> totals=db.queryForList("""
            SELECT kind,count(*) AS attempts,count(*) FILTER(WHERE correct) AS correct
            FROM fluxword_user_practice_events WHERE user_id=? AND occurred_at_ms>=? AND occurred_at_ms<? GROUP BY kind ORDER BY kind
            """,user.getId(),start,end);
        List<Map<String,Object>> timeline=db.queryForList("""
            SELECT (to_timestamp(occurred_at_ms/1000.0) AT TIME ZONE ?)::date::text AS day,kind,count(*) AS attempts,count(*) FILTER(WHERE correct) AS correct
            FROM fluxword_user_practice_events WHERE user_id=? AND occurred_at_ms>=? AND occurred_at_ms<? GROUP BY day,kind ORDER BY day,kind
            """,zone.getId(),user.getId(),start,end);
        List<Map<String,Object>> weaknesses=db.queryForList("""
            WITH latest AS (SELECT DISTINCT ON(word_id,kind) word_id,kind,correct,occurred_at_ms FROM fluxword_user_practice_events WHERE user_id=? ORDER BY word_id,kind,occurred_at_ms DESC,event_id DESC),
            failures AS (SELECT word_id,kind,count(*) AS errors FROM fluxword_user_practice_events WHERE user_id=? AND occurred_at_ms>=? AND occurred_at_ms<? AND NOT correct GROUP BY word_id,kind)
            SELECT w.word,COALESCE(n.meaning,p.personal_meaning,w.meaning_zh) AS meaning,l.kind,f.errors FROM latest l
            JOIN failures f ON f.word_id=l.word_id AND f.kind=l.kind JOIN fluxword_dictionary_words w ON w.id=l.word_id
            LEFT JOIN fluxword_user_word_notes n ON n.word_id=w.id AND n.user_id=?
            LEFT JOIN fluxword_user_learning_progress p ON p.word_id=w.id AND p.user_id=?
            WHERE NOT l.correct AND NOT COALESCE(n.removed,false) ORDER BY f.errors DESC,l.occurred_at_ms DESC,w.id LIMIT 10
            """,user.getId(),user.getId(),start,end,user.getId(),user.getId());
        return Map.of("days",days,"timezone",zone.getId(),"start",today.minusDays(days-1).toString(),"totals",totals,"timeline",timeline,"weaknesses",weaknesses);
    }
}
