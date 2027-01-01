package com.axx.mobile;

import org.json.JSONObject;

public class AxxOllamaWidget extends AxxCenterWidget {
    @Override String kind() { return "ollama"; }
    @Override String title() { return "Ollama Cloud"; }
    @Override int color() { return 0xFF7C6CF2; }
    @Override String[] lines(JSONObject state) {
        JSONObject o = state.optJSONObject("ollama");
        if (o == null) return new String[]{"Sin datos de Ollama Cloud."};
        String mode = "CONNECTED".equals(o.optString("connection")) ? "Conectado" : o.optString("connection", "Sin configurar");
        JSONObject b = o.optJSONObject("balance");
        String balance = "Saldo oficial no disponible";
        if (b != null) {
            if ("credits".equals(b.optString("modality"))) balance = "Incluidos " + money(number(b, "included", 0, 1e12)) + " / adquiridos " + money(number(b, "purchased", 0, 1e12));
            else {
                JSONObject legacy = b.optJSONObject("legacy");
                if (legacy != null) balance = "Sesi\u00f3n " + (legacy.has("session") ? Math.round(legacy.optDouble("session")) + "%" : "-") + " / semanal " + (legacy.has("weekly") ? Math.round(legacy.optDouble("weekly")) + "%" : "-");
            }
        }
        String usage = "";
        JSONObject u = o.optJSONObject("usage");
        JSONObject day = u == null ? null : u.optJSONObject("24h");
        if (day != null) usage = "24h: " + money(number(day, "usage_usd", 0, 1e12)) + " / " + (int) day.optDouble("request_count", 0) + " sol.";
        JSONObject ledger = o.optJSONObject("ledger");
        String axx = ledger == null ? "AXX: sin registro" : "AXX estimado: " + money(number(ledger, "spent_usd", 0, 1e12)) + " / " + money(number(ledger, "limit_usd", 0, 1e12));
        return new String[]{mode + (o.optBoolean("stale") ? " / dato anterior" : "") + " / " + (o.has("plan") ? o.optString("plan") : "plan no identificado"),
            o.has("model") ? o.optString("model") : "modelo no informado", balance, usage.isEmpty() ? "Sin consumo oficial 24h" : usage, axx};
    }
}
