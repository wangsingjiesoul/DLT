package com.fluxword.exam.admin;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;
import java.util.List;
import java.util.Map;
import static com.fluxword.exam.admin.OperationsController.require;

@Service
public class Publications {
    private final JdbcTemplate db;
    private final ObjectMapper mapper;

    public Publications(JdbcTemplate db, ObjectMapper mapper) {
        this.db = db;
        this.mapper = mapper;
    }

    private static ResponseStatusException invalid() {
        return new ResponseStatusException(HttpStatus.BAD_REQUEST,"请检查试卷、来源、共享依据和卷号");
    }

    private static void validate(JsonNode doc, String subject, String note, boolean trial) {
        if (doc==null || !doc.isObject() || note.isBlank() || doc.toString().length()>400000 ||
            doc.toString().contains("[[img:") || !doc.path("questions").isArray() ||
            doc.path("questions").isEmpty() || doc.path("questions").size()>500 ||
            doc.path("year").asInt()<1990 || doc.path("year").asInt()>2100) throw invalid();
        for (String field : List.of("title","province","source","level"))
            if (doc.path(field).asText("").isBlank()) throw invalid();
        if ("choice".equals(subject)) {
            if (!doc.path("key").asText().matches("[a-z0-9_-]{1,80}")) throw invalid();
        } else if (!"essay".equals(subject) || trial || !doc.path("materials").isArray()
                || doc.path("materials").isEmpty()) throw invalid();
        if ("essay".equals(subject)) {
            for (var material:doc.path("materials")) if (!material.isTextual() || material.asText().isBlank()) throw invalid();
            for (var q:doc.path("questions")) {
                if (!List.of("归纳概括","综合分析","提出对策","文章写作","公文写作").contains(q.path("category").asText())
                    || q.path("prompt").asText("").isBlank() || q.path("reference").asText("").isBlank()) throw invalid();
            }
        }
    }

    long update(OperationsController.Change change,String note) {
        long id=change.id();
        if ("draft".equals(change.action())) {
            validate(change.document(),change.subject(),note,change.trial());
            if (id==0) return db.queryForObject("""
                INSERT INTO fluxexam_publications(document,subject,trial,permission_note)
                VALUES (?::jsonb,?,?,?) RETURNING id
                """,Long.class,change.document().toString(),change.subject(),change.trial(),note);
            require(db.update("""
                UPDATE fluxexam_publications SET document=?::jsonb,permission_note=?,subject=?,trial=?,
                    version=version+1,updated_at=now() WHERE id=? AND version=? AND status='draft'
                """,change.document().toString(),note,change.subject(),change.trial(),id,change.version()));
            return id;
        }
        var row=db.queryForList("""
            SELECT status,subject,permission_note,document::text AS content,trial,paper_id
            FROM fluxexam_publications WHERE id=? AND version=? FOR UPDATE
            """,id,change.version()).stream().findFirst().orElseThrow(() -> new ResponseStatusException(HttpStatus.CONFLICT));
        String status=row.get("status").toString();
        String target=switch (status+"/"+change.action()) {
            case "draft/submit" -> "pending";
            case "pending/return" -> "draft";
            case "pending/publish", "retired/publish" -> "published";
            case "published/retire" -> "retired";
            default -> throw new ResponseStatusException(HttpStatus.CONFLICT);
        };
        Long paper=(Long) row.get("paper_id");
        boolean choice=row.get("subject").equals("choice");
        if (target.equals("published") || target.equals("retired")) {
            if (paper==null) paper=publish(id,row,choice);
            boolean visible=target.equals("published");
            if (choice) require(db.update("""
                UPDATE fluxexam_papers p SET published=?,trial=? FROM fluxexam_sources s
                WHERE p.id=? AND p.source_id=s.id AND s.owner_id IS NULL
                """,visible,row.get("trial"),paper));
            else require(db.update("UPDATE fluxexam_essay_papers SET published=? WHERE id=? AND owner_id IS NULL",visible,paper));
        }
        db.update("UPDATE fluxexam_publications SET status=?,paper_id=?,version=version+1,updated_at=now() WHERE id=?",
            target,paper,id);
        return id;
    }

    private long publish(long id,Map<String,Object> row,boolean choice) {
        String content=row.get("content").toString();
        String note=row.get("permission_note").toString();
        try {
            if (choice) return db.queryForObject("SELECT fluxexam_import(?::jsonb,NULL,?)",Long.class,content,note);
            var doc=mapper.readTree(content);
            long paper=db.queryForObject("""
                INSERT INTO fluxexam_essay_papers(source_path,source_sha,title,province,exam_year,level,materials,permission_note)
                VALUES (?,encode(sha256(convert_to(?,'UTF8')),'hex'),?,?,?,?,?::jsonb,?) RETURNING id
                """,Long.class,"publication/"+id,content,doc.path("title").asText(),doc.path("province").asText(),
                doc.path("year").asInt(),doc.path("level").asText(),doc.path("materials").toString(),note);
            int index=0;
            for (var q:doc.path("questions")) {
                db.update("""
                    INSERT INTO fluxexam_essay_questions(paper_id,position,category,prompt,word_limit,reference_text)
                    VALUES (?,?,?,?,?,?)
                    """,paper,++index,q.path("category").asText(),q.path("prompt").asText(),
                    q.hasNonNull("wordLimit") ? q.path("wordLimit").asInt() : null,q.path("reference").asText());
            }
            return paper;
        } catch (com.fasterxml.jackson.core.JsonProcessingException | org.springframework.dao.DataAccessException error) {
            throw invalid();
        }
    }
}
