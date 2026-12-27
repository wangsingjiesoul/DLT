package com.fluxword.filter;

import com.fluxword.entity.User;
import com.fluxword.repository.UserRepository;
import com.fluxword.service.AuthService;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.stereotype.Component;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.context.SecurityContextHolder;
import java.util.List;
import org.springframework.web.filter.OncePerRequestFilter;

import java.io.IOException;
import java.util.Map;

@Component
public class AuthFilter extends OncePerRequestFilter {

    private final AuthService authService;
    private final UserRepository userRepository;

    public AuthFilter(AuthService authService, UserRepository userRepository) {
        this.authService = authService;
        this.userRepository = userRepository;
    }

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain filterChain) throws ServletException, IOException {
        // 跳过 OPTIONS 预检请求（CORS）
        if ("OPTIONS".equalsIgnoreCase(request.getMethod())) {
            filterChain.doFilter(request, response);
            return;
        }

        // 跳过认证相关请求
        String path = request.getRequestURI();
        if (path.equals("/api/exam/trial") || path.equals("/api/auth/code") || path.equals("/api/auth/reset")
                || path.equals("/api/auth/login") || path.equals("/api/auth/register") || path.equals("/api/health") || path.equals("/api/version")) {
            filterChain.doFilter(request, response);
            return;
        }

        // 获取 Authorization header
        String authorization = request.getHeader("Authorization");

        // 验证 token
        if (authorization != null && authorization.startsWith("Bearer ")) {
            String token = authorization.substring(7);
            try {
                Map<String, Object> claims = authService.validateToken(token);
                Long userId = ((Number) claims.get("userId")).longValue();
                User user = userRepository.findById(userId)
                        .orElseThrow(() -> new RuntimeException("用户不存在"));
                if (user.isSuspended() || user.getSessionVersion()!=((Number) claims.getOrDefault("version",0)).intValue())
                    throw new IllegalArgumentException("登录已失效");
                request.setAttribute("user", user);
                SecurityContextHolder.getContext().setAuthentication(
                    new UsernamePasswordAuthenticationToken(user.getId(), null, List.of()));
            } catch (Exception e) {
                response.setStatus(HttpServletResponse.SC_UNAUTHORIZED);
                response.getWriter().write("无效的 token");
                return;
            }
        } else {
            response.setStatus(HttpServletResponse.SC_UNAUTHORIZED);
            response.getWriter().write("缺少 token");
            return;
        }

        filterChain.doFilter(request, response);
    }
}
