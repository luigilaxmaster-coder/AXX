package com.axx.mobile;

import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.RectF;
import android.graphics.Typeface;
import android.os.Bundle;
import android.text.TextUtils;
import android.util.AtomicFile;
import android.view.View;
import android.widget.RemoteViews;
import java.io.File;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;
import org.json.JSONArray;
import org.json.JSONObject;

/**
 * Native home-screen widgets for Ollama Cloud, Spaces, Acts and Assistance.
 * Only reads the last allowlisted snapshot the app stored; no network, service or credentials here.
 * Controls are explicit PendingIntent broadcasts handled by AxxRefreshReceiver through the paired PC.
 */
public abstract class AxxCenterWidget extends AppWidgetProvider {
    static final String STATE_FILE = "center-widgets-state.json";
    private static final int MAX_PIXELS = 1_000_000;

    abstract String kind();
    abstract String title();
    abstract int color();
    abstract String[] lines(JSONObject state);

    static String text(JSONObject source, String key, int max) {
        if (source == null || source.isNull(key)) return null;
        String value = source.optString(key, null);
        if (value == null || value.trim().isEmpty() || value.length() > max) return null;
        for (int i = 0; i < value.length(); i++) if (Character.isISOControl(value.charAt(i))) return null;
        return value.trim();
    }

    static Double number(JSONObject source, String key, double low, double high) {
        if (source == null) return null;
        Object value = source.opt(key);
        if (!(value instanceof Number)) return null;
        double n = ((Number) value).doubleValue();
        return Double.isNaN(n) || Double.isInfinite(n) || n < low || n > high ? null : n;
    }

    static String money(Double value) {
        return value == null ? "—" : String.format(java.util.Locale.US, "$%.2f", value);
    }

    static JSONObject sanitize(JSONObject input) throws Exception {
        if (input == null) throw new IllegalArgumentException("Invalid center snapshot");
        JSONObject clean = new JSONObject().put("version", 1).put("saved_at", input.optLong("saved_at", System.currentTimeMillis()));
        JSONObject rawOllama = input.optJSONObject("ollama");
        if (rawOllama != null) {
            JSONObject o = new JSONObject();
            String st = text(rawOllama, "connection", 24); o.put("connection", st == null ? "unknown" : st);
            JSONObject plan = rawOllama.optJSONObject("plan");
            String planName = plan == null ? null : text(plan, "name", 60);
            if (planName != null) o.put("plan", planName);
            String model = text(rawOllama, "active_model", 120); if (model != null) o.put("model", model);
            JSONObject b = rawOllama.optJSONObject("balance");
            if (b != null) {
                JSONObject bb = new JSONObject();
                String modality = text(b, "modality", 24); if (modality != null) bb.put("modality", modality);
                Double inc = number(b, "included_balance_usd", 0, 1e12), allow = number(b, "included_allowance_usd", 0, 1e12), bought = number(b, "purchased_balance_usd", 0, 1e12);
                if (inc != null) bb.put("included", inc);
                if (allow != null) bb.put("allowance", allow);
                if (bought != null) bb.put("purchased", bought);
                JSONObject legacy = b.optJSONObject("legacy");
                if (legacy != null) {
                    JSONObject lg = new JSONObject();
                    for (String key : new String[]{"session", "weekly"}) {
                        JSONObject row = legacy.optJSONObject(key);
                        Double pct = row == null ? null : number(row, "remaining_percent", 0, 100);
                        if (pct != null) lg.put(key, pct);
                    }
                    bb.put("legacy", lg);
                }
                o.put("balance", bb);
            }
            JSONObject usage = rawOllama.optJSONObject("usage");
            if (usage != null) {
                JSONObject u = new JSONObject();
                for (String range : new String[]{"24h", "7d", "30d"}) {
                    JSONObject row = usage.optJSONObject(range);
                    if (row == null) continue;
                    JSONObject r = new JSONObject();
                    for (String key : new String[]{"usage_usd", "request_count", "input_tokens", "output_tokens"}) {
                        Double v = number(row, key, 0, 1e15);
                        if (v != null) r.put(key, v);
                    }
                    u.put(range, r);
                }
                o.put("usage", u);
            }
            JSONObject axx = rawOllama.optJSONObject("axx_recorded");
            JSONObject ledger = axx == null ? null : axx.optJSONObject("ledger");
            if (ledger != null) {
                JSONObject l = new JSONObject();
                for (String key : new String[]{"spent_usd", "limit_usd", "daily_usd"}) {
                    Double v = number(ledger, key, 0, 1e12);
                    if (v != null) l.put(key, v);
                }
                o.put("ledger", l);
            }
            JSONObject sync = rawOllama.optJSONObject("sync");
            if (sync != null) o.put("stale", sync.optBoolean("stale", false));
            clean.put("ollama", o);
        }
        JSONObject rawSpaces = input.optJSONObject("spaces");
        if (rawSpaces != null) {
            JSONObject counts = rawSpaces.optJSONObject("counts");
            JSONObject out = new JSONObject();
            if (counts != null) {
                JSONObject c = new JSONObject();
                for (String key : new String[]{"total", "ready", "paused", "active_missions"}) {
                    Double v = number(counts, key, 0, 100000);
                    if (v != null) c.put(key, v.intValue());
                }
                out.put("counts", c);
            }
            JSONArray rows = rawSpaces.optJSONArray("spaces"), spaces = new JSONArray();
            for (int i = 0; rows != null && i < Math.min(rows.length(), 6); i++) {
                JSONObject row = rows.optJSONObject(i);
                if (row == null) continue;
                String name = text(row, "display_name", 80), state = text(row, "lifecycle_state", 16), type = text(row, "type_label", 60);
                if (name == null) continue;
                JSONObject s = new JSONObject().put("name", name).put("state", state == null ? "READY" : state);
                if (type != null) s.put("type", type);
                Double missions = number(row, "active_missions", 0, 1000);
                s.put("missions", missions == null ? 0 : missions.intValue());
                spaces.put(s);
            }
            out.put("spaces", spaces); clean.put("spaces", out);
        }
        JSONObject rawActs = input.optJSONObject("acts");
        if (rawActs != null) {
            JSONObject out = new JSONObject();
            for (String key : new String[]{"total", "enabled", "active_jobs"}) {
                Double v = number(rawActs, key, 0, 100000); if (v != null) out.put(key, v.intValue());
            }
            JSONArray rows = rawActs.optJSONArray("acts"), acts = new JSONArray();
            for (int i = 0; rows != null && i < Math.min(rows.length(), 8); i++) {
                JSONObject row = rows.optJSONObject(i);
                if (row == null) continue;
                String name = text(row, "name", 60), role = text(row, "role", 60);
                if (name == null) continue;
                JSONObject a = new JSONObject().put("name", name).put("enabled", row.optBoolean("enabled", false));
                if (role != null) a.put("role", role);
                Double jobs = number(row, "active_jobs", 0, 1000); a.put("jobs", jobs == null ? 0 : jobs.intValue());
                acts.put(a);
            }
            out.put("acts", acts); clean.put("acts", out);
        }
        JSONObject rawAssist = input.optJSONObject("assistance");
        if (rawAssist != null) {
            JSONObject out = new JSONObject();
            String st = text(rawAssist, "state", 24), mode = text(rawAssist, "mode_label", 40);
            out.put("state", st == null ? "unavailable" : st);
            if (mode != null) out.put("mode", mode);
            out.put("live", rawAssist.optBoolean("live_context", false));
            out.put("computer", rawAssist.optBoolean("computer_use", false));
            clean.put("assistance", out);
        }
        return clean;
    }

    static JSONObject readState(Context context) {
        try {
            byte[] bytes = new AtomicFile(new File(context.getFilesDir(), STATE_FILE)).readFully();
            return sanitize(new JSONObject(new String(bytes, StandardCharsets.UTF_8)));
        } catch (Exception ignored) { return null; }
    }

    static void storeFromBoard(Context context, JSONObject board) {
        if (board == null) return;
        try {
            JSONObject clean = sanitize(board).put("saved_at", System.currentTimeMillis());
            AtomicFile file = new AtomicFile(new File(context.getFilesDir(), STATE_FILE));
            FileOutputStream output = null;
            try {
                output = file.startWrite();
                output.write(clean.toString().getBytes(StandardCharsets.UTF_8));
                file.finishWrite(output);
            } catch (Exception error) {
                if (output != null) file.failWrite(output);
                return;
            }
            refreshAll(context);
        } catch (Exception ignored) { /* malformed snapshots never replace the last valid one */ }
    }

    static void clear(Context context) {
        new AtomicFile(new File(context.getFilesDir(), STATE_FILE)).delete();
        refreshAll(context);
    }

    static void refreshFromPc(Context context) throws Exception {
        JSONObject profile = AxxPcClient.load(context);
        if (profile == null) throw new IllegalStateException("Enlaza tu PC en Axx Mobile primero.");
        JSONObject response = AxxPcClient.exchange(profile, "/v1/widgets?refresh=1", "GET", null);
        storeFromBoard(context, response.getJSONObject("data"));
    }

    static void refreshAll(Context context) {
        AppWidgetManager manager = context.getSystemService(AppWidgetManager.class);
        if (manager == null) return;
        Class<?>[] classes = {AxxOllamaWidget.class, AxxSpacesWidget.class, AxxActsWidget.class, AxxAssistanceWidget.class};
        for (Class<?> cls : classes) {
            for (int id : manager.getAppWidgetIds(new ComponentName(context, cls))) {
                AxxCenterWidget instance = (AxxCenterWidget) instantiate(cls);
                if (instance != null) manager.updateAppWidget(id, instance.views(context, manager, id));
            }
        }
    }

    private static AxxCenterWidget instantiate(Class<?> cls) {
        try { return (AxxCenterWidget) cls.getDeclaredConstructor().newInstance(); }
        catch (Exception ignored) { return null; }
    }

    static int count(Context context) {
        AppWidgetManager manager = context.getSystemService(AppWidgetManager.class);
        if (manager == null) return 0;
        int total = 0;
        for (Class<?> cls : new Class<?>[]{AxxOllamaWidget.class, AxxSpacesWidget.class, AxxActsWidget.class, AxxAssistanceWidget.class})
            total += manager.getAppWidgetIds(new ComponentName(context, cls)).length;
        return total;
    }

    Bitmap render(Context context, JSONObject state, int width, int height) {
        boolean dark = AxxWidgetTheme.dark(context);
        int background = dark ? 0xFF151922 : 0xFFFFFFFF, ink = dark ? 0xFFEDF0F6 : 0xFF202127,
            muted = dark ? 0xFFA7B0BF : 0xFF666A75, accent = color();
        float density = context.getResources().getDisplayMetrics().density;
        float font = Math.min(1.3f, Math.max(0.85f, context.getResources().getConfiguration().fontScale));
        Bitmap bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888);
        Canvas canvas = new Canvas(bitmap);
        Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        paint.setColor(background); canvas.drawRoundRect(new RectF(0, 0, width, height), 22 * density, 22 * density, paint);
        paint.setColor(accent); canvas.drawRoundRect(new RectF(0, 0, 4 * density, height), 2 * density, 2 * density, paint);
        float pad = 13 * density;
        android.text.TextPaint words = new android.text.TextPaint(Paint.ANTI_ALIAS_FLAG);
        words.setTypeface(Typeface.DEFAULT_BOLD); words.setTextSize(14 * density * font); words.setColor(ink);
        canvas.drawText(TextUtils.ellipsize(title(), words, width - 2 * pad, TextUtils.TruncateAt.END).toString(), pad, pad + 12 * density * font, words);
        words.setTypeface(Typeface.DEFAULT); words.setTextSize(11.5f * density * font); words.setColor(muted);
        String[] rows = state == null ? new String[]{"Abre Axx para cargar los datos de tu PC."} : lines(state);
        float y = pad + 30 * density * font;
        for (String row : rows) {
            if (y > height - 18 * density * font) break;
            canvas.drawText(TextUtils.ellipsize(row == null ? "" : row, words, width - 2 * pad, TextUtils.TruncateAt.END).toString(), pad, y, words);
            y += 15 * density * font;
        }
        if (state != null) {
            words.setTextSize(10 * density * font); words.setColor(muted);
            long saved = state.optLong("saved_at", System.currentTimeMillis());
            canvas.drawText(TextUtils.ellipsize("Actualizado " + AxxAgentsWidget.age(saved), words, width - 2 * pad, TextUtils.TruncateAt.END).toString(), pad, height - pad * 0.7f, words);
        }
        return bitmap;
    }

    RemoteViews views(Context context, AppWidgetManager manager, int id) {
        Bundle options = manager.getAppWidgetOptions(id);
        float density = context.getResources().getDisplayMetrics().density;
        int widthDp = options == null ? 250 : options.getInt(AppWidgetManager.OPTION_APPWIDGET_MIN_WIDTH, 250);
        int heightDp = options == null ? 140 : options.getInt(AppWidgetManager.OPTION_APPWIDGET_MAX_HEIGHT, 140);
        float width = Math.max(120, widthDp) * density, height = Math.max(110, heightDp) * density;
        float shrink = (float) Math.min(1.0, Math.sqrt(MAX_PIXELS / (double) (width * height)));
        JSONObject state = readState(context);
        RemoteViews views = new RemoteViews(context.getPackageName(), R.layout.axx_center_widget);
        views.setImageViewBitmap(R.id.axx_center_image, render(context, state, Math.round(width * shrink), Math.round(height * shrink)));
        views.setViewVisibility(R.id.axx_center_placeholder, View.GONE);
        views.setContentDescription(R.id.axx_center_image, title() + " · " + String.join("; ", lines(state == null ? new JSONObject() : state)));
        String primaryWhat = "center_refresh", primaryLabel = "Actualizar", secondaryWhat = null, secondaryLabel = null;
        if ("assistance".equals(kind())) {
            JSONObject a = state == null ? null : state.optJSONObject("assistance");
            String st = a == null ? "unavailable" : a.optString("state", "unavailable");
            primaryWhat = "paused".equals(st) ? "assistance_resume" : "assistance_pause";
            primaryLabel = "paused".equals(st) ? "Reanudar" : "Pausar";
            secondaryWhat = "assistance_stop"; secondaryLabel = "Detener";
        }
        views.setTextViewText(R.id.axx_center_primary, primaryLabel);
        Intent primary = new Intent(context, AxxRefreshReceiver.class).setAction(AxxRefreshReceiver.ACTION).putExtra(AxxRefreshReceiver.EXTRA_WHAT, primaryWhat);
        views.setOnClickPendingIntent(R.id.axx_center_primary, PendingIntent.getBroadcast(context, 40 + (id % 1000), primary, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE));
        if (secondaryWhat != null) {
            views.setViewVisibility(R.id.axx_center_secondary, View.VISIBLE);
            views.setTextViewText(R.id.axx_center_secondary, secondaryLabel);
            Intent secondary = new Intent(context, AxxRefreshReceiver.class).setAction(AxxRefreshReceiver.ACTION).putExtra(AxxRefreshReceiver.EXTRA_WHAT, secondaryWhat);
            views.setOnClickPendingIntent(R.id.axx_center_secondary, PendingIntent.getBroadcast(context, 4000 + (id % 1000), secondary, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE));
        } else views.setViewVisibility(R.id.axx_center_secondary, View.GONE);
        return views;
    }

    @Override public void onEnabled(Context context) { AxxRefreshReceiver.schedule(context, 5_000L); }
    @Override public void onDisabled(Context context) { AxxRefreshReceiver.schedule(context, AxxRefreshReceiver.TICK_MS); }
    @Override public void onUpdate(Context context, AppWidgetManager manager, int[] ids) {
        for (int id : ids) manager.updateAppWidget(id, views(context, manager, id));
        AxxRefreshReceiver.schedule(context, AxxRefreshReceiver.TICK_MS);
    }
    @Override public void onAppWidgetOptionsChanged(Context context, AppWidgetManager manager, int id, Bundle options) {
        manager.updateAppWidget(id, views(context, manager, id));
    }
}
