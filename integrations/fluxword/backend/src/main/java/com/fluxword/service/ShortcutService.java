package com.fluxword.service;

import java.util.Set;
import java.util.regex.Pattern;

/** Canonical modifier order must match the keyboard recorder and PostgreSQL constraint. */
public final class ShortcutService {
    private ShortcutService() {}
    private static final Pattern VALID = Pattern.compile("^(Ctrl\\+)?(Alt\\+)?(Shift\\+)?(Meta\\+)?([A-Z0-9]|F[1-9]|F1[0-2]|Space|Escape|Enter|ArrowLeft|ArrowRight|ArrowUp|ArrowDown|Home|End|PageUp|PageDown)$");
    private static final Set<String> RESERVED = Set.of("Alt+F4","Ctrl+R","Ctrl+L","Ctrl+T","Ctrl+W","Ctrl+N","Ctrl+Shift+R","Ctrl+Shift+T","Ctrl+Shift+W","Ctrl+Shift+N","Meta+R","Meta+L","Meta+T","Meta+W","Meta+N","Meta+Shift+R","Meta+Shift+T","Meta+Shift+W","Meta+Shift+N");
    public static boolean valid(String value) {
        return value == null || value.isEmpty() || (value.length() <= 64 && VALID.matcher(value).matches() && !RESERVED.contains(value));
    }
}
