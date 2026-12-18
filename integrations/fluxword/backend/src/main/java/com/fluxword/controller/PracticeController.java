package com.fluxword.controller;

import com.fluxword.entity.User;
import com.fluxword.repository.UserRepository;
import com.fluxword.service.SkillProgressService;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;
import java.text.Normalizer;
import java.util.*;

@RestController @RequestMapping("/api/learning")
public class PracticeController {
    private final JdbcTemplate db;
    private final UserRepository users;
    private final SkillProgressService skills;
    public PracticeController(JdbcTemplate db,UserRepository users,SkillProgressService skills) { this.db=db;this.users=users;this.skills=skills; }
    public record Event(UUID event_id,String word,String kind,Boolean correct,String answer,Integer error_position,Long occurred_at_ms) { }
    @PostMapping("/practice-events") @Transactional
    public Map<String,Object> save(@RequestAttribute("user") User user,@RequestBody List<Event> events) {
        if(events==null || events.size()>1000) bad();
        users.lockForSync(user.getId()).orElseThrow();
        List<UUID> acknowledged=new ArrayList<>();
        Map<UUID,Event> normalized=new LinkedHashMap<>();
        for(Event event:events) {
            if(event==null || event.event_id()==null || event.word()==null || event.word().isBlank() || event.word().length()>160 ||
                !List.of("meaning","spelling").contains(event.kind()==null?"":event.kind()) || event.correct()==null ||
                event.occurred_at_ms()==null || event.occurred_at_ms()<0 || event.occurred_at_ms()>System.currentTimeMillis()+300000 ||
                (event.answer()!=null && event.answer().length()>200) ||
                (event.error_position()!=null && (event.error_position()<1 || event.error_position()>201 || !event.kind().equals("spelling")))) bad();
            String key=Normalizer.normalize(event.word().trim(),Normalizer.Form.NFKC).toLowerCase(Locale.ROOT).replaceAll("\\s+"," ");
            if(key.isBlank() || key.length()>160)bad();
            Event canonical=new Event(event.event_id(),key,event.kind(),event.correct(),event.answer(),event.error_position(),event.occurred_at_ms());
            Event previous=normalized.putIfAbsent(event.event_id(),canonical);
            if(previous!=null && !previous.equals(canonical))conflict();
            acknowledged.add(event.event_id());
        }
        if(normalized.isEmpty()) return Map.of("acknowledged",acknowledged);
        List<String> keys=normalized.values().stream().map(Event::word).distinct().toList();
        List<Object> args=new ArrayList<>(keys);args.add(user.getId());args.add(user.getId());
        Map<String,Long> ids=new HashMap<>();
        db.query("SELECT w.id,w.normalized_word FROM fluxword_dictionary_words w WHERE w.normalized_word IN ("+
            String.join(",",Collections.nCopies(keys.size(),"?"))+") AND ("+"""
                  EXISTS (SELECT 1 FROM fluxword_user_learning_progress p WHERE p.user_id=? AND p.word_id=w.id) OR
                  EXISTS (SELECT 1 FROM fluxword_vocabulary_book_words bw JOIN fluxword_user_books ub ON ub.book_id=bw.book_id
                    JOIN fluxword_vocabulary_books b ON b.id=bw.book_id WHERE bw.word_id=w.id AND ub.user_id=? AND ub.active AND b.status='published'))
                """,r->{ids.put(r.getString("normalized_word"),r.getLong("id"));},args.toArray());
        if(ids.size()!=keys.size()) throw new ResponseStatusException(HttpStatus.NOT_FOUND);
        // The account lock serializes event writers. A retry must match the immutable payload.
        List<Object> eventArgs=new ArrayList<>();eventArgs.add(user.getId());eventArgs.addAll(normalized.keySet());
        Map<UUID,Event> existing=new HashMap<>();
        db.query("""
            SELECT e.event_id,w.normalized_word,e.kind,e.correct,e.answer,e.error_position,e.occurred_at_ms
            FROM fluxword_user_practice_events e JOIN fluxword_dictionary_words w ON w.id=e.word_id
            WHERE e.user_id=? AND e.event_id IN (
            """+String.join(",",Collections.nCopies(normalized.size(),"?"))+")",r->{
                UUID id=r.getObject("event_id",UUID.class);
                existing.put(id,new Event(id,r.getString("normalized_word"),r.getString("kind"),r.getBoolean("correct"),r.getString("answer"),r.getObject("error_position",Integer.class),r.getLong("occurred_at_ms")));
            },eventArgs.toArray());
        List<Object[]> inserts=new ArrayList<>();
        Set<Long> changedWords=new HashSet<>();
        for(Event event:normalized.values()) {
            Event previous=existing.get(event.event_id());
            if(previous!=null){if(!previous.equals(event))conflict();continue;}
            Long wordId=ids.get(event.word());changedWords.add(wordId);
            inserts.add(new Object[]{user.getId(),event.event_id(),wordId,event.kind(),event.correct(),event.answer(),event.error_position(),event.occurred_at_ms()});
        }
        if(!inserts.isEmpty())db.batchUpdate("""
                INSERT INTO fluxword_user_practice_events(user_id,event_id,word_id,kind,correct,answer,error_position,occurred_at_ms)
                VALUES (?,?,?,?,?,?,?,?)
                """,inserts);
        if(!changedWords.isEmpty())skills.rebuild(user.getId(),changedWords);
        return Map.of("acknowledged",acknowledged,"skills",skills.read(user.getId(),keys));
    }
    public record SkillRequest(List<String> words){}
    @PostMapping("/skill-progress")
    public List<Map<String,Object>> skills(@RequestAttribute("user") User user,@RequestBody SkillRequest request){
        if(request==null || request.words()==null || request.words().size()>1000 || request.words().stream().anyMatch(w->w==null||w.isBlank()||w.length()>160))bad();
        return skills.read(user.getId(),request.words().stream().map(w->Normalizer.normalize(w.trim(),Normalizer.Form.NFKC).toLowerCase(Locale.ROOT).replaceAll("\\s+"," ")).distinct().toList());
    }
    @GetMapping("/difficulties")
    public List<Map<String,Object>> difficulties(@RequestAttribute("user") User user) {
        List<Map<String,Object>> rows=db.queryForList("""
            SELECT w.word,e.kind,e.error_position,e.occurred_at_ms,
              ARRAY(SELECT bw.book_id FROM fluxword_vocabulary_book_words bw JOIN fluxword_vocabulary_books b ON b.id=bw.book_id WHERE bw.word_id=w.id AND b.status='published') AS book_ids FROM (
              SELECT DISTINCT ON (word_id,kind) word_id,kind,correct,error_position,occurred_at_ms FROM fluxword_user_practice_events
              WHERE user_id=? ORDER BY word_id,kind,occurred_at_ms DESC,event_id DESC
            ) e JOIN fluxword_dictionary_words w ON w.id=e.word_id WHERE NOT e.correct
              AND NOT EXISTS(SELECT 1 FROM fluxword_user_word_notes n WHERE n.word_id=e.word_id AND n.user_id=? AND n.removed)
              ORDER BY e.occurred_at_ms DESC LIMIT 50000
            """,user.getId(),user.getId());
        for(Map<String,Object> row:rows) {
            try { row.put("book_ids",Arrays.asList((Long[])((java.sql.Array)row.get("book_ids")).getArray())); }
            catch(java.sql.SQLException error) { throw new IllegalStateException(error); }
        }
        return rows;
    }
    private static void bad() { throw new ResponseStatusException(HttpStatus.BAD_REQUEST,"作答记录无效"); }
    private static void conflict() { throw new ResponseStatusException(HttpStatus.CONFLICT,"同一作答标识的内容不一致，请保留本机记录后重试或联系管理员"); }
}
