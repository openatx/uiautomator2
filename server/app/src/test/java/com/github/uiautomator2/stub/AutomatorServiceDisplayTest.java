package com.github.uiautomator2.stub;

import android.view.MotionEvent;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.github.uiautomator2.exceptions.NotImplementedException;
import com.googlecode.jsonrpc4j.JsonRpcServer;

import org.junit.Test;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/**
 * Verifies JSON-RPC overload dispatch and TouchController display-ID handling
 * for coordinate-based gestures on a plain JVM.
 */
public class AutomatorServiceDisplayTest {

    private static final ObjectMapper MAPPER = new ObjectMapper();

    private static class RecordingService extends AutomatorServiceImplBase {
        final List<String> calls = new ArrayList<>();

        @Override
        public boolean click(int x, int y) {
            calls.add("click2:" + x + "," + y);
            return true;
        }

        @Override
        public boolean click(int x, int y, long milliseconds) {
            calls.add("click3:" + x + "," + y + "," + milliseconds);
            return true;
        }

        @Override
        public boolean click(int x, int y, long milliseconds, int displayId) {
            calls.add("click4:" + x + "," + y + "," + milliseconds + "," + displayId);
            return true;
        }

        @Override
        public boolean drag(int startX, int startY, int endX, int endY, int steps) {
            calls.add("drag5:" + startX + "," + startY + "," + endX + "," + endY + "," + steps);
            return true;
        }

        @Override
        public boolean drag(int startX, int startY, int endX, int endY, int steps, int displayId) {
            calls.add("drag6:" + startX + "," + startY + "," + endX + "," + endY + "," + steps + "," + displayId);
            return true;
        }

        @Override
        public boolean swipe(int startX, int startY, int endX, int endY, int steps) {
            calls.add("swipe5:" + startX + "," + startY + "," + endX + "," + endY + "," + steps);
            return true;
        }

        @Override
        public boolean swipe(int startX, int startY, int endX, int endY, int steps, int displayId) {
            calls.add("swipe6:" + startX + "," + startY + "," + endX + "," + endY + "," + steps + "," + displayId);
            return true;
        }

        @Override
        public boolean swipePoints(int[] segments, int segmentSteps) {
            calls.add("swipePoints2:" + Arrays.toString(segments) + "," + segmentSteps);
            return true;
        }

        @Override
        public boolean swipePoints(int[] segments, int segmentSteps, int displayId) {
            calls.add("swipePoints3:" + Arrays.toString(segments) + "," + segmentSteps + "," + displayId);
            return true;
        }

        @Override
        public boolean injectInputEvent(int action, float x, float y, int metaState) {
            calls.add("inject4:" + action + "," + x + "," + y + "," + metaState);
            return true;
        }

        @Override
        public boolean injectInputEvent(int action, float x, float y, int metaState, int displayId) {
            calls.add("inject5:" + action + "," + x + "," + y + "," + metaState + "," + displayId);
            return true;
        }

        @Override
        public boolean performActions(Object actions) {
            calls.add("actions1:" + ((List<?>) actions).size());
            return true;
        }

        @Override
        public boolean performActions(Object actions, int displayId) {
            calls.add("actions2:" + ((List<?>) actions).size() + ":" + displayId);
            return true;
        }

        @Override
        public DisplayInfo[] getDisplays() {
            calls.add("getDisplays");
            return new DisplayInfo[0];
        }

        @Override
        public int getDisplayFlags(int displayId) {
            calls.add("getDisplayFlags:" + displayId);
            return 0x1880;
        }

        @Override
        public String dumpWindowHierarchy(boolean compressed, int maxDepth, boolean rootInActive,
                int displayId) {
            calls.add("dumpDisplay:" + compressed + "," + maxDepth + "," + rootInActive + ","
                    + displayId);
            return "display-" + displayId;
        }

        @Override
        public boolean pressKey(String key, int displayId) {
            calls.add("pressKey:" + key + "," + displayId);
            return true;
        }

        @Override
        public boolean pressKeyCode(int keyCode, int metaState, int displayId) {
            calls.add("pressKeyCode:" + keyCode + "," + metaState + "," + displayId);
            return true;
        }

        @Override
        public boolean longPressKey(String key, int displayId) {
            calls.add("longPressKey:" + key + "," + displayId);
            return true;
        }

        @Override
        public boolean longPressKeyCode(int keyCode, int displayId) {
            calls.add("longPressKeyCode:" + keyCode + "," + displayId);
            return true;
        }

        @Override
        public boolean sendText(String text, int displayId) {
            calls.add("sendText:" + text + "," + displayId);
            return true;
        }

        @Override
        public boolean sendAction(int action, int displayId) {
            calls.add("sendAction:" + action + "," + displayId);
            return true;
        }

        @Override
        public int[] getImeWindow(int displayId) {
            calls.add("getImeWindow:" + displayId);
            return new int[]{0, 1000, 1080, 1600};
        }

        @Override
        public boolean setDisplayImePolicy(int displayId, int policy) {
            calls.add("setDisplayImePolicy:" + displayId + "," + policy);
            return true;
        }

        @Override
        public int getDisplayImePolicy(int displayId) {
            calls.add("getDisplayImePolicy:" + displayId);
            return DisplayImePolicy.HIDE;
        }

        @Override
        public int createVirtualDisplay(String name, int width, int height, int densityDpi,
                int flags, boolean destroyContent, boolean systemDecorations, int imePolicy) {
            calls.add("createVirtualDisplay:" + name + "," + width + "x" + height + "," + densityDpi
                    + "," + flags + "," + destroyContent + "," + systemDecorations + ","
                    + imePolicy);
            return 6;
        }

        @Override
        public boolean resizeVirtualDisplay(int displayId, int width, int height, int densityDpi) {
            calls.add("resizeVirtualDisplay:" + displayId + "," + width + "x" + height + ","
                    + densityDpi);
            return true;
        }

        @Override
        public boolean setVirtualDisplayRotation(int displayId, int rotation) {
            calls.add("setVirtualDisplayRotation:" + displayId + "," + rotation);
            return true;
        }

        @Override
        public boolean releaseVirtualDisplay(int displayId) {
            calls.add("releaseVirtualDisplay:" + displayId);
            return true;
        }
    }

    /**
     * Minimal stub base so RecordingService only overrides the coordinate methods under test.
     */
    private static abstract class AutomatorServiceImplBase implements AutomatorService {
        @Override public String ping() { return "pong"; }
        @Override public String getLastToast() { return null; }
        @Override public void clearLastToast() {}
        @Override public DeviceInfo deviceInfo() { return null; }
        @Override public DisplayInfo[] getDisplays() { return new DisplayInfo[0]; }
        @Override public int getDisplayFlags(int displayId) { return -1; }
        @Override public String dumpWindowHierarchy(boolean compressed) { return null; }
        @Override public String dumpWindowHierarchy(boolean compressed, int maxDepth) { return null; }
        @Override public String dumpWindowHierarchy(boolean compressed, int maxDepth, boolean rootInActive) { return null; }
        @Override public String dumpWindowHierarchy(boolean compressed, int maxDepth, boolean rootInActive, int displayId) { return null; }
        @Override public String takeScreenshot(String filename, float scale, int quality) throws NotImplementedException { return null; }
        @Override public String takeScreenshot(float scale, int quality) throws NotImplementedException { return null; }
        @Override public void freezeRotation(boolean freeze) {}
        @Override public void setOrientation(String dir) throws NotImplementedException {}
        @Override public String getLastTraversedText() { return null; }
        @Override public void clearLastTraversedText() {}
        @Override public boolean openNotification() throws NotImplementedException { return false; }
        @Override public boolean openQuickSettings() throws NotImplementedException { return false; }
        @Override public boolean hasWatcherTriggered(String watcherName) { return false; }
        @Override public boolean hasAnyWatcherTriggered() { return false; }
        @Override public void registerClickUiObjectWatcher(String name, Selector[] conditions, Selector target) {}
        @Override public void registerPressKeyskWatcher(String name, Selector[] conditions, String[] keys) {}
        @Override public void removeWatcher(String name) {}
        @Override public void resetWatcherTriggers() {}
        @Override public void runWatchers() {}
        @Override public String[] getWatchers() { return new String[0]; }
        @Override public boolean pressKey(String key) { return false; }
        @Override public boolean pressKey(String key, int displayId) { return false; }
        @Override public boolean pressKeyCode(int keyCode) { return false; }
        @Override public boolean pressKeyCode(int keyCode, int metaState) { return false; }
        @Override public boolean pressKeyCode(int keyCode, int metaState, int displayId) { return false; }
        @Override public boolean longPressKey(String key, int displayId) { return false; }
        @Override public boolean longPressKeyCode(int keyCode, int displayId) { return false; }
        @Override public boolean sendText(String text, int displayId) { return false; }
        @Override public boolean sendAction(int action, int displayId) { return false; }
        @Override public int[] getImeWindow(int displayId) { return null; }
        @Override public boolean setDisplayImePolicy(int displayId, int policy) { return false; }
        @Override public int getDisplayImePolicy(int displayId) { return -1; }
        @Override public int createVirtualDisplay(String name, int width, int height, int densityDpi, int flags, boolean destroyContent, boolean systemDecorations, int imePolicy) { return -1; }
        @Override public boolean resizeVirtualDisplay(int displayId, int width, int height, int densityDpi) { return false; }
        @Override public boolean setVirtualDisplayRotation(int displayId, int rotation) { return false; }
        @Override public boolean releaseVirtualDisplay(int displayId) { return false; }
        @Override public void wakeUp() {}
        @Override public void sleep() {}
        @Override public boolean isScreenOn() { return false; }
        @Override public void waitForIdle(long timeout) {}
        @Override public boolean waitForWindowUpdate(String packageName, long timeout) { return false; }
        @Override public void clearTextField(Selector obj) {}
        @Override public String getText(Selector obj) { return null; }
        @Override public boolean setText(Selector obj, String text) { return false; }
        @Override public boolean click(Selector obj) { return false; }
        @Override public boolean click(Selector obj, String corner) { return false; }
        @Override public boolean clickAndWaitForNewWindow(Selector obj, long timeout) { return false; }
        @Override public boolean longClick(Selector obj) { return false; }
        @Override public boolean longClick(Selector obj, String corner) { return false; }
        @Override public boolean dragTo(Selector obj, Selector destObj, int steps) throws NotImplementedException { return false; }
        @Override public boolean dragTo(Selector obj, int destX, int destY, int steps) throws NotImplementedException { return false; }
        @Override public boolean exist(Selector obj) { return false; }
        @Override public ObjInfo objInfo(Selector obj) { return null; }
        @Override public int count(Selector obj) { return 0; }
        @Override public ObjInfo[] objInfoOfAllInstances(Selector obj) { return new ObjInfo[0]; }
        @Override public boolean gesture(Selector obj, Point startPoint1, Point startPoint2, Point endPoint1, Point endPoint2, int steps) throws NotImplementedException { return false; }
        @Override public boolean pinchIn(Selector obj, int percent, int steps) throws NotImplementedException { return false; }
        @Override public boolean pinchOut(Selector obj, int percent, int steps) throws NotImplementedException { return false; }
        @Override public boolean swipe(Selector obj, String dir, int steps) { return false; }
        @Override public boolean swipe(Selector obj, String dir, float percent, int steps) { return false; }
        @Override public boolean waitForExists(Selector obj, long timeout) { return false; }
        @Override public boolean waitUntilGone(Selector obj, long timeout) { return false; }
        @Override public boolean flingBackward(Selector obj, boolean isVertical) { return false; }
        @Override public boolean flingForward(Selector obj, boolean isVertical) { return false; }
        @Override public boolean flingToBeginning(Selector obj, boolean isVertical, int maxSwipes) { return false; }
        @Override public boolean flingToEnd(Selector obj, boolean isVertical, int maxSwipes) { return false; }
        @Override public boolean scrollBackward(Selector obj, boolean isVertical, int steps) { return false; }
        @Override public boolean scrollForward(Selector obj, boolean isVertical, int steps) { return false; }
        @Override public boolean scrollToBeginning(Selector obj, boolean isVertical, int maxSwipes, int steps) { return false; }
        @Override public boolean scrollToEnd(Selector obj, boolean isVertical, int maxSwipes, int steps) { return false; }
        @Override public boolean scrollTo(Selector obj, Selector targetObj, boolean isVertical) { return false; }
        @Override public String childByText(Selector collection, Selector child, String text) { return null; }
        @Override public String childByText(Selector collection, Selector child, String text, boolean allowScrollSearch) { return null; }
        @Override public String childByDescription(Selector collection, Selector child, String text) { return null; }
        @Override public String childByDescription(Selector collection, Selector child, String text, boolean allowScrollSearch) { return null; }
        @Override public String childByInstance(Selector collection, Selector child, int instance) { return null; }
        @Override public String getChild(String obj, Selector selector) { return null; }
        @Override public String getFromParent(String obj, Selector selector) { return null; }
        @Override public String getUiObject(Selector selector) { return null; }
        @Override public void removeUiObject(String obj) {}
        @Override public String[] getUiObjects() { return new String[0]; }
        @Override public void clearTextField(String obj) {}
        @Override public String getText(String obj) { return null; }
        @Override public boolean setText(String obj, String text) { return false; }
        @Override public boolean click(String obj) { return false; }
        @Override public boolean click(String obj, String corner) { return false; }
        @Override public boolean clickAndWaitForNewWindow(String obj, long timeout) { return false; }
        @Override public boolean longClick(String obj) { return false; }
        @Override public boolean longClick(String obj, String corner) { return false; }
        @Override public boolean dragTo(String obj, Selector destObj, int steps) throws NotImplementedException { return false; }
        @Override public boolean dragTo(String obj, int destX, int destY, int steps) throws NotImplementedException { return false; }
        @Override public boolean exist(String obj) { return false; }
        @Override public ObjInfo objInfo(String obj) { return null; }
        @Override public boolean gesture(String obj, Point startPoint1, Point startPoint2, Point endPoint1, Point endPoint2, int steps) throws NotImplementedException { return false; }
        @Override public boolean pinchIn(String obj, int percent, int steps) throws NotImplementedException { return false; }
        @Override public boolean pinchOut(String obj, int percent, int steps) throws NotImplementedException { return false; }
        @Override public boolean swipe(String obj, String dir, int steps) { return false; }
        @Override public boolean waitForExists(String obj, long timeout) { return false; }
        @Override public boolean waitUntilGone(String obj, long timeout) { return false; }
        @Override public ConfiguratorInfo getConfigurator() throws NotImplementedException { return null; }
        @Override public ConfiguratorInfo setConfigurator(ConfiguratorInfo info) throws NotImplementedException { return null; }
        @Override public void setClipboard(String label, String text) {}
        @Override public String getClipboard() { return null; }
        @Override public void pasteClipboard() {}
        @Override public void clearInputText() {}
        @Override public boolean launchApp(String packageName) { return false; }
        @Override public ShellCommandResult executeShellCommand(String command, long timeout) { return null; }
    }

    private JsonNode invokeJsonRpc(JsonRpcServer rpc, String method, String paramsJson) throws IOException {
        String request = "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"" + method + "\",\"params\":" + paramsJson + "}";
        ByteArrayOutputStream os = new ByteArrayOutputStream();
        rpc.handleRequest(new ByteArrayInputStream(request.getBytes(StandardCharsets.UTF_8)), os);
        return MAPPER.readTree(os.toByteArray());
    }

    @Test
    public void jsonRpcDispatchesOldAndNewCoordinateOverloadsWithoutAmbiguity() throws IOException {
        RecordingService service = new RecordingService();
        JsonRpcServer rpc = new JsonRpcServer(MAPPER, service, AutomatorService.class);

        assertTrue(invokeJsonRpc(rpc, "click", "[100,200]").get("result").asBoolean());
        assertTrue(invokeJsonRpc(rpc, "click", "[100,200,500]").get("result").asBoolean());
        assertTrue(invokeJsonRpc(rpc, "click", "[100,200,100,2]").get("result").asBoolean());

        assertTrue(invokeJsonRpc(rpc, "drag", "[10,20,30,40,15]").get("result").asBoolean());
        assertTrue(invokeJsonRpc(rpc, "drag", "[10,20,30,40,15,2]").get("result").asBoolean());

        assertTrue(invokeJsonRpc(rpc, "swipe", "[10,20,30,40,15]").get("result").asBoolean());
        assertTrue(invokeJsonRpc(rpc, "swipe", "[10,20,30,40,15,2]").get("result").asBoolean());

        assertTrue(invokeJsonRpc(rpc, "swipePoints", "[[10,20,30,40],15]").get("result").asBoolean());
        assertTrue(invokeJsonRpc(rpc, "swipePoints", "[[10,20,30,40],15,2]").get("result").asBoolean());

        assertTrue(invokeJsonRpc(rpc, "injectInputEvent", "[0,10.5,20.5,0]").get("result").asBoolean());
        assertTrue(invokeJsonRpc(rpc, "injectInputEvent", "[0,10.5,20.5,0,2]").get("result").asBoolean());

        String actionsJson = "[{\"type\":\"pointer\",\"id\":\"finger1\","
                + "\"parameters\":{\"pointerType\":\"touch\"},"
                + "\"actions\":[{\"type\":\"pointerMove\",\"duration\":0,\"x\":10,\"y\":20},"
                + "{\"type\":\"pointerDown\",\"button\":0},"
                + "{\"type\":\"pointerUp\",\"button\":0}]}]";
        assertTrue(invokeJsonRpc(rpc, "performActions",
                "[" + actionsJson + "]").get("result").asBoolean());
        assertTrue(invokeJsonRpc(rpc, "performActions",
                "[" + actionsJson + ",2]").get("result").asBoolean());

        assertEquals(Arrays.asList(
                "click2:100,200",
                "click3:100,200,500",
                "click4:100,200,100,2",
                "drag5:10,20,30,40,15",
                "drag6:10,20,30,40,15,2",
                "swipe5:10,20,30,40,15",
                "swipe6:10,20,30,40,15,2",
                "swipePoints2:[10, 20, 30, 40],15",
                "swipePoints3:[10, 20, 30, 40],15,2",
                "inject4:0,10.5,20.5,0",
                "inject5:0,10.5,20.5,0,2",
                "actions1:1",
                "actions2:1:2"
        ), service.calls);
    }

    @Test
    public void dumpWindowHierarchyDisplayJsonRpc() throws IOException {
        RecordingService service = new RecordingService();
        JsonRpcServer rpc = new JsonRpcServer(MAPPER, service, AutomatorService.class);

        assertEquals("display-5", invokeJsonRpc(rpc, "dumpWindowHierarchy",
                "[false,50,false,5]").get("result").asText());

        assertEquals(Arrays.asList("dumpDisplay:false,50,false,5"), service.calls);
    }

    @Test
    public void displayDiscoveryAndKeyJsonRpc() throws IOException {
        RecordingService service = new RecordingService();
        JsonRpcServer rpc = new JsonRpcServer(MAPPER, service, AutomatorService.class);

        assertTrue(invokeJsonRpc(rpc, "getDisplays", "[]").get("result").isArray());
        assertEquals(0x1880, invokeJsonRpc(rpc, "getDisplayFlags", "[5]")
                .get("result").asInt());
        assertTrue(invokeJsonRpc(rpc, "pressKey", "[\"back\",5]").get("result").asBoolean());
        assertTrue(invokeJsonRpc(rpc, "pressKeyCode", "[4,0,5]").get("result").asBoolean());

        assertEquals(Arrays.asList(
                "getDisplays",
                "getDisplayFlags:5",
                "pressKey:back,5",
                "pressKeyCode:4,0,5"
        ), service.calls);
    }

    @Test
    public void directedKeyTextAndImeWindowJsonRpc() throws IOException {
        RecordingService service = new RecordingService();
        JsonRpcServer rpc = new JsonRpcServer(MAPPER, service, AutomatorService.class);

        assertTrue(invokeJsonRpc(rpc, "longPressKey", "[\"back\",5]").get("result").asBoolean());
        assertTrue(invokeJsonRpc(rpc, "longPressKeyCode", "[4,5]").get("result").asBoolean());
        assertTrue(invokeJsonRpc(rpc, "sendText", "[\"hello\",5]").get("result").asBoolean());
        assertTrue(invokeJsonRpc(rpc, "sendAction", "[0,5]").get("result").asBoolean());
        assertEquals(1600, invokeJsonRpc(rpc, "getImeWindow", "[0]")
                .get("result").get(3).asInt());

        assertEquals(Arrays.asList(
                "longPressKey:back,5",
                "longPressKeyCode:4,5",
                "sendText:hello,5",
                "sendAction:0,5",
                "getImeWindow:0"
        ), service.calls);
    }

    @Test
    public void setTextClicksOnlyTheDefaultDisplay() {
        List<String> calls = new ArrayList<>();
        DisplayTextSetter.Node node = new DisplayTextSetter.Node() {
            @Override
            public void click() {
                calls.add("click");
            }

            @Override
            public void setText(String text) {
                calls.add("setText:" + text);
            }
        };

        assertTrue(DisplayTextSetter.setText(5, node, "hello"));
        assertEquals(Arrays.asList("setText:hello"), calls);

        calls.clear();
        assertTrue(DisplayTextSetter.setText(0, node, "hello"));
        assertEquals(Arrays.asList("click", "setText:hello"), calls);
    }

    @Test
    public void displayImePolicyJsonRpc() throws IOException {
        RecordingService service = new RecordingService();
        JsonRpcServer rpc = new JsonRpcServer(MAPPER, service, AutomatorService.class);

        assertTrue(invokeJsonRpc(rpc, "setDisplayImePolicy", "[5,2]").get("result").asBoolean());
        assertEquals(DisplayImePolicy.HIDE, invokeJsonRpc(rpc, "getDisplayImePolicy", "[5]")
                .get("result").asInt());

        assertEquals(Arrays.asList(
                "setDisplayImePolicy:5,2",
                "getDisplayImePolicy:5"
        ), service.calls);
    }

    @Test
    public void virtualDisplayJsonRpc() throws IOException {
        RecordingService service = new RecordingService();
        JsonRpcServer rpc = new JsonRpcServer(MAPPER, service, AutomatorService.class);

        assertEquals(6, invokeJsonRpc(rpc, "createVirtualDisplay",
                "[\"u2\",1220,2712,320,130112,true,false,0]")
                .get("result").asInt());
        assertTrue(invokeJsonRpc(rpc, "resizeVirtualDisplay", "[6,720,1280,0]")
                .get("result").asBoolean());
        assertTrue(invokeJsonRpc(rpc, "setVirtualDisplayRotation", "[6,1]")
                .get("result").asBoolean());
        assertTrue(invokeJsonRpc(rpc, "releaseVirtualDisplay", "[6]")
                .get("result").asBoolean());

        assertEquals(Arrays.asList(
                "createVirtualDisplay:u2,1220x2712,320,130112,true,false,0",
                "resizeVirtualDisplay:6,720x1280,0",
                "setVirtualDisplayRotation:6,1",
                "releaseVirtualDisplay:6"
        ), service.calls);
    }

    /**
     * DisplayImePolicy guards the RPCs; the platform constants are stable and
     * the JSON-RPC layer must keep using them.
     */
    @Test
    public void displayImePolicyGuardRules() {
        assertTrue(DisplayImePolicy.isValid(DisplayImePolicy.LOCAL));
        assertTrue(DisplayImePolicy.isValid(DisplayImePolicy.FALLBACK_DISPLAY));
        assertTrue(DisplayImePolicy.isValid(DisplayImePolicy.HIDE));
        assertFalse(DisplayImePolicy.isValid(DisplayImePolicy.UNKNOWN));
        assertFalse(DisplayImePolicy.isValid(3));

        assertFalse(DisplayImePolicy.isSettable(0));
        assertTrue(DisplayImePolicy.isSettable(5));

        assertTrue(DisplayImePolicy.verify(DisplayImePolicy.HIDE, DisplayImePolicy.HIDE));
        assertFalse(DisplayImePolicy.verify(DisplayImePolicy.HIDE, DisplayImePolicy.LOCAL));
        assertFalse(DisplayImePolicy.verify(DisplayImePolicy.HIDE, DisplayImePolicy.UNKNOWN));
    }

    @Test
    public void touchControllerFailsSafelyWhenSetDisplayIdUnavailableForSecondaryDisplay() {
        List<Integer> injected = new ArrayList<>();
        TouchController controller = new TouchController(null) {
            @Override
            boolean injectEventSync(android.view.InputEvent event) {
                injected.add(1);
                return true;
            }
        };

        // On JVM against android.jar, InputEvent#setDisplayId is unavailable and returns false.
        // Secondary display requests must fail safely without injecting onto display 0.
        assertFalse(controller.touchDown(10f, 20f, 2));
        assertFalse(controller.touchMove(15f, 25f, 2));
        assertFalse(controller.touchUp(20f, 30f, 2));
        assertFalse(controller.touchDown(10f, 20f, -1));
        assertTrue(injected.isEmpty());

        // Display 0 preserves existing behavior without requiring setDisplayId.
        assertTrue(controller.touchDown(10f, 20f));
        assertTrue(controller.touchMove(15f, 25f));
        assertTrue(controller.touchUp(20f, 30f));
        assertEquals(3, injected.size());
    }

    @Test
    public void touchControllerAppliesRequestedDisplayIdBeforeInjection() {
        List<String> events = new ArrayList<>();
        TouchController controller = new TouchController(null) {
            @Override
            MotionEvent obtainMotionEvent(long downTime, long eventTime, int action, float x, float y,
                                          int flags) {
                events.add("obtain:" + action + "@" + x + "," + y + "+" + flags);
                return null;
            }

            @Override
            boolean applyDisplayId(MotionEvent event, int displayId) {
                events.add("setDisplayId:" + displayId);
                return true;
            }

            @Override
            boolean injectEventSync(android.view.InputEvent event) {
                events.add("inject");
                return true;
            }
        };

        assertTrue(controller.touchDown(12f, 34f, 3));
        assertTrue(controller.touchMove(56f, 78f, 3));
        assertTrue(controller.touchUp(90f, 12f, 3));

        assertEquals(Arrays.asList(
                "obtain:" + MotionEvent.ACTION_DOWN + "@12.0,34.0+64",
                "setDisplayId:3",
                "inject",
                "obtain:" + MotionEvent.ACTION_MOVE + "@56.0,78.0+64",
                "setDisplayId:3",
                "inject",
                "obtain:" + MotionEvent.ACTION_UP + "@90.0,12.0+64",
                "setDisplayId:3",
                "inject"
        ), events);
    }

    @Test
    public void touchControllerMultiPointerGestureAppliesDisplayIdToEveryEvent() {
        List<String> events = new ArrayList<>();
        List<Integer> displayIds = new ArrayList<>();
        TouchController controller = new TouchController(null) {
            @Override
            boolean applyDisplayId(MotionEvent event, int displayId) {
                displayIds.add(displayId);
                events.add("display:" + displayId);
                return true;
            }

            @Override
            boolean injectEventSync(android.view.InputEvent event) {
                events.add("inject");
                return true;
            }
        };
        MotionEvent.PointerCoords a0 = new MotionEvent.PointerCoords();
        a0.x = 10;
        a0.y = 20;
        MotionEvent.PointerCoords a1 = new MotionEvent.PointerCoords();
        a1.x = 10;
        a1.y = 30;
        MotionEvent.PointerCoords a2 = new MotionEvent.PointerCoords();
        a2.x = 10;
        a2.y = 40;
        MotionEvent.PointerCoords b0 = new MotionEvent.PointerCoords();
        b0.x = 50;
        b0.y = 20;
        MotionEvent.PointerCoords b1 = new MotionEvent.PointerCoords();
        b1.x = 50;
        b1.y = 30;
        MotionEvent.PointerCoords b2 = new MotionEvent.PointerCoords();
        b2.x = 50;
        b2.y = 40;

        assertTrue(controller.performMultiPointerGesture(3,
                new MotionEvent.PointerCoords[]{a0, a1, a2},
                new MotionEvent.PointerCoords[]{b0, b1, b2}));
        // DOWN, POINTER_DOWN, two MOVEs (including the final point), POINTER_UP, UP.
        assertEquals(6, events.size() / 2);
        for (int i = 0; i < events.size(); i += 2) {
            assertEquals("display:3", events.get(i));
            assertEquals("inject", events.get(i + 1));
        }

        events.clear();
        displayIds.clear();
        assertFalse(controller.performMultiPointerGesture(-1,
                new MotionEvent.PointerCoords[]{a0}, new MotionEvent.PointerCoords[]{b0}));
        assertTrue(events.isEmpty());
    }

    @Test
    public void touchControllerInteractivePointersTrackIdsAndDisplay() {
        List<String> events = new ArrayList<>();
        TouchController controller = new TouchController(null) {
            @Override
            boolean injectPointerEvent(long downTime, long eventTime, int action, int pointerCount,
                                       MotionEvent.PointerProperties[] properties,
                                       MotionEvent.PointerCoords[] pointerCoords, int displayId) {
                StringBuilder ids = new StringBuilder();
                for (int i = 0; i < pointerCount; i++) {
                    if (i > 0) ids.append(",");
                    ids.append(properties[i].id);
                }
                events.add(action + ":" + pointerCount + ":" + ids + "@" + displayId);
                return true;
            }
        };

        assertTrue(controller.pointerDown(0, 10, 20, 5));
        assertTrue(controller.pointerDown(1, 30, 40, 5));
        assertFalse(controller.pointerDown(2, 50, 60, 0));
        assertTrue(controller.pointerMove(1, 35, 45, 5));
        assertFalse(controller.pointerMove(9, 35, 45, 5));
        assertTrue(controller.pointerUp(1, 35, 45, 5));
        assertTrue(controller.pointerUp(0, 10, 20, 5));
        assertFalse(controller.pointerMove(0, 10, 20, 5));

        int pointerDown = MotionEvent.ACTION_POINTER_DOWN
                | (1 << MotionEvent.ACTION_POINTER_INDEX_SHIFT);
        int pointerUp = MotionEvent.ACTION_POINTER_UP
                | (1 << MotionEvent.ACTION_POINTER_INDEX_SHIFT);
        assertEquals(Arrays.asList(
                MotionEvent.ACTION_DOWN + ":1:0@5",
                pointerDown + ":2:0,1@5",
                MotionEvent.ACTION_MOVE + ":2:0,1@5",
                pointerUp + ":2:0,1@5",
                MotionEvent.ACTION_UP + ":1:0@5"
        ), events);
    }

    @Test
    public void touchControllerThreePointerGestureUsesConsistentPointerSet() {
        List<String> events = new ArrayList<>();
        TouchController controller = new TouchController(null) {
            @Override
            boolean injectPointerEvent(long downTime, long eventTime, int action, int pointerCount,
                                       MotionEvent.PointerProperties[] properties,
                                       MotionEvent.PointerCoords[] pointerCoords, int displayId) {
                StringBuilder ids = new StringBuilder();
                for (int i = 0; i < pointerCount; i++) {
                    if (i > 0) ids.append(",");
                    ids.append(properties[i].id);
                }
                events.add(action + ":" + pointerCount + ":" + ids + "@" + displayId);
                return true;
            }
        };
        MotionEvent.PointerCoords[][] touches = new MotionEvent.PointerCoords[3][2];
        for (int i = 0; i < 3; i++) {
            for (int j = 0; j < 2; j++) {
                MotionEvent.PointerCoords coords = new MotionEvent.PointerCoords();
                coords.x = 10 * i + j;
                coords.y = 20 + j;
                touches[i][j] = coords;
            }
        }

        assertTrue(controller.performMultiPointerGesture(0, touches));

        int pointerDown1 = MotionEvent.ACTION_POINTER_DOWN
                | (1 << MotionEvent.ACTION_POINTER_INDEX_SHIFT);
        int pointerDown2 = MotionEvent.ACTION_POINTER_DOWN
                | (2 << MotionEvent.ACTION_POINTER_INDEX_SHIFT);
        int pointerUp1 = MotionEvent.ACTION_POINTER_UP
                | (1 << MotionEvent.ACTION_POINTER_INDEX_SHIFT);
        int pointerUp2 = MotionEvent.ACTION_POINTER_UP
                | (2 << MotionEvent.ACTION_POINTER_INDEX_SHIFT);
        assertEquals(Arrays.asList(
                MotionEvent.ACTION_DOWN + ":1:0@0",
                pointerDown1 + ":2:0,1@0",
                pointerDown2 + ":3:0,1,2@0",
                MotionEvent.ACTION_MOVE + ":3:0,1,2@0",
                pointerUp2 + ":3:0,1,2@0",
                pointerUp1 + ":2:0,1@0",
                MotionEvent.ACTION_UP + ":1:0@0"
        ), events);
    }

    @Test
    public void touchControllerTouchDownAddsPointerZeroToActiveGesture() {
        List<String> events = new ArrayList<>();
        TouchController controller = new TouchController(null) {
            @Override
            boolean injectPointerEvent(long downTime, long eventTime, int action, int pointerCount,
                                       MotionEvent.PointerProperties[] properties,
                                       MotionEvent.PointerCoords[] pointerCoords, int displayId) {
                StringBuilder ids = new StringBuilder();
                for (int i = 0; i < pointerCount; i++) {
                    if (i > 0) ids.append(",");
                    ids.append(properties[i].id);
                }
                events.add(action + ":" + pointerCount + ":" + ids + "@" + displayId);
                return true;
            }
        };
        int pointerDown1 = MotionEvent.ACTION_POINTER_DOWN
                | (1 << MotionEvent.ACTION_POINTER_INDEX_SHIFT);
        int pointerUp1 = MotionEvent.ACTION_POINTER_UP
                | (1 << MotionEvent.ACTION_POINTER_INDEX_SHIFT);

        assertTrue(controller.pointerDown(1, 30, 40, 5));
        assertTrue(controller.touchDown(10, 20, 5));
        // A touch gesture already running on display 5 must ignore another display.
        assertFalse(controller.touchMove(15, 25, 0));
        assertTrue(controller.touchMove(15, 25, 5));
        assertFalse(controller.touchUp(20, 30, 4));
        assertTrue(controller.touchUp(20, 30, 5));
        // Pointer 0 can be pressed again while pointer 1 is still active.
        assertTrue(controller.touchDown(40, 50, 5));
        assertTrue(controller.touchUp(40, 50, 5));
        assertTrue(controller.pointerUp(1, 30, 40, 5));

        assertEquals(Arrays.asList(
                MotionEvent.ACTION_DOWN + ":1:1@5",
                pointerDown1 + ":2:1,0@5",
                MotionEvent.ACTION_MOVE + ":2:1,0@5",
                pointerUp1 + ":2:1,0@5",
                pointerDown1 + ":2:1,0@5",
                pointerUp1 + ":2:1,0@5",
                MotionEvent.ACTION_UP + ":1:1@5"
        ), events);
    }

    @Test
    public void touchControllerPerformActionsExecutesW3CPinch() throws IOException {
        String actionsJson = "["
                + "{\"type\":\"pointer\",\"id\":\"finger1\","
                + "\"parameters\":{\"pointerType\":\"touch\"},\"actions\":["
                + "{\"type\":\"pointerMove\",\"duration\":0,\"x\":10,\"y\":20},"
                + "{\"type\":\"pointerDown\",\"button\":0},"
                + "{\"type\":\"pointerMove\",\"duration\":0,\"x\":10,\"y\":40},"
                + "{\"type\":\"pointerUp\",\"button\":0}]},"
                + "{\"type\":\"pointer\",\"id\":\"finger2\","
                + "\"parameters\":{\"pointerType\":\"touch\"},\"actions\":["
                + "{\"type\":\"pointerMove\",\"duration\":0,\"x\":50,\"y\":20},"
                + "{\"type\":\"pointerDown\",\"button\":0},"
                + "{\"type\":\"pointerMove\",\"duration\":0,\"x\":50,\"y\":40},"
                + "{\"type\":\"pointerUp\",\"button\":0}]}]";
        Object actions = MAPPER.readValue(actionsJson, Object.class);
        List<String> events = new ArrayList<>();
        TouchController controller = new TouchController(null) {
            @Override
            boolean injectPointerEvent(long downTime, long eventTime, int action, int pointerCount,
                                       MotionEvent.PointerProperties[] properties,
                                       MotionEvent.PointerCoords[] pointerCoords, int displayId) {
                StringBuilder ids = new StringBuilder();
                for (int i = 0; i < pointerCount; i++) {
                    if (i > 0) ids.append(",");
                    ids.append(properties[i].id);
                }
                events.add(action + ":" + pointerCount + ":" + ids + "@" + displayId
                        + "@" + pointerCoords[0].x + "," + pointerCoords[0].y);
                return true;
            }
        };

        assertTrue(controller.performActions(5, actions));
        int pointerDown = MotionEvent.ACTION_POINTER_DOWN
                | (1 << MotionEvent.ACTION_POINTER_INDEX_SHIFT);
        int pointerUp = MotionEvent.ACTION_POINTER_UP
                | (1 << MotionEvent.ACTION_POINTER_INDEX_SHIFT);
        assertEquals(Arrays.asList(
                MotionEvent.ACTION_DOWN + ":1:0@5@10.0,20.0",
                pointerDown + ":2:0,1@5@10.0,20.0",
                MotionEvent.ACTION_MOVE + ":2:0,1@5@10.0,40.0",
                pointerUp + ":2:0,1@5@10.0,40.0",
                MotionEvent.ACTION_UP + ":1:0@5@10.0,40.0"
        ), events);

        // The {"actions": [...]} wrapper accepted by WebDriverAgent's /actions.
        Object wrapped = MAPPER.readValue("{\"actions\":" + actionsJson + "}", Object.class);
        assertTrue(controller.performActions(0, wrapped));
    }

    @Test
    public void touchControllerPerformActionsRejectsInvalidActionsSafely() throws IOException {
        List<String> events = new ArrayList<>();
        TouchController controller = new TouchController(null) {
            @Override
            boolean injectPointerEvent(long downTime, long eventTime, int action, int pointerCount,
                                       MotionEvent.PointerProperties[] properties,
                                       MotionEvent.PointerCoords[] pointerCoords, int displayId) {
                events.add("inject");
                return true;
            }
        };
        assertFalse(controller.performActions(0, null));
        assertFalse(controller.performActions(0, Collections.emptyList()));
        assertFalse(controller.performActions(0, MAPPER.readValue(
                "[{\"type\":\"key\",\"id\":\"k\",\"actions\":[{\"type\":\"keyDown\","
                        + "\"value\":\"a\"}]}]", Object.class)));
        assertFalse(controller.performActions(-1, MAPPER.readValue(
                "[{\"type\":\"pointer\",\"id\":\"finger1\",\"actions\":["
                        + "{\"type\":\"pointerMove\",\"duration\":0,\"x\":10,\"y\":20},"
                        + "{\"type\":\"pointerDown\",\"button\":0},"
                        + "{\"type\":\"pointerUp\",\"button\":0}]}]", Object.class)));
        assertTrue(events.isEmpty());
    }

    @Test
    public void touchControllerPerformActionsInterpolatesPointerMoveDuration() throws IOException {
        String actionsJson = "[{\"type\":\"pointer\",\"id\":\"finger1\","
                + "\"parameters\":{\"pointerType\":\"touch\"},\"actions\":["
                + "{\"type\":\"pointerMove\",\"duration\":0,\"x\":0,\"y\":0},"
                + "{\"type\":\"pointerDown\",\"button\":0},"
                + "{\"type\":\"pointerMove\",\"duration\":10,\"x\":100,\"y\":0},"
                + "{\"type\":\"pointerUp\",\"button\":0}]}]";
        Object actions = MAPPER.readValue(actionsJson, Object.class);
        List<Float> moveXs = new ArrayList<>();
        final float[] upX = new float[]{-1f};
        TouchController controller = new TouchController(null) {
            @Override
            boolean injectPointerEvent(long downTime, long eventTime, int action, int pointerCount,
                                       MotionEvent.PointerProperties[] properties,
                                       MotionEvent.PointerCoords[] pointerCoords, int displayId) {
                if (action == MotionEvent.ACTION_MOVE) {
                    moveXs.add(pointerCoords[0].x);
                } else if (action == MotionEvent.ACTION_UP) {
                    upX[0] = pointerCoords[0].x;
                }
                return true;
            }
        };

        assertTrue(controller.performActions(0, actions));
        assertTrue(moveXs.size() >= 2);
        assertEquals(100f, moveXs.get(moveXs.size() - 1), 0.01f);
        assertEquals(100f, upX[0], 0.01f);
    }
}
