package com.axx.mobile;

import android.content.Context;
import java.util.UUID;
import org.json.JSONObject;

/**
 * Reads and changes Axx's shape from the home screen with the same routes the app's Character panel uses
 * (/v1/appearance, /v1/avatar/customize, /v1/avatar/operation) over the same pinned connection. The PC owns the
 * character: every step starts from what the PC reports now, one change is sent under its own operation id, and an
 * unconfirmed change is never sent again by itself.
 */
final class AxxAvatarClient {
    private AxxAvatarClient() {}

    static final int FORMS = 24, PALETTES = 9;
    static final String[] FINISHES = {"obsidian", "prism", "smoke"};
    static final String[] STEPS = {"form+", "form-", "palette+", "palette-", "finish", "sync"};

    /** A step is one of the fixed words above or an absolute pick: form=0..23, palette=0..8, finish=obsidian|prism|smoke. Nothing else is sent to the PC. */
    static boolean validStep(String step) {
        if (step == null) return false;
        for (String known : STEPS) if (known.equals(step)) return true;
        if (step.matches("form=[0-9]{1,2}")) return Integer.parseInt(step.substring(5)) < FORMS;
        if (step.matches("palette=[0-9]")) return Integer.parseInt(step.substring(8)) < PALETTES;
        if (step.startsWith("finish=")) for (String finish : FINISHES) if (step.equals("finish=" + finish)) return true;
        return false;
    }

    private static JSONObject profile(Context context) throws Exception {
        JSONObject profile = AxxPcClient.load(context);
        if (profile == null) throw new IllegalStateException("Enlaza tu PC en Axx Mobile primero.");
        return profile;
    }

    static int wrap(int value, int delta, int size) { return ((value + delta) % size + size) % size; }

    /** The look the PC reports right now. */
    static JSONObject read(Context context) throws Exception {
        JSONObject appearance = AxxPcClient.exchange(profile(context), "/v1/appearance", "GET", null).getJSONObject("data").getJSONObject("appearance");
        JSONObject settings = appearance.optJSONObject("settings");
        if (settings == null) settings = new JSONObject();
        return AxxAvatarWidget.sanitize(new JSONObject().put("version", 1).put("form", settings.optInt("form", 0))
            .put("palette", settings.optInt("palette", 0)).put("finish", appearance.optString("finish", FINISHES[0])));
    }

    /** The one input a step sends, computed from the PC's current look. Package-private for the on-device test. */
    static JSONObject inputs(String step, JSONObject now) throws Exception {
        int form = now.getInt("form"), palette = now.getInt("palette");
        switch (step) {
            case "form+": return new JSONObject().put("action", "settings").put("form", wrap(form, 1, FORMS));
            case "form-": return new JSONObject().put("action", "settings").put("form", wrap(form, -1, FORMS));
            case "palette+": return new JSONObject().put("action", "settings").put("palette", wrap(palette, 1, PALETTES));
            case "palette-": return new JSONObject().put("action", "settings").put("palette", wrap(palette, -1, PALETTES));
            case "finish": {
                int at = 0;
                for (int i = 0; i < FINISHES.length; i++) if (FINISHES[i].equals(now.getString("finish"))) at = i;
                return new JSONObject().put("action", "finish").put("finish", FINISHES[(at + 1) % FINISHES.length]);
            }
            default:
                if (!validStep(step)) throw new IllegalArgumentException("Unknown avatar step");
                if (step.startsWith("form=")) return new JSONObject().put("action", "settings").put("form", Integer.parseInt(step.substring(5)));
                if (step.startsWith("palette=")) return new JSONObject().put("action", "settings").put("palette", Integer.parseInt(step.substring(8)));
                return new JSONObject().put("action", "finish").put("finish", step.substring(7));
        }
    }

    private static boolean unchanged(JSONObject inputs, JSONObject now) {
        if (inputs.has("form")) return inputs.optInt("form", -1) == now.optInt("form");
        if (inputs.has("palette")) return inputs.optInt("palette", -1) == now.optInt("palette");
        return inputs.optString("finish").equals(now.optString("finish"));
    }

    /** Apply one step on the PC, wait for its confirmation, and return the look the PC reports afterwards. */
    static JSONObject step(Context context, String step) throws Exception {
        if ("sync".equals(step)) return read(context);
        JSONObject before = read(context), profile = profile(context), inputs = inputs(step, before);
        if (unchanged(inputs, before)) return before;   // tapping the look the PC already has sends nothing
        String operation = UUID.randomUUID().toString();
        JSONObject receipt = AxxPcClient.exchange(profile, "/v1/avatar/customize", "POST",
            new JSONObject().put("operation_id", operation).put("device_id", profile.getString("device_id")).put("inputs", inputs)).getJSONObject("data");
        for (int attempt = 0; attempt < 12; attempt++) {
            String state = receipt.optString("state", "");
            if ("succeeded".equals(state) && receipt.optBoolean("postconditions_passed", false)) return read(context);
            if ("failed".equals(state) || "blocked".equals(state) || "cancelled".equals(state) || "expired".equals(state)) {
                JSONObject error = receipt.optJSONObject("error");
                throw new IllegalStateException(error != null && error.optString("message", "").length() > 0 ? error.optString("message") : "La PC no aplicó el cambio.");
            }
            Thread.sleep(400);
            receipt = AxxPcClient.exchange(profile, "/v1/avatar/operation?operation_id=" + operation, "GET", null).getJSONObject("data");
        }
        throw new IllegalStateException("La PC no confirmó el cambio. No se repite solo; mira cómo está Axx y vuelve a tocar.");
    }
}
