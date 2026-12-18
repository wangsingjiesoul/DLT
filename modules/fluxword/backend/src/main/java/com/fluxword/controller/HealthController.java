package com.fluxword.controller;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;
import java.nio.file.*;
import java.util.*;
@RestController @RequestMapping("/api")
public class HealthController {
    private final JdbcTemplate db;
    public HealthController(JdbcTemplate db){this.db=db;}
    @GetMapping("/health") public ResponseEntity<Map<String,Object>> health(){
        try{db.queryForObject("SELECT 1",Integer.class);db.queryForList("SELECT speech_provider FROM fluxword_user_preferences LIMIT 0");db.queryForList("SELECT version FROM fluxword_user_word_notes LIMIT 0");db.queryForList("SELECT kind FROM fluxword_user_skill_progress LIMIT 0");return ResponseEntity.ok(Map.of("status","ok","database","ok"));}
        catch(Exception error){return ResponseEntity.status(503).body(Map.of("status","degraded","database","unavailable"));}
    }
    @GetMapping("/version") public Map<String,Object> version(){try{String value=HexFormat.of().formatHex(java.security.MessageDigest.getInstance("SHA-256").digest(Files.readAllBytes(Path.of("source-manifest.json"))));return Map.of("module","fluxword","sourceManifest",value);}catch(Exception ignored){}return Map.of("module","fluxword","sourceManifest","development");}
}
