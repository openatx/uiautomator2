package com.github.uiautomator2.stub;

/**
 * Configuration rules for virtual display creation and control.
 *
 * The {VIRTUAL_DISPLAY_FLAG_*} values mirror
 * {@code DisplayManager.VIRTUAL_DISPLAY_FLAG_*} (hidden constants, stable
 * across Android 10-17). They travel through JSON-RPC as raw ints so callers
 * can request the focus-isolation combination
 * {@code TRUSTED | OWN_FOCUS | STEAL_TOP_FOCUS_DISABLED} without a compile
 * time platform symbol. The rules are kept free of Android framework calls so
 * they can be tested on a plain JVM.
 */
final class VirtualDisplaySetup {

    static final int VIRTUAL_DISPLAY_FLAG_PUBLIC = 1 << 0;
    static final int VIRTUAL_DISPLAY_FLAG_PRESENTATION = 1 << 1;
    static final int VIRTUAL_DISPLAY_FLAG_SECURE = 1 << 2;
    static final int VIRTUAL_DISPLAY_FLAG_OWN_CONTENT_ONLY = 1 << 3;
    static final int VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR = 1 << 4;
    static final int VIRTUAL_DISPLAY_FLAG_CAN_SHOW_WITH_INSECURE_KEYGUARD = 1 << 5;
    static final int VIRTUAL_DISPLAY_FLAG_SUPPORTS_TOUCH = 1 << 6;
    static final int VIRTUAL_DISPLAY_FLAG_ROTATES_WITH_CONTENT = 1 << 7;
    static final int VIRTUAL_DISPLAY_FLAG_DESTROY_CONTENT_ON_REMOVAL = 1 << 8;
    static final int VIRTUAL_DISPLAY_FLAG_SHOULD_SHOW_SYSTEM_DECORATIONS = 1 << 9;
    static final int VIRTUAL_DISPLAY_FLAG_TRUSTED = 1 << 10;
    static final int VIRTUAL_DISPLAY_FLAG_OWN_DISPLAY_GROUP = 1 << 11;
    static final int VIRTUAL_DISPLAY_FLAG_ALWAYS_UNLOCKED = 1 << 12;
    static final int VIRTUAL_DISPLAY_FLAG_TOUCH_FEEDBACK_DISABLED = 1 << 13;
    static final int VIRTUAL_DISPLAY_FLAG_OWN_FOCUS = 1 << 14;
    static final int VIRTUAL_DISPLAY_FLAG_DEVICE_DISPLAY_GROUP = 1 << 15;
    static final int VIRTUAL_DISPLAY_FLAG_STEAL_TOP_FOCUS_DISABLED = 1 << 16;
    static final int VIRTUAL_DISPLAY_FLAG_ALLOWS_CONTENT_MODE_SWITCH = 1 << 17;

    /** Passed as imePolicy to leave the platform default policy alone. */
    static final int NO_IME_POLICY = -1;

    // Used when the platform cannot report the main display's density.
    static final int FALLBACK_DPI = 160;

    private VirtualDisplaySetup() {
    }

    static boolean isValidName(String name) {
        return name != null && !name.trim().isEmpty();
    }

    static boolean isValidSize(int width, int height) {
        return width > 0 && height > 0;
    }

    /** 0 asks the server to auto-scale the density from the main display. */
    static boolean isValidDensityDpi(int densityDpi) {
        return densityDpi >= 0;
    }

    static boolean isValidFlags(int flags) {
        return flags >= 0;
    }

    static boolean isValidImePolicy(int policy) {
        return policy == NO_IME_POLICY || DisplayImePolicy.isValid(policy);
    }

    static boolean isValidRotation(int rotation) {
        // Surface.ROTATION_0, ROTATION_90, ROTATION_180, ROTATION_270
        return rotation >= 0 && rotation <= 3;
    }

    /**
     * Combines the caller's raw flags with the two creation toggles.
     *
     * The toggles only add their bit when true: the same bits can also be
     * requested directly through {@code flags}, so all platform flags stay
     * expressible.
     */
    static int buildFlags(int flags, boolean destroyContent, boolean systemDecorations) {
        int result = flags;
        if (destroyContent) {
            result |= VIRTUAL_DISPLAY_FLAG_DESTROY_CONTENT_ON_REMOVAL;
        }
        if (systemDecorations) {
            result |= VIRTUAL_DISPLAY_FLAG_SHOULD_SHOW_SYSTEM_DECORATIONS;
        }
        return result;
    }

    /**
     * Resolves densityDpi 0 like scrcpy's scaleDpi: scale the main display's
     * density by the larger dimension of the requested display.
     */
    static int resolveDensityDpi(int requestedDpi, int width, int height,
            int mainWidth, int mainHeight, int mainDensityDpi) {
        if (requestedDpi > 0) {
            return requestedDpi;
        }
        int displayMax = Math.max(width, height);
        int mainMax = Math.max(mainWidth, mainHeight);
        if (mainMax <= 0 || mainDensityDpi <= 0 || displayMax <= 0) {
            return FALLBACK_DPI;
        }
        return Math.max(1, (int) ((long) mainDensityDpi * displayMax / mainMax));
    }

    /**
     * True when OWN_FOCUS is requested without the flags that keep the
     * display from becoming the top focused display and stealing the main
     * screen's IME session (TRUSTED and STEAL_TOP_FOCUS_DISABLED).
     */
    static boolean requestsUnisolatedOwnFocus(int flags) {
        boolean ownFocus = (flags & VIRTUAL_DISPLAY_FLAG_OWN_FOCUS) != 0;
        if (!ownFocus) {
            return false;
        }
        return (flags & VIRTUAL_DISPLAY_FLAG_TRUSTED) == 0
                || (flags & VIRTUAL_DISPLAY_FLAG_STEAL_TOP_FOCUS_DISABLED) == 0;
    }
}
