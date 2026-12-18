package com.fluxword.controller;

import com.fluxword.entity.User;
import com.fluxword.service.ShortcutService;
import com.fluxword.repository.UserRepository;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.*;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;
import java.util.*;

@RestController @RequestMapping("/api/account/preferences")
public class PreferencesController {
    private final JdbcTemplate db;
    private final UserRepository users;
    public PreferencesController(JdbcTemplate db, UserRepository users) { this.db=db; this.users=users; }
    public record Preferences(int dailyGoal, String accent, double rate, String locale,
        int avatarIndex, String customAvatar, Long activeBookId, long version, String spellingShortcut, String spellingCloseShortcut, String previousWordShortcut, String nextWordShortcut, String speechProvider) { }
    private Preferences read(Long id) {
        return db.query("""
            SELECT * FROM fluxword_user_preferences WHERE user_id=?
            """, (r,n)->new Preferences(r.getInt("daily_goal"),r.getString("accent"),r.getDouble("speech_rate"),
                r.getString("locale"),r.getInt("avatar_index"),r.getString("custom_avatar"),
                (Long)r.getObject("active_book_id"),r.getLong("version"),r.getString("spelling_shortcut"),r.getString("spelling_close_shortcut"),r.getString("previous_word_shortcut"),r.getString("next_word_shortcut"),r.getString("speech_provider")),id).stream().findFirst()
            .orElse(new Preferences(30,"en-US",0.9,"zh",0,"",null,0,"Alt+S","Escape","ArrowLeft","ArrowRight","browser"));
    }
    @GetMapping public Preferences get(@RequestAttribute("user") User user) { return read(user.getId()); }
    @PutMapping @Transactional
    public Preferences put(@RequestAttribute("user") User user, @RequestBody Preferences p) {
        if (p==null || !Set.of(10,20,30,50,100).contains(p.dailyGoal()) ||
            !Set.of("en-US","en-GB").contains(Objects.toString(p.accent(),"")) ||
            !Set.of(0.7,0.9,1.0,1.2).contains(p.rate()) ||
            !Set.of("zh","en").contains(Objects.toString(p.locale(),"")) ||
            p.avatarIndex()<0 || p.avatarIndex()>7 || p.customAvatar()==null || p.customAvatar().length()>200000 ||
            (!p.customAvatar().isEmpty() && !p.customAvatar().matches("data:image/(png|jpeg|webp);base64,[A-Za-z0-9+/=]+")) ||
            (!ShortcutService.valid(p.spellingShortcut()) || !ShortcutService.valid(p.spellingCloseShortcut()) || !ShortcutService.valid(p.previousWordShortcut()) || !ShortcutService.valid(p.nextWordShortcut())))
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST,"Invalid preferences");
        if(p.speechProvider()!=null && !Set.of("browser","cloud").contains(p.speechProvider()))throw new ResponseStatusException(HttpStatus.BAD_REQUEST,"Invalid speech provider");
        users.lockForSync(user.getId()).orElseThrow();
        Preferences previous=read(user.getId());
        if (previous.version()!=p.version()) throw new ResponseStatusException(HttpStatus.CONFLICT,"Preferences changed; reload and retry");
        // Older clients omit the new field: keep the existing shortcut instead of resetting it.
        String shortcut=p.spellingShortcut()==null ? previous.spellingShortcut() : p.spellingShortcut();
        String close=p.spellingCloseShortcut()==null?previous.spellingCloseShortcut():p.spellingCloseShortcut();
        String previousKey=p.previousWordShortcut()==null?previous.previousWordShortcut():p.previousWordShortcut();
        String nextKey=p.nextWordShortcut()==null?previous.nextWordShortcut():p.nextWordShortcut();
        if (p.activeBookId()!=null && db.queryForObject("""
            SELECT count(*) FROM fluxword_user_books u JOIN fluxword_vocabulary_books b ON b.id=u.book_id
            WHERE u.user_id=? AND u.book_id=? AND u.active AND b.status='published'
            """,Long.class,user.getId(),p.activeBookId())!=1)
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST,"Book is not subscribed");
        db.update("""
            INSERT INTO fluxword_user_preferences(user_id,daily_goal,accent,speech_rate,locale,avatar_index,custom_avatar,active_book_id,version,spelling_shortcut,spelling_close_shortcut,previous_word_shortcut,next_word_shortcut,speech_provider)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET
              daily_goal=excluded.daily_goal,accent=excluded.accent,speech_rate=excluded.speech_rate,
              locale=excluded.locale,avatar_index=excluded.avatar_index,custom_avatar=excluded.custom_avatar,
              active_book_id=excluded.active_book_id,version=excluded.version,spelling_shortcut=excluded.spelling_shortcut,spelling_close_shortcut=excluded.spelling_close_shortcut,previous_word_shortcut=excluded.previous_word_shortcut,next_word_shortcut=excluded.next_word_shortcut,speech_provider=excluded.speech_provider,updated_at=clock_timestamp()
            """,user.getId(),p.dailyGoal(),p.accent(),p.rate(),p.locale(),p.avatarIndex(),p.customAvatar(),p.activeBookId(),p.version()+1,shortcut,close,previousKey,nextKey,p.speechProvider()==null?previous.speechProvider():p.speechProvider());
        return read(user.getId());
    }
}
