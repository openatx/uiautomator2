package androidx.test.uiautomator;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import android.view.accessibility.AccessibilityNodeInfo;

import org.junit.Test;

/**
 * Regression tests for instance(n) inside a child selector chain, issue #262.
 *
 * <p>UiSelector is normally exercised on a device. The tests below feed the
 * criteria directly to {@link UiSelector#isMatchFor(AccessibilityNodeInfo, int)}
 * in the same order QueryController walks a window, which is where the bug
 * lived.
 */
public class UiSelectorInstanceTest {

    private static AccessibilityNodeInfo node(String className, String text) {
        AccessibilityNodeInfo node = new AccessibilityNodeInfo();
        node.className = className;
        node.text = text;
        return node;
    }

    private static UiSelector editText(int instance) {
        return new UiSelector().className("android.widget.EditText").instance(instance);
    }

    @Test
    public void instanceSelectsOnlyTheNthMatchingNode() {
        AccessibilityNodeInfo[] nodes = {
                node("android.widget.EditText", "first"),
                node("android.widget.EditText", "second"),
                node("android.widget.EditText", "third"),
        };

        for (int instance = 0; instance < nodes.length; instance++) {
            UiSelector selector = editText(instance);
            for (int i = 0; i < nodes.length; i++) {
                assertEquals("instance " + instance + " at node " + i,
                        i == instance, selector.isMatchFor(nodes[i], i));
            }
        }
    }

    @Test
    public void instanceDoesNotMatchLaterSiblings() {
        // d(className="EditText")[0].child(text="x") must only look below the
        // first EditText. QueryController searches that subtree first and, when
        // it finds nothing, asks the same selector about the following
        // siblings: those must not match any more, otherwise a node below a
        // sibling would satisfy the query (issue #262).
        UiSelector selector = editText(0);
        assertTrue(selector.isMatchFor(node("android.widget.EditText", "first"), 0));
        assertFalse(selector.isMatchFor(node("android.widget.EditText", "second"), 1));
        assertFalse(selector.isMatchFor(node("android.widget.EditText", "third"), 2));
    }

    @Test
    public void selectorWithoutInstanceMatchesEveryCandidate() {
        UiSelector selector = new UiSelector().className("android.widget.EditText");
        assertTrue(selector.isMatchFor(node("android.widget.EditText", "first"), 0));
        assertTrue(selector.isMatchFor(node("android.widget.EditText", "second"), 1));
        assertTrue(selector.isMatchFor(node("android.widget.EditText", "third"), 2));
    }

    @Test
    public void childChainKeepsEveryLevel() {
        // parent.child(A).child(B1) must stay nested; keeping only the last
        // child selector would make B1 under a sibling of A match too.
        UiSelector selector = new UiSelector().className("Parent");
        selector = selector.childSelector(new UiSelector().className("A").instance(0));
        selector = selector.childSelector(new UiSelector().text("B1"));

        UiSelector a = selector.getChildSelector();
        assertEquals("UiSelector[CLASS=A, INSTANCE=0, CHILD=UiSelector[TEXT=B1]]", a.toString());
        assertEquals("UiSelector[TEXT=B1]", a.getChildSelector().toString());
        assertEquals("UiSelector[CLASS=Parent, CHILD=UiSelector[CLASS=A, INSTANCE=0,"
                + " CHILD=UiSelector[TEXT=B1]]]", selector.toString());
    }
}
