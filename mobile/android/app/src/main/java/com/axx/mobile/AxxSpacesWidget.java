package com.axx.mobile;

import java.util.ArrayList;
import java.util.List;
import org.json.JSONArray;
import org.json.JSONObject;

public class AxxSpacesWidget extends AxxCenterWidget {
    @Override String kind() { return "spaces"; }
    @Override String title() { return "Spaces"; }
    @Override int color() { return 0xFF5FB8FF; }
    @Override String[] lines(JSONObject state) {
        JSONObject s = state.optJSONObject("spaces");
        if (s == null) return new String[]{"Sin datos de Spaces."};
        JSONObject c = s.optJSONObject("counts");
        if (c == null) c = new JSONObject();
        List<String> out = new ArrayList<>();
        out.add(c.optInt("ready", 0) + " listos / " + c.optInt("paused", 0) + " en pausa / " + c.optInt("active_missions", 0) + " misiones activas");
        JSONArray rows = s.optJSONArray("spaces");
        for (int i = 0; rows != null && i < Math.min(rows.length(), 4); i++) {
            JSONObject row = rows.optJSONObject(i);
            if (row == null) continue;
            out.add(row.optString("name", "Space") + " / " + row.optString("type", "Espacio") + " / " + row.optString("state", "READY") + (row.optInt("missions", 0) > 0 ? " / " + row.optInt("missions") + " mision(es)" : ""));
        }
        return out.toArray(new String[0]);
    }
}
