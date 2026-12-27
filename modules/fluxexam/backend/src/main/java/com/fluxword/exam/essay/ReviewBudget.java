package com.fluxword.exam.essay;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;
import java.util.UUID;

@Service
public class ReviewBudget {
    @Value("${FLUXEXAM_REVIEW_USER_LIMIT:2}") private int limit;
    @Value("${FLUXEXAM_REVIEW_BUDGET_CENTS:0}") private int budget;
    @Value("${FLUXEXAM_REVIEW_COST_CENTS:0}") private int cost;
    private final JdbcTemplate db;

    public ReviewBudget(JdbcTemplate db) { this.db=db; }

    public boolean enabled() { return cost>0 && budget>=cost && limit>0; }

    public record Ticket(UUID id,String feedback) {}

    @Transactional
    public Ticket reserve(long userId, long attempt) {
        // Serialize only the reservation. No connection is held during the provider call.
        db.queryForList("SELECT pg_advisory_xact_lock(6872451283)");
        db.update("DELETE FROM fluxexam_review_quotas WHERE feedback IS NULL AND reserved_at < now()-interval '3 minutes'");
        var cached=db.queryForList("SELECT feedback FROM fluxexam_review_quotas WHERE user_id=? AND attempt_id=?",
            String.class,userId,attempt);
        if (!cached.isEmpty()) {
            if (cached.getFirst()==null) throw new ResponseStatusException(HttpStatus.TOO_MANY_REQUESTS);
            return new Ticket(null,cached.getFirst());
        }
        UUID id=UUID.randomUUID();
        int count=db.update("""
            INSERT INTO fluxexam_review_quotas(attempt_id,user_id,usage_day,cost_cents,reservation)
            SELECT ?,?,(now() AT TIME ZONE 'Asia/Shanghai')::date,?,?
            FROM fluxexam_review_quotas WHERE usage_day=(now() AT TIME ZONE 'Asia/Shanghai')::date
            HAVING coalesce(sum(cost_cents),0)+?<=? AND count(*) FILTER(WHERE user_id=?)<?
            """,attempt,userId,cost,id,cost,budget,userId,limit);
        if (count==0) throw new ResponseStatusException(HttpStatus.TOO_MANY_REQUESTS);
        return new Ticket(id,null);
    }

    public void complete(long attempt,Ticket ticket,String text) {
        db.update("UPDATE fluxexam_review_quotas SET feedback=? WHERE attempt_id=? AND reservation=?",text,attempt,ticket.id());
    }

    public void release(long attempt,Ticket ticket) {
        db.update("DELETE FROM fluxexam_review_quotas WHERE attempt_id=? AND reservation=? AND feedback IS NULL",attempt,ticket.id());
    }
}
