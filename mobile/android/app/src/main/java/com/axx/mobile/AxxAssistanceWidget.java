package com.axx.mobile;

import org.json.JSONObject;

public class AxxAssistanceWidget extends AxxCenterWidget {
    @Override String kind() { return "assistance"; }
    @Override String title() { return "Asistencia"; }
    @Override int color() { return 0xFF57D6A0; }
    @Override String[] lines(JSONObject state) {
        JSONObject a = state.optJSONObject("assistance");
        if (a == null) return new String[]{"Sin datos de asistencia."};
        String st = a.optString("state", "unavailable");
        String label = "active".equals(st) ? "Activa" : "paused".equals(st) ? "En pausa" : "inactive".equals(st) ? "Inactiva" : "No disponible";
        return new String[]{label + (a.has("mode") ? " / " + a.optString("mode") : ""),
            "Live Context " + (a.optBoolean("live") ? "activo" : "inactivo") + " / Computer Use " + (a.optBoolean("computer") ? "activo" : "inactivo")};
    }
}
