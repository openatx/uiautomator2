package com.github.uiautomator2.stub;

import org.junit.Test;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/**
 * Verifies the virtual display flag, DPI and validation rules.
 */
public class VirtualDisplaySetupTest {

    @Test
    public void flagValuesMatchDisplayManager() {
        assertEquals(1 << 0, VirtualDisplaySetup.VIRTUAL_DISPLAY_FLAG_PUBLIC);
        assertEquals(1 << 1, VirtualDisplaySetup.VIRTUAL_DISPLAY_FLAG_PRESENTATION);
        assertEquals(1 << 2, VirtualDisplaySetup.VIRTUAL_DISPLAY_FLAG_SECURE);
        assertEquals(1 << 3, VirtualDisplaySetup.VIRTUAL_DISPLAY_FLAG_OWN_CONTENT_ONLY);
        assertEquals(1 << 4, VirtualDisplaySetup.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR);
        assertEquals(1 << 5, VirtualDisplaySetup.VIRTUAL_DISPLAY_FLAG_CAN_SHOW_WITH_INSECURE_KEYGUARD);
        assertEquals(1 << 6, VirtualDisplaySetup.VIRTUAL_DISPLAY_FLAG_SUPPORTS_TOUCH);
        assertEquals(1 << 7, VirtualDisplaySetup.VIRTUAL_DISPLAY_FLAG_ROTATES_WITH_CONTENT);
        assertEquals(1 << 8, VirtualDisplaySetup.VIRTUAL_DISPLAY_FLAG_DESTROY_CONTENT_ON_REMOVAL);
        assertEquals(1 << 9, VirtualDisplaySetup.VIRTUAL_DISPLAY_FLAG_SHOULD_SHOW_SYSTEM_DECORATIONS);
        assertEquals(1 << 10, VirtualDisplaySetup.VIRTUAL_DISPLAY_FLAG_TRUSTED);
        assertEquals(1 << 11, VirtualDisplaySetup.VIRTUAL_DISPLAY_FLAG_OWN_DISPLAY_GROUP);
        assertEquals(1 << 12, VirtualDisplaySetup.VIRTUAL_DISPLAY_FLAG_ALWAYS_UNLOCKED);
        assertEquals(1 << 13, VirtualDisplaySetup.VIRTUAL_DISPLAY_FLAG_TOUCH_FEEDBACK_DISABLED);
        assertEquals(1 << 14, VirtualDisplaySetup.VIRTUAL_DISPLAY_FLAG_OWN_FOCUS);
        assertEquals(1 << 15, VirtualDisplaySetup.VIRTUAL_DISPLAY_FLAG_DEVICE_DISPLAY_GROUP);
        assertEquals(1 << 16, VirtualDisplaySetup.VIRTUAL_DISPLAY_FLAG_STEAL_TOP_FOCUS_DISABLED);
        assertEquals(1 << 17, VirtualDisplaySetup.VIRTUAL_DISPLAY_FLAG_ALLOWS_CONTENT_MODE_SWITCH);
    }

    @Test
    public void buildFlagsAddsDestroyContentAndSystemDecorations() {
        int base = VirtualDisplaySetup.VIRTUAL_DISPLAY_FLAG_PUBLIC
                | VirtualDisplaySetup.VIRTUAL_DISPLAY_FLAG_TRUSTED;
        assertEquals(base,
                VirtualDisplaySetup.buildFlags(base, false, false));
        assertEquals(base | VirtualDisplaySetup.VIRTUAL_DISPLAY_FLAG_DESTROY_CONTENT_ON_REMOVAL,
                VirtualDisplaySetup.buildFlags(base, true, false));
        assertEquals(base | VirtualDisplaySetup.VIRTUAL_DISPLAY_FLAG_SHOULD_SHOW_SYSTEM_DECORATIONS,
                VirtualDisplaySetup.buildFlags(base, false, true));
        assertEquals(base
                        | VirtualDisplaySetup.VIRTUAL_DISPLAY_FLAG_DESTROY_CONTENT_ON_REMOVAL
                        | VirtualDisplaySetup.VIRTUAL_DISPLAY_FLAG_SHOULD_SHOW_SYSTEM_DECORATIONS,
                VirtualDisplaySetup.buildFlags(base, true, true));
    }

    @Test
    public void buildFlagsKeepsRawFlagsExpressible() {
        // Every flag is passable through flags, including the two toggles.
        int all = VirtualDisplaySetup.VIRTUAL_DISPLAY_FLAG_DESTROY_CONTENT_ON_REMOVAL
                | VirtualDisplaySetup.VIRTUAL_DISPLAY_FLAG_SHOULD_SHOW_SYSTEM_DECORATIONS;
        assertEquals(all, VirtualDisplaySetup.buildFlags(all, false, false));
    }

    @Test
    public void resolveDensityDpiUsesRequestedValueOrScalesMainDisplay() {
        assertEquals(320, VirtualDisplaySetup.resolveDensityDpi(320, 1220, 2712, 1080, 2400, 420));
        // Same max dimension as the main display keeps its density.
        assertEquals(420, VirtualDisplaySetup.resolveDensityDpi(0, 1080, 2400, 1080, 2400, 420));
        // Scale by the larger dimension: 420 * 2712 / 2400 == 474.
        assertEquals(474, VirtualDisplaySetup.resolveDensityDpi(0, 1220, 2712, 1080, 2400, 420));
        // Missing main metrics fall back to a usable positive density.
        assertEquals(VirtualDisplaySetup.FALLBACK_DPI,
                VirtualDisplaySetup.resolveDensityDpi(0, 720, 1280, 0, 0, 0));
        assertTrue(VirtualDisplaySetup.resolveDensityDpi(0, 1, 1, 1080, 2400, 1) >= 1);
    }

    @Test
    public void validatesCreationParameters() {
        assertTrue(VirtualDisplaySetup.isValidName("u2"));
        assertFalse(VirtualDisplaySetup.isValidName(null));
        assertFalse(VirtualDisplaySetup.isValidName(""));
        assertFalse(VirtualDisplaySetup.isValidName("  "));

        assertTrue(VirtualDisplaySetup.isValidSize(1220, 2712));
        assertFalse(VirtualDisplaySetup.isValidSize(0, 2712));
        assertFalse(VirtualDisplaySetup.isValidSize(1220, 0));
        assertFalse(VirtualDisplaySetup.isValidSize(-1, 100));

        assertTrue(VirtualDisplaySetup.isValidDensityDpi(0));
        assertTrue(VirtualDisplaySetup.isValidDensityDpi(320));
        assertFalse(VirtualDisplaySetup.isValidDensityDpi(-1));

        assertTrue(VirtualDisplaySetup.isValidFlags(0));
        assertTrue(VirtualDisplaySetup.isValidFlags(1 << 17));
        assertFalse(VirtualDisplaySetup.isValidFlags(-1));

        assertTrue(VirtualDisplaySetup.isValidImePolicy(VirtualDisplaySetup.NO_IME_POLICY));
        assertTrue(VirtualDisplaySetup.isValidImePolicy(DisplayImePolicy.LOCAL));
        assertTrue(VirtualDisplaySetup.isValidImePolicy(DisplayImePolicy.FALLBACK_DISPLAY));
        assertTrue(VirtualDisplaySetup.isValidImePolicy(DisplayImePolicy.HIDE));
        assertFalse(VirtualDisplaySetup.isValidImePolicy(3));
    }

    @Test
    public void validatesRotation() {
        assertTrue(VirtualDisplaySetup.isValidRotation(0));
        assertTrue(VirtualDisplaySetup.isValidRotation(1));
        assertTrue(VirtualDisplaySetup.isValidRotation(2));
        assertTrue(VirtualDisplaySetup.isValidRotation(3));
        assertFalse(VirtualDisplaySetup.isValidRotation(-1));
        assertFalse(VirtualDisplaySetup.isValidRotation(4));
    }

    @Test
    public void ownFocusWithoutStealDisabledIsUnisolated() {
        int trusted = VirtualDisplaySetup.VIRTUAL_DISPLAY_FLAG_TRUSTED;
        int ownFocus = VirtualDisplaySetup.VIRTUAL_DISPLAY_FLAG_OWN_FOCUS;
        int stealDisabled = VirtualDisplaySetup.VIRTUAL_DISPLAY_FLAG_STEAL_TOP_FOCUS_DISABLED;

        assertFalse(VirtualDisplaySetup.requestsUnisolatedOwnFocus(
                trusted | ownFocus | stealDisabled));
        assertFalse(VirtualDisplaySetup.requestsUnisolatedOwnFocus(trusted | stealDisabled));
        assertFalse(VirtualDisplaySetup.requestsUnisolatedOwnFocus(0));
        assertTrue(VirtualDisplaySetup.requestsUnisolatedOwnFocus(trusted | ownFocus));
        assertTrue(VirtualDisplaySetup.requestsUnisolatedOwnFocus(ownFocus | stealDisabled));
        assertTrue(VirtualDisplaySetup.requestsUnisolatedOwnFocus(ownFocus));
    }
}
