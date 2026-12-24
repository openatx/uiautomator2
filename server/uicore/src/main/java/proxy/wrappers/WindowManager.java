package proxy.wrappers;

import android.os.Build;
import android.os.IInterface;
import android.view.IRotationWatcher;

import com.genymobile.scrcpy.Ln;

import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;

public final class WindowManager {
    private final IInterface manager;

    // Values of the IWindowManager display IME policies, stable since Android 12.
    // HIDE keeps the input method away from the display entirely; FALLBACK_DISPLAY
    // puts it on the default display, which is what a virtual display does anyway
    // and why its keyboard covers the physical screen.
    public static final int DISPLAY_IME_POLICY_LOCAL = 0;
    public static final int DISPLAY_IME_POLICY_FALLBACK_DISPLAY = 1;
    public static final int DISPLAY_IME_POLICY_HIDE = 2;

    private Method getRotationMethod;
    private Method freezeRotationMethod;
    private Method isRotationFrozenMethod;
    private Method thawRotationMethod;
    private Method getDisplayImePolicyMethod;
    private Method setDisplayImePolicyMethod;


    public WindowManager(IInterface manager) {
        this.manager = manager;
    }

    private Method getGetRotationMethod() throws NoSuchMethodException {
        if (getRotationMethod == null) {
            Class<?> cls = manager.getClass();
            try {
                // method changed since this commit:
                // https://android.googlesource.com/platform/frameworks/base/+/8ee7285128c3843401d4c4d0412cd66e86ba49e3%5E%21/#F2
                getRotationMethod = cls.getMethod("getDefaultDisplayRotation");
            } catch (NoSuchMethodException e) {
                // old version
                getRotationMethod = cls.getMethod("getRotation");
            }
        }
        return getRotationMethod;
    }

    private Method getFreezeRotationMethod() throws NoSuchMethodException {
        if (freezeRotationMethod == null) {
            freezeRotationMethod = manager.getClass().getMethod("freezeRotation", int.class);
        }
        return freezeRotationMethod;
    }

    private Method getIsRotationFrozenMethod() throws NoSuchMethodException {
        if (isRotationFrozenMethod == null) {
            isRotationFrozenMethod = manager.getClass().getMethod("isRotationFrozen");
        }
        return isRotationFrozenMethod;
    }

    private Method getThawRotationMethod() throws NoSuchMethodException {
        if (thawRotationMethod == null) {
            thawRotationMethod = manager.getClass().getMethod("thawRotation");
        }
        return thawRotationMethod;
    }

    public int getRotation() {
        try {
            Method method = getGetRotationMethod();
            return (int) method.invoke(manager);
        } catch (InvocationTargetException | IllegalAccessException | NoSuchMethodException e) {
            Ln.e("Could not invoke method", e);
            return 0;
        }
    }

    public void freezeRotation(int rotation) {
        try {
            Method method = getFreezeRotationMethod();
            method.invoke(manager, rotation);
        } catch (InvocationTargetException | IllegalAccessException | NoSuchMethodException e) {
            Ln.e("Could not invoke method", e);
        }
    }

    public boolean isRotationFrozen() {
        try {
            Method method = getIsRotationFrozenMethod();
            return (boolean) method.invoke(manager);
        } catch (InvocationTargetException | IllegalAccessException | NoSuchMethodException e) {
            Ln.e("Could not invoke method", e);
            return false;
        }
    }

    public void thawRotation() {
        try {
            Method method = getThawRotationMethod();
            method.invoke(manager);
        } catch (InvocationTargetException | IllegalAccessException | NoSuchMethodException e) {
            Ln.e("Could not invoke method", e);
        }
    }

    public void registerRotationWatcher(IRotationWatcher rotationWatcher, int displayId) {
        try {
            Class<?> cls = manager.getClass();
            try {
                // display parameter added since this commit:
                // https://android.googlesource.com/platform/frameworks/base/+/35fa3c26adcb5f6577849fd0df5228b1f67cf2c6%5E%21/#F1
                cls.getMethod("watchRotation", IRotationWatcher.class, int.class).invoke(manager, rotationWatcher, displayId);
            } catch (NoSuchMethodException e) {
                // old version
                cls.getMethod("watchRotation", IRotationWatcher.class).invoke(manager, rotationWatcher);
            }
        } catch (Exception e) {
            throw new AssertionError(e);
        }
    }

    // Android 12 (API 31) added the dedicated policy methods; Android 10/11 only
    // know shouldShowIme, which cannot express HIDE.
    private static boolean hasDisplayImePolicyApi() {
        return Build.VERSION.SDK_INT >= Build.VERSION_CODES.S;
    }

    private Method getSetDisplayImePolicyMethod() throws NoSuchMethodException {
        if (setDisplayImePolicyMethod == null) {
            if (hasDisplayImePolicyApi()) {
                setDisplayImePolicyMethod = manager.getClass().getMethod("setDisplayImePolicy", int.class, int.class);
            } else {
                setDisplayImePolicyMethod = manager.getClass().getMethod("setShouldShowIme", int.class, boolean.class);
            }
        }
        return setDisplayImePolicyMethod;
    }

    /**
     * Sets the IME policy of a display.
     *
     * @return false when the platform refused or cannot express the policy,
     *         so the caller can report the failure instead of assuming the
     *         keyboard stayed hidden
     */
    public boolean setDisplayImePolicy(int displayId, int policy) {
        try {
            Method method = getSetDisplayImePolicyMethod();
            if (hasDisplayImePolicyApi()) {
                method.invoke(manager, displayId, policy);
                return true;
            }
            // The shouldShowIme fallback cannot express HIDE: report that
            // honestly rather than silently leaving the keyboard enabled.
            if (policy == DISPLAY_IME_POLICY_HIDE) {
                Ln.w("DISPLAY_IME_POLICY_HIDE is not supported before Android 12");
                return false;
            }
            method.invoke(manager, displayId, policy == DISPLAY_IME_POLICY_LOCAL);
            return true;
        } catch (InvocationTargetException | IllegalAccessException | NoSuchMethodException e) {
            // A device that dropped the hidden API must not make setDisplayImePolicy
            // pretend success; the caller reads the policy back to verify anyway.
            Ln.e("Could not set the display IME policy of display " + displayId, e);
            return false;
        }
    }

    private Method getGetDisplayImePolicyMethod() throws NoSuchMethodException {
        if (getDisplayImePolicyMethod == null) {
            if (hasDisplayImePolicyApi()) {
                getDisplayImePolicyMethod = manager.getClass().getMethod("getDisplayImePolicy", int.class);
            } else {
                getDisplayImePolicyMethod = manager.getClass().getMethod("shouldShowIme", int.class);
            }
        }
        return getDisplayImePolicyMethod;
    }

    /**
     * Reads the IME policy of a display.
     *
     * @return the policy value, or -1 when the platform cannot report one
     */
    public int getDisplayImePolicy(int displayId) {
        try {
            Method method = getGetDisplayImePolicyMethod();
            if (hasDisplayImePolicyApi()) {
                return (int) method.invoke(manager, displayId);
            }
            boolean shouldShowIme = (boolean) method.invoke(manager, displayId);
            return shouldShowIme ? DISPLAY_IME_POLICY_LOCAL : DISPLAY_IME_POLICY_FALLBACK_DISPLAY;
        } catch (InvocationTargetException | IllegalAccessException | NoSuchMethodException e) {
            Ln.e("Could not read the display IME policy of display " + displayId, e);
            return -1;
        }
    }
}
