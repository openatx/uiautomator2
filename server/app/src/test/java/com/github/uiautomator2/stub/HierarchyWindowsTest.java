package com.github.uiautomator2.stub;

import org.junit.Test;
import org.xmlpull.v1.XmlSerializer;

import java.io.IOException;
import java.lang.reflect.InvocationHandler;
import java.lang.reflect.Method;
import java.lang.reflect.Proxy;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;

import static org.junit.Assert.assertEquals;

public class HierarchyWindowsTest {

    private static List<String> roots(List<String> windowRoots, String activeRoot) {
        return new ArrayList<>(HierarchyWindows.roots(windowRoots, activeRoot));
    }

    @Test
    public void windowOrderIsKeptAndTheActiveWindowIsNotRepeated() {
        assertEquals(Arrays.asList("status bar", "dialog", "app"),
                roots(Arrays.asList("status bar", "dialog", "app"), "app"));
    }

    @Test
    public void activeWindowMissingFromTheListComesLast() {
        assertEquals(Arrays.asList("status bar", "app"),
                roots(Collections.singletonList("status bar"), "app"));
    }

    @Test
    public void missingActiveWindowAddsNothing() {
        assertEquals(Collections.singletonList("app"),
                roots(Collections.singletonList("app"), null));
    }

    @Test
    public void typeAndLayerAreWrittenAsNumbers() throws IOException {
        final List<String> written = new ArrayList<>();
        XmlSerializer serializer = (XmlSerializer) Proxy.newProxyInstance(
                XmlSerializer.class.getClassLoader(),
                new Class<?>[] {XmlSerializer.class},
                new InvocationHandler() {
                    @Override
                    public Object invoke(Object proxy, Method method, Object[] args) {
                        written.add(method.getName() + Arrays.toString(args));
                        return proxy;
                    }
                });

        HierarchyWindows.writeAttributes(serializer, 3, 21);

        assertEquals(Arrays.asList(
                "attribute[, window-type, 3]",
                "attribute[, window-layer, 21]"), written);
    }
}
