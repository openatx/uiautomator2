package com.github.uiautomator2.stub;

import android.view.Display;

/**
 * Rules for a display's input-focus isolation flags.
 *
 * The flag values mirror {@code Display.FLAG_*} (hidden constants, stable
 * since Android 14). A virtual display with {@code OWN_FOCUS} but without
 * {@code STEAL_TOP_FOCUS_DISABLED} becomes the top focused display when an
 * app starts on it, which unbinds the main screen's IME client: the keyboard
 * disappears and cannot be brought back by tapping the main screen field.
 * {@code FLAG_TRUSTED} is required for the display to have its own focus at
 * all. The flags belong to whoever creates the display; this helper only
 * classifies the read-back.
 */
final class DisplayFocusIsolation {

    static final int FLAG_TRUSTED = 1 << 7;
    static final int FLAG_OWN_FOCUS = 1 << 11;
    static final int FLAG_STEAL_TOP_FOCUS_DISABLED = 1 << 12;

    private DisplayFocusIsolation() {
    }

    static boolean hasTrusted(int flags) {
        return (flags & FLAG_TRUSTED) != 0;
    }

    static boolean hasOwnFocus(int flags) {
        return (flags & FLAG_OWN_FOCUS) != 0;
    }

    static boolean cannotStealTopFocus(int flags) {
        return (flags & FLAG_STEAL_TOP_FOCUS_DISABLED) != 0;
    }

    /**
     * Whether the display has every flag needed to keep its input focus away
     * from the main screen.
     */
    static boolean isIsolated(int flags) {
        return hasTrusted(flags) && hasOwnFocus(flags) && cannotStealTopFocus(flags);
    }
}
