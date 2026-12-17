package androidx.test.uiautomator;

import android.graphics.Point;
import android.view.InputEvent;
import android.view.KeyEvent;
import android.view.MotionEvent;

import org.junit.Test;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/**
 * Verifies InteractionController display-ID propagation and fail-safe handling
 * for swipe and drag gestures on a plain JVM.
 */
public class InteractionControllerDisplayTest {

    @Test
    public void swipeFailsSafelyWhenSetDisplayIdUnavailableForSecondaryDisplay() {
        List<String> events = new ArrayList<>();
        InteractionController controller = new InteractionController(null) {
            @Override
            MotionEvent obtainMotionEvent(long downTime, long eventTime, int action, float x, float y,
                    int flags) {
                return null;
            }

            @Override
            boolean injectEventSync(InputEvent event) {
                events.add("inject:" + event);
                return true;
            }
        };

        // Secondary display with default InputManager.setDisplayId (which fails on null/missing API)
        // must fail immediately on touchDown without injecting any MotionEvents onto display 0.
        assertFalse(controller.swipe(10, 20, 30, 40, 2, false, 2));
        assertFalse(controller.swipe(10, 20, 30, 40, 2, true, 2));
        assertFalse(controller.swipe(new Point[]{new Point(10, 20), new Point(30, 40)}, 2, 2));
        assertFalse(controller.swipe(10, 20, 30, 40, 2, false, -1));
        assertTrue(events.isEmpty());

        // Legacy signatures continue targeting Display.DEFAULT_DISPLAY (0).
        assertTrue(controller.swipe(10, 20, 30, 40, 2));
        assertEquals(3, events.size()); // DOWN, 1 MOVE, UP
    }

    @Test
    public void swipeAndDragApplyRequestedDisplayIdToEveryMotionEvent() {
        List<String> trace = new ArrayList<>();
        InteractionController controller = new InteractionController(null) {
            @Override
            MotionEvent obtainMotionEvent(long downTime, long eventTime, int action, float x, float y,
                    int flags) {
                trace.add("obtain:" + action + "@" + (int) x + "," + (int) y + "+" + flags);
                return null;
            }

            @Override
            boolean applyDisplayId(MotionEvent event, int displayId) {
                trace.add("display:" + displayId);
                return true;
            }

            @Override
            boolean injectEventSync(InputEvent event) {
                trace.add("inject");
                return true;
            }
        };

        assertTrue(controller.swipe(0, 0, 100, 200, 2, true, 4));
        assertEquals(Arrays.asList(
                "obtain:" + MotionEvent.ACTION_DOWN + "@0,0+64",
                "display:4",
                "inject",
                "obtain:" + MotionEvent.ACTION_MOVE + "@50,100+64",
                "display:4",
                "inject",
                "obtain:" + MotionEvent.ACTION_UP + "@100,200+64",
                "display:4",
                "inject"
        ), trace);

        trace.clear();
        assertTrue(controller.swipe(new Point[]{new Point(1, 2), new Point(11, 22)}, 2, 5));
        assertEquals(Arrays.asList(
                "obtain:" + MotionEvent.ACTION_DOWN + "@1,2+64",
                "display:5",
                "inject",
                "obtain:" + MotionEvent.ACTION_MOVE + "@6,12+64",
                "display:5",
                "inject",
                "obtain:" + MotionEvent.ACTION_UP + "@11,22+64",
                "display:5",
                "inject"
        ), trace);

        trace.clear();
        assertTrue(controller.swipe(0, 0, 100, 200, 2, false, 0));
        assertEquals(Arrays.asList(
                "obtain:" + MotionEvent.ACTION_DOWN + "@0,0+0",
                "inject",
                "obtain:" + MotionEvent.ACTION_MOVE + "@50,100+0",
                "inject",
                "obtain:" + MotionEvent.ACTION_UP + "@100,200+0",
                "inject"
        ), trace);
    }

    private static class KeyTraceController extends InteractionController {
        final List<String> trace = new ArrayList<>();
        boolean targetedSucceeds = true;
        boolean displayIdSucceeds = true;

        KeyTraceController() {
            super(null);
        }

        @Override
        boolean prepareKeyEvent(InputEvent event, int displayId) {
            trace.add("display:" + displayId);
            return displayIdSucceeds;
        }

        @Override
        boolean injectTargetedKeyEvent(InputEvent event, int targetUid) {
            trace.add("targeted:" + targetUid);
            return targetedSucceeds;
        }

        @Override
        boolean injectEventSync(InputEvent event) {
            trace.add("inject");
            return true;
        }

        @Override
        KeyEvent[] obtainTextEvents(String text) {
            KeyEvent down = new KeyEvent(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_A);
            KeyEvent up = new KeyEvent(KeyEvent.ACTION_UP, KeyEvent.KEYCODE_A);
            return new KeyEvent[]{down, up};
        }
    }

    @Test
    public void secondaryDisplayKeysTargetTheFocusedAppUid() {
        KeyTraceController controller = new KeyTraceController();

        assertTrue(controller.sendKey(KeyEvent.KEYCODE_BACK, 0, 5, 10123));
        assertEquals(Arrays.asList("display:5", "targeted:10123", "display:5", "targeted:10123"),
                controller.trace);
    }

    @Test
    public void targetedKeyInjectionIsDroppedWhenRejected() {
        KeyTraceController controller = new KeyTraceController();
        controller.targetedSucceeds = false;

        // Retrying without the uid would follow the global input focus and can
        // reach the main display's IME, so the key is reported as not sent.
        assertFalse(controller.sendKey(KeyEvent.KEYCODE_BACK, 0, 5, 10123));
        assertEquals(Arrays.asList("display:5", "targeted:10123"), controller.trace);
    }

    @Test
    public void targetedLongPressIsDroppedWhenRejected() {
        KeyTraceController controller = new KeyTraceController();
        controller.targetedSucceeds = false;

        assertFalse(controller.sendLongKey(KeyEvent.KEYCODE_BACK, 0, 5, 10123));
        assertEquals(Arrays.asList("display:5", "targeted:10123"), controller.trace);
    }

    @Test
    public void unknownTargetUidKeepsLegacyInjection() {
        KeyTraceController controller = new KeyTraceController();

        assertTrue(controller.sendKey(KeyEvent.KEYCODE_BACK, 0, 5, -1));
        assertEquals(Arrays.asList("display:5", "inject", "display:5", "inject"),
                controller.trace);
    }

    @Test
    public void defaultDisplayKeepsLegacyInjection() {
        KeyTraceController controller = new KeyTraceController();

        assertTrue(controller.sendKey(KeyEvent.KEYCODE_BACK, 0, 0, 10123));
        assertEquals(Arrays.asList("inject", "inject"), controller.trace);
    }

    @Test
    public void secondaryDisplayFailsSafelyWhenSetDisplayIdUnavailable() {
        KeyTraceController controller = new KeyTraceController();
        controller.displayIdSucceeds = false;

        assertFalse(controller.sendKey(KeyEvent.KEYCODE_BACK, 0, 5, 10123));
        assertEquals(Arrays.asList("display:5"), controller.trace);
    }

    @Test
    public void sendTextOnDefaultDisplayKeepsNonTargetedInjection() {
        KeyTraceController controller = new KeyTraceController();

        assertTrue(controller.sendText("a", 0, -1));
        assertEquals(Arrays.asList("inject", "inject"), controller.trace);
    }

    @Test
    public void sendTextReturnsFalseWhenTheTextNeedsAnIme() {
        InteractionController controller = new InteractionController(null) {
            @Override
            KeyEvent[] obtainTextEvents(String text) {
                return null;
            }

            @Override
            boolean injectEventSync(InputEvent event) {
                throw new AssertionError("nothing should be injected");
            }
        };

        assertFalse(controller.sendText("你好", 5, 10123));
        assertFalse(controller.sendText("你好", 0, -1));
    }

    @Test
    public void sendTextOnSecondaryDisplayNeedsATargetUid() {
        KeyTraceController controller = new KeyTraceController();

        assertFalse(controller.sendText("a", 5, -1));
        assertTrue(controller.trace.isEmpty());

        assertTrue(controller.sendText("a", 5, 10123));
        assertEquals(Arrays.asList("display:5", "targeted:10123",
                "display:5", "targeted:10123"), controller.trace);
    }

    @Test
    public void sendTextStopsAfterAFailedTargetedEvent() {
        KeyTraceController controller = new KeyTraceController();
        controller.targetedSucceeds = false;

        assertFalse(controller.sendText("a", 5, 10123));
        // The first event failed, so the second one must not be replayed.
        assertEquals(Arrays.asList("display:5", "targeted:10123"), controller.trace);
    }

    @Test
    public void sendActionTargetsDisplayAndMarksEditorKey() {
        List<String> trace = new ArrayList<>();
        InteractionController controller = new InteractionController(null) {
            @Override
            boolean prepareKeyEvent(InputEvent event, int displayId) {
                trace.add("display:" + displayId + ":flags:" + ((KeyEvent) event).getFlags());
                return true;
            }

            @Override
            boolean injectTargetedKeyEvent(InputEvent event, int targetUid) {
                trace.add("targeted:" + targetUid);
                return true;
            }
        };

        assertTrue(controller.sendAction(0, 5, 10123));
        assertEquals(Arrays.asList(
                "display:5:flags:" + KeyEvent.FLAG_EDITOR_ACTION,
                "targeted:10123",
                "display:5:flags:" + KeyEvent.FLAG_EDITOR_ACTION,
                "targeted:10123"
        ), trace);
    }

    @Test
    public void sendActionStopsWhenTheFirstTargetedEventFails() {
        KeyTraceController controller = new KeyTraceController();
        controller.targetedSucceeds = false;

        assertFalse(controller.sendAction(0, 5, 10123));
        assertEquals(Arrays.asList("display:5", "targeted:10123"), controller.trace);
    }

    @Test
    public void sendActionRejectsNonZeroActionCodes() {
        KeyTraceController controller = new KeyTraceController();

        assertFalse(controller.sendAction(3, 5, 10123));
        assertTrue(controller.trace.isEmpty());
    }

    @Test
    public void longPressSendsDownAndUpToTheSameTarget() {
        KeyTraceController controller = new KeyTraceController();

        assertTrue(controller.sendLongKey(KeyEvent.KEYCODE_BACK, 0, 5, 10123));
        assertEquals(Arrays.asList("display:5", "targeted:10123",
                "display:5", "targeted:10123"), controller.trace);
    }
}
