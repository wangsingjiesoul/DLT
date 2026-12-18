package com.fluxword.controller;

import com.fluxword.entity.User;
import com.fluxword.service.WordToolsService;
import com.fluxword.repository.UserRepository;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;
import java.util.*;
import org.springframework.http.ResponseEntity;
import org.springframework.transaction.annotation.Isolation;

@RestController @RequestMapping("/api/learning")
public class WordToolsController {
    private final JdbcTemplate db;private final WordToolsService tools;private final UserRepository users;
    public WordToolsController(JdbcTemplate db,WordToolsService tools,UserRepository users){this.db=db;this.tools=tools;this.users=users;}
    public record Notes(String word,String meaning,String phonetic,String example,String example_translation,Boolean favorite,Boolean removed,Long version){}
    @GetMapping("/word-notes") public Map<String,Object> notes(@RequestAttribute("user") User user,@RequestParam String word){return tools.notes(user.getId(),tools.accessible(user.getId(),word));}
    @PutMapping("/word-notes") @Transactional
    public Map<String,Object> put(@RequestAttribute("user") User user,@RequestBody Notes n){
        if(n==null || n.version()==null || n.version()<0 || n.favorite()==null || n.removed()==null ||
            !valid(n.meaning(),4000) || !valid(n.phonetic(),255) || !valid(n.example(),4000) || !valid(n.example_translation(),4000) ||
            (n.example_translation()!=null && !n.example_translation().isBlank() && (n.example()==null || n.example().isBlank())))bad();
        users.lockForSync(user.getId()).orElseThrow();long word=tools.accessible(user.getId(),n.word());
        if(((Number)tools.notes(user.getId(),word).get("version")).longValue()!=n.version())throw new ResponseStatusException(HttpStatus.CONFLICT,"资料已在其他设备修改，请重新读取后再保存");
        db.update("""
            INSERT INTO fluxword_user_word_notes(user_id,word_id,meaning,phonetic,example,example_translation,favorite,removed,version)
            VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(user_id,word_id) DO UPDATE SET meaning=excluded.meaning,phonetic=excluded.phonetic,
              example=excluded.example,example_translation=excluded.example_translation,favorite=excluded.favorite,removed=excluded.removed,
              version=excluded.version,updated_at=clock_timestamp()
            """,user.getId(),word,clean(n.meaning()),clean(n.phonetic()),clean(n.example()),clean(n.example_translation()),n.favorite(),n.removed(),n.version()+1);
        return tools.notes(user.getId(),word);
    }
    public record Feedback(UUID event_id,String word,String category,String message){}
    @PostMapping("/feedback") @Transactional
    public Map<String,Object> feedback(@RequestAttribute("user") User user,@RequestBody Feedback f){
        if(f==null || f.event_id()==null || !Set.of("meaning","translation","morphology","pronunciation","other").contains(Objects.toString(f.category(),"")) || f.message()==null || f.message().isBlank() || f.message().length()>1000)bad();
        users.lockForSync(user.getId()).orElseThrow();long word=tools.accessible(user.getId(),f.word());
        List<Map<String,Object>> previous=db.queryForList("SELECT id,word_id,category,message,status FROM fluxword_content_feedback WHERE user_id=? AND event_id=?",user.getId(),f.event_id());
        if(!previous.isEmpty()){
            Map<String,Object> row=previous.get(0);if(((Number)row.get("word_id")).longValue()!=word || !row.get("category").equals(f.category()) || !row.get("message").equals(f.message().trim()))throw new ResponseStatusException(HttpStatus.CONFLICT,"反馈标识已使用");
            return Map.of("id",row.get("id"),"status",row.get("status"));
        }
        if(db.queryForObject("SELECT count(*) FROM fluxword_content_feedback WHERE user_id=? AND created_at>clock_timestamp()-interval '1 day'",Long.class,user.getId())>=30)throw new ResponseStatusException(HttpStatus.TOO_MANY_REQUESTS,"今天的反馈较多，请稍后再试");
        return db.queryForMap("INSERT INTO fluxword_content_feedback(user_id,event_id,word_id,category,message) VALUES (?,?,?,?,?) RETURNING id,status",user.getId(),f.event_id(),word,f.category(),f.message().trim());
    }
    @GetMapping("/feedback") public List<Map<String,Object>> feedback(@RequestAttribute("user") User user){return db.queryForList("SELECT f.id,w.word,f.category,f.message,f.status,f.resolution,f.created_at FROM fluxword_content_feedback f JOIN fluxword_dictionary_words w ON w.id=f.word_id WHERE f.user_id=? ORDER BY f.id DESC LIMIT 50",user.getId());}
    @GetMapping("/managed-words")
    public Map<String,Object> managed(@RequestAttribute("user") User user,@RequestParam String filter,@RequestParam(defaultValue="1") int page,@RequestParam(defaultValue="") String q){
        if(!Set.of("favorites","removed").contains(filter) || page<1 || page>100000 || q.length()>160)bad();
        String where=" WHERE n.user_id=? AND "+(filter.equals("removed")?"n.removed":"n.favorite AND NOT n.removed")+" AND (lower(w.word) LIKE ? OR lower(COALESCE(n.meaning,p.personal_meaning,w.meaning_zh)) LIKE ?)";
        String from=" FROM fluxword_user_word_notes n JOIN fluxword_dictionary_words w ON w.id=n.word_id LEFT JOIN fluxword_user_learning_progress p ON p.word_id=w.id AND p.user_id=n.user_id";
        String pattern="%"+q.toLowerCase(Locale.ROOT).replace("\\","\\\\").replace("%","\\%").replace("_","\\_")+"%";
        Object[] args={user.getId(),pattern,pattern};
        return Map.of("total",db.queryForObject("SELECT count(*)"+from+where,Long.class,args),"items",db.queryForList("SELECT w.word,COALESCE(n.meaning,p.personal_meaning,w.meaning_zh) AS meaning,n.favorite,n.removed"+from+where+" ORDER BY w.normalized_word LIMIT 50 OFFSET ?",user.getId(),pattern,pattern,(page-1)*50));
    }
    @GetMapping(value="/export",produces="text/csv;charset=UTF-8") @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    public ResponseEntity<String> export(@RequestAttribute("user") User user){
        Long id=user.getId();String from="""
            FROM candidates c JOIN fluxword_dictionary_words w ON w.id=c.word_id
            LEFT JOIN fluxword_user_learning_progress p ON p.word_id=w.id AND p.user_id=c.user_id
            LEFT JOIN fluxword_user_word_notes n ON n.word_id=w.id AND n.user_id=c.user_id
            """;
        Object[] args={id,null,null,id,null};
        if(db.queryForObject(LearningReadController.CATALOG+"SELECT count(*) "+from,Long.class,args)>50000)throw new ResponseStatusException(HttpStatus.PAYLOAD_TOO_LARGE,"词库较大，请联系管理员导出");
        StringBuilder csv=new StringBuilder("\uFEFFword,meaning,phonetic,example,example_translation\r\n");
        for(int offset=0;offset<50000;offset+=200){
            List<Map<String,Object>> rows=db.queryForList(LearningReadController.CATALOG+"""
                SELECT w.word,COALESCE(n.meaning,p.personal_meaning,w.meaning_zh) AS meaning,
                  COALESCE(n.phonetic,NULLIF(w.phonetic,''),p.personal_phonetic) AS phonetic,
                  COALESCE(n.example,NULLIF(w.example,''),p.personal_example) AS example,
                  CASE WHEN n.example IS NOT NULL THEN n.example_translation WHEN NULLIF(w.example,'') IS NOT NULL THEN w.example_translation ELSE p.personal_example_translation END AS example_translation
                """+from+" ORDER BY w.normalized_word LIMIT 200 OFFSET ?",id,null,null,id,null,offset);
            for(Map<String,Object> row:rows){csv.append(String.join(",",List.of("word","meaning","phonetic","example","example_translation").stream().map(k->cell(row.get(k))).toList())).append("\r\n");if(csv.length()>10_000_000)throw new ResponseStatusException(HttpStatus.PAYLOAD_TOO_LARGE,"导出内容较大，请联系管理员导出");}
            if(rows.size()<200)break;
        }
        return ResponseEntity.ok().header("Content-Disposition","attachment; filename=FluxWord-words.csv").header("Cache-Control","no-store").body(csv.toString());
    }
    static String cell(Object value){String text=Objects.toString(value,"");String leading=text.stripLeading();if(!leading.isEmpty() && "=+@-".indexOf(leading.charAt(0))>=0 || text.startsWith("\t") || text.startsWith("\r") || text.startsWith("\n"))text="'"+text;return "\""+text.replace("\"","\"\"")+"\"";}
    private static boolean valid(String value,int max){return value==null || value.length()<=max;}
    private static String clean(String value){return value==null || value.isBlank()?null:value.trim();}
    private static void bad(){throw new ResponseStatusException(HttpStatus.BAD_REQUEST,"资料格式无效；私人例句译文需要对应的英文例句");}
}
