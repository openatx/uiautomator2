package android.view.accessibility;

/**
 * Minimal node for the JVM unit tests: only the accessors UiSelector reads are
 * implemented, backed by plain fields. Like SparseArray this class shadows the
 * stub in the mockable android.jar on the unit test classpath.
 */
public class AccessibilityNodeInfo {
    public String text;
    public String contentDescription;
    public String className;
    public String packageName;
    public String viewIdResourceName;

    public boolean enabled = true;
    public boolean focused;
    public boolean focusable = true;
    public boolean scrollable;
    public boolean selected;
    public boolean checked;
    public boolean clickable = true;
    public boolean checkable;
    public boolean longClickable;

    public CharSequence getText() {
        return text;
    }

    public CharSequence getContentDescription() {
        return contentDescription;
    }

    public CharSequence getClassName() {
        return className;
    }

    public CharSequence getPackageName() {
        return packageName;
    }

    public String getViewIdResourceName() {
        return viewIdResourceName;
    }

    public boolean isEnabled() {
        return enabled;
    }

    public boolean isFocused() {
        return focused;
    }

    public boolean isFocusable() {
        return focusable;
    }

    public boolean isScrollable() {
        return scrollable;
    }

    public boolean isSelected() {
        return selected;
    }

    public boolean isChecked() {
        return checked;
    }

    public boolean isClickable() {
        return clickable;
    }

    public boolean isCheckable() {
        return checkable;
    }

    public boolean isLongClickable() {
        return longClickable;
    }
}
