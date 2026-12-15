package androidx.test.uiautomator;

import android.content.Context;
import android.content.ContextWrapper;
import android.os.Build;
import android.os.Bundle;
import android.view.Display;

import androidx.annotation.RequiresApi;

import org.junit.Test;

import static org.junit.Assert.assertNotSame;
import static org.junit.Assert.assertSame;

/**
 * Verifies Android 17's missing ApplicationSharedMemory workaround: a rejected
 * createWindowContext() must fall back to the base context instead of crashing
 * every selector lookup.
 */
@RequiresApi(Build.VERSION_CODES.S)
public class UiDeviceContextFallbackTest {

    private static class FailingContext extends ContextWrapper {
        FailingContext() {
            super(null);
        }

        @Override
        public Context createWindowContext(Display display, int type, Bundle options) {
            throw new IllegalStateException("ApplicationSharedMemory not initialized");
        }
    }

    private static class NullContext extends ContextWrapper {
        NullContext() {
            super(null);
        }

        @Override
        public Context createWindowContext(Display display, int type, Bundle options) {
            return null;
        }
    }

    private static class WorkingContext extends ContextWrapper {
        Context child;

        WorkingContext() {
            super(null);
        }

        @Override
        public Context createWindowContext(Display display, int type, Bundle options) {
            child = new ContextWrapper(null);
            return child;
        }
    }

    @Test
    public void fallsBackWhenCreateWindowContextThrows() {
        Context base = new FailingContext();
        assertSame(base, UiDevice.createWindowContextOrFallback(base, null));
    }

    @Test
    public void fallsBackWhenCreateWindowContextReturnsNull() {
        Context base = new NullContext();
        assertSame(base, UiDevice.createWindowContextOrFallback(base, null));
    }

    @Test
    public void returnsCreatedWindowContextWhenAvailable() {
        WorkingContext base = new WorkingContext();
        Context result = UiDevice.createWindowContextOrFallback(base, null);
        assertSame(base.child, result);
        assertNotSame(base, result);
    }
}
