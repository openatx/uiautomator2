/*
 * The MIT License (MIT)
 * Copyright (c) 2015 xiaocong@gmail.com
 *
 * Permission is hereby granted, free of charge, to any person obtaining a copy
 * of this software and associated documentation files (the "Software"), to deal
 * in the Software without restriction, including without limitation the rights
 * to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
 * copies of the Software, and to permit persons to whom the Software is
 * furnished to do so, subject to the following conditions:
 *
 * The above copyright notice and this permission notice shall be included in all
 * copies or substantial portions of the Software.
 *
 * THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,
 * EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
 * MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT.
 * IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM,
 * DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
 * OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE
 * OR OTHER DEALINGS IN THE SOFTWARE.
 */

package com.github.uiautomator2.stub;

import android.annotation.SuppressLint;
import android.app.Instrumentation;
import android.app.UiAutomation;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.ContextWrapper;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Bitmap;
import android.graphics.PixelFormat;
import android.graphics.Rect;
import android.hardware.display.DisplayManager;
import android.hardware.display.VirtualDisplay;
import android.media.Image;
import android.media.ImageReader;
import android.os.Build;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.Looper;
import android.os.ParcelFileDescriptor;
import android.os.RemoteException;
import android.os.SystemClock;
import android.util.Base64;
import android.util.Base64OutputStream;
import android.util.DisplayMetrics;
import android.util.SparseArray;
import android.view.Display;
import android.view.InputDevice;
import android.view.KeyCharacterMap;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.InputEvent;

import java.io.BufferedReader;
import java.io.FileInputStream;
import java.io.InputStreamReader;
import java.lang.reflect.Constructor;
import java.lang.reflect.Method;
import java.util.Set;
import java.util.TimerTask;

import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityNodeInfo;
import android.view.accessibility.AccessibilityWindowInfo;

import androidx.test.uiautomator.Configurator;
import androidx.test.uiautomator.Direction;
import androidx.test.uiautomator.StaleObjectException;
import androidx.test.uiautomator.UiCollection;
import androidx.test.uiautomator.UiDevice;
import androidx.test.uiautomator.UiObject;
import androidx.test.uiautomator.UiObject2;
import androidx.test.uiautomator.UiObjectNotFoundException;
import androidx.test.uiautomator.UiScrollable;
import androidx.test.uiautomator.UiSelector;
import androidx.test.uiautomator.Until;

import com.github.uiautomator2.Ln;
import com.github.uiautomator2.exceptions.NotImplementedException;
import com.github.uiautomator2.stub.watcher.ClickUiObjectWatcher;
import com.github.uiautomator2.stub.watcher.PressKeysWatcher;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Timer;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.TimeUnit;

import mirror.android.os.ServiceManager;
import proxy.Bridge;
import proxy.wrappers.InputManager;
import uiautomator.InstrumentShellWrapper;

import android.content.IOnPrimaryClipChangedListener;

public class AutomatorServiceImpl implements AutomatorService {

    // Screenshots are memory intensive, serialize them to avoid multiple full-size
    // bitmaps and base64 buffers living on the heap at the same time.
    private static final Object SCREENSHOT_LOCK = new Object();
    private static final int MAX_BASE64_BUFFER = 4 * 1024 * 1024;

    /**
     * ByteArrayOutputStream that exposes its internal buffer to avoid an extra
     * array copy when converting the base64 payload to a String.
     */
    private static class BufferOutputStream extends ByteArrayOutputStream {
        BufferOutputStream(int size) {
            super(size);
        }

        byte[] buffer() {
            return buf;
        }
    }

    private final HashSet<String> watchers = new HashSet<>();
    private final ConcurrentHashMap<String, UiObject> uiObjects = new ConcurrentHashMap<>();
    private final Map<Integer, VirtualDisplayEntry> virtualDisplays = new ConcurrentHashMap<>();

    Handler handler = new Handler(Looper.getMainLooper());

    final private Instrumentation mInstrumentation = InstrumentShellWrapper.getInstance();
    final private UiDevice device = UiDevice.getInstance(mInstrumentation);
    final private UiAutomation uiAutomation = device.getUiAutomation();
    final private TouchController touchController = new TouchController(mInstrumentation);
    ClipboardManager clipboardManager;
    private String lastToastMessage;

    public AutomatorServiceImpl() {
        // Reset Configurator Wait Timeout
        Configurator configurator = Configurator.getInstance();
        configurator.setWaitForSelectorTimeout(0L); // Default 10000
        configurator.setWaitForIdleTimeout(0L); // Default 10000
        configurator.setActionAcknowledgmentTimeout(500); // Default 3000
        configurator.setScrollAcknowledgmentTimeout(200); // Default 200
        configurator.setKeyInjectionDelay(0); // Default 0
        // https://developer.android.com/reference/androidx/core/accessibilityservice/AccessibilityServiceInfoCompat#FLAG_REQUEST_ENHANCED_WEB_ACCESSIBILITY()
        // https://www.jianshu.com/p/a8ccd607e172
        // https://developer.android.com/reference/android/app/UiAutomation
        // The problem is after set flags |= 8, the service always crash.
        // configurator.setUiAutomationFlags(configurator.getUiAutomationFlags() | AccessibilityServiceInfoCompat.FLAG_REQUEST_ENHANCED_WEB_ACCESSIBILITY);

        uiAutomation.setOnAccessibilityEventListener(event -> {
            if (event.getEventType() == AccessibilityEvent.TYPE_NOTIFICATION_STATE_CHANGED
                    && Objects.requireNonNull(event.getClassName()).toString().contains(android.widget.Toast.class.getName())) {
                Ln.i("detect toast:" + event.getText());
                String originText = event.getText().toString();
                // originText is always wrapped with []. e.g. [This is toast]
                lastToastMessage = originText.substring(1, originText.length() - 1);
            }
        });

        // FIXME(ssx): it's not working
        Ln.i("clipboardManager inited");
        clipboardManager = (ClipboardManager) FakeContext.get().getSystemService(Context.CLIPBOARD_SERVICE);
//        clipboardManager.addPrimaryClipChangedListener(new IOnPrimaryClipChangedListener.Stub() {
//            @Override
//            public void dispatchPrimaryClipChanged() {
//                Ln.i("clipboard changes to:" + clipboardManager.getText());
//            }
//        });
        clipboardManager.addPrimaryClipChangedListener(() -> Ln.i("clipboard changes to:" + clipboardManager.getText()));
    }

    private UiAutomation getUiAutomation() {
        return uiAutomation;
    }

    /**
     * It's to test if the service is alive.
     *
     * @return 'pong'
     */
    @Override
    public String ping() {
        return "pong";
    }

    /**
     * Get the device info.
     *
     * @return device info.
     */
    @Override
    public DeviceInfo deviceInfo() {
        return DeviceInfo.getDeviceInfo();
    }

    @Override
    public DisplayInfo[] getDisplays() {
        DisplayManager displayManager = (DisplayManager) mInstrumentation.getContext()
                .getSystemService(Context.DISPLAY_SERVICE);
        List<DisplayInfo> displays = new ArrayList<>();
        if (displayManager == null) {
            return displays.toArray(new DisplayInfo[0]);
        }
        for (Display display : displayManager.getDisplays()) {
            android.graphics.Point size = new android.graphics.Point();
            display.getRealSize(size);
            displays.add(new DisplayInfo(display.getDisplayId(), size.x, size.y));
        }
        return displays.toArray(new DisplayInfo[0]);
    }

    /**
     * Raw {@code Display.getFlags()} bitmask of one display.
     *
     * The flags that isolate a virtual display's focus are hidden API
     * constants, so the value is read reflectively and passed through; the
     * caller compares it with the documented bits. -1 means the display is
     * unknown or the platform refused to report its flags.
     */
    @Override
    public int getDisplayFlags(int displayId) {
        try {
            DisplayManager displayManager = (DisplayManager) mInstrumentation.getContext()
                    .getSystemService(Context.DISPLAY_SERVICE);
            if (displayManager == null) {
                return -1;
            }
            Display display = displayManager.getDisplay(displayId);
            if (display == null) {
                return -1;
            }
            Method getFlags = Display.class.getMethod("getFlags");
            return (int) getFlags.invoke(display);
        } catch (Throwable t) {
            Ln.w("Cannot read the flags of display " + displayId, t);
            return -1;
        }
    }

    @Override
    public String getLastToast() {
        return lastToastMessage;
    }

    @Override
    public void clearLastToast() {
        lastToastMessage = null;
    }

    /**
     * Perform a click at arbitrary coordinates specified by the user.
     *
     * @param x coordinate
     * @param y coordinate
     * @return true if the click succeeded else false
     */
    @Override
    public boolean click(int x, int y) {
        // The original implementation got bug here.
        // when y >= getDiaplayHeight() return false, but getDisplayHeight() is not right in infinity display
        //  return device.click(x, y);
        return click(x, y, 100L, Display.DEFAULT_DISPLAY);
    }

    @Override
    public boolean click(int x, int y, long milliseconds) {
        return click(x, y, milliseconds, Display.DEFAULT_DISPLAY);
    }

    @Override
    public boolean click(int x, int y, long milliseconds, int displayId) {
        if (x < 0 || y < 0 || displayId < 0) {
            return false;
        }
        if (!touchController.touchDown(x, y, displayId)) {
            return false;
        }
        SystemClock.sleep(milliseconds);
        return touchController.touchUp(x, y, displayId);
    }

    /**
     * Performs a swipe from one coordinate to another coordinate. You can control the smoothness and speed of the swipe by specifying the number of steps. Each step execution is throttled to 5 milliseconds per step, so for a 100 steps, the swipe will take around 0.5 seconds to complete.
     *
     * @param startX X-axis value for the starting coordinate
     * @param startY Y-axis value for the starting coordinate
     * @param endX   X-axis value for the ending coordinate
     * @param endY   Y-axis value for the ending coordinate
     * @param steps  is the number of steps for the swipe action
     * @return true if swipe is performed, false if the operation fails or the coordinates are invalid
     * @throws NotImplementedException
     */
    @Override
    public boolean drag(int startX, int startY, int endX, int endY, int steps) throws NotImplementedException {
        return drag(startX, startY, endX, endY, steps, Display.DEFAULT_DISPLAY);
    }

    @Override
    public boolean drag(int startX, int startY, int endX, int endY, int steps, int displayId)
            throws NotImplementedException {
        return device.drag(startX, startY, endX, endY, steps, displayId);
    }

    /**
     * Performs a swipe from one coordinate to another using the number of steps to determine smoothness and speed. Each step execution is throttled to 5ms per step. So for a 100 steps, the swipe will take about 1/2 second to complete.
     *
     * @param startX X-axis value for the starting coordinate
     * @param startY Y-axis value for the starting coordinate
     * @param endX   X-axis value for the ending coordinate
     * @param endY   Y-axis value for the ending coordinate
     * @param steps  is the number of move steps sent to the system
     * @return false if the operation fails or the coordinates are invalid
     */
    @Override
    public boolean swipe(int startX, int startY, int endX, int endY, int steps) {
        return swipe(startX, startY, endX, endY, steps, Display.DEFAULT_DISPLAY);
    }

    @Override
    public boolean swipe(int startX, int startY, int endX, int endY, int steps, int displayId) {
        return device.swipe(startX, startY, endX, endY, steps, displayId);
    }

    @Override
    public boolean swipePoints(int[] segments, int segmentSteps) {
        return swipePoints(segments, segmentSteps, Display.DEFAULT_DISPLAY);
    }

    @Override
    public boolean swipePoints(int[] segments, int segmentSteps, int displayId) {
        android.graphics.Point[] points = new android.graphics.Point[segments.length / 2];
        for (int i = 0; i < segments.length / 2; i++) {
            points[i] = new android.graphics.Point(segments[2 * i], segments[2 * i + 1]);
        }
        return device.swipe(points, segmentSteps, displayId);
    }

    @Override
    public boolean performMultiPointerGesture(float[][][] points) {
        return performMultiPointerGesture(Display.DEFAULT_DISPLAY, points);
    }

    @Override
    public boolean performMultiPointerGesture(int displayId, float[][][] points) {
        if (displayId < 0 || points == null || points.length < 2) {
            return false;
        }
        MotionEvent.PointerCoords[][] touches = new MotionEvent.PointerCoords[points.length][];
        for (int i = 0; i < points.length; i++) {
            if (points[i] == null || points[i].length == 0) {
                return false;
            }
            touches[i] = new MotionEvent.PointerCoords[points[i].length];
            for (int j = 0; j < points[i].length; j++) {
                float[] point = points[i][j];
                if (point == null || point.length < 2) {
                    return false;
                }
                MotionEvent.PointerCoords coords = new MotionEvent.PointerCoords();
                coords.x = point[0];
                coords.y = point[1];
                coords.pressure = 1f;
                coords.size = 1f;
                touches[i][j] = coords;
            }
        }
        return touchController.performMultiPointerGesture(displayId, touches);
    }

    @Override
    public boolean pointerDown(int pointerId, float x, float y) {
        return pointerDown(pointerId, x, y, Display.DEFAULT_DISPLAY);
    }

    @Override
    public boolean pointerDown(int pointerId, float x, float y, int displayId) {
        return touchController.pointerDown(pointerId, x, y, displayId);
    }

    @Override
    public boolean pointerMove(int pointerId, float x, float y) {
        return pointerMove(pointerId, x, y, Display.DEFAULT_DISPLAY);
    }

    @Override
    public boolean pointerMove(int pointerId, float x, float y, int displayId) {
        return touchController.pointerMove(pointerId, x, y, displayId);
    }

    @Override
    public boolean pointerUp(int pointerId, float x, float y) {
        return pointerUp(pointerId, x, y, Display.DEFAULT_DISPLAY);
    }

    @Override
    public boolean pointerUp(int pointerId, float x, float y, int displayId) {
        return touchController.pointerUp(pointerId, x, y, displayId);
    }

    // Multi touch is a little complicated
    @Override
    public boolean injectInputEvent(int action, float x, float y, int metaState) {
        return injectInputEvent(action, x, y, metaState, Display.DEFAULT_DISPLAY);
    }

    @Override
    public boolean injectInputEvent(int action, float x, float y, int metaState, int displayId) {
        switch (action) {
            case MotionEvent.ACTION_DOWN: // 0
                return touchController.touchDown(x, y, displayId);
            case MotionEvent.ACTION_MOVE: // 2
                return touchController.touchMove(x, y, displayId);
            case MotionEvent.ACTION_UP: // 1
                return touchController.touchUp(x, y, displayId);
            default:
                return false;
        }
    }

    /**
     * Helper method used for debugging to dump the current window's layout hierarchy.
     *
     * @param compressed use compressed layout hierarchy or not using setCompressedLayoutHeirarchy method. Ignore the parameter in case the API level lt 18.
     * @return the absolute path name of dumped file.
     */
    @Override
    public String dumpWindowHierarchy(boolean compressed) {
        return dumpWindowHierarchy(compressed, 50);
    }

    @Override
    public String dumpWindowHierarchy(boolean compressed, int maxDepth) {
        return dumpWindowHierarchy(compressed, maxDepth, false);
    }

    @Override
    public String dumpWindowHierarchy(boolean compressed, int maxDepth, boolean rootInActive) {
//        device.setCompressedLayoutHierarchy(compressed);
        InstrumentShellWrapper.getInstance().setCompressedLayoutHierarchy(compressed);
        ByteArrayOutputStream os = new ByteArrayOutputStream();
        try {
            AccessibilityNodeInfoDumper.dumpWindowHierarchy(device, os, maxDepth, rootInActive);
            // device.dumpWindowHierarchy(os);
            return os.toString("UTF-8");
        } catch (IOException e) {
            Log.d("dumpWindowHierarchy got IOException: " + e);
        } finally {
            try {
                os.close();
            } catch (IOException e) {
                // ignore
            }
        }

        return null;
    }

    @Override
    public String dumpWindowHierarchy(boolean compressed, int maxDepth, boolean rootInActive,
            int displayId) {
        if (displayId == Display.DEFAULT_DISPLAY) {
            return dumpWindowHierarchy(compressed, maxDepth, rootInActive);
        }
        InstrumentShellWrapper.getInstance().setCompressedLayoutHierarchy(compressed);
        ByteArrayOutputStream os = new ByteArrayOutputStream();
        try {
            AccessibilityNodeInfoDumper.dumpWindowHierarchy(device, os, maxDepth, rootInActive,
                    displayId);
            return os.toString("UTF-8");
        } catch (IOException e) {
            Log.d("dumpWindowHierarchy display " + displayId + " got IOException: " + e);
        } finally {
            try {
                os.close();
            } catch (IOException e) {
                // ignore
            }
        }

        return null;
    }

    /**
     * Take a screenshot of current window and store it as PNG The screenshot is adjusted per screen rotation
     *
     * @param filename where the PNG should be written to
     * @param scale    scale the screenshot down if needed; 1.0f for original size
     * @param quality  quality of the PNG compression; range: 0-100
     * @return the file name of the screenshot. null if failed.
     * @throws NotImplementedException
     */
    @Override
    public String takeScreenshot(String filename, float scale, int quality) throws NotImplementedException {
        File f = new File(mInstrumentation.getTargetContext().getFilesDir(), filename);
        device.takeScreenshot(f, scale, quality);
        if (f.exists()) return f.getAbsolutePath();
        return null;
    }

    @Override
    public String takeScreenshot(float scale, int quality) throws NotImplementedException {
        synchronized (SCREENSHOT_LOCK) {
            Bitmap screenshot = getUiAutomation().takeScreenshot();
            if (screenshot == null) {
                return null;
            }

            Bitmap output = screenshot;
            try {
                float clampedScale = (scale <= 0f || scale > 1f) ? 1.0f : scale;
                if (clampedScale < 1.0f) {
                    int width = Math.max(1, Math.round(screenshot.getWidth() * clampedScale));
                    int height = Math.max(1, Math.round(screenshot.getHeight() * clampedScale));
                    output = Bitmap.createScaledBitmap(screenshot, width, height, true);
                }

                int clampedQuality = Math.max(1, Math.min(quality, 100));
                // Size the base64 buffer conservatively to avoid repeated array copies.
                int estimatedSize = Math.max(8192,
                        Math.min(MAX_BASE64_BUFFER, output.getWidth() * output.getHeight() / 4));
                BufferOutputStream bos = new BufferOutputStream(estimatedSize);
                Base64OutputStream base64os = new Base64OutputStream(bos, Base64.NO_WRAP);
                try {
                    output.compress(Bitmap.CompressFormat.JPEG, clampedQuality, base64os);
                    base64os.flush();
                } finally {
                    base64os.close();
                }
                return new String(bos.buffer(), 0, bos.size(), StandardCharsets.US_ASCII);
            } catch (IOException ioe) {
                Log.e("takeScreenshot error: " + ioe);
                return null;
            } finally {
                if (output != screenshot) {
                    output.recycle();
                }
                screenshot.recycle();
            }
        }
    }

    /**
     * Disables the sensors and freezes the device rotation at its current rotation state, or enable it.
     *
     * @param freeze true to freeze the rotation, false to unfreeze the rotation.
     * @throws RemoteException
     */
    @Override
    public void freezeRotation(boolean freeze) throws RemoteException {
        if (freeze) device.freezeRotation();
        else device.unfreezeRotation();
    }

    /**
     * Simulates orienting the device to the left/right/natural and also freezes rotation by disabling the sensors.
     *
     * @param dir Left or l, Right or r, Natural or n, case insensitive
     * @throws RemoteException
     * @throws NotImplementedException
     */
    @Override
    public void setOrientation(String dir) throws RemoteException, NotImplementedException {
        dir = dir.toLowerCase();
        if ("left".equals(dir) || "l".equals(dir)) device.setOrientationLeft();
        else if ("right".equals(dir) || "r".equals(dir)) device.setOrientationRight();
        else if ("natural".equals(dir) || "n".equals(dir)) device.setOrientationNatural();
    }

    /**
     * Retrieves the text from the last UI traversal event received.
     *
     * @return the text from the last UI traversal event received.
     */
    @Override
    public String getLastTraversedText() {
        return device.getLastTraversedText();
    }

    /**
     * Clears the text from the last UI traversal event.
     */
    @Override
    public void clearLastTraversedText() {
        device.clearLastTraversedText();
    }

    /**
     * Opens the notification shade.
     *
     * @return true if successful, else return false
     * @throws NotImplementedException
     */
    @Override
    public boolean openNotification() throws NotImplementedException {
        return device.openNotification();
    }

    /**
     * Opens the Quick Settings shade.
     *
     * @return true if successful, else return false
     * @throws NotImplementedException
     */
    @Override
    public boolean openQuickSettings() throws NotImplementedException {
        return device.openQuickSettings();
    }

    /**
     * Checks if a specific registered UiWatcher has triggered. See registerWatcher(String, UiWatcher). If a UiWatcher runs and its checkForCondition() call returned true, then the UiWatcher is considered triggered. This is helpful if a watcher is detecting errors from ANR or crash dialogs and the test needs to know if a UiWatcher has been triggered.
     *
     * @param watcherName the name of registered watcher.
     * @return true if triggered else false
     */
    @Override
    public boolean hasWatcherTriggered(String watcherName) {
        return device.hasWatcherTriggered(watcherName);
    }

    /**
     * Checks if any registered UiWatcher have triggered.
     *
     * @return true if any UiWatcher have triggered else false.
     */
    @Override
    public boolean hasAnyWatcherTriggered() {
        return device.hasAnyWatcherTriggered();
    }

    /**
     * Register a ClickUiObjectWatcher
     *
     * @param name       Watcher name
     * @param conditions If all UiObject in the conditions match, the watcher should be triggered.
     * @param target     The target UiObject should be clicked if all conditions match.
     */
    @Override
    public void registerClickUiObjectWatcher(String name, Selector[] conditions, Selector target) {
        synchronized (watchers) {
            if (watchers.contains(name)) {
                device.removeWatcher(name);
                watchers.remove(name);
            }

            UiSelector[] selectors = new UiSelector[conditions.length];
            for (int i = 0; i < conditions.length; i++) {
                selectors[i] = conditions[i].toUiSelector();
            }
            device.registerWatcher(name, new ClickUiObjectWatcher(selectors, target.toUiSelector()));
            watchers.add(name);
        }
    }

    /**
     * Register a PressKeysWatcher
     *
     * @param name       Watcher name
     * @param conditions If all UiObject in the conditions match, the watcher should be triggered.
     * @param keys       All keys will be pressed in sequence.
     */
    @Override
    public void registerPressKeyskWatcher(String name, Selector[] conditions, String[] keys) {
        synchronized (watchers) {
            if (watchers.contains(name)) {
                device.removeWatcher(name);
                watchers.remove(name);
            }

            UiSelector[] selectors = new UiSelector[conditions.length];
            for (int i = 0; i < conditions.length; i++) {
                selectors[i] = conditions[i].toUiSelector();
            }
            device.registerWatcher(name, new PressKeysWatcher(selectors, keys));
            watchers.add(name);
        }
    }

    /**
     * Removes a previously registered UiWatcher.
     *
     * @param name Watcher name
     */
    @Override
    public void removeWatcher(String name) {
        synchronized (watchers) {
            if (watchers.contains(name)) {
                device.removeWatcher(name);
                watchers.remove(name);
            }
        }
    }

    /**
     * Resets a UiWatcher that has been triggered. If a UiWatcher runs and its checkForCondition() call returned true, then the UiWatcher is considered triggered.
     */
    @Override
    public void resetWatcherTriggers() {
        device.resetWatcherTriggers();
    }

    /**
     * Force to run all watchers.
     */
    @Override
    public void runWatchers() {
        device.runWatchers();
    }

    /**
     * Get all registered UiWatchers
     *
     * @return UiWatcher names
     */
    @Override
    public String[] getWatchers() {
        synchronized (watchers) {
            return watchers.toArray(new String[watchers.size()]);
        }
    }

    /**
     * Simulates a short press using key name.
     *
     * @param key possible key name is home, back, left, right, up, down, center, menu, search, enter, delete(or del), recent(recent apps), volume_up, volume_down, volume_mute, camera, power
     * @return true if successful, else return false
     * @throws RemoteException
     */
    @Override
    public boolean pressKey(String key) throws RemoteException {
        boolean result;
        key = key.toLowerCase();
        if ("home".equals(key)) result = device.pressHome();
        else if ("back".equals(key)) result = device.pressBack();
        else if ("left".equals(key)) result = device.pressDPadLeft();
        else if ("right".equals(key)) result = device.pressDPadRight();
        else if ("up".equals(key)) result = device.pressDPadUp();
        else if ("down".equals(key)) result = device.pressDPadDown();
        else if ("center".equals(key)) result = device.pressDPadCenter();
        else if ("menu".equals(key)) result = device.pressMenu();
        else if ("search".equals(key)) result = device.pressSearch();
        else if ("enter".equals(key)) result = device.pressEnter();
        else if ("delete".equals(key) || "del".equals(key)) result = device.pressDelete();
        else if ("recent".equals(key)) result = device.pressRecentApps();
        else if ("volume_up".equals(key)) result = device.pressKeyCode(KeyEvent.KEYCODE_VOLUME_UP);
        else if ("volume_down".equals(key))
            result = device.pressKeyCode(KeyEvent.KEYCODE_VOLUME_DOWN);
        else if ("volume_mute".equals(key))
            result = device.pressKeyCode(KeyEvent.KEYCODE_VOLUME_MUTE);
        else if ("camera".equals(key)) result = device.pressKeyCode(KeyEvent.KEYCODE_CAMERA);
        else result = "power".equals(key) && device.pressKeyCode(KeyEvent.KEYCODE_POWER);

        return result;
    }

    @Override
    public boolean pressKey(String key, int displayId) throws RemoteException {
        if (displayId == Display.DEFAULT_DISPLAY) {
            return pressKey(key);
        }
        int keyCode = keyCodeOf(key);
        if (keyCode < 0) {
            return false;
        }
        Integer targetUid = getKeyTargetUid(displayId);
        if (targetUid == null) {
            return false;
        }
        return device.pressKeyCode(keyCode, 0, displayId, targetUid);
    }

    /**
     * Long presses a key by name on one display.
     *
     * The shell ``input keyevent --longpress`` path used by older clients is
     * not display directed: with an IME open on the main display the key lands
     * there. Injecting the down/up pair ourselves keeps the event on the
     * target display.
     */
    @Override
    public boolean longPressKey(String key, int displayId) {
        int keyCode = keyCodeOf(key);
        if (keyCode < 0) {
            return false;
        }
        Integer targetUid = getKeyTargetUid(displayId);
        if (targetUid == null) {
            return false;
        }
        return device.pressKeyCodeLong(keyCode, 0, displayId, targetUid);
    }

    /**
     * Types text with key events instead of an IME, so an EditText on a virtual
     * display does not request the main display's keyboard.
     *
     * Only characters representable by the virtual keyboard (ASCII/Latin) can
     * be sent. On a secondary display this needs Android 13+ and a resolvable
     * focused app uid; false means the text could not be delivered, but a
     * rejection partway through may have typed a prefix already.
     */
    @Override
    public boolean sendText(String text, int displayId) {
        return device.sendText(text, displayId, getDisplayTargetUid(displayId));
    }

    /**
     * Performs the focused editor's default IME action on one display without
     * switching the global default input method.
     *
     * The default action is injected as an editor key targeted at the
     * display's focused app, so the main display's IME client (and keyboard) is
     * left alone. Key injection cannot carry an arbitrary EditorInfo action
     * code, so only action 0 is accepted; other codes are rejected instead of
     * silently running the field's default action. On Android 13+ the target
     * uid is required: when it cannot be resolved this answers false instead
     * of injecting elsewhere.
     */
    @Override
    public boolean sendAction(int action, int displayId) {
        if (action != 0) {
            Ln.w("sendAction on display " + displayId
                    + " only supports the default editor action (0), got " + action);
            return false;
        }
        Integer targetUid = getKeyTargetUid(displayId);
        if (targetUid == null) {
            return false;
        }
        return device.sendAction(action, displayId, targetUid);
    }

    /**
     * Bounds of the input method window on {@code displayId}.
     *
     * A virtual display normally has no IME window (the platform puts it on the
     * default display), so this returns null there. That is exactly what a
     * caller needs to know before assuming the keyboard covers the UI it reads.
     *
     * @return {left, top, right, bottom}, or null when no IME window exists
     */
    @Override
    public int[] getImeWindow(int displayId) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.R) {
            return null;
        }
        try {
            SparseArray<List<AccessibilityWindowInfo>> allWindows =
                    getUiAutomation().getWindowsOnAllDisplays();
            List<AccessibilityWindowInfo> windows = allWindows.get(displayId);
            if (windows == null) {
                return null;
            }
            for (AccessibilityWindowInfo window : windows) {
                if (window.getType() == AccessibilityWindowInfo.TYPE_INPUT_METHOD) {
                    Rect bounds = new Rect();
                    window.getBoundsInScreen(bounds);
                    return new int[]{bounds.left, bounds.top, bounds.right, bounds.bottom};
                }
            }
        } catch (Throwable t) {
            Ln.w("Cannot read the IME window of display " + displayId, t);
        }
        return null;
    }

    private static int keyCodeOf(String key) {
        switch (key.toLowerCase()) {
            case "home": return KeyEvent.KEYCODE_HOME;
            case "back": return KeyEvent.KEYCODE_BACK;
            case "left": return KeyEvent.KEYCODE_DPAD_LEFT;
            case "right": return KeyEvent.KEYCODE_DPAD_RIGHT;
            case "up": return KeyEvent.KEYCODE_DPAD_UP;
            case "down": return KeyEvent.KEYCODE_DPAD_DOWN;
            case "center": return KeyEvent.KEYCODE_DPAD_CENTER;
            case "menu": return KeyEvent.KEYCODE_MENU;
            case "search": return KeyEvent.KEYCODE_SEARCH;
            case "enter": return KeyEvent.KEYCODE_ENTER;
            case "delete":
            case "del": return KeyEvent.KEYCODE_DEL;
            case "recent": return KeyEvent.KEYCODE_APP_SWITCH;
            case "volume_up": return KeyEvent.KEYCODE_VOLUME_UP;
            case "volume_down": return KeyEvent.KEYCODE_VOLUME_DOWN;
            case "volume_mute": return KeyEvent.KEYCODE_VOLUME_MUTE;
            case "camera": return KeyEvent.KEYCODE_CAMERA;
            case "power": return KeyEvent.KEYCODE_POWER;
            default: return -1;
        }
    }

    /**
     * Sets the IME policy of a display and verifies it with a read-back.
     *
     * Policy HIDE on a virtual display keeps the keyboard off the default
     * display, which also keeps the single global IME client bound to the
     * main screen instead of being stolen by the virtual display's input
     * focus. The read-back is the only proof: some ROMs accept the call but
     * ignore the value, and Android 11 only has shouldShowIme (no HIDE).
     */
    @Override
    public boolean setDisplayImePolicy(int displayId, int policy) {
        if (!DisplayImePolicy.isValid(policy)) {
            Ln.w("Cannot set an unknown display IME policy " + policy
                    + " on display " + displayId);
            return false;
        }
        if (!DisplayImePolicy.isSettable(displayId)) {
            Ln.w("The IME policy of the default display is fixed by the platform");
            return false;
        }
        try {
            // proxy.wrappers.ServiceManager, not the mirror one this file
            // imports for the clipboard.
            proxy.wrappers.WindowManager windowManager =
                    new proxy.wrappers.ServiceManager().newWindowManager();
            if (!windowManager.setDisplayImePolicy(displayId, policy)) {
                return false;
            }
            int readBack = windowManager.getDisplayImePolicy(displayId);
            if (!DisplayImePolicy.verify(policy, readBack)) {
                Ln.w("Display " + displayId + " reports IME policy " + readBack
                        + " after setting " + policy);
                return false;
            }
            int flags = getDisplayFlags(displayId);
            if (flags >= 0 && !DisplayFocusIsolation.isIsolated(flags)) {
                Ln.w("Display " + displayId + " is not focus-isolated (flags 0x"
                        + Integer.toHexString(flags) + "); the IME policy does not "
                        + "stop the display from stealing input focus when an app "
                        + "starts on it. Recreate it with FLAG_TRUSTED | "
                        + "FLAG_OWN_FOCUS | FLAG_STEAL_TOP_FOCUS_DISABLED (Android 14+)");
            }
            return true;
        } catch (Throwable t) {
            // getService throws AssertionError when the window service is
            // unavailable; the caller must hear false, not an RPC crash.
            Ln.w("Cannot set the IME policy of display " + displayId, t);
            return false;
        }
    }

    @Override
    public int getDisplayImePolicy(int displayId) {
        try {
            return new proxy.wrappers.ServiceManager().newWindowManager()
                    .getDisplayImePolicy(displayId);
        } catch (Throwable t) {
            Ln.w("Cannot read the IME policy of display " + displayId, t);
            return DisplayImePolicy.UNKNOWN;
        }
    }

    /**
     * Known virtual display and the internal surface that keeps it awake.
     *
     * A VirtualDisplay created with a null surface starts in STATE_OFF, which
     * stops its apps from resuming and showing an IME. The ImageReader surface
     * is drained continuously on its own thread so composition never stalls,
     * while the client does not need to supply a capture pipeline.
     */
    private static final class VirtualDisplayEntry {
        final int displayId;
        final VirtualDisplay display;
        final Object lock = new Object();
        ImageReader surfaceReader;
        HandlerThread drainThread;
        boolean released;

        VirtualDisplayEntry(int displayId, VirtualDisplay display, ImageReader surfaceReader,
                HandlerThread drainThread) {
            this.displayId = displayId;
            this.display = display;
            this.surfaceReader = surfaceReader;
            this.drainThread = drainThread;
        }
    }

    private static ImageReader newSurfaceReader(HandlerThread thread, int width, int height) {
        ImageReader reader = ImageReader.newInstance(width, height, PixelFormat.RGBA_8888, 2);
        reader.setOnImageAvailableListener(imageReader -> {
            Image image = null;
            try {
                image = imageReader.acquireLatestImage();
            } catch (Throwable ignored) {
                // The reader may be closed while a queued frame event is delivered.
            } finally {
                if (image != null) {
                    image.close();
                }
            }
        }, new Handler(thread.getLooper()));
        return reader;
    }

    private static void closeSurfaceReader(ImageReader reader, HandlerThread thread) {
        try {
            if (reader != null) {
                reader.setOnImageAvailableListener(null, null);
                reader.close();
            }
        } catch (Throwable t) {
            Ln.w("Cannot close the virtual display surface", t);
        } finally {
            if (thread != null) {
                thread.quitSafely();
            }
        }
    }

    private static boolean releaseEntry(int displayId, VirtualDisplayEntry entry) {
        ImageReader reader;
        HandlerThread thread;
        boolean released = false;
        synchronized (entry.lock) {
            if (entry.released) {
                return false;
            }
            entry.released = true;
            reader = entry.surfaceReader;
            thread = entry.drainThread;
            entry.surfaceReader = null;
            entry.drainThread = null;
            try {
                entry.display.release();
                released = true;
            } catch (Throwable t) {
                Ln.w("Cannot release virtual display " + displayId, t);
            }
        }
        closeSurfaceReader(reader, thread);
        return released;
    }

    private DisplayManager getDisplayManager() {
        // DisplayManagerGlobal.createVirtualDisplay sends the context's package
        // name and the system server checks it belongs to the calling uid. The
        // instrumentation's system context reports "android", while the server
        // process runs as shell (2000), so wrap it with the shell package name.
        Context context = new ContextWrapper(mInstrumentation.getContext()) {
            @Override
            public String getPackageName() {
                return "com.android.shell";
            }

            @Override
            public String getOpPackageName() {
                return "com.android.shell";
            }
        };
        try {
            Constructor<DisplayManager> constructor =
                    DisplayManager.class.getDeclaredConstructor(Context.class);
            constructor.setAccessible(true);
            return constructor.newInstance(context);
        } catch (Throwable t) {
            Ln.w("Cannot construct a DisplayManager for virtual displays", t);
            return null;
        }
    }

    /**
     * Resolves densityDpi for creation or resize; 0 auto-scales from the main
     * display the way scrcpy's scaleDpi does.
     */
    private int resolveDensityDpi(int densityDpi, int width, int height) {
        if (densityDpi > 0) {
            return densityDpi;
        }
        int mainWidth = 0;
        int mainHeight = 0;
        int mainDpi = 0;
        try {
            DisplayManager displayManager = getDisplayManager();
            if (displayManager != null) {
                Display mainDisplay = displayManager.getDisplay(Display.DEFAULT_DISPLAY);
                if (mainDisplay != null) {
                    DisplayMetrics metrics = new DisplayMetrics();
                    mainDisplay.getRealMetrics(metrics);
                    mainWidth = metrics.widthPixels;
                    mainHeight = metrics.heightPixels;
                    mainDpi = metrics.densityDpi;
                }
            }
        } catch (Throwable t) {
            Ln.w("Cannot read the main display metrics for virtual display DPI", t);
        }
        return VirtualDisplaySetup.resolveDensityDpi(densityDpi, width, height,
                mainWidth, mainHeight, mainDpi);
    }

    @Override
    public int createVirtualDisplay(String name, int width, int height, int densityDpi,
            int flags, boolean destroyContent, boolean systemDecorations, int imePolicy) {
        if (!VirtualDisplaySetup.isValidName(name)
                || !VirtualDisplaySetup.isValidSize(width, height)
                || !VirtualDisplaySetup.isValidDensityDpi(densityDpi)
                || !VirtualDisplaySetup.isValidFlags(flags)
                || !VirtualDisplaySetup.isValidImePolicy(imePolicy)) {
            Ln.w("Invalid virtual display configuration: name=" + name
                    + ", size=" + width + "x" + height + ", dpi=" + densityDpi
                    + ", flags=0x" + Integer.toHexString(flags)
                    + ", imePolicy=" + imePolicy);
            return -1;
        }
        HandlerThread drainThread = new HandlerThread("u2-virtual-display-surface");
        drainThread.start();
        ImageReader surfaceReader = null;
        VirtualDisplayEntry entry = null;
        try {
            DisplayManager displayManager = getDisplayManager();
            if (displayManager == null) {
                Ln.w("Cannot create virtual display " + name + ": no DisplayManager");
                closeSurfaceReader(null, drainThread);
                return -1;
            }
            int resolvedDpi = resolveDensityDpi(densityDpi, width, height);
            int effectiveFlags = VirtualDisplaySetup.buildFlags(
                    flags, destroyContent, systemDecorations);
            if (VirtualDisplaySetup.requestsUnisolatedOwnFocus(effectiveFlags)) {
                Ln.w("Virtual display " + name + " requests OWN_FOCUS without TRUSTED | "
                        + "STEAL_TOP_FOCUS_DISABLED; it can steal input focus and the "
                        + "main screen's IME session when an app starts on it");
            }
            surfaceReader = newSurfaceReader(drainThread, width, height);
            VirtualDisplay display = displayManager.createVirtualDisplay(
                    name, width, height, resolvedDpi, surfaceReader.getSurface(), effectiveFlags);
            if (display == null || display.getDisplay() == null) {
                Ln.w("DisplayManager refused to create virtual display " + name);
                if (display != null) {
                    display.release();
                }
                closeSurfaceReader(surfaceReader, drainThread);
                return -1;
            }
            int displayId = display.getDisplay().getDisplayId();
            if (displayId == Display.DEFAULT_DISPLAY) {
                Ln.w("Virtual display " + name + " got the default display id");
                display.release();
                closeSurfaceReader(surfaceReader, drainThread);
                return -1;
            }
            entry = new VirtualDisplayEntry(displayId, display, surfaceReader, drainThread);
            VirtualDisplayEntry previous = virtualDisplays.put(displayId, entry);
            if (previous != null) {
                Ln.w("Replacing stale virtual display " + displayId);
                releaseEntry(displayId, previous);
            }
            if (imePolicy != VirtualDisplaySetup.NO_IME_POLICY
                    && !setDisplayImePolicy(displayId, imePolicy)) {
                Ln.w("Cannot apply IME policy " + imePolicy
                        + " to virtual display " + displayId + "; releasing it");
                releaseVirtualDisplay(displayId);
                return -1;
            }
            return displayId;
        } catch (Throwable t) {
            Ln.w("Cannot create virtual display " + name, t);
            if (entry != null) {
                virtualDisplays.remove(entry.displayId, entry);
                releaseEntry(entry.displayId, entry);
            } else {
                closeSurfaceReader(surfaceReader, drainThread);
            }
            return -1;
        }
    }

    @Override
    public boolean resizeVirtualDisplay(int displayId, int width, int height, int densityDpi) {
        if (!VirtualDisplaySetup.isValidSize(width, height)
                || !VirtualDisplaySetup.isValidDensityDpi(densityDpi)) {
            return false;
        }
        VirtualDisplayEntry entry = virtualDisplays.get(displayId);
        if (entry == null) {
            return false;
        }
        int resolvedDpi = resolveDensityDpi(densityDpi, width, height);
        HandlerThread drainThread = new HandlerThread("u2-virtual-display-surface");
        drainThread.start();
        ImageReader surfaceReader = null;
        try {
            surfaceReader = newSurfaceReader(drainThread, width, height);
        } catch (Throwable t) {
            Ln.w("Cannot prepare the surface for virtual display " + displayId, t);
            closeSurfaceReader(surfaceReader, drainThread);
            return false;
        }

        ImageReader oldReader;
        HandlerThread oldThread;
        synchronized (entry.lock) {
            // Release may have removed and released the entry while the new
            // surface was being allocated.
            if (entry.released || virtualDisplays.get(displayId) != entry) {
                closeSurfaceReader(surfaceReader, drainThread);
                return false;
            }
            oldReader = entry.surfaceReader;
            oldThread = entry.drainThread;
            boolean surfaceAttached = false;
            try {
                // Attach first so a failed setSurface leaves the display at its
                // previous size and surface.
                entry.display.setSurface(surfaceReader.getSurface());
                surfaceAttached = true;
                entry.display.resize(width, height, resolvedDpi);
            } catch (Throwable t) {
                if (surfaceAttached) {
                    try {
                        entry.display.setSurface(oldReader.getSurface());
                    } catch (Throwable restoreError) {
                        Ln.w("Cannot restore the surface of virtual display " + displayId,
                                restoreError);
                    }
                }
                Ln.w("Cannot resize virtual display " + displayId, t);
                closeSurfaceReader(surfaceReader, drainThread);
                return false;
            }
            entry.surfaceReader = surfaceReader;
            entry.drainThread = drainThread;
        }
        closeSurfaceReader(oldReader, oldThread);
        return true;
    }

    @Override
    public boolean setVirtualDisplayRotation(int displayId, int rotation) {
        if (!VirtualDisplaySetup.isValidRotation(rotation)) {
            return false;
        }
        VirtualDisplayEntry entry = virtualDisplays.get(displayId);
        if (entry == null) {
            return false;
        }
        synchronized (entry.lock) {
            if (entry.released || virtualDisplays.get(displayId) != entry) {
                return false;
            }
            try {
                // VirtualDisplay.setRotation is public from Android 16 (API 36);
                // older releases do not expose a per-display setter.
                Method method = VirtualDisplay.class.getMethod("setRotation", int.class);
                method.invoke(entry.display, rotation);
            } catch (NoSuchMethodException e) {
                Ln.w("VirtualDisplay.setRotation is not supported on Android "
                        + Build.VERSION.SDK_INT);
                return false;
            } catch (Throwable t) {
                Ln.w("Cannot set the rotation of virtual display " + displayId
                        + " to " + rotation, t);
                return false;
            }
            // setRotation returns without changing anything when the platform
            // feature flag is disabled or the display rotation is fixed.
            Display display = entry.display.getDisplay();
            int actualRotation = display != null ? display.getRotation() : -1;
            if (actualRotation != rotation) {
                Ln.w("Virtual display " + displayId + " rotation stayed "
                        + actualRotation + " instead of " + rotation
                        + "; the platform rejected or disabled it");
                return false;
            }
            return true;
        }
    }

    @Override
    public boolean releaseVirtualDisplay(int displayId) {
        VirtualDisplayEntry entry = virtualDisplays.remove(displayId);
        if (entry == null) {
            return false;
        }
        return releaseEntry(displayId, entry);
    }

    /**
     * Uid for a directed key on {@code displayId}, or null when the key must
     * not be injected.
     *
     * Android 13+ can only keep a secondary display's key away from the main
     * display when the focused app uid is known. Returning null makes the RPC
     * answer false instead of injecting an untargeted event that could reach
     * the main display's IME. Older systems have no targeted path, so they keep
     * the display-id injection.
     */
    private Integer getKeyTargetUid(int displayId) {
        int targetUid = getDisplayTargetUid(displayId);
        if (targetUid < 0
                && DisplayWindowTarget.needsTargetUid(displayId, Build.VERSION.SDK_INT)) {
            Ln.d("No focused app uid on display " + displayId + "; key not injected");
            return null;
        }
        return targetUid;
    }

    /**
     * Uid of the app whose window is focused on {@code displayId}, or -1.
     *
     * Android 13's targeted injectInputEvent needs it: an event is only
     * delivered when the focused window belongs to that uid, which is what
     * keeps a secondary display's keys away from the main display's IME.
     */
    private int getDisplayTargetUid(int displayId) {
        if (displayId == Display.DEFAULT_DISPLAY
                || Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU) {
            return -1;
        }
        try {
            SparseArray<List<AccessibilityWindowInfo>> allWindows =
                    getUiAutomation().getWindowsOnAllDisplays();
            List<AccessibilityWindowInfo> windows = allWindows.get(displayId);
            if (windows == null) {
                return -1;
            }
            List<DisplayWindowTarget.Window> candidates = new ArrayList<>(windows.size());
            for (int index = 0; index < windows.size(); index++) {
                AccessibilityWindowInfo window = windows.get(index);
                candidates.add(new DisplayWindowTarget.Window(
                        index, window.getType(), window.isFocused()));
            }
            DisplayWindowTarget.Window target = DisplayWindowTarget.select(candidates);
            if (target == null) {
                return -1;
            }
            AccessibilityNodeInfo root = windows.get(target.index).getRoot();
            if (root == null) {
                return -1;
            }
            try {
                if (root.getPackageName() == null) {
                    return -1;
                }
                String packageName = root.getPackageName().toString();
                return mInstrumentation.getContext().getPackageManager()
                        .getApplicationInfo(packageName, 0).uid;
            } finally {
                // recycle() is deprecated and a no-op from API 33 on.
                if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU) {
                    root.recycle();
                }
            }
        } catch (Throwable t) {
            Ln.d("Cannot resolve the focused uid of display " + displayId + ": "
                    + t.getClass().getSimpleName());
            return -1;
        }
    }

    /**
     * Simulates a short press using a key code. See KeyEvent.
     *
     * @param keyCode the key code of the event.
     * @return true if successful, else return false
     */
    @Override
    public boolean pressKeyCode(int keyCode) {
        return device.pressKeyCode(keyCode);
    }

    /**
     * Simulates a short press using a key code. See KeyEvent.
     *
     * @param keyCode   the key code of the event.
     * @param metaState an integer in which each bit set to 1 represents a pressed meta key
     * @return true if successful, else return false
     */
    @Override
    public boolean pressKeyCode(int keyCode, int metaState) {
        return device.pressKeyCode(keyCode, metaState);
    }

    @Override
    public boolean pressKeyCode(int keyCode, int metaState, int displayId) {
        Integer targetUid = getKeyTargetUid(displayId);
        if (targetUid == null) {
            return false;
        }
        return device.pressKeyCode(keyCode, metaState, displayId, targetUid);
    }

    @Override
    public boolean longPressKeyCode(int keyCode, int displayId) {
        Integer targetUid = getKeyTargetUid(displayId);
        if (targetUid == null) {
            return false;
        }
        return device.pressKeyCodeLong(keyCode, 0, displayId, targetUid);
    }

    /**
     * This method simulates pressing the power button if the screen is OFF else it does nothing if the screen is already ON. If the screen was OFF and it just got turned ON, this method will insert a 500ms delay to allow the device time to wake up and accept input.
     *
     * @throws RemoteException
     */
    @Override
    public void wakeUp() throws RemoteException {
        device.wakeUp();
    }

    /**
     * This method simply presses the power button if the screen is ON else it does nothing if the screen is already OFF.
     *
     * @throws RemoteException
     */
    @Override
    public void sleep() throws RemoteException {
        device.sleep();
    }

    /**
     * Checks the power manager if the screen is ON.
     *
     * @return true if the screen is ON else false
     * @throws RemoteException
     */
    @Override
    public boolean isScreenOn() throws RemoteException {
        return device.isScreenOn();
    }

    /**
     * Waits for the current application to idle.
     *
     * @param timeout in milliseconds
     */
    @Override
    public void waitForIdle(long timeout) {
        device.waitForIdle(timeout);
    }

    /**
     * Waits for a window content update event to occur. If a package name for the window is specified, but the current window does not have the same package name, the function returns immediately.
     *
     * @param packageName the specified window package name (can be null). If null, a window update from any front-end window will end the wait.
     * @param timeout     the timeout for the wait
     * @return true if a window update occurred, false if timeout has elapsed or if the current window does not have the specified package name
     */
    @Override
    public boolean waitForWindowUpdate(String packageName, long timeout) {
        return device.waitForWindowUpdate(packageName, timeout);
    }

    /**
     * Clears the existing text contents in an editable field. The UiSelector of this object must reference a UI element that is editable. When you call this method, the method first sets focus at the start edge of the field. The method then simulates a long-press to select the existing text, and deletes the selected text. If a "Select-All" option is displayed, the method will automatically attempt to use it to ensure full text selection. Note that it is possible that not all the text in the field is selected; for example, if the text contains separators such as spaces, slashes, at symbol etc. Also, not all editable fields support the long-press functionality.
     *
     * @param obj the selector of the UiObject.
     * @throws UiObjectNotFoundException
     */
    @Override
    public void clearTextField(Selector obj) throws UiObjectNotFoundException {
        try {
            obj.toUiObject2().clear();
        } catch (NullPointerException | StaleObjectException e) {
            findObject(obj).clearTextField();
        }

    }

    /**
     * Reads the text property of the UI element
     *
     * @param obj the selector of the UiObject.
     * @return text value of the current node represented by this UiObject
     * @throws UiObjectNotFoundException
     */
    @Override
    public String getText(Selector obj) throws UiObjectNotFoundException {
        if (obj.toUiObject2() == null) {
            return findObject(obj).getText();
        } else {
            return obj.toUiObject2().getText();
        }
    }

    /**
     * Sets the text in an editable field, after clearing the field's content.
     * The UiSelector selector of this object must reference a UI element that
     * is editable. ACTION_SET_TEXT does not need focus, so the node is not
     * clicked: clicking a field on a secondary display requests input focus
     * and steals the main display's active IME session (dismissing its
     * keyboard). The default display keeps the historical focus click.
     *
     * @param obj  the selector of the UiObject.
     * @param text string to set
     * @return true if operation is successful
     * @throws UiObjectNotFoundException
     */
    @Override
    public boolean setText(Selector obj, String text) throws UiObjectNotFoundException {
        try {
            final UiObject2 obj2 = obj.toUiObject2();
            if (obj2 == null) {
                return findObject(obj).setText(text);
            }
            return DisplayTextSetter.setText(obj.getDisplayId(), new DisplayTextSetter.Node() {
                @Override
                public void click() {
                    obj2.click();
                }

                @Override
                public void setText(String value) {
                    obj2.setText(value);
                }
            }, text);
        } catch (NullPointerException | StaleObjectException e) {
            return findObject(obj).setText(text);
        }
    }

    /**
     * Performs a click at the center of the visible bounds of the UI element represented by this UiObject.
     *
     * @param obj the target ui object.
     * @return true id successful else false
     * @throws UiObjectNotFoundException
     */
    @Override
    public boolean click(Selector obj) throws UiObjectNotFoundException {
        if (obj.toUiObject2() == null) {
            return findObject(obj).click();
        } else {
            obj.toUiObject2().click();
            return true;
        }
    }

    /**
     * Clicks the bottom and right corner or top and left corner of the UI element
     *
     * @param obj    the target ui object.
     * @param corner "br"/"bottomright" means BottomRight, "tl"/"topleft" means TopLeft, "center" means Center.
     * @return true on success
     * @throws UiObjectNotFoundException
     */
    @Override
    public boolean click(Selector obj, String corner) throws UiObjectNotFoundException {
        return click(findObject(obj), corner);
    }

    private boolean click(UiObject obj, String corner) throws UiObjectNotFoundException {
        if (corner == null) corner = "center";
        corner = corner.toLowerCase();
        if ("br".equals(corner) || "bottomright".equals(corner)) return obj.clickBottomRight();
        else if ("tl".equals(corner) || "topleft".equals(corner)) return obj.clickTopLeft();
        else if ("c".equals(corner) || "center".equals(corner)) return obj.click();
        return false;
    }

    /**
     * Performs a click at the center of the visible bounds of the UI element represented by this UiObject and waits for window transitions. This method differ from click() only in that this method waits for a a new window transition as a result of the click. Some examples of a window transition:
     * - launching a new activity
     * - bringing up a pop-up menu
     * - bringing up a dialog
     *
     * @param obj     the target ui object.
     * @param timeout timeout before giving up on waiting for a new window
     * @return true if the event was triggered, else false
     * @throws UiObjectNotFoundException
     */
    @Override
    public boolean clickAndWaitForNewWindow(Selector obj, long timeout) throws UiObjectNotFoundException {
        if (obj.toUiObject2() == null) {
            return findObject(obj).clickAndWaitForNewWindow(timeout);
        } else {
            return obj.toUiObject2().clickAndWait(Until.newWindow(), timeout);
        }
    }

    /**
     * Long clicks the center of the visible bounds of the UI element
     *
     * @param obj the target ui object.
     * @return true if operation was successful
     * @throws UiObjectNotFoundException
     */
    @Override
    public boolean longClick(Selector obj) throws UiObjectNotFoundException {
        if (obj.toUiObject2() == null) {
            return findObject(obj).longClick();
        } else {
            obj.toUiObject2().longClick();
            return true;
        }
    }

    /**
     * Long clicks bottom and right corner of the UI element
     *
     * @param obj    the target ui object.
     * @param corner "br"/"bottomright" means BottomRight, "tl"/"topleft" means TopLeft, "center" means Center.
     * @return true if operation was successful
     * @throws UiObjectNotFoundException
     */
    @Override
    public boolean longClick(Selector obj, String corner) throws UiObjectNotFoundException {
        return longClick(findObject(obj), corner);
    }

    private boolean longClick(UiObject obj, String corner) throws UiObjectNotFoundException {
        if (corner == null) corner = "center";

        corner = corner.toLowerCase();
        if ("br".equals(corner) || "bottomright".equals(corner)) return obj.longClickBottomRight();
        else if ("tl".equals(corner) || "topleft".equals(corner)) return obj.longClickTopLeft();
        else if ("c".equals(corner) || "center".equals(corner)) return obj.longClick();

        return false;
    }

    /**
     * Drags this object to a destination UiObject. The number of steps specified in your input parameter can influence the drag speed, and varying speeds may impact the results. Consider evaluating different speeds when using this method in your tests.
     *
     * @param obj     the ui object to be dragged.
     * @param destObj the ui object to be dragged to.
     * @param steps   usually 40 steps. You can increase or decrease the steps to change the speed.
     * @return true if successful
     * @throws UiObjectNotFoundException
     * @throws NotImplementedException
     */
    @Override
    public boolean dragTo(Selector obj, Selector destObj, int steps) throws UiObjectNotFoundException, NotImplementedException {
        return dragTo(findObject(obj), destObj, steps);
    }

    private boolean dragTo(UiObject obj, Selector destObj, int steps) throws UiObjectNotFoundException, NotImplementedException {
        return obj.dragTo(findObject(destObj), steps);
    }

    /**
     * Drags this object to arbitrary coordinates. The number of steps specified in your input parameter can influence the drag speed, and varying speeds may impact the results. Consider evaluating different speeds when using this method in your tests.
     *
     * @param obj   the ui object to be dragged.
     * @param destX the X-axis coordinate of destination.
     * @param destY the Y-axis coordinate of destination.
     * @param steps usually 40 steps. You can increase or decrease the steps to change the speed.
     * @return true if successful
     * @throws UiObjectNotFoundException
     * @throws NotImplementedException
     */
    @Override
    public boolean dragTo(Selector obj, int destX, int destY, int steps) throws UiObjectNotFoundException, NotImplementedException {
        return dragTo(findObject(obj), destX, destY, steps);
    }

    private boolean dragTo(UiObject obj, int destX, int destY, int steps) throws UiObjectNotFoundException, NotImplementedException {
        return obj.dragTo(destX, destY, steps);
    }

    /**
     * Check if view exists. This methods performs a waitForExists(long) with zero timeout. This basically returns immediately whether the view represented by this UiObject exists or not.
     *
     * @param obj the ui object.
     * @return true if the view represented by this UiObject does exist
     */
    @Override
    public boolean exist(Selector obj) {
        if (obj.getChildOrSibling().length == 0
                && (obj.getMask() & (Selector.MASK_INDEX | Selector.MASK_INSTANCE)) == 0) {
            return device.hasObject(obj.toBySelector(), obj.getDisplayId());
        }
        // BySelector is missing the conversion for index and instance.
        // UiSelector is fine
        // see
        // https://developer.android.com/reference/androidx/test/uiautomator/BySelector
        // https://developer.android.com/reference/androidx/test/uiautomator/UiSelector
        // ref https://github.com/openatx/uiautomator2/issues/778
        return findObject(obj).exists();
    }

    /**
     * Get the object info.
     *
     * @param obj the target ui object.
     * @return object info.
     * @throws UiObjectNotFoundException
     */
    @Override
    public ObjInfo objInfo(Selector obj) throws UiObjectNotFoundException {
        final UiObject2 obj2 = obj.toUiObject2();
        if (obj2 != null) {
            return ObjInfo.getObjInfo(obj2);
        }
        return ObjInfo.getObjInfo(findObject(obj));
    }

    /**
     * Get the count of the UiObject instances by the selector
     *
     * @param obj the selector of the ui object
     * @return the count of instances.
     */
    @Override
    public int count(Selector obj) {
        if ((obj.deepSelector().getMask() & Selector.MASK_INSTANCE) > 0) {
            if (findObject(obj).exists()) return 1;
            else return 0;
        } else {
            UiSelector sel = obj.toUiSelector();
            if (!device.findObject(sel, obj.getDisplayId()).exists()) return 0;
            int low = 1;
            int high = 2;

            // Note: can not use `sel = sel.instance(high -1)`
            // because this will change first selector in chain not last.
            sel = obj.toUiSelector(high - 1);
            while (device.findObject(sel, obj.getDisplayId()).exists()) {
                low = high;
                high = high * 2;
                sel = obj.toUiSelector(high - 1);
            }
            while (high > low + 1) {
                int mid = (low + high) / 2;
                sel = obj.toUiSelector(mid - 1);
                if (device.findObject(sel, obj.getDisplayId()).exists()) low = mid;
                else high = mid;
            }
            return low;
        }
    }

    /**
     * Get the info of all instance by the selector.
     *
     * @param obj the selector of ui object.
     * @return array of object info.
     */
    @Override
    public ObjInfo[] objInfoOfAllInstances(Selector obj) {
        // Clear cache to prevent caching issues during list view reuse
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            uiAutomation.clearCache();
        }
        int total = count(obj);
        ObjInfo objs[] = new ObjInfo[total];
        if ((obj.getMask() & Selector.MASK_INSTANCE) > 0 && total > 0) {
            try {
                objs[0] = objInfo(obj);
            } catch (UiObjectNotFoundException e) {
            }
        } else {
            UiSelector sel = obj.toUiSelector();
            for (int i = 0; i < total; i++) {
                try {
                    objs[i] = ObjInfo.getObjInfo(sel.instance(i), obj.getDisplayId());
                } catch (UiObjectNotFoundException e) {
                }
            }
        }
        return objs;
    }

    /**
     * Generates a two-pointer gesture with arbitrary starting and ending points.
     *
     * @param obj         the target ui object. ??
     * @param startPoint1 start point of pointer 1
     * @param startPoint2 start point of pointer 2
     * @param endPoint1   end point of pointer 1
     * @param endPoint2   end point of pointer 2
     * @param steps       the number of steps for the gesture. Steps are injected about 5 milliseconds apart, so 100 steps may take around 0.5 seconds to complete.
     * @return true if all touch events for this gesture are injected successfully, false otherwise
     * @throws UiObjectNotFoundException
     */
    @Override
    public boolean gesture(Selector obj, Point startPoint1, Point startPoint2, Point endPoint1, Point endPoint2, int steps) throws UiObjectNotFoundException, NotImplementedException {
        return gesture(findObject(obj), startPoint1, startPoint2, endPoint1, endPoint2, steps);
    }

    private boolean gesture(UiObject obj, Point startPoint1, Point startPoint2, Point endPoint1, Point endPoint2, int steps) throws UiObjectNotFoundException, NotImplementedException {
        return obj.performTwoPointerGesture(startPoint1.toPoint(), startPoint2.toPoint(), endPoint1.toPoint(), endPoint2.toPoint(), steps);
    }

    /**
     * Performs a two-pointer gesture, where each pointer moves diagonally toward the other, from the edges to the center of this UiObject .
     *
     * @param obj     the target ui object.
     * @param percent percentage of the object's diagonal length for the pinch gesture
     * @param steps   the number of steps for the gesture. Steps are injected about 5 milliseconds apart, so 100 steps may take around 0.5 seconds to complete.
     * @return true if all touch events for this gesture are injected successfully, false otherwise
     * @throws UiObjectNotFoundException
     * @throws NotImplementedException
     */
    @Override
    public boolean pinchIn(Selector obj, int percent, int steps) throws UiObjectNotFoundException, NotImplementedException {
        return pinchIn(findObject(obj), percent, steps);
    }

    private boolean pinchIn(UiObject obj, int percent, int steps) throws UiObjectNotFoundException, NotImplementedException {
        return obj.pinchIn(percent, steps);
    }

    /**
     * Performs a two-pointer gesture, where each pointer moves diagonally opposite across the other, from the center out towards the edges of the this UiObject.
     *
     * @param obj     the target ui object.
     * @param percent percentage of the object's diagonal length for the pinch gesture
     * @param steps   the number of steps for the gesture. Steps are injected about 5 milliseconds apart, so 100 steps may take around 0.5 seconds to complete.
     * @return true if all touch events for this gesture are injected successfully, false otherwise
     * @throws UiObjectNotFoundException
     * @throws NotImplementedException
     */
    @Override
    public boolean pinchOut(Selector obj, int percent, int steps) throws UiObjectNotFoundException, NotImplementedException {
        return pinchOut(findObject(obj), percent, steps);
    }

    private boolean pinchOut(UiObject obj, int percent, int steps) throws UiObjectNotFoundException, NotImplementedException {
        return obj.pinchOut(percent, steps);
    }

    /**
     * Performs the swipe up/down/left/right action on the UiObject
     *
     * @param obj   the target ui object.
     * @param dir   "u"/"up", "d"/"down", "l"/"left", "r"/"right"
     * @param steps indicates the number of injected move steps into the system. Steps are injected about 5ms apart. So a 100 steps may take about 1/2 second to complete.
     * @return true of successful
     * @throws UiObjectNotFoundException
     */
    @Override
    public boolean swipe(Selector obj, String dir, int steps) throws UiObjectNotFoundException {
        return swipe(findObject(obj), dir, steps);
    }

    private boolean swipe(UiObject item, String dir, int steps) throws UiObjectNotFoundException {
        dir = dir.toLowerCase();
        boolean result = false;
        if ("u".equals(dir) || "up".equals(dir)) result = item.swipeUp(steps);
        else if ("d".equals(dir) || "down".equals(dir)) result = item.swipeDown(steps);
        else if ("l".equals(dir) || "left".equals(dir)) result = item.swipeLeft(steps);
        else if ("r".equals(dir) || "right".equals(dir)) result = item.swipeRight(steps);
        return result;
    }

    /**
     * Performs the swipe up/down/left/right action on the UiObject
     *
     * @param obj     the target ui object.
     * @param dir     "u"/"up", "d"/"down", "l"/"left", "r"/"right"
     * @param percent expect value: percent >= 0.0F && percent <= 1.0F,The length of the swipe as a percentage of this object's size.
     * @param steps   indicates the number of injected move steps into the system. Steps are injected about 5ms apart. So a 100 steps may take about 1/2 second to complete.
     * @return true of successful
     * @throws UiObjectNotFoundException
     */
    @Override
    public boolean swipe(Selector obj, String dir, float percent, int steps) throws UiObjectNotFoundException {
        if (obj.toUiObject2() == null) {
            return swipe(findObject(obj), dir, steps);
        }
        return swipe(obj.toUiObject2(), dir, percent, steps);
    }

    private boolean swipe(UiObject2 item, String dir, float percent, int steps) throws UiObjectNotFoundException {
        dir = dir.toLowerCase();
        if ("u".equals(dir) || "up".equals(dir)) item.swipe(Direction.UP, percent, steps);
        else if ("d".equals(dir) || "down".equals(dir)) item.swipe(Direction.DOWN, percent, steps);
        else if ("l".equals(dir) || "left".equals(dir)) item.swipe(Direction.LEFT, percent, steps);
        else if ("r".equals(dir) || "right".equals(dir))
            item.swipe(Direction.RIGHT, percent, steps);
        return true;
    }

    /**
     * Waits a specified length of time for a view to become visible. This method waits until the view becomes visible on the display, or until the timeout has elapsed. You can use this method in situations where the content that you want to select is not immediately displayed.
     *
     * @param obj     the target ui object
     * @param timeout time to wait (in milliseconds)
     * @return true if the view is displayed, else false if timeout elapsed while waiting
     */
    @Override
    public boolean waitForExists(Selector obj, long timeout) {
        try {
            if (obj.getChildOrSibling().length == 0 && obj.checkBySelectorNull(obj) == false)
                return device.wait(Until.hasObject(obj.toBySelector()), timeout);
        } catch (ClassCastException e) {
            Log.d("waitForExists got ClassCastException " + e);
            // Hotfix because of https://github.com/openatx/uiautomator2/issues/140
        }
        // https://developer.android.com/reference/android/support/test/uiautomator/UiObject#waitforexists
        return findObject(obj).waitForExists(timeout);
    }

    /**
     * Waits a specified length of time for a view to become undetectable. This method waits until a view is no longer matchable, or until the timeout has elapsed. A view becomes undetectable when the UiSelector of the object is unable to find a match because the element has either changed its state or is no longer displayed. You can use this method when attempting to wait for some long operation to compete, such as downloading a large file or connecting to a remote server.
     *
     * @param obj     the target ui object
     * @param timeout time to wait (in milliseconds)
     * @return true if the element is gone before timeout elapsed, else false if timeout elapsed but a matching element is still found.
     */
    @Override
    public boolean waitUntilGone(Selector obj, long timeout) {
        try {
            if (obj.getChildOrSibling().length == 0 && obj.checkBySelectorNull(obj) == false)
                return device.wait(Until.gone(obj.toBySelector()), timeout);
        } catch (ClassCastException e) {
            Log.d("waitUntilGone got ClassCastException " + e);
        }
        return findObject(obj).waitUntilGone(timeout);
    }

    /**
     * Performs a backwards fling action with the default number of fling steps (5). If the swipe direction is set to vertical, then the swipe will be performed from top to bottom. If the swipe direction is set to horizontal, then the swipes will be performed from left to right. Make sure to take into account devices configured with right-to-left languages like Arabic and Hebrew.
     *
     * @param obj        the selector of the scrollable object
     * @param isVertical vertical or horizontal
     * @return true if scrolled, and false if can't scroll anymore
     * @throws UiObjectNotFoundException
     */
    @Override
    public boolean flingBackward(Selector obj, boolean isVertical) throws UiObjectNotFoundException {
        UiScrollable scrollable = new UiScrollable(obj.toUiSelector());
        if (isVertical) scrollable.setAsVerticalList();
        else scrollable.setAsHorizontalList();
        return scrollable.flingBackward();
    }

    /**
     * Performs a forward fling with the default number of fling steps (5). If the swipe direction is set to vertical, then the swipes will be performed from bottom to top. If the swipe direction is set to horizontal, then the swipes will be performed from right to left. Make sure to take into account devices configured with right-to-left languages like Arabic and Hebrew.
     *
     * @param obj        the selector of the scrollable object
     * @param isVertical vertical or horizontal
     * @return true if scrolled, and false if can't scroll anymore
     * @throws UiObjectNotFoundException
     */
    @Override
    public boolean flingForward(Selector obj, boolean isVertical) throws UiObjectNotFoundException {
        UiScrollable scrollable = new UiScrollable(obj.toUiSelector());
        if (isVertical) scrollable.setAsVerticalList();
        else scrollable.setAsHorizontalList();
        return scrollable.flingForward();
    }

    /**
     * Performs a fling gesture to reach the beginning of a scrollable layout element. The beginning can be at the top-most edge in the case of vertical controls, or the left-most edge for horizontal controls. Make sure to take into account devices configured with right-to-left languages like Arabic and Hebrew.
     *
     * @param obj        the selector of the scrollable object
     * @param isVertical vertical or horizontal
     * @param maxSwipes  max swipes to achieve beginning.
     * @return true on scrolled, else false
     * @throws UiObjectNotFoundException
     */
    @Override
    public boolean flingToBeginning(Selector obj, boolean isVertical, int maxSwipes) throws UiObjectNotFoundException {
        UiScrollable scrollable = new UiScrollable(obj.toUiSelector());
        if (isVertical) scrollable.setAsVerticalList();
        else scrollable.setAsHorizontalList();
        return scrollable.flingToBeginning(maxSwipes);
    }

    /**
     * Performs a fling gesture to reach the end of a scrollable layout element. The end can be at the bottom-most edge in the case of vertical controls, or the right-most edge for horizontal controls. Make sure to take into account devices configured with right-to-left languages like Arabic and Hebrew.
     *
     * @param obj        the selector of the scrollable object
     * @param isVertical vertical or horizontal
     * @param maxSwipes  max swipes to achieve end.
     * @return true on scrolled, else false
     * @throws UiObjectNotFoundException
     */
    @Override
    public boolean flingToEnd(Selector obj, boolean isVertical, int maxSwipes) throws UiObjectNotFoundException {
        UiScrollable scrollable = new UiScrollable(obj.toUiSelector());
        if (isVertical) scrollable.setAsVerticalList();
        else scrollable.setAsHorizontalList();
        return scrollable.flingToEnd(maxSwipes);
    }

    /**
     * Performs a backward scroll. If the swipe direction is set to vertical, then the swipes will be performed from top to bottom. If the swipe direction is set to horizontal, then the swipes will be performed from left to right. Make sure to take into account devices configured with right-to-left languages like Arabic and Hebrew.
     *
     * @param obj        the selector of the scrollable object
     * @param isVertical vertical or horizontal
     * @param steps      number of steps. Use this to control the speed of the scroll action.
     * @return true if scrolled, false if can't scroll anymore
     * @throws UiObjectNotFoundException
     */
    @Override
    public boolean scrollBackward(Selector obj, boolean isVertical, int steps) throws UiObjectNotFoundException {
        UiScrollable scrollable = new UiScrollable(obj.toUiSelector());
        if (isVertical) scrollable.setAsVerticalList();
        else scrollable.setAsHorizontalList();
        return scrollable.scrollBackward(steps);
    }

    /**
     * Performs a forward scroll with the default number of scroll steps (55). If the swipe direction is set to vertical, then the swipes will be performed from bottom to top. If the swipe direction is set to horizontal, then the swipes will be performed from right to left. Make sure to take into account devices configured with right-to-left languages like Arabic and Hebrew.
     *
     * @param obj        the selector of the scrollable object
     * @param isVertical vertical or horizontal
     * @param steps      number of steps. Use this to control the speed of the scroll action.
     * @return true on scrolled, else false
     * @throws UiObjectNotFoundException
     */
    @Override
    public boolean scrollForward(Selector obj, boolean isVertical, int steps) throws UiObjectNotFoundException {
        UiScrollable scrollable = new UiScrollable(obj.toUiSelector());
        if (isVertical) scrollable.setAsVerticalList();
        else scrollable.setAsHorizontalList();
        return scrollable.scrollForward(steps);
    }

    /**
     * Scrolls to the beginning of a scrollable layout element. The beginning can be at the top-most edge in the case of vertical controls, or the left-most edge for horizontal controls. Make sure to take into account devices configured with right-to-left languages like Arabic and Hebrew.
     *
     * @param obj        the selector of the scrollable object
     * @param isVertical vertical or horizontal
     * @param maxSwipes  max swipes to be performed.
     * @param steps      use steps to control the speed, so that it may be a scroll, or fling
     * @return true on scrolled else false
     * @throws UiObjectNotFoundException
     */
    @Override
    public boolean scrollToBeginning(Selector obj, boolean isVertical, int maxSwipes, int steps) throws UiObjectNotFoundException {
        UiScrollable scrollable = new UiScrollable(obj.toUiSelector());
        if (isVertical) scrollable.setAsVerticalList();
        else scrollable.setAsHorizontalList();
        return scrollable.scrollToBeginning(maxSwipes, steps);
    }

    /**
     * Scrolls to the end of a scrollable layout element. The end can be at the bottom-most edge in the case of vertical controls, or the right-most edge for horizontal controls. Make sure to take into account devices configured with right-to-left languages like Arabic and Hebrew.
     *
     * @param obj        the selector of the scrollable object
     * @param isVertical vertical or horizontal
     * @param maxSwipes  max swipes to be performed.
     * @param steps      use steps to control the speed, so that it may be a scroll, or fling
     * @return true on scrolled, else false
     * @throws UiObjectNotFoundException
     */
    @Override
    public boolean scrollToEnd(Selector obj, boolean isVertical, int maxSwipes, int steps) throws UiObjectNotFoundException {
        UiScrollable scrollable = new UiScrollable(obj.toUiSelector());
        if (isVertical) scrollable.setAsVerticalList();
        else scrollable.setAsHorizontalList();
        return scrollable.scrollToEnd(maxSwipes, steps);
    }

    /**
     * Perform a scroll forward action to move through the scrollable layout element until a visible item that matches the selector is found.
     *
     * @param obj        the selector of the scrollable object
     * @param targetObj  the item matches the selector to be found.
     * @param isVertical vertical or horizontal
     * @return true on scrolled, else false
     * @throws UiObjectNotFoundException
     */
    @Override
    public boolean scrollTo(Selector obj, Selector targetObj, boolean isVertical) throws UiObjectNotFoundException {
        UiScrollable scrollable = new UiScrollable(obj.toUiSelector());
        if (isVertical) scrollable.setAsVerticalList();
        else scrollable.setAsHorizontalList();
        return scrollable.scrollIntoView(targetObj.toUiSelector());
    }

    /** Resolve a selector on the display it was built for. */
    private UiObject findObject(Selector selector) {
        return device.findObject(selector.toUiSelector(), selector.getDisplayId());
    }

    /**
     * Name an UiObject and cache it.
     *
     * @param obj UiObject
     * @return the name of the UiObject
     */
    private String addUiObject(UiObject obj) {
        String key = UUID.randomUUID().toString();
        uiObjects.put(key, obj);
        // schedule the clear timer.
        Timer clearTimer = new Timer();
        clearTimer.schedule(new ClearUiObjectTimerTask(key), 60000);
        return key;
    }

    class ClearUiObjectTimerTask extends TimerTask {
        String name;

        public ClearUiObjectTimerTask(String name) {
            this.name = name;
        }

        @Override
        public void run() {
            uiObjects.remove(name);
        }
    }

    /**
     * Searches for child UI element within the constraints of this UiSelector selector. It looks for any child matching the childPattern argument that has a child UI element anywhere within its sub hierarchy that has a text attribute equal to text. The returned UiObject will point at the childPattern instance that matched the search and not at the identifying child element that matched the text attribute.
     *
     * @param collection Selector of UiCollection or UiScrollable.
     * @param text       String of the identifying child contents of of the childPattern
     * @param child      UiSelector selector of the child pattern to match and return
     * @return A string ID represent the returned UiObject.
     */
    @Override
    public String childByText(Selector collection, Selector child, String text) throws UiObjectNotFoundException {
        UiObject obj;
        if (exist(collection) && objInfo(collection).isScrollable()) {
            obj = new UiScrollable(collection.toUiSelector()).getChildByText(child.toUiSelector(), text);
        } else {
            obj = new UiCollection(collection.toUiSelector()).getChildByText(child.toUiSelector(), text);
        }
        return addUiObject(obj);
    }

    @Override
    public String childByText(Selector collection, Selector child, String text, boolean allowScrollSearch) throws UiObjectNotFoundException {
        UiObject obj = new UiScrollable(collection.toUiSelector()).getChildByText(child.toUiSelector(), text, allowScrollSearch);
        return addUiObject(obj);
    }

    /**
     * Searches for child UI element within the constraints of this UiSelector selector. It looks for any child matching the childPattern argument that has a child UI element anywhere within its sub hierarchy that has content-description text. The returned UiObject will point at the childPattern instance that matched the search and not at the identifying child element that matched the content description.
     *
     * @param collection Selector of UiCollection or UiScrollable
     * @param child      UiSelector selector of the child pattern to match and return
     * @param text       String of the identifying child contents of of the childPattern
     * @return A string ID represent the returned UiObject.
     */
    @Override
    public String childByDescription(Selector collection, Selector child, String text) throws UiObjectNotFoundException {
        UiObject obj;
        if (exist(collection) && objInfo(collection).isScrollable()) {
            obj = new UiScrollable(collection.toUiSelector()).getChildByDescription(child.toUiSelector(), text);
        } else {
            obj = new UiCollection(collection.toUiSelector()).getChildByDescription(child.toUiSelector(), text);
        }
        return addUiObject(obj);
    }

    @Override
    public String childByDescription(Selector collection, Selector child, String text, boolean allowScrollSearch) throws UiObjectNotFoundException {
        UiObject obj = new UiScrollable(collection.toUiSelector()).getChildByDescription(child.toUiSelector(), text, allowScrollSearch);
        return addUiObject(obj);
    }

    /**
     * Searches for child UI element within the constraints of this UiSelector. It looks for any child matching the childPattern argument that has a child UI element anywhere within its sub hierarchy that is at the instance specified. The operation is performed only on the visible items and no scrolling is performed in this case.
     *
     * @param collection Selector of UiCollection or UiScrollable
     * @param child      UiSelector selector of the child pattern to match and return
     * @param instance   int the desired matched instance of this childPattern
     * @return A string ID represent the returned UiObject.
     */
    @Override
    public String childByInstance(Selector collection, Selector child, int instance) throws UiObjectNotFoundException {
        UiObject obj;
        if (exist(collection) && objInfo(collection).isScrollable()) {
            obj = new UiScrollable(collection.toUiSelector()).getChildByInstance(child.toUiSelector(), instance);
        } else {
            obj = new UiCollection(collection.toUiSelector()).getChildByInstance(child.toUiSelector(), instance);
        }
        return addUiObject(obj);
    }

    /**
     * Creates a new UiObject for a child view that is under the present UiObject.
     *
     * @param obj      The ID string represent the parent UiObject.
     * @param selector UiSelector selector of the child pattern to match and return
     * @return A string ID represent the returned UiObject.
     */
    @Override
    public String getChild(String obj, Selector selector) throws UiObjectNotFoundException {
        UiObject ui = uiObjects.get(obj);
        if (ui != null) {
            return addUiObject(ui.getChild(selector.toUiSelector()));
        }
        return null;
    }

    /**
     * Creates a new UiObject for a sibling view or a child of the sibling view, relative to the present UiObject.
     *
     * @param obj      The ID string represent the source UiObject.
     * @param selector for a sibling view or children of the sibling view
     * @return A string ID represent the returned UiObject.
     */
    @Override
    public String getFromParent(String obj, Selector selector) throws UiObjectNotFoundException {
        UiObject ui = uiObjects.get(obj);
        if (ui != null) {
            return addUiObject(ui.getFromParent(selector.toUiSelector()));
        }
        return null;
    }

    /**
     * Get a new UiObject from the selector.
     *
     * @param selector Selector of the UiObject
     * @return A string ID represent the returned UiObject.
     * @throws UiObjectNotFoundException
     */
    @Override
    public String getUiObject(Selector selector) throws UiObjectNotFoundException {
        return addUiObject(findObject(selector));
    }

    /**
     * Remove the UiObject from memory.
     */
    @Override
    public void removeUiObject(String obj) {
        uiObjects.remove(obj);
    }

    /**
     * Get all named UiObjects.
     *
     * @return all names
     */
    @Override
    public String[] getUiObjects() {
        Set<String> strings = uiObjects.keySet();
        return strings.toArray(new String[strings.size()]);
    }

    private UiObject getUiObject(String name) throws UiObjectNotFoundException {
        if (uiObjects.containsKey(name)) {
            return uiObjects.get(name);
        } else {
            throw new UiObjectNotFoundException("UiObject " + name + " not found!");
        }
    }

    /**
     * Clears the existing text contents in an editable field. The UiSelector of this object must reference a UI element that is editable. When you call this method, the method first sets focus at the start edge of the field. The method then simulates a long-press to select the existing text, and deletes the selected text. If a "Select-All" option is displayed, the method will automatically attempt to use it to ensure full text selection. Note that it is possible that not all the text in the field is selected; for example, if the text contains separators such as spaces, slashes, at symbol etc. Also, not all editable fields support the long-press functionality.
     *
     * @param obj the id of the UiObject.
     * @throws UiObjectNotFoundException
     */
    @Override
    public void clearTextField(String obj) throws UiObjectNotFoundException {
        getUiObject(obj).clearTextField();
    }

    /**
     * Reads the text property of the UI element
     *
     * @param obj the id of the UiObject.
     * @return text value of the current node represented by this UiObject
     * @throws UiObjectNotFoundException
     */
    @Override
    public String getText(String obj) throws UiObjectNotFoundException {
        return getUiObject(obj).getText();
    }

    /**
     * Sets the text in an editable field, after clearing the field's content. The UiSelector selector of this object must reference a UI element that is editable. When you call this method, the method first simulates a click() on editable field to set focus. The method then clears the field's contents and injects your specified text into the field. If you want to capture the original contents of the field, call getText() first. You can then modify the text and use this method to update the field.
     *
     * @param obj  the id of the UiObject.
     * @param text string to set
     * @return true if operation is successful
     * @throws UiObjectNotFoundException
     */
    @Override
    public boolean setText(String obj, String text) throws UiObjectNotFoundException {
        return getUiObject(obj).setText(text);
    }

    /**
     * Performs a click at the center of the visible bounds of the UI element represented by this UiObject.
     *
     * @param obj the id of target ui object.
     * @return true id successful else false
     * @throws UiObjectNotFoundException
     */
    @Override
    public boolean click(String obj) throws UiObjectNotFoundException {
        return getUiObject(obj).click();
    }

    /**
     * Clicks the bottom and right corner or top and left corner of the UI element
     *
     * @param obj    the id of target ui object.
     * @param corner "br"/"bottomright" means BottomRight, "tl"/"topleft" means TopLeft, "center" means Center.
     * @return true on success
     * @throws UiObjectNotFoundException
     */
    @Override
    public boolean click(String obj, String corner) throws UiObjectNotFoundException {
        return click(getUiObject(obj), corner);
    }

    /**
     * Performs a click at the center of the visible bounds of the UI element represented by this UiObject and waits for window transitions. This method differ from click() only in that this method waits for a a new window transition as a result of the click. Some examples of a window transition:
     * - launching a new activity
     * - bringing up a pop-up menu
     * - bringing up a dialog
     *
     * @param obj     the id of target ui object.
     * @param timeout timeout before giving up on waiting for a new window
     * @return true if the event was triggered, else false
     * @throws UiObjectNotFoundException
     */
    @Override
    public boolean clickAndWaitForNewWindow(String obj, long timeout) throws UiObjectNotFoundException {
        return getUiObject(obj).clickAndWaitForNewWindow(timeout);
    }

    /**
     * Long clicks the center of the visible bounds of the UI element
     *
     * @param obj the id of target ui object.
     * @return true if operation was successful
     * @throws UiObjectNotFoundException
     */
    @Override
    public boolean longClick(String obj) throws UiObjectNotFoundException {
        return getUiObject(obj).longClick();
    }

    /**
     * Long clicks bottom and right corner of the UI element
     *
     * @param obj    the id of target ui object.
     * @param corner "br"/"bottomright" means BottomRight, "tl"/"topleft" means TopLeft, "center" means Center.
     * @return true if operation was successful
     * @throws UiObjectNotFoundException
     */
    @Override
    public boolean longClick(String obj, String corner) throws UiObjectNotFoundException {
        return longClick(getUiObject(obj), corner);
    }

    /**
     * Drags this object to a destination UiObject. The number of steps specified in your input parameter can influence the drag speed, and varying speeds may impact the results. Consider evaluating different speeds when using this method in your tests.
     *
     * @param obj     the id of ui object to be dragged.
     * @param destObj the ui object to be dragged to.
     * @param steps   usually 40 steps. You can increase or decrease the steps to change the speed.
     * @return true if successful
     * @throws UiObjectNotFoundException
     * @throws NotImplementedException
     */
    @Override
    public boolean dragTo(String obj, Selector destObj, int steps) throws UiObjectNotFoundException, NotImplementedException {
        return dragTo(getUiObject(obj), destObj, steps);
    }

    /**
     * Drags this object to arbitrary coordinates. The number of steps specified in your input parameter can influence the drag speed, and varying speeds may impact the results. Consider evaluating different speeds when using this method in your tests.
     *
     * @param obj   the id of ui object to be dragged.
     * @param destX the X-axis coordinate of destination.
     * @param destY the Y-axis coordinate of destination.
     * @param steps usually 40 steps. You can increase or decrease the steps to change the speed.
     * @return true if successful
     * @throws UiObjectNotFoundException
     * @throws NotImplementedException
     */
    @Override
    public boolean dragTo(String obj, int destX, int destY, int steps) throws UiObjectNotFoundException, NotImplementedException {
        return dragTo(getUiObject(obj), destX, destY, steps);
    }

    /**
     * Check if view exists. This methods performs a waitForExists(long) with zero timeout. This basically returns immediately whether the view represented by this UiObject exists or not.
     *
     * @param obj the id of ui object.
     * @return true if the view represented by this UiObject does exist
     */
    @Override
    public boolean exist(String obj) {
        try {
            return getUiObject(obj).exists();
        } catch (UiObjectNotFoundException e) {
            return false;
        }
    }

    /**
     * Get the object info.
     *
     * @param obj the id of target ui object.
     * @return object info.
     * @throws UiObjectNotFoundException
     */
    @Override
    public ObjInfo objInfo(String obj) throws UiObjectNotFoundException {
        return ObjInfo.getObjInfo(getUiObject(obj));
    }

    /**
     * Generates a two-pointer gesture with arbitrary starting and ending points.
     *
     * @param obj         the id of target ui object. ??
     * @param startPoint1 start point of pointer 1
     * @param startPoint2 start point of pointer 2
     * @param endPoint1   end point of pointer 1
     * @param endPoint2   end point of pointer 2
     * @param steps       the number of steps for the gesture. Steps are injected about 5 milliseconds apart, so 100 steps may take around 0.5 seconds to complete.
     * @return true if all touch events for this gesture are injected successfully, false otherwise
     * @throws UiObjectNotFoundException
     */
    @Override
    public boolean gesture(String obj, Point startPoint1, Point startPoint2, Point endPoint1, Point endPoint2, int steps) throws UiObjectNotFoundException, NotImplementedException {
        return gesture(getUiObject(obj), startPoint1, startPoint2, endPoint1, endPoint2, steps);
    }

    /**
     * Performs a two-pointer gesture, where each pointer moves diagonally toward the other, from the edges to the center of this UiObject .
     *
     * @param obj     the id of target ui object.
     * @param percent percentage of the object's diagonal length for the pinch gesture
     * @param steps   the number of steps for the gesture. Steps are injected about 5 milliseconds apart, so 100 steps may take around 0.5 seconds to complete.
     * @return true if all touch events for this gesture are injected successfully, false otherwise
     * @throws UiObjectNotFoundException
     * @throws NotImplementedException
     */
    @Override
    public boolean pinchIn(String obj, int percent, int steps) throws UiObjectNotFoundException, NotImplementedException {
        return pinchIn(getUiObject(obj), percent, steps);
    }

    /**
     * Performs a two-pointer gesture, where each pointer moves diagonally opposite across the other, from the center out towards the edges of the this UiObject.
     *
     * @param obj     the id of target ui object.
     * @param percent percentage of the object's diagonal length for the pinch gesture
     * @param steps   the number of steps for the gesture. Steps are injected about 5 milliseconds apart, so 100 steps may take around 0.5 seconds to complete.
     * @return true if all touch events for this gesture are injected successfully, false otherwise
     * @throws UiObjectNotFoundException
     * @throws NotImplementedException
     */
    @Override
    public boolean pinchOut(String obj, int percent, int steps) throws UiObjectNotFoundException, NotImplementedException {
        return pinchOut(getUiObject(obj), percent, steps);
    }

    /**
     * Performs the swipe up/down/left/right action on the UiObject
     *
     * @param obj   the id of target ui object.
     * @param dir   "u"/"up", "d"/"down", "l"/"left", "r"/"right"
     * @param steps indicates the number of injected move steps into the system. Steps are injected about 5ms apart. So a 100 steps may take about 1/2 second to complete.
     * @return true of successful
     * @throws UiObjectNotFoundException
     */
    @Override
    public boolean swipe(String obj, String dir, int steps) throws UiObjectNotFoundException {
        return swipe(getUiObject(obj), dir, steps);
    }

    /**
     * Waits a specified length of time for a view to become visible. This method waits until the view becomes visible on the display, or until the timeout has elapsed. You can use this method in situations where the content that you want to select is not immediately displayed.
     *
     * @param obj     the id of target ui object
     * @param timeout time to wait (in milliseconds)
     * @return true if the view is displayed, else false if timeout elapsed while waiting
     */
    @Override
    public boolean waitForExists(String obj, long timeout) throws UiObjectNotFoundException {
        return getUiObject(obj).waitForExists(timeout);
    }

    /**
     * Waits a specified length of time for a view to become undetectable. This method waits until a view is no longer matchable, or until the timeout has elapsed. A view becomes undetectable when the UiSelector of the object is unable to find a match because the element has either changed its state or is no longer displayed. You can use this method when attempting to wait for some long operation to compete, such as downloading a large file or connecting to a remote server.
     *
     * @param obj     the id of target ui object
     * @param timeout time to wait (in milliseconds)
     * @return true if the element is gone before timeout elapsed, else false if timeout elapsed but a matching element is still found.
     */
    @Override
    public boolean waitUntilGone(String obj, long timeout) throws UiObjectNotFoundException {
        return getUiObject(obj).waitUntilGone(timeout);
    }

    /**
     * Get Configurator
     *
     * @return Configurator information.
     * @throws NotImplementedException
     */
    @Override
    public ConfiguratorInfo getConfigurator() throws NotImplementedException {
        return new ConfiguratorInfo();
    }

    /**
     * Set Configurator.
     *
     * @param info the configurator information to be set.
     * @throws NotImplementedException
     */
    @Override
    public ConfiguratorInfo setConfigurator(ConfiguratorInfo info) throws NotImplementedException {
        ConfiguratorInfo.setConfigurator(info);
        return new ConfiguratorInfo();
    }

    @Override
    public void setClipboard(String label, String text) {
        clipboardManager.setPrimaryClip(ClipData.newPlainText(label, text));
        // cm.setText(text);
    }

    @Override
    public String getClipboard() {
        CharSequence s = clipboardManager.getText();
        if (s == null) {
            return null;
        }
        return s.toString();
    }

    @Override
    public void pasteClipboard() {
        injectKeyEvent(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_CTRL_LEFT, KeyEvent.META_CTRL_ON | KeyEvent.META_CTRL_LEFT_ON);
        injectKeyEvent(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_V, KeyEvent.META_CTRL_ON | KeyEvent.META_CTRL_LEFT_ON);
        injectKeyEvent(KeyEvent.ACTION_UP, KeyEvent.KEYCODE_V, KeyEvent.META_CTRL_ON | KeyEvent.META_CTRL_LEFT_ON);
        injectKeyEvent(KeyEvent.ACTION_UP, KeyEvent.KEYCODE_CTRL_LEFT, KeyEvent.META_NUM_LOCK_ON);
    }

    @Override
    public void clearInputText() {
        injectKeyEvent(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_CTRL_LEFT, KeyEvent.META_CTRL_ON | KeyEvent.META_CTRL_LEFT_ON);
        injectKeyEvent(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_A, KeyEvent.META_CTRL_ON | KeyEvent.META_CTRL_LEFT_ON);
        injectKeyEvent(KeyEvent.ACTION_UP, KeyEvent.KEYCODE_A, KeyEvent.META_CTRL_ON | KeyEvent.META_CTRL_LEFT_ON);
        injectKeyEvent(KeyEvent.ACTION_UP, KeyEvent.KEYCODE_CTRL_LEFT, KeyEvent.META_NUM_LOCK_ON);
        injectKeyEvent(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_DEL, KeyEvent.META_CTRL_ON | KeyEvent.META_CTRL_LEFT_ON);
        injectKeyEvent(KeyEvent.ACTION_UP, KeyEvent.KEYCODE_DEL, KeyEvent.META_CTRL_ON | KeyEvent.META_CTRL_LEFT_ON);
    }

    private static void injectKeyEvent(int action, int keyCode, int metaState) {
        long now = SystemClock.uptimeMillis();
        KeyEvent event = new KeyEvent(now, now, action, keyCode, 0, metaState, KeyCharacterMap.VIRTUAL_KEYBOARD, 0, 0,
                InputDevice.SOURCE_KEYBOARD);
        InputManager inputManager = Bridge.getInstance().getInputManager();
        inputManager.injectInputEvent(event, 0);
    }

    @Override
    public boolean launchApp(String packageName) {
        Context context = mInstrumentation.getContext();
        PackageManager pm = context.getPackageManager();
        Intent intent = pm.getLaunchIntentForPackage(packageName);
        if (intent != null) {
            intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK);
            context.startActivity(intent);
            Log.i("launchApp succeeded for package: " + packageName);
            return true;
        } else {
            Log.e("launchApp failed, package not found: " + packageName);
            return false;
        }
    }
  
    public ShellCommandResult executeShellCommand(String command, long timeout) {
        StringBuilder stdout = new StringBuilder();
        StringBuilder stderr = new StringBuilder();
        Process process = null;
        BufferedReader reader = null;
        BufferedReader errorReader = null;

        try {
            process = Runtime.getRuntime().exec(command);

            // read stdout
            reader = new BufferedReader(new InputStreamReader(process.getInputStream()));
            BufferedReader finalReader = reader;
            Thread stdoutThread = new Thread(() -> {
                try {
                    String line;
                    while ((line = finalReader.readLine()) != null) {
                        stdout.append(line).append("\n");
                    }
                } catch (Exception e) {
                }
            });

            // read stderr
            errorReader = new BufferedReader(new InputStreamReader(process.getErrorStream()));
            BufferedReader finalErrorReader = errorReader;
            Thread stderrThread = new Thread(() -> {
                try {
                    String line;
                    while ((line = finalErrorReader.readLine()) != null) {
                        stderr.append(line).append("\n");
                    }
                } catch (Exception e) {
                }
            });

            stdoutThread.start();
            stderrThread.start();

            // wait until timeout
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                boolean finished = process.waitFor(timeout, TimeUnit.MILLISECONDS);
                if (!finished) {
                    process.destroyForcibly();
                    return new ShellCommandResult(stdout.toString(), stderr.toString(), -1);
                }
            } else {
                process.waitFor();
            }

            // 等待线程完成
            stdoutThread.join();
            stderrThread.join();

            int returnCode = process.exitValue();

            return new ShellCommandResult(stdout.toString(), stderr.toString(), returnCode);
        } catch (Exception e) {
            return new ShellCommandResult("", "Exception occurred: " + e.getMessage(), -1);
        } finally {
            try {
                if (reader != null) {
                    reader.close();
                }
                if (errorReader != null) {
                    errorReader.close();
                }
                if (process != null) {
                    process.destroy();
                }
            } catch (Exception e) {
                // 忽略关闭资源时的异常
            }
        }
    }
}
