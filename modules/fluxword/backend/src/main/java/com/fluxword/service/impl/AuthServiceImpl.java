package com.fluxword.service.impl;

import com.fluxword.entity.User;
import com.fluxword.repository.UserRepository;
import com.fluxword.service.AuthService;
import io.jsonwebtoken.Jwts;
import io.jsonwebtoken.SignatureAlgorithm;
import io.jsonwebtoken.security.Keys;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.beans.factory.annotation.Value;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.nio.file.FileAlreadyExistsException;
import java.io.IOException;
import java.util.Base64;

import javax.crypto.SecretKey;
import java.util.Date;
import java.util.HashMap;
import java.util.Map;

@Service
public class AuthServiceImpl implements AuthService {

    private final UserRepository userRepository;
    private final BCryptPasswordEncoder passwordEncoder;
    private final SecretKey secretKey;

    public AuthServiceImpl(UserRepository userRepository,
        @Value("${app.jwt-secret:}") String configuredSecret,
        @Value("${app.jwt-key-file:./data/jwt.key}") String keyFile) throws IOException {
        this.userRepository = userRepository;
        this.passwordEncoder = new BCryptPasswordEncoder();
        if (!configuredSecret.isBlank()) {
            this.secretKey = Keys.hmacShaKeyFor(Base64.getDecoder().decode(configuredSecret));
        } else {
            // 仅首次生成，重启继续读取；配置目录与数据库一起持久化。
            Path file = Path.of(keyFile).toAbsolutePath();
            Files.createDirectories(file.getParent());
            if (!Files.exists(file)) {
                try { Files.write(file, Keys.secretKeyFor(SignatureAlgorithm.HS256).getEncoded(), StandardOpenOption.CREATE_NEW); }
                catch (FileAlreadyExistsException ignored) { /* 另一个启动实例已创建 */ }
            }
            this.secretKey = Keys.hmacShaKeyFor(Files.readAllBytes(file));
        }
    }

    @Override
    public User register(String username, String password, String email, boolean verified) {
        // 检查用户名是否已存在
        if (userRepository.findByUsername(username).isPresent()) {
            throw new RuntimeException("用户名已存在");
        }

        // 检查邮箱是否已存在
        if (userRepository.findByEmail(email).isPresent()) {
            throw new RuntimeException("邮箱已存在");
        }

        // 创建新用户
        User user = new User();
        user.setUsername(username);
        user.setPassword(passwordEncoder.encode(password));
        user.setEmail(email);
        user.setEmailVerified(verified);

        return userRepository.save(user);
    }

    @Override
    public String login(String username, String password) {
        // 查找用户
        User user = userRepository.findByUsername(username)
                .orElseThrow(() -> new RuntimeException("用户名或密码错误"));

        // 验证密码
        if (user.isSuspended() || !passwordEncoder.matches(password, user.getPassword())) {
            throw new RuntimeException("用户名或密码错误");
        }

        // 生成 JWT token
        Map<String, Object> claims = new HashMap<>();
        claims.put("userId", user.getId());
        claims.put("username", user.getUsername());
        claims.put("version", user.getSessionVersion());

        return Jwts.builder()
                .claims(claims)
                .expiration(new Date(System.currentTimeMillis() + 86400000)) // 24小时过期
                .signWith(secretKey)
                .compact();
    }

    @Override
    public Map<String, Object> validateToken(String token) {
        try {
            return Jwts.parser()
                    .verifyWith(secretKey)
                    .build()
                    .parseSignedClaims(token)
                    .getPayload();
        } catch (Exception e) {
            throw new RuntimeException("无效的 token");
        }
    }
}
