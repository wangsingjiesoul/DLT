package com.fluxword.service;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import java.text.Normalizer;
import java.util.*;

/** 公共参考资料只读；一次查询当前批次，避免每个词各查数据库。 */
@Service
public class MorphologyService {
    private final JdbcTemplate db;
    private final ObjectMapper mapper;
    public MorphologyService(JdbcTemplate db, ObjectMapper mapper) { this.db=db; this.mapper=mapper; }
    private String normalized(Object word) {
        return Normalizer.normalize(word.toString().trim(),Normalizer.Form.NFKC).toLowerCase(Locale.ROOT).replaceAll("\\s+"," ");
    }
    public List<Map<String,Object>> attach(List<Map<String,Object>> rows) {
        if(rows.isEmpty()) return rows;
        List<String> words=rows.stream().map(row->normalized(row.get("word"))).distinct().toList();
        Map<String,JsonNode> details=new HashMap<>();
        db.query("SELECT w.normalized_word,m.morphology::text FROM fluxword_dictionary_words w "+
            "JOIN fluxword_morphology_details m ON m.word_id=w.id WHERE w.normalized_word IN ("+
            String.join(",",Collections.nCopies(words.size(),"?"))+")", r->{
                try { details.put(r.getString(1),mapper.readTree(r.getString(2))); }
                catch(java.io.IOException error) { throw new IllegalStateException("Invalid morphology reference data",error); }
            }, words.toArray());
        // 明确返回 null，资料下架后客户端必须清除旧提示，不能继续沿用缓存。
        for(Map<String,Object> row:rows) row.put("morphology",details.get(normalized(row.get("word"))));
        return rows;
    }
}
