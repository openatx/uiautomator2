package com.github.uiautomator2.stub;

import org.junit.Test;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/**
 * Verifies the display flag combination required for focus isolation.
 */
public class DisplayFocusIsolationTest {

    @Test
    public void allThreeFlagsAreRequired() {
        int all = DisplayFocusIsolation.FLAG_TRUSTED
                | DisplayFocusIsolation.FLAG_OWN_FOCUS
                | DisplayFocusIsolation.FLAG_STEAL_TOP_FOCUS_DISABLED;
        assertTrue(DisplayFocusIsolation.isIsolated(all));
        assertTrue(DisplayFocusIsolation.hasTrusted(all));
        assertTrue(DisplayFocusIsolation.hasOwnFocus(all));
        assertTrue(DisplayFocusIsolation.cannotStealTopFocus(all));
    }

    @Test
    public void ownFocusWithoutStealDisabledCanStealFocus() {
        int flags = DisplayFocusIsolation.FLAG_TRUSTED
                | DisplayFocusIsolation.FLAG_OWN_FOCUS;
        assertFalse(DisplayFocusIsolation.isIsolated(flags));
        assertTrue(DisplayFocusIsolation.hasOwnFocus(flags));
        assertFalse(DisplayFocusIsolation.cannotStealTopFocus(flags));
    }

    @Test
    public void missingTrustedOwnFocusOrStealFlagIsNotIsolated() {
        int ownFocus = DisplayFocusIsolation.FLAG_OWN_FOCUS;
        int steal = DisplayFocusIsolation.FLAG_STEAL_TOP_FOCUS_DISABLED;
        int trusted = DisplayFocusIsolation.FLAG_TRUSTED;
        assertFalse(DisplayFocusIsolation.isIsolated(ownFocus | steal));
        assertFalse(DisplayFocusIsolation.isIsolated(trusted | steal));
        assertFalse(DisplayFocusIsolation.isIsolated(trusted | ownFocus));
        assertFalse(DisplayFocusIsolation.isIsolated(0));
    }
}
