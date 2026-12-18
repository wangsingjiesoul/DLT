package com.fluxword.exam;

import com.fluxword.entity.User;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/exam/plan")
public class StudyPlanController {
    private final StudyPlanService plans;

    public StudyPlanController(StudyPlanService plans) {
        this.plans = plans;
    }

    @GetMapping
    public StudyPlanService.Plan read(@RequestAttribute("user") User user) {
        return plans.read(user.getId());
    }

    @PutMapping
    public StudyPlanService.Plan save(@RequestAttribute("user") User user,
                                      @RequestBody StudyPlanService.Settings settings) {
        if (settings.version() == null || settings.version() < 0
                || settings.choiceGoal() == null || settings.choiceGoal() < 0 || settings.choiceGoal() > 200
                || settings.essayGoal() == null || settings.essayGoal() < 0 || settings.essayGoal() > 10
                || (settings.examDate() != null && (settings.examDate().getYear() < 1
                                                   || settings.examDate().getYear() > 9999))) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        }
        return plans.save(user.getId(), settings);
    }
}
