package com.fluxword.service;

import org.springframework.jdbc.core.JdbcTemplate;
import java.sql.Timestamp;
import java.text.Normalizer;

import com.fluxword.repository.UserRepository;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;
import org.springframework.http.HttpStatus;
import java.util.*;

@Service
public class LearningSyncService {
    public record Entry(String word, String meaning, int interval, double ease_factor,
        int repetitions, long next_review_time, long updated_at_ms, String phonetic, String example, String example_source, String phonetic_source, List<Long> book_ids,
        String example_translation, String example_translation_source, Boolean removed) { }
    private final UserRepository users;
    private final JdbcTemplate db;
    public LearningSyncService(UserRepository users, JdbcTemplate db) {
        this.users = users; this.db = db;
        db.queryForList("SELECT personal_word,personal_meaning,client_updated_at_ms,personal_phonetic,personal_example,personal_example_translation FROM fluxword_user_learning_progress LIMIT 0");
    }

    @Transactional
    public List<Entry> sync(Long userId, List<Entry> incoming) {
        return sync(userId,incoming,false);
    }

    @Transactional
    public List<Entry> sync(Long userId, List<Entry> incoming, boolean compact) {
        if (incoming == null || incoming.size() > 10000) badRequest();
        // 只锁定当前账号，避免两个客户端同时首次写入产生重复词条。
        users.lockForSync(userId).orElseThrow();
        Map<String,Entry> normalized=new LinkedHashMap<>();
        for (Entry input : incoming) {
            if (input == null || input.word() == null || input.word().isBlank() || input.word().length() > 160 ||
                input.meaning() == null || input.meaning().isBlank() || input.meaning().length() > 4000 ||
                (input.phonetic()!=null && input.phonetic().length()>255) || (input.example()!=null && input.example().length()>4000) ||
                (input.example_translation()!=null && input.example_translation().length()>4000) ||
                input.interval() < 1 || input.interval() > 36500 || !Double.isFinite(input.ease_factor()) ||
                input.ease_factor() < 1.3 || input.ease_factor() > 100 || input.repetitions() < 0 ||
                input.repetitions() > 100000 || input.next_review_time() < 0 || input.next_review_time() > 4102444800000L ||
                input.updated_at_ms() < 0 || input.updated_at_ms() > System.currentTimeMillis() + 300000) badRequest();
            String word = Normalizer.normalize(input.word().trim(), Normalizer.Form.NFKC).toLowerCase(Locale.ROOT).replaceAll("\\s+", " ");
            if (word.isBlank() || word.length()>160) badRequest();
            Entry previous=normalized.get(word);
            if (previous==null || previous.updated_at_ms()<input.updated_at_ms()) normalized.put(word,input);
        }
        if (!normalized.isEmpty()) {
            String placeholders=String.join(",",Collections.nCopies(normalized.size(),"?"));
            Map<String,Long> ids=new HashMap<>();
            db.query("SELECT id,normalized_word FROM fluxword_dictionary_words WHERE normalized_word IN ("+placeholders+")",
                r->{ids.put(r.getString("normalized_word"),r.getLong("id"));},normalized.keySet().toArray());
            List<Object[]> unknown=new ArrayList<>();
            if (ids.size()<normalized.size()) {
                Long source=db.queryForObject("""
                    INSERT INTO fluxword_dictionary_sources(repository,version,license,file_name,file_sha256)
                    VALUES ('user-entry','1','private user content','not-a-source-file',repeat('0',64))
                    ON CONFLICT(repository,version,file_sha256) DO UPDATE SET repository=excluded.repository RETURNING id
                    """,Long.class);
                for (String word:normalized.keySet()) if (!ids.containsKey(word)) unknown.add(new Object[]{word,word,source});
                db.batchUpdate("""
                    INSERT INTO fluxword_dictionary_words(word,normalized_word,meaning_zh,source_id)
                    VALUES (?,?,'个人词条',?) ON CONFLICT(normalized_word) DO NOTHING
                    """,unknown);
                db.query("SELECT id,normalized_word FROM fluxword_dictionary_words WHERE normalized_word IN ("+placeholders+")",
                    r->{ids.put(r.getString("normalized_word"),r.getLong("id"));},normalized.keySet().toArray());
            }
            List<Object[]> updates=new ArrayList<>();
            // Notes are a display overlay. Never copy an overlay back into its fallback fields,
            // otherwise clearing a note would no longer restore the original personal/public data.
            Map<Long,Map<String,Object>> overlays=new HashMap<>();
            for(Map<String,Object> row:db.queryForList("""
                SELECT n.word_id,n.meaning,n.phonetic,n.example,n.example_translation,
                  COALESCE(p.personal_meaning,w.meaning_zh) AS baseline_meaning,p.personal_phonetic AS baseline_phonetic,
                  p.personal_example AS baseline_example,p.personal_example_translation AS baseline_translation
                FROM fluxword_user_word_notes n JOIN fluxword_dictionary_words w ON w.id=n.word_id
                LEFT JOIN fluxword_user_learning_progress p ON p.word_id=n.word_id AND p.user_id=n.user_id WHERE n.user_id=?
                """,userId))overlays.put(((Number)row.get("word_id")).longValue(),row);
            for (Map.Entry<String,Entry> item:normalized.entrySet()) {
                Entry input=item.getValue(); String word=item.getKey();
                Map<String,Object> note=overlays.getOrDefault(ids.get(word),Map.of());
                updates.add(new Object[]{userId,ids.get(word),word,note.get("meaning")!=null?note.get("baseline_meaning"):input.meaning(),input.interval(),input.ease_factor(),input.repetitions(),
                    new Timestamp(input.next_review_time()),input.updated_at_ms(),note.get("phonetic")!=null?note.get("baseline_phonetic"):input.phonetic(),note.get("example")!=null?note.get("baseline_example"):input.example(),note.get("example")!=null?note.get("baseline_translation"):input.example_translation()});
            }
            // Batch round trips rather than 2-3 network queries per word in a 5,000-word book.
            db.batchUpdate("""
                INSERT INTO fluxword_user_learning_progress(user_id,word_id,personal_word,personal_meaning,
                    interval_days,ease_factor,repetitions,next_review_at,client_updated_at_ms,personal_phonetic,personal_example,personal_example_translation)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(user_id,word_id) DO UPDATE SET
                    personal_word=excluded.personal_word,personal_meaning=excluded.personal_meaning,
                    personal_phonetic=COALESCE(excluded.personal_phonetic,fluxword_user_learning_progress.personal_phonetic),
                    personal_example=COALESCE(excluded.personal_example,fluxword_user_learning_progress.personal_example),
                    personal_example_translation=CASE WHEN excluded.personal_example IS NOT NULL AND excluded.personal_example IS DISTINCT FROM fluxword_user_learning_progress.personal_example
                      THEN excluded.personal_example_translation ELSE COALESCE(excluded.personal_example_translation,fluxword_user_learning_progress.personal_example_translation) END,
                    interval_days=excluded.interval_days,ease_factor=excluded.ease_factor,repetitions=excluded.repetitions,
                    next_review_at=excluded.next_review_at,client_updated_at_ms=excluded.client_updated_at_ms,
                    version=fluxword_user_learning_progress.version+1
                WHERE fluxword_user_learning_progress.client_updated_at_ms < excluded.client_updated_at_ms
                """,updates);
        }
        if (db.queryForObject("SELECT count(*) FROM fluxword_user_learning_progress WHERE user_id=?",Long.class,userId)>50000) badRequest();
        if (compact && normalized.isEmpty()) return List.of();
        List<Object> parameters=new ArrayList<>();parameters.add(userId);
        String filter="";
        if (compact) { filter=" AND w.normalized_word IN ("+String.join(",",Collections.nCopies(normalized.size(),"?"))+")"; parameters.addAll(normalized.keySet()); }
        return db.query("""
            SELECT COALESCE(p.personal_word,w.word) AS word,COALESCE(n.meaning,p.personal_meaning,w.meaning_zh) AS meaning,
              COALESCE(n.phonetic,NULLIF(w.phonetic,''),p.personal_phonetic) AS phonetic,
              COALESCE(n.example,NULLIF(w.example,''),p.personal_example) AS example,
              CASE WHEN n.example IS NULL AND NULLIF(w.example,'') IS NOT NULL THEN w.example_source END AS example_source,
              CASE WHEN n.phonetic IS NULL THEN w.phonetic_source END AS phonetic_source,
              CASE WHEN n.example IS NOT NULL THEN n.example_translation WHEN NULLIF(w.example,'') IS NOT NULL THEN w.example_translation ELSE p.personal_example_translation END AS example_translation,
              CASE WHEN n.example IS NULL AND NULLIF(w.example,'') IS NOT NULL THEN w.example_translation_source END AS example_translation_source,
              COALESCE(n.removed,false) AS removed,
              ARRAY(SELECT bw.book_id FROM fluxword_vocabulary_book_words bw JOIN fluxword_user_books ub
                ON ub.book_id=bw.book_id AND ub.user_id=p.user_id AND ub.active WHERE bw.word_id=w.id) AS book_ids,p.*
            FROM fluxword_user_learning_progress p JOIN fluxword_dictionary_words w ON w.id=p.word_id
            LEFT JOIN fluxword_user_word_notes n ON n.user_id=p.user_id AND n.word_id=p.word_id
            WHERE p.user_id=?
            """+filter+" ORDER BY w.normalized_word",(r,n)->new Entry(r.getString("word"),r.getString("meaning"),r.getInt("interval_days"),
                r.getDouble("ease_factor"),r.getInt("repetitions"),r.getTimestamp("next_review_at").getTime(),
                r.getLong("client_updated_at_ms"),r.getString("phonetic"),r.getString("example"),
                r.getString("example_source"),r.getString("phonetic_source"),Arrays.asList((Long[])r.getArray("book_ids").getArray()),
                r.getString("example_translation"),r.getString("example_translation_source"),r.getBoolean("removed")),parameters.toArray());
    }

    private static void badRequest() { throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "词条或进度数据无效"); }
}
