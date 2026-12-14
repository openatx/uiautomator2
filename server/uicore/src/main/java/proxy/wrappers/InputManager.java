package proxy.wrappers;

import android.view.InputEvent;

import com.genymobile.scrcpy.Ln;

import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;

import proxy.Bridge;

public final class InputManager {

    public static final int INJECT_INPUT_EVENT_MODE_ASYNC = 0;
    public static final int INJECT_INPUT_EVENT_MODE_WAIT_FOR_RESULT = 1;
    public static final int INJECT_INPUT_EVENT_MODE_WAIT_FOR_FINISH = 2;

    private final android.hardware.input.InputManager manager;
    private Method injectInputEventMethod;
    private Method injectInputEventTargetedMethod;

    private static Method setDisplayIdMethod;

    public InputManager(android.hardware.input.InputManager manager) {
        this.manager = manager;
    }

    private Method getInjectInputEventMethod() throws NoSuchMethodException {
        if (injectInputEventMethod == null) {
            injectInputEventMethod = manager.getClass().getMethod("injectInputEvent", InputEvent.class, int.class);
        }
        return injectInputEventMethod;
    }

    private Method getInjectInputEventTargetedMethod() throws NoSuchMethodException {
        if (injectInputEventTargetedMethod == null) {
            // Android 13 (API 33) added injectInputEvent(InputEvent, int, int):
            // the last argument is the uid of the window allowed to receive the
            // event. The system drops the event when that window has no input
            // focus, so it cannot leak to the focused window of another display.
            injectInputEventTargetedMethod = manager.getClass()
                    .getMethod("injectInputEvent", InputEvent.class, int.class, int.class);
        }
        return injectInputEventTargetedMethod;
    }

    public boolean injectInputEvent(InputEvent inputEvent, int mode) {
        try {
            Method method = getInjectInputEventMethod();
            return (boolean) method.invoke(manager, inputEvent, mode);
        } catch (InvocationTargetException | IllegalAccessException | NoSuchMethodException e) {
            Ln.e("Could not invoke method", e);
            return false;
        }
    }

    /**
     * Inject an event only if {@code targetUid} owns the focused window.
     *
     * Returns false on Android 12 and older, where the overload does not exist.
     */
    public boolean injectInputEvent(InputEvent inputEvent, int mode, int targetUid) {
        try {
            Method method = getInjectInputEventTargetedMethod();
            return (boolean) method.invoke(manager, inputEvent, mode, targetUid);
        } catch (InvocationTargetException | IllegalAccessException | NoSuchMethodException e) {
            // Expected on Android 12 and older; callers fall back to the
            // non-targeted injection path.
            Ln.d("Could not inject a targeted input event: " + e.getClass().getSimpleName());
            return false;
        }
    }

    /**
     * Targeted injection through the process wide InputManager.
     *
     * This is the static entry point used by the uiautomator2 library, which
     * does not own a ServiceManager instance.
     */
    public static boolean injectInputEventTargeted(InputEvent inputEvent, int targetUid) {
        try {
            return Bridge.getInstance().getInputManager()
                    .injectInputEvent(inputEvent, INJECT_INPUT_EVENT_MODE_WAIT_FOR_FINISH, targetUid);
        } catch (Throwable t) {
            Ln.d("Targeted injection through InputManager unavailable: "
                    + t.getClass().getSimpleName());
        }
        // Android 14 moved the implementation to InputManagerGlobal; keep a
        // second entry point so a device that removed the wrapper still gets
        // directed injection instead of silently falling back.
        try {
            Class<?> cls = Class.forName("android.hardware.input.InputManagerGlobal");
            Object manager = cls.getMethod("getInstance").invoke(null);
            Method method = cls.getMethod("injectInputEvent", InputEvent.class, int.class, int.class);
            return (boolean) method.invoke(manager, inputEvent,
                    INJECT_INPUT_EVENT_MODE_WAIT_FOR_FINISH, targetUid);
        } catch (Throwable t) {
            Ln.d("Targeted injection unavailable: " + t.getClass().getSimpleName());
            return false;
        }
    }

    private static Method getSetDisplayIdMethod() throws NoSuchMethodException {
        if (setDisplayIdMethod == null) {
            setDisplayIdMethod = InputEvent.class.getMethod("setDisplayId", int.class);
        }
        return setDisplayIdMethod;
    }

    public static boolean setDisplayId(InputEvent inputEvent, int displayId) {
        try {
            Method method = getSetDisplayIdMethod();
            method.invoke(inputEvent, displayId);
            return true;
        } catch (InvocationTargetException | IllegalAccessException | NoSuchMethodException e) {
            Ln.e("Cannot associate a display id to the input event", e);
            return false;
        }
    }
}
