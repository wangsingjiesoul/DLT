package com.fluxword.controller;

import com.fluxword.entity.User;
import com.fluxword.service.EmailVerification;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;
import java.util.Map;

@RestController
@RequestMapping("/api/auth")
public class AccountAccessController {
    private final EmailVerification verification;
    private final JdbcTemplate db;
    private final BCryptPasswordEncoder encoder = new BCryptPasswordEncoder();

    public AccountAccessController(EmailVerification verification, JdbcTemplate db) {
        this.verification = verification;
        this.db = db;
    }

    @PostMapping("/code")
    public Map<String,Boolean> send(@RequestBody Map<String,String> form) {
        verification.send(form.get("email"),form.get("purpose"));
        return Map.of("sent",true);
    }

    @PostMapping("/reset")
    public Map<String,Boolean> reset(@RequestBody Map<String,String> form) {
        String password = form.get("password");
        if (password==null || password.length()<8 || password.length()>72)
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        String email = form.get("email");
        verification.consume(email,"reset",form.get("code"));
        int rows = db.update("""
            UPDATE fluxword_users SET password=?,session_version=session_version+1,updated_at=now()
            WHERE email=? AND email_verified AND username=?
            """,encoder.encode(password),email,form.get("username"));
        if (rows!=1) throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        return Map.of("reset",true);
    }

    @PostMapping("/verify")
    public Map<String,Boolean> verify(@RequestAttribute("user") User user,@RequestBody Map<String,String> form) {
        verification.consume(user.getEmail(),"verify",form.get("code"));
        db.update("UPDATE fluxword_users SET email_verified=true WHERE id=? AND email=?",user.getId(),user.getEmail());
        return Map.of("verified",true);
    }

    @Transactional
    @PostMapping("/close")
    public Map<String,Boolean> close(@RequestAttribute("user") User user,@RequestBody Map<String,String> form) {
        if (!user.getUsername().equals(form.get("username")) || !"注销学习账号".equals(form.get("confirm"))
            || form.get("password")==null || !encoder.matches(form.get("password"),user.getPassword()))
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        Long uid = user.getId();
        db.queryForObject("SELECT id FROM fluxword_users WHERE id=? AND session_version=? FOR UPDATE",Long.class,uid,user.getSessionVersion());
        db.update("DELETE FROM fluxword_user_preferences WHERE user_id=?",uid);
        db.update("DELETE FROM fluxword_learning_events WHERE user_id=?",uid);
        db.update("DELETE FROM fluxword_user_learning_progress WHERE user_id=?",uid);
        db.update("DELETE FROM fluxword_user_books WHERE user_id=?",uid);
        db.update("DELETE FROM fluxword_email_codes WHERE email=?",user.getEmail());
        db.update("DELETE FROM fluxword_users WHERE id=?",uid);
        return Map.of("closed",true);
    }
}
