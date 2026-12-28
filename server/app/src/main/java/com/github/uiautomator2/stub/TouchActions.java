package com.github.uiautomator2.stub;

import android.os.SystemClock;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * Executes W3C WebDriver actions (the same action sequence accepted by
 * WebDriverAgent's {@code POST /actions} endpoint) as Android touch events.
 *
 * <p>Only pointer sources with pointerType "touch" are supported. Each pointer
 * source is mapped to a stable Android pointer id for the duration of the
 * request.</p>
 */
final class TouchActions {
    private static final int FRAME_DELAY_MILLIS = 5;

    private TouchActions() {
    }

    static boolean perform(TouchController controller, int displayId, Object config) {
        List<Map<String, Object>> rawSources = extractSources(config);
        if (rawSources == null || rawSources.isEmpty()) {
            return false;
        }

        List<PointerSource> sources = new ArrayList<>();
        int nextPointerId = 0;
        int maxSteps = 0;
        for (Map<String, Object> rawSource : rawSources) {
            String type = asString(rawSource.get("type"));
            if ("none".equals(type)) {
                List<ActionStep> steps = parseSteps(rawSource.get("actions"), false);
                if (steps == null) {
                    return false;
                }
                sources.add(new PointerSource(-1, steps));
                maxSteps = Math.max(maxSteps, steps.size());
                continue;
            }
            if (!"pointer".equals(type)) {
                return false;
            }
            Object parameters = rawSource.get("parameters");
            if (parameters instanceof Map) {
                Object pointerType = ((Map<?, ?>) parameters).get("pointerType");
                if (pointerType != null && !"touch".equals(asString(pointerType))) {
                    return false;
                }
            } else if (parameters != null) {
                return false;
            }
            List<ActionStep> steps = parseSteps(rawSource.get("actions"), true);
            if (steps == null) {
                return false;
            }
            sources.add(new PointerSource(nextPointerId++, steps));
            maxSteps = Math.max(maxSteps, steps.size());
        }

        if (sources.isEmpty() || maxSteps == 0) {
            return false;
        }

        float[] posX = new float[sources.size()];
        float[] posY = new float[sources.size()];
        boolean[] pressed = new boolean[sources.size()];
        boolean ok = true;
        try {
            ok = execute(controller, displayId, sources, maxSteps, posX, posY, pressed);
        } finally {
            for (int i = sources.size() - 1; i >= 0; i--) {
                PointerSource source = sources.get(i);
                if (pressed[i] && source.pointerId >= 0) {
                    controller.pointerUp(source.pointerId, posX[i], posY[i], displayId);
                    pressed[i] = false;
                }
            }
        }
        return ok;
    }

    private static boolean execute(TouchController controller, int displayId,
                                   List<PointerSource> sources, int maxSteps,
                                   float[] posX, float[] posY, boolean[] pressed) {
        for (int stepIndex = 0; stepIndex < maxSteps; stepIndex++) {
            ActionStep[] tick = new ActionStep[sources.size()];
            long tickDuration = 0;
            for (int i = 0; i < sources.size(); i++) {
                List<ActionStep> steps = sources.get(i).steps;
                if (stepIndex < steps.size()) {
                    tick[i] = steps.get(stepIndex);
                    tickDuration = Math.max(tickDuration, tick[i].duration);
                }
            }

            for (int i = 0; i < sources.size(); i++) {
                ActionStep step = tick[i];
                if (step == null || !"pointerDown".equals(step.type)) {
                    continue;
                }
                PointerSource source = sources.get(i);
                if (source.pointerId < 0 || pressed[i]) {
                    return false;
                }
                if (!controller.pointerDown(source.pointerId, posX[i], posY[i], displayId)) {
                    return false;
                }
                pressed[i] = true;
            }

            for (int i = sources.size() - 1; i >= 0; i--) {
                ActionStep step = tick[i];
                if (step == null || !("pointerUp".equals(step.type)
                        || "pointerCancel".equals(step.type))) {
                    continue;
                }
                PointerSource source = sources.get(i);
                if (source.pointerId < 0 || !pressed[i]) {
                    return false;
                }
                if (!controller.pointerUp(source.pointerId, posX[i], posY[i], displayId)) {
                    return false;
                }
                pressed[i] = false;
            }

            float[] startX = posX.clone();
            float[] startY = posY.clone();
            if (tickDuration > 0) {
                int frames = (int) Math.max(1, (tickDuration + FRAME_DELAY_MILLIS - 1)
                        / FRAME_DELAY_MILLIS);
                long interval = Math.max(1, tickDuration / frames);
                for (int frame = 1; frame <= frames; frame++) {
                    float elapsed = (float) frame * tickDuration / frames;
                    if (!applyMoves(controller, displayId, sources, tick, pressed,
                            posX, posY, startX, startY, elapsed)) {
                        return false;
                    }
                    SystemClock.sleep(interval);
                }
            } else {
                if (!applyMoves(controller, displayId, sources, tick, pressed,
                        posX, posY, startX, startY, Float.MAX_VALUE)) {
                    return false;
                }
            }
        }
        return true;
    }

    private static boolean applyMoves(TouchController controller, int displayId,
                                      List<PointerSource> sources, ActionStep[] tick,
                                      boolean[] pressed, float[] posX, float[] posY,
                                      float[] startX, float[] startY, float elapsedMillis) {
        Map<Integer, float[]> updates = new LinkedHashMap<>();
        for (int i = 0; i < sources.size(); i++) {
            ActionStep step = tick[i];
            if (step == null || !"pointerMove".equals(step.type)) {
                continue;
            }
            float progress = step.duration <= 0
                    ? 1f
                    : Math.min(1f, elapsedMillis / step.duration);
            posX[i] = startX[i] + (step.x - startX[i]) * progress;
            posY[i] = startY[i] + (step.y - startY[i]) * progress;
            if (pressed[i] && sources.get(i).pointerId >= 0) {
                updates.put(sources.get(i).pointerId, new float[]{posX[i], posY[i]});
            }
        }
        if (updates.isEmpty()) {
            return true;
        }
        return controller.moveActivePointers(displayId, updates);
    }

    private static List<Map<String, Object>> extractSources(Object config) {
        Object raw = config;
        if (raw instanceof Map) {
            raw = ((Map<?, ?>) raw).get("actions");
        }
        if (!(raw instanceof List)) {
            return null;
        }
        List<Map<String, Object>> sources = new ArrayList<>();
        for (Object item : (List<?>) raw) {
            if (!(item instanceof Map)) {
                return null;
            }
            Map<String, Object> source = new LinkedHashMap<>();
            for (Map.Entry<?, ?> entry : ((Map<?, ?>) item).entrySet()) {
                if (!(entry.getKey() instanceof String)) {
                    return null;
                }
                source.put((String) entry.getKey(), entry.getValue());
            }
            sources.add(source);
        }
        return sources;
    }

    private static List<ActionStep> parseSteps(Object rawSteps, boolean pointerSource) {
        if (!(rawSteps instanceof List)) {
            return null;
        }
        List<ActionStep> steps = new ArrayList<>();
        for (Object item : (List<?>) rawSteps) {
            if (!(item instanceof Map)) {
                return null;
            }
            Map<?, ?> action = (Map<?, ?>) item;
            String type = asString(action.get("type"));
            if ("pause".equals(type)) {
                long duration = parseDuration(action.get("duration"));
                if (duration < 0) {
                    return null;
                }
                steps.add(new ActionStep("pause", 0f, 0f, duration));
                continue;
            }
            if (!pointerSource) {
                return null;
            }
            if ("pointerMove".equals(type)) {
                Double x = asDouble(action.get("x"));
                Double y = asDouble(action.get("y"));
                long duration = parseDuration(action.get("duration"));
                if (x == null || y == null || duration < 0) {
                    return null;
                }
                Object origin = action.get("origin");
                if (origin != null && !"viewport".equals(asString(origin))) {
                    return null;
                }
                steps.add(new ActionStep("pointerMove", x.floatValue(), y.floatValue(), duration));
            } else if ("pointerDown".equals(type) || "pointerUp".equals(type)
                    || "pointerCancel".equals(type)) {
                if (action.get("button") != null && asDouble(action.get("button")) == null) {
                    return null;
                }
                steps.add(new ActionStep(type, 0f, 0f, 0));
            } else {
                return null;
            }
        }
        return steps;
    }

    private static long parseDuration(Object value) {
        if (value == null) {
            return 0;
        }
        Double duration = asDouble(value);
        if (duration == null || duration.isNaN() || duration.isInfinite() || duration < 0) {
            return -1;
        }
        return Math.round(duration);
    }

    private static Double asDouble(Object value) {
        if (value instanceof Number) {
            return ((Number) value).doubleValue();
        }
        return null;
    }

    private static String asString(Object value) {
        return value == null ? null : String.valueOf(value);
    }

    private static final class PointerSource {
        final int pointerId;
        final List<ActionStep> steps;

        PointerSource(int pointerId, List<ActionStep> steps) {
            this.pointerId = pointerId;
            this.steps = steps;
        }
    }

    private static final class ActionStep {
        final String type;
        final float x;
        final float y;
        final long duration;

        ActionStep(String type, float x, float y, long duration) {
            this.type = type;
            this.x = x;
            this.y = y;
            this.duration = duration;
        }
    }
}
