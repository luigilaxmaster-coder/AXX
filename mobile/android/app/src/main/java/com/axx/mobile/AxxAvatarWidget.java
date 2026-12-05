package com.axx.mobile;

import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.res.Configuration;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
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
        int[] ids = manager.getAppWidgetIds(new ComponentName(context, AxxAvatarWidget.class));
        for (int id : ids) manager.updateAppWidget(id, views(context, manager, id));
        if (ids.length > 0) manager.notifyAppWidgetViewDataChanged(ids, R.id.avatar_grid);   // the picker redraws in the new palette and marks the chosen form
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

    /** The still of one form in one palette and finish, or null if the asset is missing (the orb then stands in). */
    static Bitmap still(Context context, int form, int palette, String finish) {
        try (java.io.InputStream in = context.getAssets().open("avatar-forms/f" + form + "-p" + palette + "-" + finish + ".webp")) {
            return BitmapFactory.decodeStream(in);
        } catch (Exception missing) {
            return null;
        }
    }

    static Bitmap render(Context context, JSONObject state, int width, int height) {
        boolean dark = AxxWidgetTheme.dark(context);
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
        String finishKey = state.optString("finish");
        float diameter = Math.min(height - 2 * pad, width * 0.42f), cx = pad + diameter / 2f, cy = height / 2f;
        Bitmap still = still(context, form, palette, finishKey);
        if (still != null) {
            // The real shape: a still of the desktop's own renderer (scripts/generate-avatar-forms.cjs), not an approximation.
            canvas.drawBitmap(still, null, new RectF(cx - diameter / 2f, cy - diameter / 2f, cx + diameter / 2f, cy + diameter / 2f), paint);
        } else {
            paint.setShader(new RadialGradient(cx - diameter * 0.18f, cy - diameter * 0.2f, diameter * 0.75f, new int[]{colors[1], colors[0], colors[2]}, new float[]{0f, 0.55f, 1f}, Shader.TileMode.CLAMP));
            canvas.drawCircle(cx, cy, diameter / 2f, paint);
            paint.setShader(null);
        }
        float left = pad + diameter + 14 * density, room = width - left - pad;
        String label = PALETTE_NAMES[palette] + " · " + FINISH_NAMES[Math.max(0, java.util.Arrays.asList(AxxAvatarClient.FINISHES).indexOf(finishKey))];
        words.setTypeface(Typeface.DEFAULT_BOLD);
        words.setTextSize(14 * density * font);
        float small = 12 * density * font, dots = 12 * density, gap = 4 * density;
        int lines = height - 2 * pad > 2 * 14 * density * font + 2 * small + dots + 3 * gap ? 2 : 1;   // the name gets two lines only when they fit
        StaticLayout name = StaticLayout.Builder.obtain(FORMS[form], 0, FORMS[form].length(), words, (int) Math.max(10, room)).setMaxLines(lines)
            .setEllipsize(TextUtils.TruncateAt.END).setAlignment(Layout.Alignment.ALIGN_NORMAL).build();
        float total = small + gap + name.getHeight() + gap + small + gap + dots;
        float y = Math.max(pad, (height - total) / 2f);
        words.setTypeface(Typeface.DEFAULT);
        words.setTextSize(10 * density * font);
        words.setColor(muted);
        canvas.drawText(TextUtils.ellipsize("FORMA " + (form + 1) + "/" + AxxAvatarClient.FORMS + " · " + age(state.optLong("saved_at", 0)), words, room, TextUtils.TruncateAt.END).toString(), left, y + 10 * density * font, words);
        y += small + gap;
        words.setTypeface(Typeface.DEFAULT_BOLD);
        words.setTextSize(14 * density * font);
        words.setColor(ink);
        canvas.save(); canvas.translate(left, y); name.draw(canvas); canvas.restore();
        y += name.getHeight() + gap;
        words.setTypeface(Typeface.DEFAULT);
        words.setTextSize(12 * density * font);
        words.setColor(muted);
        canvas.drawText(TextUtils.ellipsize(label, words, room, TextUtils.TruncateAt.END).toString(), left, y + 10 * density * font, words);
        y += small + gap;
        float dot = 5 * density;
        for (int i = 0; i < 4; i++) {
            paint.setColor(colors[i]);
            canvas.drawCircle(left + dot + i * (dot * 2 + 4 * density), y + dot, dot, paint);
        }
        return bitmap;
    }

    private static PendingIntent step(Context context, int code, String step) {
        return PendingIntent.getBroadcast(context, code, new Intent(context, AxxRefreshReceiver.class).setAction(AxxRefreshReceiver.ACTION)
            .putExtra(AxxRefreshReceiver.EXTRA_WHAT, "avatar").putExtra(AxxRefreshReceiver.EXTRA_STEP, step), PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    private static final int[] PALETTE_IDS = {R.id.avatar_pal_0, R.id.avatar_pal_1, R.id.avatar_pal_2, R.id.avatar_pal_3, R.id.avatar_pal_4, R.id.avatar_pal_5, R.id.avatar_pal_6, R.id.avatar_pal_7, R.id.avatar_pal_8};
    private static final int[] FINISH_IDS = {R.id.avatar_fin_0, R.id.avatar_fin_1, R.id.avatar_fin_2};

    static RemoteViews views(Context context, AppWidgetManager manager, int id) {
        Bundle options = manager.getAppWidgetOptions(id);
        float density = context.getResources().getDisplayMetrics().density;
        int widthDp = options == null ? 250 : options.getInt(AppWidgetManager.OPTION_APPWIDGET_MIN_WIDTH, 250);
        float width = Math.max(150, widthDp) * density, height = 96 * density;   // the picker, palettes and finishes take the rest
        float shrink = (float) Math.min(1.0, Math.sqrt(MAX_PIXELS / (double) (width * height)));
        JSONObject state = read(context);
        boolean dark = AxxWidgetTheme.dark(context);
        RemoteViews views = new RemoteViews(context.getPackageName(), R.layout.axx_avatar_widget);
        views.setImageViewBitmap(R.id.avatar_image, render(context, state, Math.round(width * shrink), Math.round(height * shrink)));
        views.setContentDescription(R.id.avatar_image, description(state));
        views.setViewVisibility(R.id.avatar_placeholder, View.GONE);
        views.setOnClickPendingIntent(R.id.avatar_image, step(context, 30, "sync"));
        views.setOnClickPendingIntent(R.id.avatar_sync, step(context, 36, "sync"));
        // All 24 forms at once; a tap on one is an absolute pick (form=N), filled into this template by AxxAvatarGridService.
        views.setRemoteAdapter(R.id.avatar_grid, new Intent(context, AxxAvatarGridService.class).setData(android.net.Uri.parse("axx://avatar-grid/" + id)));
        views.setPendingIntentTemplate(R.id.avatar_grid, PendingIntent.getBroadcast(context, 31, new Intent(context, AxxRefreshReceiver.class)
            .setAction(AxxRefreshReceiver.ACTION).putExtra(AxxRefreshReceiver.EXTRA_WHAT, "avatar"), PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_MUTABLE));
        int palette = state == null ? -1 : state.optInt("palette", -1), finish = state == null ? -1 : java.util.Arrays.asList(AxxAvatarClient.FINISHES).indexOf(state.optString("finish"));
        int keyFace = dark ? R.drawable.axx_key_bg_dark : R.drawable.axx_key_bg_light, ink = dark ? AxxWidgetTheme.INK_DARK : AxxWidgetTheme.INK_LIGHT;
        for (int i = 0; i < PALETTE_IDS.length; i++) {
            views.setTextColor(PALETTE_IDS[i], Color.parseColor(PALETTE_COLORS[i][dark ? 1 : 0]));
            views.setInt(PALETTE_IDS[i], "setBackgroundResource", i == palette ? keyFace : 0);   // the chosen palette sits on a key face
            views.setOnClickPendingIntent(PALETTE_IDS[i], step(context, 40 + i, "palette=" + i));
        }
        for (int i = 0; i < FINISH_IDS.length; i++) {
            boolean chosen = i == finish;
            views.setInt(FINISH_IDS[i], "setBackgroundResource", chosen ? R.drawable.axx_key_accent_bg : keyFace);
            views.setTextColor(FINISH_IDS[i], chosen ? 0xFFFFFFFF : ink);
            views.setOnClickPendingIntent(FINISH_IDS[i], step(context, 60 + i, "finish=" + AxxAvatarClient.FINISHES[i]));
        }
        views.setInt(R.id.avatar_sync, "setBackgroundResource", keyFace);
        views.setTextColor(R.id.avatar_sync, ink);
        AxxWidgetTheme.style(context, views, new int[0], new int[0]);   // the surface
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
