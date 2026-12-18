package com.fluxword.service;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import java.sql.Timestamp;
import java.util.*;

@Service
public class SkillProgressService {
    private final JdbcTemplate db;
    public SkillProgressService(JdbcTemplate db){this.db=db;}
    private static final long MAX_TIME=4102444800000L;
    private static class Schedule {int interval=1,repetitions=0;long at,due;}

    // Caller holds the per-user sync lock. Rebuilding from immutable events makes
    // duplicate delivery and late offline events deterministic across devices.
    public void rebuild(Long user,Collection<Long> wordIds){
        if(wordIds.isEmpty())return;
        String placeholders=String.join(",",Collections.nCopies(wordIds.size(),"?"));
        List<Object> args=new ArrayList<>();args.add(user);args.addAll(wordIds);
        Map<String,Schedule> schedules=new LinkedHashMap<>();
        Map<String,Long> words=new HashMap<>();Map<String,String> kinds=new HashMap<>();
        db.query("SELECT word_id,kind,correct,occurred_at_ms FROM fluxword_user_practice_events WHERE user_id=? AND word_id IN ("+placeholders+") ORDER BY word_id,kind,occurred_at_ms,event_id",r->{
            long word=r.getLong("word_id");String kind=r.getString("kind"),key=word+":"+kind;
            Schedule s=schedules.computeIfAbsent(key,k->new Schedule());
            if(r.getBoolean("correct")){s.interval=s.repetitions==0?1:s.repetitions==1?6:Math.min(36500,(int)Math.round(s.interval*2.5));s.repetitions=Math.min(100000,s.repetitions+1);}
            else{s.interval=1;s.repetitions=0;}
            s.at=r.getLong("occurred_at_ms");s.due=Math.min(MAX_TIME,s.at+(r.getBoolean("correct")?s.interval*86400000L:600000L));words.put(key,word);kinds.put(key,kind);
        },args.toArray());
        List<Object[]> updates=new ArrayList<>();
        schedules.forEach((key,s)->updates.add(new Object[]{user,words.get(key),kinds.get(key),s.interval,s.repetitions,new Timestamp(s.due),s.at}));
        db.batchUpdate("""
            INSERT INTO fluxword_user_skill_progress(user_id,word_id,kind,interval_days,repetitions,next_review_at,last_event_at_ms)
            VALUES (?,?,?,?,?,?,?) ON CONFLICT(user_id,word_id,kind) DO UPDATE SET interval_days=excluded.interval_days,
              repetitions=excluded.repetitions,next_review_at=excluded.next_review_at,last_event_at_ms=excluded.last_event_at_ms
            """,updates);
    }
    public List<Map<String,Object>> read(Long user,List<String> keys){
        if(keys.isEmpty())return List.of();
        List<Object> args=new ArrayList<>();args.add(user);args.addAll(keys);
        return db.queryForList("""
            SELECT w.normalized_word AS word,s.kind,s.interval_days AS interval,s.repetitions,
              (extract(epoch FROM s.next_review_at)*1000)::bigint AS next_review_time,s.last_event_at_ms AS updated_at_ms
            FROM fluxword_user_skill_progress s JOIN fluxword_dictionary_words w ON w.id=s.word_id
            WHERE s.user_id=? AND w.normalized_word IN (
            """+String.join(",",Collections.nCopies(keys.size(),"?"))+") ORDER BY w.normalized_word,s.kind",args.toArray());
    }
    public void attach(Long user,List<Map<String,Object>> rows){
        Map<String,List<Map<String,Object>>> byWord=new HashMap<>();
        for(Map<String,Object> s:read(user,rows.stream().map(r->r.get("word").toString()).toList()))byWord.computeIfAbsent(s.get("word").toString(),k->new ArrayList<>()).add(s);
        for(Map<String,Object> row:rows)row.put("skills",byWord.getOrDefault(row.get("word").toString(),List.of()));
    }
}
