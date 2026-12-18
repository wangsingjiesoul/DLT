package com.fluxword.service;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import java.util.*;

/** 只读取公开词典的少量释义；干扰项不会成为用户学习记录。 */
@Service
public class ChoiceService {
    private final JdbcTemplate db;
    public ChoiceService(JdbcTemplate db) { this.db=db; }
    public static String label(String meaning) {
        for(String part:meaning.split("[；;\\n]")) {
            String clean=part.trim();
            if(!withoutPartOfSpeech(clean).isBlank()) return clean.length()>100?clean.substring(0,99)+"…":clean;
        }
        return "";
    }
    private static String withoutPartOfSpeech(String value) {
        return value.replaceFirst("(?i)^(?:(?:n|v|vt|vi|adj|adv|prep|pron|conj|int|interj|num|art|aux|det|n&v)\\.\\s*)+","").trim();
    }
    private static Set<String> senses(String meaning) {
        Set<String> result=new HashSet<>();
        for(String part:meaning.split("[；;,，、\\n]")) {
            String clean=withoutPartOfSpeech(label(part)).replaceAll("[\\s\\p{Punct}。]","").toLowerCase(Locale.ROOT);
            if(clean.length()>1) result.add(clean);
        }
        return result;
    }
    private static boolean overlaps(String left,String right) {
        if(withoutPartOfSpeech(label(left)).equalsIgnoreCase(withoutPartOfSpeech(label(right)))) return true;
        for(String a:senses(left)) for(String b:senses(right))
            if(a.equals(b) || (Math.min(a.length(),b.length())>=2 && (a.contains(b)||b.contains(a)))) return true;
        return false;
    }
    public List<Map<String,Object>> attach(List<Map<String,Object>> rows,Long book) {
        if(rows.isEmpty()) return rows;
        // EXISTS avoids duplicated memberships; public published books only.
        List<Map<String,Object>> pool=db.queryForList("""
            SELECT w.word,w.meaning_zh AS meaning FROM fluxword_dictionary_words w
            WHERE EXISTS (SELECT 1 FROM fluxword_vocabulary_book_words bw
              JOIN fluxword_vocabulary_books b ON b.id=bw.book_id AND b.status='published'
              WHERE bw.word_id=w.id AND (?::bigint IS NULL OR bw.book_id=?))
            ORDER BY random() LIMIT 128
            """,book,book);
        // Small personal books can still use public distractors, without exposing other users' words.
        if(pool.size()<8 && book!=null) pool.addAll(db.queryForList("""
            SELECT w.word,w.meaning_zh AS meaning FROM fluxword_dictionary_words w
            WHERE EXISTS (SELECT 1 FROM fluxword_vocabulary_book_words bw
              JOIN fluxword_vocabulary_books b ON b.id=bw.book_id AND b.status='published' WHERE bw.word_id=w.id)
            ORDER BY random() LIMIT 64
            """));
        for(Map<String,Object> row:rows) {
            List<Map<String,String>> choices=new ArrayList<>();
            String word=row.get("word").toString(),meaning=row.get("meaning").toString();
            choices.add(Map.of("word",word,"meaning",label(meaning)));
            Collections.shuffle(pool);
            List<String> selected=new ArrayList<>(List.of(meaning));
            for(Map<String,Object> candidate:pool) {
                String other=candidate.get("word").toString(),text=candidate.get("meaning").toString();
                if(other.equalsIgnoreCase(word)||label(text).isBlank()||selected.stream().anyMatch(previous->overlaps(previous,text))) continue;
                choices.add(Map.of("word",other,"meaning",label(text)));selected.add(text);
                if(choices.size()==4) break;
            }
            Collections.shuffle(choices);row.put("choice_options",choices);
        }
        return rows;
    }
}
