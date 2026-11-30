package com.axx.mobile;

import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.res.Configuration;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.RadialGradient;
import android.graphics.RectF;
import android.graphics.Shader;
import android.graphics.Typeface;
import android.os.Bundle;
import android.text.Layout;
import android.text.StaticLayout;
import android.text.TextPaint;
import android.text.TextUtils;
import android.util.AtomicFile;
import android.view.View;
import android.widget.RemoteViews;
import java.io.File;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * Axx's shape on the home screen: it shows the look the PC reported last (a colour orb for the palette, the name of the shape
 * and finish) and has keys to step the shape, the colour and the finish, which the PC applies and confirms. The names and the
 * palette colours mirror the desktop's Axx.FORMS / Axx.PALETTES (test_widgets.py compares them).
 */
public class AxxAvatarWidget extends AppWidgetProvider {
    static final String STATE_FILE = "avatar-state.json";
    static final String[] FORMS = {"Esfera compacta", "Masa fluida", "Gota redondeada", "Anillo líquido", "Volumen abierto", "Onda alargada",
        "Lóbulos conectados", "Materia plegada", "Puntas suaves", "Bandas fluidas", "Núcleo orbital", "Metamorfosis orgánica",
        "Cojín de metal líquido", "Trébol de tres lóbulos", "Estrella de seis puntas blandas", "Corazón volumétrico",
        "Lazo infinito con cruce tridimensional", "Hélice de doble vuelta", "Nudo tubular cerrado", "Flor de cinco pétalos",
        "Prisma blando retorcido", "Cápsula vertical", "Luna abierta de puntas redondeadas", "Disco ondulado con relieve"};
    static final String[] PALETTE_NAMES = {"Obsidiana", "Nébula", "Océano", "Atardecer", "Amatista", "Esmeralda", "Champán", "Plata", "Vacío"};
    static final String[][] PALETTE_COLORS = {{"#157eff", "#79e7ff", "#a14dff", "#edb58c"}, {"#734bff", "#d599ff", "#e846d9", "#8faaff"},
        {"#057dff", "#7ef5ff", "#315dea", "#cbf4ff"}, {"#ea4228", "#ffb47a", "#8a283f", "#ffe0b1"}, {"#8c2bea", "#d8a5ff", "#b21ff1", "#eed8ff"},
        {"#079c84", "#8dfad5", "#007158", "#e4dd9a"}, {"#b58952", "#f1d8b6", "#795a46", "#fff1cd"}, {"#8e9dac", "#e3f0fa", "#7e8698", "#f4ece4"},
        {"#352966", "#847aa7", "#402460", "#b2b7d5"}};
    static final String[] FINISH_NAMES = {"Obsidiana", "Prisma", "Humo"};
    private static final int MAX_PIXELS = 700_000;

    // ---- state: strict allowlist ----

    static JSONObject sanitize(JSONObject input) throws JSONException {
        if (input == null || input.optInt("version", 0) != 1) throw new IllegalArgumentException("Invalid avatar state");
        int form = input.optInt("form", -1), palette = input.optInt("palette", -1), finish = -1;
        for (int i = 0; i < AxxAvatarClient.FINISHES.length; i++) if (AxxAvatarClient.FINISHES[i].equals(input.optString("finish", ""))) finish = i;
        if (form < 0 || form >= AxxAvatarClient.FORMS || palette < 0 || palette >= AxxAvatarClient.PALETTES || finish < 0) throw new IllegalArgumentException("Invalid avatar look");
        return new JSONObject().put("version", 1).put("form", form).put("palette", palette).put("finish", AxxAvatarClient.FINISHES[finish]);
    }

    static JSONObject read(Context context) {
        try {
            JSONObject raw = new JSONObject(new String(new AtomicFile(new File(context.getFilesDir(), STATE_FILE)).readFully(), StandardCharsets.UTF_8));
            return sanitize(raw).put("saved_at", raw.optLong("saved_at", 0));
        } catch (Exception missingOrCorrupt) {
            return null;
        }
    }

    static void write(Context context, JSONObject look) throws Exception {
        JSONObject state = sanitize(look).put("saved_at", System.currentTimeMillis());
        AtomicFile file = new AtomicFile(new File(context.getFilesDir(), STATE_FILE));
        FileOutputStream output = null;
        try {
            output = file.startWrite();
            output.write(state.toString().getBytes(StandardCharsets.UTF_8));
            file.finishWrite(output);
        } catch (Exception error) {
            if (output != null) file.failWrite(output);
            throw error;
        }
        refreshAll(context);
    }

    static void clear(Context context) {
        new AtomicFile(new File(context.getFilesDir(), STATE_FILE)).delete();
        refreshAll(context);
    }

    static int count(Context context) {
        AppWidgetManager manager = context.getSystemService(AppWidgetManager.class);
        return manager == null ? 0 : manager.getAppWidgetIds(new ComponentName(context, AxxAvatarWidget.class)).length;
    }

    static void refreshAll(Context context) {
        AppWidgetManager manager = context.getSystemService(AppWidgetManager.class);
        if (manager == null) return;
        for (int id : manager.getAppWidgetIds(new ComponentName(context, AxxAvatarWidget.class))) manager.updateAppWidget(id, views(context, manager, id));
    }

    // ---- rendering ----

    private static String age(long savedAt) {
        long minutes = Math.max(0, (System.currentTimeMillis() - savedAt) / 60_000L);
        return minutes < 1 ? "ahora" : minutes < 60 ? "hace " + minutes + " min" : minutes < 1440 ? "hace " + Math.round(minutes / 60.0) + " h" : "hace " + Math.round(minutes / 1440.0) + " d";
    }

    static String description(JSONObject state) {
        if (state == null) return "Axx · Forma. Abre Axx una vez para cargar su aspecto.";
        return "Axx · Forma. " + FORMS[state.optInt("form")] + ", paleta " + PALETTE_NAMES[state.optInt("palette")] + ", acabado "
            + FINISH_NAMES[Math.max(0, java.util.Arrays.asList(AxxAvatarClient.FINISHES).indexOf(state.optString("finish")))] + ". Actualizado " + age(state.optLong("saved_at", 0)) + ".";
    }

    static Bitmap render(Context context, JSONObject state, int width, int height) {
        boolean dark = (context.getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES;
        int ink = dark ? 0xFFEDF0F6 : 0xFF202127, muted = dark ? 0xFFA7B0BF : 0xFF666A75;
        float density = context.getResources().getDisplayMetrics().density;
        float font = Math.min(1.3f, Math.max(0.85f, context.getResources().getConfiguration().fontScale));
        Bitmap bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888);
        Canvas canvas = new Canvas(bitmap);
        Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        TextPaint words = new TextPaint(Paint.ANTI_ALIAS_FLAG);
        float pad = 12 * density;
        if (state == null) {
            words.setTextSize(13 * density * font);
            words.setColor(muted);
            canvas.drawText(TextUtils.ellipsize("Abre Axx una vez para cargar su aspecto", words, width - 2 * pad, TextUtils.TruncateAt.END).toString(), pad, height / 2f, words);
            return bitmap;
        }
        int palette = state.optInt("palette"), form = state.optInt("form");
        int[] colors = new int[4];
        for (int i = 0; i < 4; i++) colors[i] = Color.parseColor(PALETTE_COLORS[palette][i]);
        // The orb: a soft sphere lit by the palette. The 3D shape itself only exists on the PC, so its name is shown beside it.
        float diameter = Math.min(height - 2 * pad, width * 0.36f), cx = pad + diameter / 2f, cy = height / 2f;
        paint.setShader(new RadialGradient(cx - diameter * 0.18f, cy - diameter * 0.2f, diameter * 0.75f, new int[]{colors[1], colors[0], colors[2]}, new float[]{0f, 0.55f, 1f}, Shader.TileMode.CLAMP));
        canvas.drawCircle(cx, cy, diameter / 2f, paint);
        paint.setShader(null);
        paint.setColor(colors[3]);
        paint.setAlpha(110);
        canvas.drawOval(new RectF(cx - diameter * 0.28f, cy - diameter * 0.36f, cx - diameter * 0.02f, cy - diameter * 0.18f), paint);
        paint.setAlpha(255);
        float left = pad + diameter + 14 * density, room = width - left - pad, y = pad + 10 * density * font;
        words.setTextSize(10 * density * font);
        words.setColor(muted);
        words.setTypeface(Typeface.DEFAULT);
        canvas.drawText("FORMA " + (form + 1) + "/" + AxxAvatarClient.FORMS, left, y, words);
        words.setTextSize(15 * density * font);
        words.setTypeface(Typeface.DEFAULT_BOLD);
        words.setColor(ink);
        StaticLayout name = StaticLayout.Builder.obtain(FORMS[form], 0, FORMS[form].length(), words, (int) Math.max(10, room)).setMaxLines(2)
            .setEllipsize(TextUtils.TruncateAt.END).setAlignment(Layout.Alignment.ALIGN_NORMAL).build();
        canvas.save(); canvas.translate(left, y + 4 * density); name.draw(canvas); canvas.restore();
        y += 4 * density + name.getHeight() + 14 * density * font;
        words.setTextSize(12 * density * font);
        words.setTypeface(Typeface.DEFAULT);
        words.setColor(muted);
        String label = PALETTE_NAMES[palette] + " · " + FINISH_NAMES[Math.max(0, java.util.Arrays.asList(AxxAvatarClient.FINISHES).indexOf(state.optString("finish")))];
        canvas.drawText(TextUtils.ellipsize(label, words, room, TextUtils.TruncateAt.END).toString(), left, y, words);
        float dot = 5 * density;
        for (int i = 0; i < 4; i++) {
            paint.setColor(colors[i]);
            canvas.drawCircle(left + dot + i * (dot * 2 + 4 * density), y + 12 * density * font, dot, paint);
        }
        words.setTextSize(10 * density * font);
        canvas.drawText("Actualizado " + age(state.optLong("saved_at", 0)), left, height - 4 * density, words);
        return bitmap;
    }

    private static PendingIntent step(Context context, int code, String step) {
        return PendingIntent.getBroadcast(context, code, new Intent(context, AxxRefreshReceiver.class).setAction(AxxRefreshReceiver.ACTION)
            .putExtra(AxxRefreshReceiver.EXTRA_WHAT, "avatar").putExtra(AxxRefreshReceiver.EXTRA_STEP, step), PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    static RemoteViews views(Context context, AppWidgetManager manager, int id) {
        Bundle options = manager.getAppWidgetOptions(id);
        float density = context.getResources().getDisplayMetrics().density;
        int widthDp = options == null ? 250 : options.getInt(AppWidgetManager.OPTION_APPWIDGET_MIN_WIDTH, 250);
        int heightDp = options == null ? 180 : options.getInt(AppWidgetManager.OPTION_APPWIDGET_MAX_HEIGHT, 180);
        float width = Math.max(150, widthDp) * density, height = Math.max(60, heightDp - 112) * density;   // two key rows take the rest
        float shrink = (float) Math.min(1.0, Math.sqrt(MAX_PIXELS / (double) (width * height)));
        JSONObject state = read(context);
        RemoteViews views = new RemoteViews(context.getPackageName(), R.layout.axx_avatar_widget);
        views.setImageViewBitmap(R.id.avatar_image, render(context, state, Math.round(width * shrink), Math.round(height * shrink)));
        views.setContentDescription(R.id.avatar_image, description(state));
        views.setViewVisibility(R.id.avatar_placeholder, View.GONE);
        views.setOnClickPendingIntent(R.id.avatar_image, step(context, 30, "sync"));
        views.setOnClickPendingIntent(R.id.avatar_form_prev, step(context, 31, "form-"));
        views.setOnClickPendingIntent(R.id.avatar_form_next, step(context, 32, "form+"));
        views.setOnClickPendingIntent(R.id.avatar_palette_prev, step(context, 33, "palette-"));
        views.setOnClickPendingIntent(R.id.avatar_palette_next, step(context, 34, "palette+"));
        views.setOnClickPendingIntent(R.id.avatar_finish, step(context, 35, "finish"));
        views.setOnClickPendingIntent(R.id.avatar_sync, step(context, 36, "sync"));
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
