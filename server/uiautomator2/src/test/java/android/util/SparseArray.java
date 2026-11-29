package android.util;

/**
 * JVM unit tests run against the mockable android.jar where every method of
 * SparseArray is a stub. UiSelector keeps its criteria in a SparseArray, so the
 * tests need a working implementation; a class in the test source set shadows
 * the stub on the unit test classpath.
 */
public class SparseArray<E> implements Cloneable {
    private int[] keys = new int[8];
    private Object[] values = new Object[8];
    private int size;

    public SparseArray() {
    }

    @Override
    public SparseArray<E> clone() {
        SparseArray<E> copy = new SparseArray<>();
        copy.keys = keys.clone();
        copy.values = values.clone();
        copy.size = size;
        return copy;
    }

    public int indexOfKey(int key) {
        for (int i = 0; i < size; i++) {
            if (keys[i] == key) {
                return i;
            }
        }
        return -1;
    }

    @SuppressWarnings("unchecked")
    public E get(int key) {
        return get(key, null);
    }

    @SuppressWarnings("unchecked")
    public E get(int key, E defaultValue) {
        int i = indexOfKey(key);
        return i < 0 ? defaultValue : (E) values[i];
    }

    public void put(int key, E value) {
        int i = indexOfKey(key);
        if (i >= 0) {
            values[i] = value;
            return;
        }
        if (size == keys.length) {
            keys = java.util.Arrays.copyOf(keys, size * 2);
            values = java.util.Arrays.copyOf(values, size * 2);
        }
        keys[size] = key;
        values[size] = value;
        size++;
    }

    public int size() {
        return size;
    }

    public int keyAt(int index) {
        return keys[index];
    }

    @SuppressWarnings("unchecked")
    public E valueAt(int index) {
        return (E) values[index];
    }
}
