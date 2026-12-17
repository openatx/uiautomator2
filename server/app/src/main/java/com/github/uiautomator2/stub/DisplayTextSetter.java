package com.github.uiautomator2.stub;

import android.view.Display;

/**
 * Applies the focus click policy for ACTION_SET_TEXT.
 *
 * ACTION_SET_TEXT works without focus. The default display keeps the historical
 * focus click, while a secondary display must not click the field: that
 * requests input focus and steals the main display's active IME session,
 * dismissing its keyboard.
 */
final class DisplayTextSetter {
    interface Node {
        void click();

        void setText(String text);
    }

    private DisplayTextSetter() {
    }

    static boolean setText(int displayId, Node node, String text) {
        if (displayId == Display.DEFAULT_DISPLAY) {
            node.click();
        }
        node.setText(text);
        return true;
    }
}
