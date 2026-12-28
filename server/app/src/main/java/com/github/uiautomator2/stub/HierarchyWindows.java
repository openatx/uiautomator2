package com.github.uiautomator2.stub;

import org.xmlpull.v1.XmlSerializer;

import java.io.IOException;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;

final class HierarchyWindows {

    private HierarchyWindows() {
    }

    static <T> Set<T> roots(List<T> windowRoots, T activeRoot) {
        Set<T> roots = new LinkedHashSet<>(windowRoots);
        if (activeRoot != null) {
            roots.add(activeRoot);
        }
        return roots;
    }

    static void writeAttributes(XmlSerializer serializer, int type, int layer)
            throws IOException {
        serializer.attribute("", "window-type", Integer.toString(type));
        serializer.attribute("", "window-layer", Integer.toString(layer));
    }
}
