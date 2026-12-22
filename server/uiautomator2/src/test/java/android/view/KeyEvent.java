package android.view;

/**
 * Minimal KeyEvent stub for JVM unit tests in uiautomator2.
 */
public class KeyEvent extends InputEvent {
    public static final int ACTION_DOWN = 0;
    public static final int ACTION_UP = 1;

    public static final int KEYCODE_BACK = 4;
    public static final int KEYCODE_A = 29;
    public static final int KEYCODE_ENTER = 66;
    public static final int FLAG_EDITOR_ACTION = 0x10;

    private final int action;
    private final int keyCode;
    private final int metaState;
    private final int flags;

    public KeyEvent(int action, int keyCode) {
        this(0, 0, action, keyCode, 0, 0, 0, 0, 0, 0);
    }

    public KeyEvent(long downTime, long eventTime, int action, int keyCode, int repeat,
            int metaState, int deviceId, int scanCode, int flags, int source) {
        this.action = action;
        this.keyCode = keyCode;
        this.metaState = metaState;
        this.flags = flags;
    }

    public static KeyEvent changeTimeRepeat(KeyEvent event, long eventTime, int newRepeat) {
        return event;
    }

    public int getAction() {
        return action;
    }

    public int getKeyCode() {
        return keyCode;
    }

    public int getMetaState() {
        return metaState;
    }

    public int getFlags() {
        return flags;
    }

    @Override
    public int getDeviceId() {
        return 0;
    }

    @Override
    public int getSource() {
        return 0;
    }

    @Override
    public long getEventTime() {
        return 0;
    }

    @Override
    public void writeToParcel(android.os.Parcel dest, int flags) {
    }
}
