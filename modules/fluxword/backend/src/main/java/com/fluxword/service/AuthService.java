package com.fluxword.service;

import com.fluxword.entity.User;
import java.util.Map;

public interface AuthService {
    User register(String username, String password, String email, boolean verified);
    String login(String username, String password);
    Map<String, Object> validateToken(String token);
}