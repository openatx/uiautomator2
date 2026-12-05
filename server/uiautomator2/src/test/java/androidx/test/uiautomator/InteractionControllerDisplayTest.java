package androidx.test.uiautomator;

import android.graphics.Point;
import android.view.InputEvent;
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
            MotionEvent obtainMotionEvent(long downTime, long eventTime, int action, float x, float y) {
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
            MotionEvent obtainMotionEvent(long downTime, long eventTime, int action, float x, float y) {
                trace.add("obtain:" + action + "@" + (int) x + "," + (int) y);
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
                "obtain:" + MotionEvent.ACTION_DOWN + "@0,0",
                "display:4",
                "inject",
                "obtain:" + MotionEvent.ACTION_MOVE + "@50,100",
                "display:4",
                "inject",
                "obtain:" + MotionEvent.ACTION_UP + "@100,200",
                "display:4",
                "inject"
        ), trace);

        trace.clear();
        assertTrue(controller.swipe(new Point[]{new Point(1, 2), new Point(11, 22)}, 2, 5));
        assertEquals(Arrays.asList(
                "obtain:" + MotionEvent.ACTION_DOWN + "@1,2",
                "display:5",
                "inject",
                "obtain:" + MotionEvent.ACTION_MOVE + "@6,12",
                "display:5",
                "inject",
                "obtain:" + MotionEvent.ACTION_UP + "@11,22",
                "display:5",
                "inject"
        ), trace);
    }
}
