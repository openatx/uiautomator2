package com.github.uiautomator2.stub;

import android.os.Build;
import android.view.Display;

import java.util.List;

/**
 * Chooses the window whose app should receive directed key events on one
 * display.
 *
 * The rule is kept free of {@code AccessibilityWindowInfo} so it can be tested
 * on a plain JVM. Android routes keys by the focused window of the event's
 * display, so a window that reports focus is the only reliable target. When no
 * window reports focus, the topmost application window is the best remaining
 * candidate; a later TARGET_MISMATCH must be reported as "not delivered" by the
 * injector instead of being retried on the default display.
 */
final class DisplayWindowTarget {

    // Values of AccessibilityWindowInfo.TYPE_APPLICATION / TYPE_INPUT_METHOD,
    // stable since API 21.
    static final int TYPE_APPLICATION = 1;
    static final int TYPE_INPUT_METHOD = 2;

    static final class Window {
        final int index;
        final int type;
        final boolean focused;

        Window(int index, int type, boolean focused) {
            this.index = index;
            this.type = type;
            this.focused = focused;
        }
    }

    private DisplayWindowTarget() {
    }

    /**
     * Whether a key addressed to {@code displayId} can only be directed safely
     * with a resolved uid.
     *
     * Android 13 is the first release with targeted injection; on newer systems
     * an unresolved uid means a non-directed injection could reach another
     * display, so callers should report the key as not sent instead.
     */
    static boolean needsTargetUid(int displayId, int sdkInt) {
        return displayId != Display.DEFAULT_DISPLAY
                && sdkInt >= Build.VERSION_CODES.TIRAMISU;
    }

    /**
     * Returns the window to target, or null when the display has no usable one.
     *
     * The input method window is skipped: an app key must never be directed at
     * the keyboard. A focused window wins even when it is not the first one,
     * otherwise the first application window (top of the z-order) is used.
     */
    static Window select(List<Window> windows) {
        Window topmostApplication = null;
        for (Window window : windows) {
            if (window.type == TYPE_INPUT_METHOD) {
                continue;
            }
            if (window.focused) {
                return window;
            }
            if (topmostApplication == null && window.type == TYPE_APPLICATION) {
                topmostApplication = window;
            }
        }
        return topmostApplication;
    }
}
