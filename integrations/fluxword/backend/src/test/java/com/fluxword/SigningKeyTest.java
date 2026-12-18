package com.fluxword;

import com.fluxword.entity.User;
import com.fluxword.repository.UserRepository;
import com.fluxword.service.impl.AuthServiceImpl;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import java.nio.file.Path;
import java.util.Optional;
import static org.mockito.Mockito.*;
import static org.assertj.core.api.Assertions.assertThat;

class SigningKeyTest {
    @TempDir Path temporary;
    @Test void tokenStillWorksAfterRestartWithTheSameKeyFile() throws Exception {
        UserRepository users = mock(UserRepository.class);
        User user = new User(); user.setId(42L); user.setUsername("test");
        user.setPassword(new BCryptPasswordEncoder().encode("test-password"));
        when(users.findByUsername("test")).thenReturn(Optional.of(user));
        String file = temporary.resolve("jwt.key").toString();
        String token = new AuthServiceImpl(users, "", file).login("test", "test-password");
        assertThat(((Number)new AuthServiceImpl(users, "", file).validateToken(token).get("userId")).longValue()).isEqualTo(42L);
    }
}
