package com.github.uiautomator2.stub;

import org.junit.Test;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

/**
 * Verifies how a display's accessibility windows are reduced to one key target.
 */
public class DisplayWindowTargetTest {

    private static DisplayWindowTarget.Window window(int index, int type, boolean focused) {
        return new DisplayWindowTarget.Window(index, type, focused);
    }

    private static List<DisplayWindowTarget.Window> windows(
            DisplayWindowTarget.Window... items) {
        List<DisplayWindowTarget.Window> list = new ArrayList<>();
        Collections.addAll(list, items);
        return list;
    }

    @Test
    public void focusedApplicationWindowWins() {
        DisplayWindowTarget.Window target = DisplayWindowTarget.select(windows(
                window(0, DisplayWindowTarget.TYPE_APPLICATION, false),
                window(1, DisplayWindowTarget.TYPE_APPLICATION, true)));

        assertEquals(1, target.index);
    }

    @Test
    public void inputMethodWindowIsNeverAKeyTarget() {
        // Even a focused IME window must not receive app keys; the topmost
        // application window is used instead.
        DisplayWindowTarget.Window target = DisplayWindowTarget.select(windows(
                window(0, DisplayWindowTarget.TYPE_INPUT_METHOD, true),
                window(1, DisplayWindowTarget.TYPE_APPLICATION, false)));

        assertEquals(1, target.index);
    }

    @Test
    public void topmostApplicationWindowIsUsedWithoutFocusInformation() {
        // A system window may sit above the app, but keys still go to the
        // topmost application window when no window reports focus.
        DisplayWindowTarget.Window target = DisplayWindowTarget.select(windows(
                window(0, 3 /* TYPE_SYSTEM */, false),
                window(1, DisplayWindowTarget.TYPE_APPLICATION, false),
                window(2, DisplayWindowTarget.TYPE_APPLICATION, false)));

        assertEquals(1, target.index);
    }

    @Test
    public void onlyTheInputMethodWindowYieldsNoTarget() {
        assertNull(DisplayWindowTarget.select(windows(
                window(0, DisplayWindowTarget.TYPE_INPUT_METHOD, true))));
    }

    @Test
    public void emptyWindowListYieldsNoTarget() {
        assertNull(DisplayWindowTarget.select(new ArrayList<DisplayWindowTarget.Window>()));
    }

    @Test
    public void android13NeedsAUidOnlyForSecondaryDisplays() {
        assertTrue(DisplayWindowTarget.needsTargetUid(5, android.os.Build.VERSION_CODES.TIRAMISU));
        assertTrue(DisplayWindowTarget.needsTargetUid(5, android.os.Build.VERSION_CODES.UPSIDE_DOWN_CAKE));
        assertFalse(DisplayWindowTarget.needsTargetUid(5, android.os.Build.VERSION_CODES.S));
        assertFalse(DisplayWindowTarget.needsTargetUid(0, android.os.Build.VERSION_CODES.TIRAMISU));
    }
}
