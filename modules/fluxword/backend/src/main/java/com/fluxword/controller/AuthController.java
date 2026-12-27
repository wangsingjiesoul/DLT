package com.fluxword.controller;

import com.fluxword.entity.User;
import com.fluxword.service.AuthService;
import com.fluxword.service.EmailVerification;
import com.fluxword.repository.UserRepository;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

@RestController
@RequestMapping("/api/auth")
public class AuthController {

    private final AuthService authService;
    private final UserRepository users;

    private final EmailVerification mail;

    public AuthController(AuthService authService, UserRepository users, EmailVerification mail) {
        this.mail = mail;
        this.authService = authService;
        this.users = users;
    }

    @PostMapping("/register")
    public User register(@RequestBody Map<String, String> request) {
        String username = request.get("username");
        String password = request.get("password");
        String email = request.get("email");

        if (username == null || username.isBlank() || username.length() > 80 ||
            password == null || password.length() < 8 || password.length() > 72 ||
            email == null || !email.matches("[^@\\s]+@[^@\\s]+\\.[^@\\s]+") || email.length() > 200) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "请填写有效用户名、邮箱及 8–72 位密码");
        }

        if (mail.enabled()) mail.consume(email,"register",request.get("code"));
        try { return authService.register(username, password, email, mail.enabled()); }
        catch (RuntimeException error) { throw new ResponseStatusException(HttpStatus.CONFLICT, "用户名或邮箱已存在"); }
    }

    @PostMapping("/login")
    public Map<String, Object> login(@RequestBody Map<String, String> request) {
        String username = request.get("username");
        String password = request.get("password");

        if (username == null || password == null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "缺少必要参数");
        }

        try {
            String token = authService.login(username, password);
            return Map.of("token", token, "user", users.findByUsername(username).orElseThrow());
        } catch (RuntimeException error) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "用户名或密码错误");
        }
    }
}
