package com.fluxword.controller;

import com.fluxword.entity.User;
import com.fluxword.service.LearningSyncService;
import com.fluxword.service.LearningSyncService.Entry;
import com.fluxword.service.MorphologyService;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.core.type.TypeReference;
import org.springframework.web.bind.annotation.*;
import java.util.*;

@RestController @RequestMapping("/api")
public class LearningController {
    private final LearningSyncService learning;
    private final MorphologyService morphology;
    private final ObjectMapper mapper;
    public LearningController(LearningSyncService learning,MorphologyService morphology,ObjectMapper mapper) {
        this.learning=learning;this.morphology=morphology;this.mapper=mapper;
    }
    @GetMapping("/account")
    public User account(@RequestAttribute("user") User user) { return user; }
    @PostMapping("/learning/sync")
    public List<Map<String,Object>> sync(@RequestAttribute("user") User user, @RequestBody List<Entry> entries,
        @RequestParam(defaultValue="false") boolean compact) {
        List<Map<String,Object>> rows=mapper.convertValue(learning.sync(user.getId(), entries, compact),new TypeReference<>(){});
        return morphology.attach(rows);
    }
}
