package android.os;

/**
 * Minimal SystemClock stub for JVM unit tests in uiautomator2.
 */
public final class SystemClock {
    private static long now = 1000L;

    private SystemClock() {
    }

    public static long uptimeMillis() {
        return now++;
    }

    public static void sleep(long ms) {
    }
}
