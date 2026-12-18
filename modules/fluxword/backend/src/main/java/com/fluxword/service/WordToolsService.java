package com.fluxword.service;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;
import org.springframework.http.HttpStatus;
import java.text.Normalizer;
import java.util.*;

@Service
public class WordToolsService {
    private final JdbcTemplate db;
    public WordToolsService(JdbcTemplate db) {this.db=db;}
    public static String key(String word) {
        if(word==null || word.isBlank() || word.length()>160) throw new ResponseStatusException(HttpStatus.BAD_REQUEST,"单词无效");
        return Normalizer.normalize(word.trim(),Normalizer.Form.NFKC).toLowerCase(Locale.ROOT).replaceAll("\\s+"," ");
    }
    public long accessible(Long user,String word) {
        List<Long> ids=db.queryForList("""
            SELECT w.id FROM fluxword_dictionary_words w WHERE w.normalized_word=? AND (
              EXISTS (SELECT 1 FROM fluxword_user_learning_progress p WHERE p.user_id=? AND p.word_id=w.id) OR
              EXISTS (SELECT 1 FROM fluxword_user_word_notes n WHERE n.user_id=? AND n.word_id=w.id) OR
              EXISTS (SELECT 1 FROM fluxword_vocabulary_book_words bw JOIN fluxword_vocabulary_books b ON b.id=bw.book_id
                WHERE bw.word_id=w.id AND b.status='published'))
            """,Long.class,key(word),user,user);
        if(ids.isEmpty())throw new ResponseStatusException(HttpStatus.NOT_FOUND,"单词不存在或不可访问");
        return ids.get(0);
    }
    public Map<String,Object> notes(Long user,long word) {
        List<Map<String,Object>> rows=db.queryForList("SELECT meaning,phonetic,example,example_translation,favorite,removed,version FROM fluxword_user_word_notes WHERE user_id=? AND word_id=?",user,word);
        if(!rows.isEmpty())return rows.get(0);
        Map<String,Object> empty=new LinkedHashMap<>();for(String field:List.of("meaning","phonetic","example","example_translation"))empty.put(field,null);
        empty.put("favorite",false);empty.put("removed",false);empty.put("version",0);return empty;
    }
}
