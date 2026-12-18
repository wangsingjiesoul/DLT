package com.fluxword.controller;

import com.fluxword.entity.User;
import com.fluxword.repository.UserRepository;
import com.fluxword.service.MorphologyService;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.*;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;
import org.springframework.http.HttpStatus;
import java.util.*;

@RestController @RequestMapping("/api/books")
public class BookController {
    private final JdbcTemplate db;
    private final UserRepository users;
    private final MorphologyService morphology;
    public BookController(JdbcTemplate db, UserRepository users, MorphologyService morphology) {
        this.db=db; this.users=users; this.morphology=morphology;
    }

    @GetMapping
    public List<Map<String,Object>> list(@RequestAttribute("user") User user) {
        return db.queryForList("""
            SELECT b.id,b.code,b.title,b.level,b.description,b.version,
              (SELECT count(*) FROM fluxword_vocabulary_book_words w WHERE w.book_id=b.id) AS word_count,
              COALESCE(u.active,false) AS subscribed,
              (SELECT count(*) FROM fluxword_vocabulary_book_words bw JOIN fluxword_user_learning_progress p
                ON p.word_id=bw.word_id AND p.user_id=? WHERE bw.book_id=b.id AND p.repetitions>0) AS learned_count,
              (SELECT count(*) FROM fluxword_vocabulary_book_words bw LEFT JOIN fluxword_user_learning_progress p
                ON p.word_id=bw.word_id AND p.user_id=? WHERE bw.book_id=b.id AND (p.next_review_at IS NULL OR p.next_review_at<=clock_timestamp())
                AND NOT EXISTS(SELECT 1 FROM fluxword_user_word_notes n WHERE n.word_id=bw.word_id AND n.user_id=? AND n.removed)) AS due_count,
              (SELECT count(*) FROM fluxword_vocabulary_book_words bw WHERE bw.book_id=b.id
                AND NOT EXISTS(SELECT 1 FROM fluxword_user_word_notes n WHERE n.word_id=bw.word_id AND n.user_id=u.user_id AND n.removed)
                AND NOT EXISTS(SELECT 1 FROM fluxword_user_skill_progress s WHERE s.word_id=bw.word_id AND s.user_id=u.user_id AND s.kind='meaning' AND s.next_review_at>clock_timestamp())) AS meaning_due_count,
              (SELECT count(*) FROM fluxword_vocabulary_book_words bw WHERE bw.book_id=b.id
                AND NOT EXISTS(SELECT 1 FROM fluxword_user_word_notes n WHERE n.word_id=bw.word_id AND n.user_id=u.user_id AND n.removed)
                AND NOT EXISTS(SELECT 1 FROM fluxword_user_skill_progress s WHERE s.word_id=bw.word_id AND s.user_id=u.user_id AND s.kind='spelling' AND s.next_review_at>clock_timestamp())) AS spelling_due_count
            FROM fluxword_vocabulary_books b LEFT JOIN fluxword_user_books u ON u.book_id=b.id AND u.user_id=?
            WHERE b.status='published' ORDER BY b.id
            """,user.getId(),user.getId(),user.getId(),user.getId());
    }

    private void published(Long id) {
        if (db.queryForObject("SELECT count(*) FROM fluxword_vocabulary_books WHERE id=? AND status='published'",Long.class,id)!=1)
            throw new ResponseStatusException(HttpStatus.NOT_FOUND,"词书不存在或已下架");
    }

    @GetMapping("/{id}/words")
    public Map<String,Object> words(@PathVariable Long id,@RequestParam(defaultValue="1") int page,
        @RequestParam(defaultValue="100") int pageSize) {
        if (page<1 || page>100000 || pageSize<1 || pageSize>200) throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        published(id);
        return Map.of("page",page,"page_size",pageSize,
            "total",db.queryForObject("SELECT count(*) FROM fluxword_vocabulary_book_words WHERE book_id=?",Long.class,id),
            "items",db.queryForList("""
                SELECT w.id,w.word,COALESCE(b.book_meaning,w.meaning_zh) AS meaning,w.phonetic,w.example,w.example_source,w.phonetic_source,w.example_translation,w.example_translation_source,b.sort_order
                FROM fluxword_vocabulary_book_words b JOIN fluxword_dictionary_words w ON w.id=b.word_id
                WHERE b.book_id=? ORDER BY b.sort_order,w.id LIMIT ? OFFSET ?
                """,id,pageSize,(page-1)*pageSize));
    }

    @GetMapping("/{id}/words/{wordId}")
    public Map<String,Object> word(@PathVariable Long id,@PathVariable Long wordId) {
        published(id);
        // Only shared data belonging to this book is readable; preview never creates personal progress.
        List<Map<String,Object>> rows=db.queryForList("""
            SELECT w.id,w.word,COALESCE(b.book_meaning,w.meaning_zh) AS meaning,
                w.phonetic,w.phonetic_source,w.example,w.example_source,
                w.example_translation,w.example_translation_source,b.sort_order
            FROM fluxword_vocabulary_book_words b JOIN fluxword_dictionary_words w ON w.id=b.word_id
            WHERE b.book_id=? AND w.id=?
            """,id,wordId);
        if(rows.isEmpty()) throw new ResponseStatusException(HttpStatus.NOT_FOUND,"这本词书中没有该单词");
        Map<String,Object> detail=morphology.attach(rows).get(0);
        int order=((Number)detail.get("sort_order")).intValue();
        for(boolean previous:List.of(true,false)) {
            String comparison=previous?"<":">",direction=previous?"DESC":"ASC";
            List<Map<String,Object>> adjacent=db.queryForList("""
                SELECT w.id,w.word,COALESCE(b.book_meaning,w.meaning_zh) AS meaning
                FROM fluxword_vocabulary_book_words b JOIN fluxword_dictionary_words w ON w.id=b.word_id
                WHERE b.book_id=? AND (b.sort_order,b.word_id) """+comparison+" (?,?) ORDER BY b.sort_order "+direction+",b.word_id "+direction+" LIMIT 1",id,order,wordId);
            detail.put(previous?"previous_word":"next_word",adjacent.isEmpty()?null:adjacent.get(0));
        }
        return detail;
    }

    @PostMapping("/{id}/subscribe") @Transactional
    public Map<String,Object> subscribe(@RequestAttribute("user") User user,@PathVariable Long id,
        @RequestParam(defaultValue="true") boolean active) {
        published(id); users.lockForSync(user.getId()).orElseThrow();
        db.update("""
            INSERT INTO fluxword_user_books(user_id,book_id,active) VALUES (?,?,?)
            ON CONFLICT(user_id,book_id) DO UPDATE SET active=excluded.active
            """,user.getId(),id,active);
        // Subscription is metadata; personal progress is created only after the user learns/imports a word.
        return Map.of("book_id",id,"active",active);
    }
}
