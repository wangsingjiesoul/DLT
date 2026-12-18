package com.fluxword.controller;

import com.fluxword.entity.User;
import com.fluxword.service.MorphologyService;
import com.fluxword.service.ChoiceService;
import com.fluxword.service.WordToolsService;
import com.fluxword.service.SkillProgressService;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;
import org.springframework.http.HttpStatus;
import java.sql.Timestamp;
import java.text.Normalizer;
import java.util.*;

@RestController @RequestMapping("/api/learning")
public class LearningReadController {
    private final JdbcTemplate db;
    private final MorphologyService morphology;
    private final ChoiceService choices;
    private final WordToolsService tools;
    private final SkillProgressService skills;
    public LearningReadController(JdbcTemplate db,MorphologyService morphology,ChoiceService choices,WordToolsService tools,SkillProgressService skills) { this.db=db;this.morphology=morphology;this.choices=choices;this.tools=tools;this.skills=skills; }
    // DISTINCT book membership prevents overlaps from multiplying rows. Read-only:
    // choosing a book or preparing a round never creates thousands of progress rows.
    static final String CATALOG="""
        WITH catalog AS (
          SELECT bw.word_id,min(bw.sort_order) AS sort_order,min(ub.user_id) AS user_id FROM fluxword_vocabulary_book_words bw
          JOIN fluxword_user_books ub ON ub.book_id=bw.book_id AND ub.user_id=? AND ub.active
          JOIN fluxword_vocabulary_books b ON b.id=bw.book_id AND b.status='published'
          WHERE (?::bigint IS NULL OR bw.book_id=?) AND NOT EXISTS (SELECT 1 FROM fluxword_user_word_notes n WHERE n.user_id=ub.user_id AND n.word_id=bw.word_id AND n.removed) GROUP BY bw.word_id
        ), candidates AS (
          SELECT word_id,sort_order,user_id FROM catalog UNION ALL
          SELECT p.word_id,2147483647,p.user_id FROM fluxword_user_learning_progress p
          WHERE p.user_id=? AND ?::bigint IS NULL AND NOT EXISTS (SELECT 1 FROM catalog c WHERE c.word_id=p.word_id)
            AND NOT EXISTS (SELECT 1 FROM fluxword_user_word_notes n WHERE n.user_id=p.user_id AND n.word_id=p.word_id AND n.removed)
        )
        """;
    private static final String DETAILS="""
        SELECT w.word,COALESCE(n.meaning,p.personal_meaning,w.meaning_zh) AS meaning,
          COALESCE(n.phonetic,NULLIF(w.phonetic,''),p.personal_phonetic) AS phonetic,
          COALESCE(n.example,NULLIF(w.example,''),p.personal_example) AS example,
          CASE WHEN n.example IS NULL AND NULLIF(w.example,'') IS NOT NULL THEN w.example_source END AS example_source,
          CASE WHEN n.phonetic IS NULL THEN w.phonetic_source END AS phonetic_source,
          CASE WHEN n.example IS NOT NULL THEN n.example_translation WHEN NULLIF(w.example,'') IS NOT NULL THEN w.example_translation ELSE p.personal_example_translation END AS example_translation,
          CASE WHEN n.example IS NULL AND NULLIF(w.example,'') IS NOT NULL THEN w.example_translation_source END AS example_translation_source,
          ARRAY(SELECT bw.book_id FROM fluxword_vocabulary_book_words bw JOIN fluxword_user_books ub
            ON ub.book_id=bw.book_id AND ub.user_id=? AND ub.active WHERE bw.word_id=w.id) AS book_ids,
          COALESCE(p.interval_days,1) AS interval,COALESCE(p.ease_factor,2.5) AS ease_factor,
          COALESCE(p.repetitions,0) AS repetitions,COALESCE((extract(epoch FROM p.next_review_at)*1000)::bigint,0) AS next_review_time,
          COALESCE(p.client_updated_at_ms,0) AS updated_at_ms
        FROM candidates c JOIN fluxword_dictionary_words w ON w.id=c.word_id
        LEFT JOIN fluxword_user_learning_progress p ON p.word_id=w.id AND p.user_id=?
        LEFT JOIN fluxword_user_word_notes n ON n.word_id=w.id AND n.user_id=c.user_id
        """;
    public record RoundRequest(Long bookId,Integer limit,String scope,List<String> exclude,String mode,String focusWord) { }
    @PostMapping("/round")
    public List<Map<String,Object>> round(@RequestAttribute("user") User user,@RequestBody RoundRequest request) {
        int limit=request.limit()==null?30:request.limit();
        String scope=request.scope()==null?"due":request.scope();
        List<String> exclude=request.exclude()==null?List.of():request.exclude();
        if (limit<1 || limit>100 || !List.of("due","all","mistakes").contains(scope) ||
            (scope.equals("mistakes") && !List.of("choice","spelling").contains(request.mode()==null?"":request.mode())) ||
            (request.mode()!=null && !List.of("choice","spelling").contains(request.mode())) || exclude.size()>1000 ||
            exclude.stream().anyMatch(w->w==null || w.length()>160) ||
            (request.focusWord()!=null && (request.focusWord().isBlank()||request.focusWord().length()>160))) throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        Long id=user.getId(),book=request.bookId();
        if (book!=null && db.queryForObject("""
            SELECT count(*) FROM fluxword_user_books ub JOIN fluxword_vocabulary_books b ON b.id=ub.book_id
            WHERE ub.user_id=? AND ub.book_id=? AND ub.active AND b.status='published'
            """,Long.class,id,book)!=1) throw new ResponseStatusException(HttpStatus.NOT_FOUND);
        List<Object> args=new ArrayList<>(Arrays.asList(id,book,book,id,book,id,id));
        String filter=" WHERE true";
        if (scope.equals("mistakes")) {
            filter+=" AND EXISTS (SELECT 1 FROM (SELECT DISTINCT ON (e.word_id) e.word_id,e.correct FROM fluxword_user_practice_events e WHERE e.user_id=? AND e.kind=? ORDER BY e.word_id,e.occurred_at_ms DESC,e.event_id DESC) errors WHERE errors.word_id=w.id AND NOT errors.correct)";
            args.add(id);args.add("spelling".equals(request.mode())?"spelling":"meaning");
        }
        String skill="spelling".equals(request.mode())?"spelling":"meaning";
        String due=request.mode()==null?"p.next_review_at":"(SELECT s.next_review_at FROM fluxword_user_skill_progress s WHERE s.user_id=c.user_id AND s.word_id=w.id AND s.kind='"+skill+"')";
        if (scope.equals("due")) { filter+=" AND ("+due+" IS NULL OR "+due+"<=?)";args.add(new Timestamp(System.currentTimeMillis())); }
        if (!exclude.isEmpty()) { filter+=" AND w.normalized_word NOT IN ("+String.join(",",Collections.nCopies(exclude.size(),"?"))+")";args.addAll(exclude); }
        String order=scope.equals("all")?"random()":"CASE WHEN "+due+">to_timestamp(0) THEN 0 ELSE 1 END,"+due+" NULLS LAST,c.sort_order,w.id";
        if(request.focusWord()!=null){
            String focus=Normalizer.normalize(request.focusWord().trim(),Normalizer.Form.NFKC).toLowerCase(Locale.ROOT).replaceAll("\\s+"," ");
            // First select only among the caller's currently eligible candidates, never another account's entry.
            List<Object> focusArgs=new ArrayList<>(args);focusArgs.add(focus);
            if(db.queryForObject(CATALOG+"SELECT count(*) FROM candidates c JOIN fluxword_dictionary_words w ON w.id=c.word_id LEFT JOIN fluxword_user_learning_progress p ON p.word_id=w.id AND p.user_id=c.user_id "+filter+" AND w.normalized_word=?",Long.class,dropDetailsArgs(focusArgs))==0)throw new ResponseStatusException(HttpStatus.NOT_FOUND,"该词已不在当前待练范围");
            order="CASE WHEN w.normalized_word=? THEN 0 ELSE 1 END,"+order;args.add(focus);
        }
        args.add(limit);
        List<Map<String,Object>> rows=db.queryForList(CATALOG+DETAILS+filter+" ORDER BY "+order+" LIMIT ?",args.toArray());
        for (Map<String,Object> row:rows) {
            try { row.put("book_ids",Arrays.asList((Long[])((java.sql.Array)row.get("book_ids")).getArray())); }
            catch (java.sql.SQLException error) { throw new IllegalStateException(error); }
        }
        if("choice".equals(request.mode())) choices.attach(rows,book);
        skills.attach(id,rows);
        return morphology.attach(rows);
    }
    private Object[] dropDetailsArgs(List<Object> args){List<Object> copy=new ArrayList<>(args);copy.remove(6);copy.remove(5);return copy.toArray();}
    @GetMapping("/words")
    public Map<String,Object> words(@RequestAttribute("user") User user,@RequestParam(defaultValue="1") int page,
        @RequestParam(defaultValue="50") int pageSize,@RequestParam(defaultValue="") String q) {
        if(page<1 || page>100000 || pageSize<1 || pageSize>100 || q.length()>160) throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        Long id=user.getId();String pattern="%"+q.toLowerCase(Locale.ROOT).replace("\\","\\\\").replace("%","\\%").replace("_","\\_")+"%";
        String from="""
            FROM candidates c JOIN fluxword_dictionary_words w ON w.id=c.word_id
            LEFT JOIN fluxword_user_learning_progress p ON p.word_id=w.id AND p.user_id=?
            LEFT JOIN fluxword_user_word_notes n ON n.word_id=w.id AND n.user_id=c.user_id
            WHERE lower(w.word) LIKE ? OR lower(COALESCE(n.meaning,p.personal_meaning,w.meaning_zh)) LIKE ?
            """;
        Object[] base={id,null,null,id,null,id,pattern,pattern};
        Long total=db.queryForObject(CATALOG+"SELECT count(*) "+from,Long.class,base);
        List<Object> args=new ArrayList<>(Arrays.asList(base));args.add(pageSize);args.add((page-1)*pageSize);
        return Map.of("total",total,"items",db.queryForList(CATALOG+"""
            SELECT w.word,COALESCE(n.meaning,p.personal_meaning,w.meaning_zh) AS meaning,COALESCE(n.favorite,false) AS favorite,
              (SELECT e.correct FROM fluxword_user_practice_events e WHERE e.user_id=c.user_id AND e.word_id=w.id AND e.kind='meaning' ORDER BY e.occurred_at_ms DESC,e.event_id DESC LIMIT 1) AS meaning_known,
              (SELECT e.correct FROM fluxword_user_practice_events e WHERE e.user_id=c.user_id AND e.word_id=w.id AND e.kind='spelling' ORDER BY e.occurred_at_ms DESC,e.event_id DESC LIMIT 1) AS spelling_known
            """+from+" ORDER BY w.normalized_word LIMIT ? OFFSET ?",args.toArray()));
    }
    @GetMapping("/word")
    public Map<String,Object> word(@RequestAttribute("user") User user,@RequestParam String word) {
        if(word.isBlank() || word.length()>160) throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        String key=Normalizer.normalize(word.trim(),Normalizer.Form.NFKC).toLowerCase(Locale.ROOT).replaceAll("\\s+"," ");
        Long id=user.getId();
        long wordId=tools.accessible(id,key);
        if(db.queryForObject("""
            SELECT count(*) FROM fluxword_dictionary_words w WHERE w.id=? AND (
              EXISTS(SELECT 1 FROM fluxword_user_learning_progress p WHERE p.word_id=w.id AND p.user_id=?) OR
              EXISTS(SELECT 1 FROM fluxword_user_word_notes n WHERE n.word_id=w.id AND n.user_id=?) OR
              EXISTS(SELECT 1 FROM fluxword_vocabulary_book_words bw JOIN fluxword_user_books ub ON ub.book_id=bw.book_id JOIN fluxword_vocabulary_books b ON b.id=bw.book_id WHERE bw.word_id=w.id AND ub.user_id=? AND ub.active AND b.status='published'))
            """,Long.class,wordId,id,id,id)==0)throw new ResponseStatusException(HttpStatus.NOT_FOUND);
        List<Map<String,Object>> rows=db.queryForList("WITH candidates AS (SELECT ?::bigint AS word_id,?::bigint AS user_id) "+DETAILS,wordId,id,id,id);
        if(rows.isEmpty()) throw new ResponseStatusException(HttpStatus.NOT_FOUND);
        // Personal notes are resolved only for the authenticated account, never via another user's id.
        Map<String,Object> detail=morphology.attach(rows).get(0);
        detail.remove("book_ids");
        return detail;
    }
    @GetMapping("/summary")
    public Map<String,Object> summary(@RequestAttribute("user") User user,@RequestParam long dayStart,@RequestParam long tomorrow,@RequestParam long dayAfter) {
        if(dayStart<0 || tomorrow<dayStart || dayAfter<tomorrow || dayAfter-dayStart>3*86400000L) throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        Long id=user.getId();
        return db.queryForMap(CATALOG+"""
            SELECT count(*) AS total,count(*) FILTER (WHERE p.repetitions>0) AS learned,
              count(*) FILTER (WHERE p.repetitions IS NULL OR p.repetitions=0) AS initial,
              count(*) FILTER (WHERE p.repetitions BETWEEN 1 AND 2) AS familiar,
              count(*) FILTER (WHERE p.repetitions>=3) AS consolidated,
              count(*) FILTER (WHERE p.next_review_at IS NULL OR p.next_review_at<=clock_timestamp()) AS due,
              count(*) FILTER (WHERE p.client_updated_at_ms>=? AND p.client_updated_at_ms<? AND p.next_review_at>to_timestamp(0)) AS today,
              count(*) FILTER (WHERE p.next_review_at>=? AND p.next_review_at<?) AS tomorrow,
              count(*) FILTER (WHERE NOT EXISTS(SELECT 1 FROM fluxword_user_skill_progress s WHERE s.user_id=c.user_id AND s.word_id=c.word_id AND s.kind='meaning' AND s.next_review_at>clock_timestamp())) AS meaning_due,
              count(*) FILTER (WHERE NOT EXISTS(SELECT 1 FROM fluxword_user_skill_progress s WHERE s.user_id=c.user_id AND s.word_id=c.word_id AND s.kind='spelling' AND s.next_review_at>clock_timestamp())) AS spelling_due
            FROM candidates c LEFT JOIN fluxword_user_learning_progress p ON p.word_id=c.word_id AND p.user_id=?
            """,id,null,null,id,null,dayStart,tomorrow,new Timestamp(tomorrow),new Timestamp(dayAfter),id);
    }
}
