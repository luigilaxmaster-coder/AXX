package com.axx.mobile;

import java.util.ArrayList;
import java.util.List;
import org.json.JSONArray;
import org.json.JSONObject;

public class AxxActsWidget extends AxxCenterWidget {
    @Override String kind() { return "acts"; }
    @Override String title() { return "Acts"; }
    @Override int color() { return 0xFFB68CFF; }
    @Override String[] lines(JSONObject state) {
        JSONObject a = state.optJSONObject("acts");
        if (a == null) return new String[]{"Sin datos de Acts."};
        List<String> out = new ArrayList<>();
        out.add(a.optInt("enabled", 0) + "/" + a.optInt("total", 0) + " habilitados / " + a.optInt("active_jobs", 0) + " activos");
        JSONArray rows = a.optJSONArray("acts");
        for (int i = 0; rows != null && i < Math.min(rows.length(), 5); i++) {
            JSONObject row = rows.optJSONObject(i);
            if (row == null) continue;
            out.add(row.optString("name", "Act") + (row.has("role") ? " / " + row.optString("role") : "") + " / " + (row.optInt("jobs", 0) > 0 ? row.optInt("jobs") + " en curso" : row.optBoolean("enabled") ? "Listo" : "Deshabilitado"));
        }
        return out.toArray(new String[0]);
    }
}
