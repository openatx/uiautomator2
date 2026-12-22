package com.github.uiautomator2.stub;

import android.view.Display;

/**
 * Rules for the display IME policy RPCs.
 *
 * The rule set is kept free of {@code IWindowManager} so it can be tested on a
 * plain JVM. Android can only bind the one global IME client to the top
 * focused display, so an EditText focused on a virtual display puts the
 * keyboard on the default display and unbinds the main screen's IME client.
 * Policy HIDE refuses the IME on that display, which keeps the keyboard and
 * its input focus off the main screen. The read-back keeps the caller honest:
 * a vendor ROM that ignores the setting must not pass as "hidden".
 */
final class DisplayImePolicy {

    // Same values as WindowManager's DISPLAY_IME_POLICY_* constants, which are
    // not visible to this package on a JVM without android.jar.
    static final int LOCAL = 0;
    static final int FALLBACK_DISPLAY = 1;
    static final int HIDE = 2;
    /** Value the wrapper reports when the platform has no readable policy. */
    static final int UNKNOWN = -1;

    private DisplayImePolicy() {
    }

    /** Whether {@code policy} is one of the three platform policy values. */
    static boolean isValid(int policy) {
        return policy == LOCAL || policy == FALLBACK_DISPLAY || policy == HIDE;
    }

    /**
     * Whether the policy of {@code displayId} may be changed at all.
     *
     * The default display's policy is fixed by the platform: hiding the IME
     * there would break every keyboard on the physical screen, and a virtual
     * display id the server does not know would only produce a confusing
     * "policy read-back failed" error instead of a clear one.
     */
    static boolean isSettable(int displayId) {
        return displayId != Display.DEFAULT_DISPLAY;
    }

    /**
     * Whether a read-back answers the write for {@code displayId}.
     *
     * On the default display the read-back always returns the platform value,
     * which is not what the write asked for, so callers skip the comparison
     * there.
     */
    static boolean verify(int requested, int readBack) {
        return requested == readBack;
    }
}
