package com.fluxword.service;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;
import java.io.IOException;
import java.net.URI;
import java.net.http.*;
import java.security.SecureRandom;
import java.time.Duration;
import java.util.Map;
import java.util.Set;

@Service
public class EmailVerification {
    private final JdbcTemplate db;
    private final ObjectMapper mapper;
    private final SecureRandom random = new SecureRandom();
    @Value("${FLUXWORD_MAIL_ENDPOINT:}") private String endpoint;
    @Value("${FLUXWORD_MAIL_KEY:}") private String secret;

    public EmailVerification(JdbcTemplate db, ObjectMapper mapper) {
        this.db = db;
        this.mapper = mapper;
    }

    public boolean enabled() {
        return !secret.isBlank() && (endpoint.startsWith("https://") || endpoint.startsWith("http://127.0.0.1:"));
    }

    public void send(String email, String purpose) {
        if (!enabled()) throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE);
        if (email == null || email.length()>200 || !email.matches("[^@\\s]+@[^@\\s]+\\.[^@\\s]+")
            || purpose == null || !Set.of("register","reset","verify").contains(purpose))
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        String code = Integer.toString(100000 + random.nextInt(900000));
        db.update("DELETE FROM fluxword_email_codes WHERE sent_at < now()-interval '1 hour'");
        int rows = db.update("""
            INSERT INTO fluxword_email_codes(email,purpose,digest) VALUES (?,?,encode(sha256(convert_to(?,'UTF8')),'hex'))
            ON CONFLICT(email) DO UPDATE SET purpose=excluded.purpose,digest=excluded.digest,attempts=0,sent_at=now()
            WHERE fluxword_email_codes.sent_at < now()-interval '60 seconds'
            """,email,purpose,secret+code);
        if (rows==0) throw new ResponseStatusException(HttpStatus.TOO_MANY_REQUESTS);
        try {
            var payload = mapper.writeValueAsString(Map.of("to",email,"purpose",purpose,"code",code));
            var request = HttpRequest.newBuilder(URI.create(endpoint)).timeout(Duration.ofSeconds(8))
                .header("Authorization","Bearer "+secret).header("Content-Type","application/json")
                .POST(HttpRequest.BodyPublishers.ofString(payload)).build();
            var response = HttpClient.newHttpClient().send(request,HttpResponse.BodyHandlers.discarding());
            if (response.statusCode()/100!=2) throw new IOException();
        } catch (InterruptedException error) {
            Thread.currentThread().interrupt();
            throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE);
        } catch (IOException | IllegalArgumentException error) {
            throw new ResponseStatusException(HttpStatus.BAD_GATEWAY);
        }
    }

    @Transactional(noRollbackFor=ResponseStatusException.class)
    public void consume(String email, String purpose, String code) {
        if (!enabled() || code==null || !code.matches("[0-9]{6}")) throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        var accepted = db.queryForList("""
            UPDATE fluxword_email_codes SET attempts=attempts+1
            WHERE email=? AND purpose=? AND attempts<5 AND sent_at>now()-interval '10 minutes'
            RETURNING digest=encode(sha256(convert_to(?,'UTF8')),'hex')
            """,Boolean.class,email,purpose,secret+code);
        if (!accepted.contains(true)) throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        db.update("DELETE FROM fluxword_email_codes WHERE email=?",email);
    }
}
