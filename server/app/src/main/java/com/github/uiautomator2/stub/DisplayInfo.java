package com.github.uiautomator2.stub;

/** One display as reported by getDisplays(). */
public class DisplayInfo {
    private final int id;
    private final int width;
    private final int height;

    public DisplayInfo(int id, int width, int height) {
        this.id = id;
        this.width = width;
        this.height = height;
    }

    public int getId() {
        return id;
    }

    public int getWidth() {
        return width;
    }

    public int getHeight() {
        return height;
    }
}
