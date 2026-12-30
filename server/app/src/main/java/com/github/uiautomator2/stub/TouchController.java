package com.github.uiautomator2.stub;

import android.app.Instrumentation;
import android.app.Service;
import android.app.UiAutomation;
import android.content.Context;
import android.os.PowerManager;
import android.os.SystemClock;
import android.util.Log;
import android.view.Display;
import android.view.InputDevice;
import android.view.InputEvent;
import android.view.KeyCharacterMap;
import android.view.MotionEvent;

import androidx.test.uiautomator.Configurator;

import java.util.LinkedHashMap;
import java.util.Map;

import proxy.wrappers.InputManager;

public class TouchController {
    private static final String LOG_TAG = TouchController.class.getSimpleName();
    private static final boolean DEBUG = Log.isLoggable(LOG_TAG, Log.DEBUG);
    private static final int MOTION_EVENT_INJECTION_DELAY_MILLIS = 5;
    // MotionEvent.FLAG_NO_FOCUS_CHANGE: a touch directed at an unfocused
    // window on a secondary display must not move focus there (and away from
    // the main display's IME client).
    private static final int FLAG_NO_FOCUS_CHANGE = 0x40;

    private final KeyCharacterMap mKeyCharacterMap =
            KeyCharacterMap.load(KeyCharacterMap.VIRTUAL_KEYBOARD);

    private long mDownTime;
    private int mActiveDisplayId = Display.DEFAULT_DISPLAY;
    private final Map<Integer, MotionEvent.PointerCoords> mActivePointers =
            new LinkedHashMap<>();
    private final Instrumentation mInstrumentation;

    public TouchController(Instrumentation instrumentation) {
        mInstrumentation = instrumentation;
    }

    public boolean isScreenOn() {
        PowerManager pm = (PowerManager) getContext().getSystemService(Service.POWER_SERVICE);
        return pm.isScreenOn();
    }

    boolean injectEventSync(InputEvent event) {
        return getUiAutomation().injectInputEvent(event, true);
    }

    public boolean touchDown(float x, float y) {
        return touchDown(x, y, Display.DEFAULT_DISPLAY);
    }

    public synchronized boolean touchDown(float x, float y, int displayId) {
        if (DEBUG) {
            Log.d(LOG_TAG, "touchDown (" + x + ", " + y + ") displayId=" + displayId);
        }
        if (!mActivePointers.isEmpty() && !mActivePointers.containsKey(0)) {
            // Another finger is already down: pointer 0 becomes an additional
            // pointer instead of resetting the active gesture.
            return pointerDown(0, x, y, displayId);
        }
        if (mActivePointers.size() > 1) {
            return false;
        }
        mDownTime = SystemClock.uptimeMillis();
        mActiveDisplayId = displayId;
        mActivePointers.clear();
        mActivePointers.put(0, newPointerCoords(x, y));
        boolean ret = createAndInjectMotionEvent(mDownTime, mDownTime, MotionEvent.ACTION_DOWN, x, y, displayId);
        if (!ret) {
            mActivePointers.clear();
            mDownTime = 0;
        }
        return ret;
    }

    public boolean touchUp(float x, float y) {
        return touchUp(x, y, Display.DEFAULT_DISPLAY);
    }

    public synchronized boolean touchUp(float x, float y, int displayId) {
        if (DEBUG) {
            Log.d(LOG_TAG, "touchUp (" + x + ", " + y + ") displayId=" + displayId);
        }
        final long eventTime = SystemClock.uptimeMillis();
        if (!mActivePointers.isEmpty() && displayId != mActiveDisplayId) {
            return false;
        }
        if (!mActivePointers.isEmpty() && !mActivePointers.containsKey(0)) {
            return false;
        }
        MotionEvent.PointerCoords coords = mActivePointers.get(0);
        if (coords != null && mActivePointers.size() > 1) {
            coords.x = x;
            coords.y = y;
            int index = activePointerIndex(0);
            boolean ret = injectActivePointers(
                    getPointerAction(MotionEvent.ACTION_POINTER_UP, index), displayId);
            mActivePointers.remove(0);
            return ret;
        }
        boolean ret = createAndInjectMotionEvent(mDownTime, eventTime, MotionEvent.ACTION_UP, x, y, displayId);
        mDownTime = 0;
        mActivePointers.clear();
        return ret;
    }

    public boolean touchMove(float x, float y) {
        return touchMove(x, y, Display.DEFAULT_DISPLAY);
    }

    public synchronized boolean touchMove(float x, float y, int displayId) {
        if (DEBUG) {
            Log.d(LOG_TAG, "touchMove (" + x + ", " + y + ") displayId=" + displayId);
        }
        final long eventTime = SystemClock.uptimeMillis();
        if (!mActivePointers.isEmpty() && displayId != mActiveDisplayId) {
            return false;
        }
        if (!mActivePointers.isEmpty() && !mActivePointers.containsKey(0)) {
            return false;
        }
        MotionEvent.PointerCoords coords = mActivePointers.get(0);
        if (coords != null) {
            coords.x = x;
            coords.y = y;
            if (mActivePointers.size() > 1) {
                return injectActivePointers(MotionEvent.ACTION_MOVE, displayId);
            }
        }
        return createAndInjectMotionEvent(mDownTime, eventTime, MotionEvent.ACTION_MOVE, x, y, displayId);
    }

    private boolean createAndInjectMotionEvent(long downTime, long eventTime, int action,
                                               float x, float y, int displayId) {
        if (displayId < 0) {
            Log.e(LOG_TAG, "Invalid display ID: " + displayId);
            return false;
        }
        int flags = displayId != Display.DEFAULT_DISPLAY ? FLAG_NO_FOCUS_CHANGE : 0;
        MotionEvent event = obtainMotionEvent(downTime, eventTime, action, x, y, flags);
        if (displayId != Display.DEFAULT_DISPLAY) {
            if (!applyDisplayId(event, displayId)) {
                if (event != null) {
                    event.recycle();
                }
                return false;
            }
        }
        return injectEventSync(event);
    }

    MotionEvent obtainMotionEvent(long downTime, long eventTime, int action, float x, float y,
                                  int flags) {
        return getMotionEvent(downTime, eventTime, action, x, y, flags);
    }

    boolean applyDisplayId(MotionEvent event, int displayId) {
        if (event == null) {
            Log.e(LOG_TAG, "Cannot set display ID " + displayId + " on null MotionEvent");
            return false;
        }
        return InputManager.setDisplayId(event, displayId);
    }

    private static MotionEvent getMotionEvent(long downTime, long eventTime, int action,
                                              float x, float y, int flags) {

        MotionEvent.PointerProperties properties = new MotionEvent.PointerProperties();
        properties.id = 0;
        properties.toolType = Configurator.getInstance().getToolType();

        MotionEvent.PointerCoords coords = newPointerCoords(x, y);

        MotionEvent event = MotionEvent.obtain(downTime, eventTime, action, 1,
                new MotionEvent.PointerProperties[]{properties}, new MotionEvent.PointerCoords[]{coords},
                0, 0, 1.0f, 1.0f, 0, 0, InputDevice.SOURCE_TOUCHSCREEN, flags);
        return event;
    }

    private static MotionEvent.PointerCoords newPointerCoords(float x, float y) {
        MotionEvent.PointerCoords coords = new MotionEvent.PointerCoords();
        coords.pressure = 1;
        coords.size = 1;
        coords.x = x;
        coords.y = y;
        return coords;
    }

    public boolean performMultiPointerGesture(MotionEvent.PointerCoords[]... touches) {
        return performMultiPointerGesture(Display.DEFAULT_DISPLAY, touches);
    }

    public boolean performMultiPointerGesture(int displayId, MotionEvent.PointerCoords[]... touches) {
        if (displayId < 0) {
            Log.e(LOG_TAG, "Invalid display ID: " + displayId);
            return false;
        }
        if (touches == null || touches.length < 2) {
            throw new IllegalArgumentException("Must provide coordinates for at least 2 pointers");
        }

        // Get the pointer with the max steps to inject.
        int maxSteps = 0;
        for (int x = 0; x < touches.length; x++) {
            if (touches[x] == null || touches[x].length == 0) {
                throw new IllegalArgumentException("Each pointer needs at least one coordinate");
            }
            maxSteps = (maxSteps < touches[x].length) ? touches[x].length : maxSteps;
        }

        boolean ret = true;
        // specify the properties for each pointer as finger touch
        MotionEvent.PointerProperties[] properties = new MotionEvent.PointerProperties[touches.length];
        MotionEvent.PointerCoords[] pointerCoords = new MotionEvent.PointerCoords[touches.length];
        for (int x = 0; x < touches.length; x++) {
            MotionEvent.PointerProperties prop = new MotionEvent.PointerProperties();
            prop.id = x;
            prop.toolType = Configurator.getInstance().getToolType();
            properties[x] = prop;

            // for each pointer set the first coordinates for touch down
            pointerCoords[x] = touches[x][0];
        }

        // Touch down all pointers
        long downTime = SystemClock.uptimeMillis();
        ret &= injectPointerEvent(downTime, SystemClock.uptimeMillis(), MotionEvent.ACTION_DOWN, 1,
                properties, pointerCoords, displayId);

        for (int x = 1; x < touches.length; x++) {
            ret &= injectPointerEvent(downTime, SystemClock.uptimeMillis(),
                    getPointerAction(MotionEvent.ACTION_POINTER_DOWN, x), x + 1, properties,
                    pointerCoords, displayId);
        }

        // Move all pointers
        for (int i = 1; i < maxSteps; i++) {
            // for each pointer
            for (int x = 0; x < touches.length; x++) {
                // check if it has coordinates to move
                if (touches[x].length > i)
                    pointerCoords[x] = touches[x][i];
                else
                    pointerCoords[x] = touches[x][touches[x].length - 1];
            }

            ret &= injectPointerEvent(downTime, SystemClock.uptimeMillis(),
                    MotionEvent.ACTION_MOVE, touches.length, properties, pointerCoords, displayId);
            SystemClock.sleep(MOTION_EVENT_INJECTION_DELAY_MILLIS);
        }

        // For each pointer get the last coordinates
        for (int x = 0; x < touches.length; x++)
            pointerCoords[x] = touches[x][touches[x].length - 1];

        // touch up in reverse order (last pointer down is first pointer up)
        for (int x = touches.length - 1; x >= 1; x--) {
            ret &= injectPointerEvent(downTime, SystemClock.uptimeMillis(),
                    getPointerAction(MotionEvent.ACTION_POINTER_UP, x), x + 1, properties,
                    pointerCoords, displayId);
        }

        // first to touch down is last up
        ret &= injectPointerEvent(downTime, SystemClock.uptimeMillis(), MotionEvent.ACTION_UP, 1,
                properties, pointerCoords, displayId);
        return ret;
    }

    /*
     * Interactive multi-pointer API. Pointers are tracked by id so an app can
     * add or remove fingers during a gesture. All events share the same
     * displayId / focus-isolation path as the single-finger API.
     */
    public synchronized boolean pointerDown(int pointerId, float x, float y, int displayId) {
        if (displayId < 0 || pointerId < 0) {
            return false;
        }
        if (mActivePointers.containsKey(pointerId)) {
            return false;
        }
        if (mActivePointers.isEmpty()) {
            mDownTime = SystemClock.uptimeMillis();
            mActiveDisplayId = displayId;
            mActivePointers.put(pointerId, newPointerCoords(x, y));
            boolean ret = injectActivePointers(MotionEvent.ACTION_DOWN, displayId);
            if (!ret) {
                mActivePointers.clear();
                mDownTime = 0;
            }
            return ret;
        }
        if (displayId != mActiveDisplayId) {
            return false;
        }
        mActivePointers.put(pointerId, newPointerCoords(x, y));
        int index = mActivePointers.size() - 1;
        boolean ret = injectActivePointers(
                getPointerAction(MotionEvent.ACTION_POINTER_DOWN, index), displayId);
        if (!ret) {
            mActivePointers.remove(pointerId);
        }
        return ret;
    }

    public synchronized boolean pointerMove(int pointerId, float x, float y, int displayId) {
        if (displayId < 0 || pointerId < 0 || displayId != mActiveDisplayId) {
            return false;
        }
        MotionEvent.PointerCoords coords = mActivePointers.get(pointerId);
        if (coords == null) {
            return false;
        }
        coords.x = x;
        coords.y = y;
        return injectActivePointers(MotionEvent.ACTION_MOVE, displayId);
    }

    public synchronized boolean pointerUp(int pointerId, float x, float y, int displayId) {
        if (displayId < 0 || pointerId < 0 || displayId != mActiveDisplayId) {
            return false;
        }
        MotionEvent.PointerCoords coords = mActivePointers.get(pointerId);
        if (coords == null) {
            return false;
        }
        coords.x = x;
        coords.y = y;
        if (mActivePointers.size() == 1) {
            boolean ret = injectActivePointers(MotionEvent.ACTION_UP, displayId);
            mActivePointers.clear();
            mDownTime = 0;
            return ret;
        }
        int index = activePointerIndex(pointerId);
        boolean ret = injectActivePointers(
                getPointerAction(MotionEvent.ACTION_POINTER_UP, index), displayId);
        mActivePointers.remove(pointerId);
        return ret;
    }

    private int activePointerIndex(int pointerId) {
        int index = 0;
        for (Integer id : mActivePointers.keySet()) {
            if (id == pointerId) {
                return index;
            }
            index++;
        }
        return -1;
    }

    public synchronized boolean performActions(int displayId, Object actions) {
        return TouchActions.perform(this, displayId, actions);
    }

    synchronized boolean moveActivePointers(int displayId, Map<Integer, float[]> positions) {
        if (displayId < 0 || displayId != mActiveDisplayId) {
            return false;
        }
        if (mActivePointers.isEmpty()) {
            return positions.isEmpty();
        }
        for (Map.Entry<Integer, float[]> entry : positions.entrySet()) {
            MotionEvent.PointerCoords coords = mActivePointers.get(entry.getKey());
            if (coords == null) {
                return false;
            }
            float[] position = entry.getValue();
            coords.x = position[0];
            coords.y = position[1];
        }
        return injectActivePointers(MotionEvent.ACTION_MOVE, displayId);
    }

    private boolean injectActivePointers(int action, int displayId) {
        int count = mActivePointers.size();
        if (count == 0) {
            return false;
        }
        MotionEvent.PointerProperties[] properties = new MotionEvent.PointerProperties[count];
        MotionEvent.PointerCoords[] pointerCoords = new MotionEvent.PointerCoords[count];
        int index = 0;
        for (Map.Entry<Integer, MotionEvent.PointerCoords> entry : mActivePointers.entrySet()) {
            MotionEvent.PointerProperties prop = new MotionEvent.PointerProperties();
            prop.id = entry.getKey();
            prop.toolType = Configurator.getInstance().getToolType();
            properties[index] = prop;
            pointerCoords[index] = entry.getValue();
            index++;
        }
        return injectPointerEvent(mDownTime, SystemClock.uptimeMillis(), action, count,
                properties, pointerCoords, displayId);
    }

    boolean injectPointerEvent(long downTime, long eventTime, int action, int pointerCount,
                               MotionEvent.PointerProperties[] properties,
                               MotionEvent.PointerCoords[] pointerCoords, int displayId) {
        if (displayId < 0) {
            Log.e(LOG_TAG, "Invalid display ID: " + displayId);
            return false;
        }
        int flags = displayId != Display.DEFAULT_DISPLAY ? FLAG_NO_FOCUS_CHANGE : 0;
        MotionEvent event = MotionEvent.obtain(downTime, eventTime, action, pointerCount,
                properties, pointerCoords, 0, 0, 1f, 1f, 0, 0,
                InputDevice.SOURCE_TOUCHSCREEN, flags);
        try {
            if (displayId != Display.DEFAULT_DISPLAY && !applyDisplayId(event, displayId)) {
                return false;
            }
            return injectEventSync(event);
        } finally {
            if (event != null) {
                event.recycle();
            }
        }
    }

    private int getPointerAction(int motionEnvent, int index) {
        return motionEnvent + (index << MotionEvent.ACTION_POINTER_INDEX_SHIFT);
    }

    UiAutomation getUiAutomation() {
        return getInstrumentation().getUiAutomation();
    }

    Context getContext() {
        return getInstrumentation().getContext();
    }

    Instrumentation getInstrumentation() {
        return mInstrumentation;
    }
}
