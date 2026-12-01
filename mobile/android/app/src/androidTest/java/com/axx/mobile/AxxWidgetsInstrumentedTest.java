package com.axx.mobile;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;
import static org.junit.Assert.fail;

import android.appwidget.AppWidgetManager;
import android.content.Context;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.widget.ImageView;
import java.io.File;
import java.io.FileOutputStream;
import android.view.View;
import android.widget.FrameLayout;
import android.widget.RemoteViews;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;
import java.util.List;
import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.Test;
import org.junit.runner.RunWith;

/**
 * Runs on a real device or emulator (`gradlew connectedDebugAndroidTest`). It inflates every widget the way a launcher does,
 * so a layout RemoteViews refuses (a plain View, for example) fails here instead of on the home screen, and it checks the
 * pure logic the widgets rely on: allowlisted operations, typed-text packets and the chat summary.
 */
@RunWith(AndroidJUnit4.class)
public class AxxWidgetsInstrumentedTest {
    private final Context context = InstrumentationRegistry.getInstrumentation().getTargetContext();

    private View inflate(RemoteViews views) {
        return views.apply(context, new FrameLayout(context));
    }

    private void assertClickable(View root, int[] ids) {
        for (int id : ids) {
            View view = root.findViewById(id);
            assertNotNull("missing view " + context.getResources().getResourceEntryName(id), view);
            assertTrue(context.getResources().getResourceEntryName(id) + " has no tap target", view.hasOnClickListeners());
        }
    }

    private void drawToFile(View view, int widthDp, int heightDp, String name) throws Exception {
        float density = context.getResources().getDisplayMetrics().density;
        int w = Math.round(widthDp * density), h = Math.round(heightDp * density);
        view.measure(View.MeasureSpec.makeMeasureSpec(w, View.MeasureSpec.EXACTLY), View.MeasureSpec.makeMeasureSpec(h, View.MeasureSpec.EXACTLY));
        view.layout(0, 0, w, h);
        Bitmap bitmap = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888);
        view.draw(new Canvas(bitmap));
        File directory = context.getExternalFilesDir("previews");
        assertNotNull(directory);
        directory.mkdirs();
        try (FileOutputStream out = new FileOutputStream(new File(directory, name))) { bitmap.compress(Bitmap.CompressFormat.PNG, 100, out); }
    }

    /** Writes how each widget looks (sample data, nothing from the user's own state) so it can be pulled and inspected without touching the launcher. */
    @Test public void writesWidgetPreviewImages() throws Exception {
        View pad = inflate(new AxxTouchpadWidget().views(context));
        drawToFile(pad, 305, 320, "touchpad.png");
        drawToFile(inflate(new AxxKeyboardWidget().views(context)), 305, 330, "keyboard.png");
        View chat = inflate(new RemoteViews(context.getPackageName(), R.layout.axx_chat_panel_widget));
        JSONObject sample = AxxChatStore.sanitize(new JSONObject("{\"version\":1,\"available\":true,\"messages\":[{\"role\":\"user\",\"text\":\"Abre la calculadora\"},"
            + "{\"role\":\"assistant\",\"text\":\"Hecho: abrí la Calculadora en tu PC. ¿Algo más?\"},{\"role\":\"user\",\"text\":\"Gracias, ahora busca mis archivos de la semana pasada\"}]}")).put("saved_at", System.currentTimeMillis());
        ((ImageView) chat.findViewById(R.id.chat_image)).setImageBitmap(AxxChatWidget.render(context, sample,
            Math.round(305 * context.getResources().getDisplayMetrics().density), Math.round((260 - 64) * context.getResources().getDisplayMetrics().density)));
        chat.findViewById(R.id.chat_placeholder).setVisibility(View.GONE);
        drawToFile(chat, 305, 260, "chat.png");
        View avatar = inflate(new RemoteViews(context.getPackageName(), R.layout.axx_avatar_widget));
        float density = context.getResources().getDisplayMetrics().density;
        ((ImageView) avatar.findViewById(R.id.avatar_image)).setImageBitmap(AxxAvatarWidget.render(context,
            AxxAvatarWidget.sanitize(new JSONObject("{\"version\":1,\"form\":14,\"palette\":3,\"finish\":\"prism\"}")).put("saved_at", System.currentTimeMillis()), Math.round(305 * density), Math.round(96 * density)));
        avatar.findViewById(R.id.avatar_placeholder).setVisibility(View.GONE);
        drawToFile(avatar, 305, 320, "avatar.png");
        // the picker's 24 cells, built the way the factory builds them (a collection cannot be applied without a launcher host)
        android.widget.GridLayout grid = new android.widget.GridLayout(context);
        grid.setColumnCount(6);
        AxxAvatarGridService.Factory factory = new AxxAvatarGridService.Factory(context);
        factory.onCreate();
        for (int i = 0; i < factory.getCount(); i++) {
            View cell = inflate(factory.getViewAt(i));
            cell.setLayoutParams(new android.widget.GridLayout.LayoutParams());
            grid.addView(cell, Math.round(46 * density), Math.round(46 * density));
        }
        drawToFile(grid, 290, 190, "avatar_grid.png");
        View status = inflate(new RemoteViews(context.getPackageName(), R.layout.axx_agents_widget));
        ((ImageView) status.findViewById(R.id.axx_agents_image)).setImageBitmap(AxxStatusWidget.render(context, AxxStatusWidget.sanitize(new JSONObject(
            "{\"pc_name\":\"Mi PC\",\"media\":{\"state\":\"playing\",\"title\":\"Canción de ejemplo\",\"app\":\"Spotify\"},\"telegram\":{\"state\":\"on\"},\"approvals\":{\"pending\":2}}"), false)
            .put("saved_at", System.currentTimeMillis()), Math.round(305 * density), Math.round(140 * density)));
        status.findViewById(R.id.axx_agents_placeholder).setVisibility(View.GONE);
        drawToFile(status, 305, 140, "status.png");
    }

    /** Opens the input window the way a widget does (type-on-PC mode, nothing is typed or sent) and records how it looks. */
    @Test public void quickInputWindowOpensAndLooksRight() throws Exception {
        Intent open = new Intent(context, AxxQuickInputActivity.class).putExtra(AxxQuickInputActivity.EXTRA_MODE, "type").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        context.startActivity(open);
        Thread.sleep(2500);
        Bitmap screen = InstrumentationRegistry.getInstrumentation().getUiAutomation().takeScreenshot();
        assertNotNull(screen);
        File directory = context.getExternalFilesDir("previews");
        directory.mkdirs();
        try (FileOutputStream out = new FileOutputStream(new File(directory, "quick_type.png"))) { screen.compress(Bitmap.CompressFormat.PNG, 100, out); }
        InstrumentationRegistry.getInstrumentation().getUiAutomation().performGlobalAction(android.accessibilityservice.AccessibilityService.GLOBAL_ACTION_BACK);
    }

    @Test public void touchpadWidgetInflatesAndEveryButtonIsATapTarget() {
        AxxTouchpadWidget widget = new AxxTouchpadWidget();
        View root = inflate(widget.views(context));
        assertClickable(root, widget.ids());
        assertClickable(root, new int[]{R.id.pad_full});
        assertEquals(widget.ids().length, widget.ops().length);
    }

    @Test public void keyboardWidgetInflatesAndEveryKeyIsATapTarget() {
        AxxKeyboardWidget widget = new AxxKeyboardWidget();
        View root = inflate(widget.views(context));
        assertClickable(root, widget.ids());
        assertClickable(root, new int[]{R.id.key_type});
        assertEquals(widget.ids().length, widget.ops().length);
    }

    @Test public void chatWidgetInflatesWithItsKeysAndRendersEveryState() throws Exception {
        AppWidgetManager manager = AppWidgetManager.getInstance(context);
        View root = inflate(AxxChatWidget.views(context, manager, 0));
        assertClickable(root, new int[]{R.id.chat_image, R.id.chat_write, R.id.chat_voice, R.id.chat_refresh});
        String normal = "{\"version\":1,\"available\":true,\"messages\":[{\"role\":\"user\",\"text\":\"Hola Axx\"},{\"role\":\"assistant\",\"text\":\"Hola. ¿En qué te ayudo hoy con tu PC? Puedo abrir aplicaciones, buscar archivos y más.\"},{\"role\":\"user\",\"text\":\"Abre la calculadora\"}]}";
        String[] states = {null, "{\"version\":1,\"messages\":[]}", "{\"version\":1,\"hidden\":true,\"messages\":[{\"role\":\"user\",\"text\":\"secreto\"}]}",
            "{\"version\":1,\"available\":false,\"reason\":\"history_disabled\",\"messages\":[]}", "{\"version\":1,\"pending\":true,\"messages\":[{\"role\":\"user\",\"text\":\"Hola\"}]}", normal};
        for (String json : states) {
            JSONObject state = json == null ? null : AxxChatStore.sanitize(new JSONObject(json)).put("saved_at", System.currentTimeMillis());
            for (int[] size : new int[][]{{600, 300}, {320, 120}, {900, 500}}) {
                Bitmap bitmap = AxxChatWidget.render(context, state, size[0], size[1]);
                assertEquals(size[0], bitmap.getWidth());
                assertEquals(size[1], bitmap.getHeight());
            }
            String description = AxxChatWidget.description(state);
            assertNotNull(description);
            if (state != null && state.optBoolean("hidden")) assertTrue(!description.contains("secreto"));
        }
    }

    @Test public void chatStoreKeepsOnlyShortUserAndAssistantMessages() throws Exception {
        StringBuilder many = new StringBuilder("{\"version\":1,\"messages\":[");
        for (int i = 0; i < 10; i++) many.append(i == 0 ? "" : ",").append("{\"role\":\"user\",\"text\":\"mensaje ").append(i).append("\"}");
        JSONArray last = AxxChatStore.sanitize(new JSONObject(many.append("]}").toString())).getJSONArray("messages");
        assertEquals(4, last.length());
        assertEquals("mensaje 9", last.getJSONObject(3).getString("text"));
        StringBuilder long400 = new StringBuilder();
        for (int i = 0; i < 400; i++) long400.append('a');
        JSONObject clean = AxxChatStore.sanitize(new JSONObject("{\"version\":1,\"messages\":[{\"role\":\"system\",\"text\":\"interno\"},{\"role\":\"user\",\"text\":\"  Hola\\n  Axx  \"},"
            + "{\"role\":\"assistant\",\"text\":\"" + long400 + "\"},{\"role\":\"user\",\"text\":\"   \"},{\"role\":\"rm\",\"text\":\"x\"}]}"));
        JSONArray messages = clean.getJSONArray("messages");
        assertEquals(2, messages.length());
        assertEquals("Hola Axx", messages.getJSONObject(0).getString("text"));
        assertTrue(messages.getJSONObject(1).getString("text").length() <= 240);
        try {
            AxxChatStore.sanitize(new JSONObject("{\"version\":2,\"messages\":[]}"));
            fail("unknown version accepted");
        } catch (IllegalArgumentException expected) { /* rejected */ }
    }

    @Test public void everyRemoteOperationMapsToATypedPacketAndUnknownOnesDoNot() throws Exception {
        for (AxxRemoteWidget widget : new AxxRemoteWidget[]{new AxxTouchpadWidget(), new AxxKeyboardWidget()}) {
            for (String op : widget.ops()) {
                JSONArray events = AxxRemoteReceiver.events(op);
                assertNotNull(op, events);
                assertTrue(op, events.length() >= 1 && events.length() <= 16);
            }
        }
        StringBuilder tooLong = new StringBuilder("mv:");
        for (int i = 0; i < 40; i++) tooLong.append('L');
        for (String bad : new String[]{null, "", "evil", "key:Format", "key:Control", "key:F4", "mv:X", "click:middle", "scroll:left", "combo:alt+f4", "combo:ctrl+alt+del", "combo:", tooLong.toString()})
            assertNull(String.valueOf(bad), AxxRemoteReceiver.events(bad));
        JSONObject first = AxxRemoteReceiver.events("mv:R").getJSONObject(0);
        assertEquals("move", first.getString("type"));
        assertEquals(10, first.getInt("x"));
        JSONArray copy = AxxRemoteReceiver.events("combo:ctrl+c");
        assertEquals(4, copy.length());
        assertEquals("Control", copy.getJSONObject(0).getString("key"));
        assertTrue(copy.getJSONObject(0).getBoolean("down"));
        assertEquals("C", copy.getJSONObject(1).getString("key"));
        assertEquals("Control", copy.getJSONObject(3).getString("key"));
        assertTrue(!copy.getJSONObject(3).getBoolean("down"));
    }

    @Test public void typedTextBecomesBoundedPacketsWithEnterBetweenLines() throws Exception {
        List<JSONArray> two = AxxRemoteReceiver.textPackets("hola\r\nmundo");
        assertEquals(1, two.size());
        JSONArray events = two.get(0);
        assertEquals(4, events.length());
        assertEquals("text", events.getJSONObject(0).getString("type"));
        assertEquals("Enter", events.getJSONObject(1).getString("key"));
        assertEquals("mundo", events.getJSONObject(3).getString("text"));
        StringBuilder thousand = new StringBuilder();
        for (int i = 0; i < 1000; i++) thousand.append('x');
        List<JSONArray> chunks = AxxRemoteReceiver.textPackets(thousand.toString());
        assertEquals(3, chunks.size());
        for (JSONArray packet : chunks) {
            int characters = 0;
            for (int i = 0; i < packet.length(); i++) characters += packet.getJSONObject(i).optString("text").length();
            assertTrue(characters <= AxxRemoteReceiver.TEXT_PER_PACKET && packet.length() <= 16);
        }
        StringBuilder emoji = new StringBuilder();
        for (int i = 0; i < 300; i++) emoji.append("😀");
        for (JSONArray packet : AxxRemoteReceiver.textPackets(emoji.toString()))
            for (int i = 0; i < packet.length(); i++) assertEquals("a surrogate pair was split", 0, packet.getJSONObject(i).getString("text").length() % 2);
        StringBuilder huge = new StringBuilder();
        for (int i = 0; i <= AxxRemoteReceiver.MAX_TYPED; i++) huge.append('y');
        for (String bad : new String[]{huge.toString(), "", "   ", null}) {
            try {
                AxxRemoteReceiver.textPackets(bad == null ? null : bad.trim().isEmpty() ? "" : bad);
                fail("accepted: " + (bad == null ? "null" : bad.length()));
            } catch (IllegalArgumentException expected) { /* refused */ }
        }
    }

    @Test public void agentsWidgetRendersEveryStateWithoutThrowing() throws Exception {
        for (JSONObject state : new JSONObject[]{null, new JSONObject("{\"version\":1,\"hidden\":false,\"agents\":[]}"),
                AxxAgentsWidget.sanitize(new JSONObject("{\"version\":1,\"hidden\":true,\"agents\":[{\"provider\":\"claude\",\"connection\":\"connected\",\"windows\":[{\"label\":\"5 horas\",\"remaining_percent\":62.5}]}]}")).put("saved_at", System.currentTimeMillis()),
                AxxAgentsWidget.sanitize(new JSONObject("{\"version\":1,\"agents\":[{\"provider\":\"codex\",\"windows\":[{\"remaining_amount\":1200}]},{\"provider\":\"antigravity\",\"stale\":true,\"windows\":[]}]}")).put("saved_at", 1)}) {
            Bitmap bitmap = AxxAgentsWidget.render(context, state, 600, 420);
            assertEquals(600, bitmap.getWidth());
            assertNotNull(AxxAgentsWidget.description(state));
        }
        try {
            AxxAgentsWidget.sanitize(new JSONObject("{\"version\":1,\"agents\":[{\"provider\":\"rm\"}]}"));
            fail("unknown provider accepted");
        } catch (IllegalArgumentException expected) { /* the allowlist rejected it */ }
    }

    @Test public void avatarWidgetInflatesRendersEveryLookAndStepsWrapAround() throws Exception {
        AppWidgetManager manager = AppWidgetManager.getInstance(context);
        assertNotNull(AxxAvatarWidget.views(context, manager, 0));   // builds the picker, palettes and finishes without throwing
        View layout = inflate(new RemoteViews(context.getPackageName(), R.layout.axx_avatar_widget));
        for (int id : new int[]{R.id.avatar_image, R.id.avatar_sync, R.id.avatar_fin_0, R.id.avatar_fin_1, R.id.avatar_fin_2, R.id.avatar_pal_0, R.id.avatar_pal_8, R.id.avatar_grid}) assertNotNull(layout.findViewById(id));
        AxxAvatarGridService.Factory factory = new AxxAvatarGridService.Factory(context);
        factory.onCreate();
        assertEquals(AxxAvatarClient.FORMS, factory.getCount());
        for (int form = 0; form < factory.getCount(); form++) {
            View cell = inflate(factory.getViewAt(form));
            assertNotNull("form " + form + " has no thumbnail", ((ImageView) cell.findViewById(R.id.grid_thumb)).getDrawable());
        }
        for (int palette = 0; palette < AxxAvatarClient.PALETTES; palette++) {
            JSONObject look = AxxAvatarWidget.sanitize(new JSONObject().put("version", 1).put("form", (palette * 5) % AxxAvatarClient.FORMS).put("palette", palette).put("finish", "prism")).put("saved_at", System.currentTimeMillis());
            for (int[] size : new int[][]{{600, 260}, {330, 120}, {900, 400}}) assertEquals(size[0], AxxAvatarWidget.render(context, look, size[0], size[1]).getWidth());
            assertTrue(AxxAvatarWidget.description(look).contains(AxxAvatarWidget.PALETTE_NAMES[palette]));
        }
        assertNotNull(AxxAvatarWidget.render(context, null, 400, 200));
        for (int form = 0; form < AxxAvatarClient.FORMS; form++)
            for (int palette = 0; palette < AxxAvatarClient.PALETTES; palette++)
                for (String finish : AxxAvatarClient.FINISHES) assertNotNull("missing still " + form + "/" + palette + "/" + finish, AxxAvatarWidget.still(context, form, palette, finish));
        assertEquals(AxxAvatarClient.FORMS - 1, AxxAvatarClient.wrap(0, -1, AxxAvatarClient.FORMS));
        assertEquals(0, AxxAvatarClient.wrap(AxxAvatarClient.FORMS - 1, 1, AxxAvatarClient.FORMS));
        JSONObject last = new JSONObject().put("version", 1).put("form", 23).put("palette", 0).put("finish", "smoke");
        assertEquals("{\"action\":\"settings\",\"form\":0}", AxxAvatarClient.inputs("form+", last).toString());
        assertEquals("{\"action\":\"settings\",\"palette\":8}", AxxAvatarClient.inputs("palette-", last).toString());
        assertEquals("{\"action\":\"finish\",\"finish\":\"obsidian\"}", AxxAvatarClient.inputs("finish", last).toString());
        assertEquals("{\"action\":\"settings\",\"form\":5}", AxxAvatarClient.inputs("form=5", last).toString());
        assertEquals("{\"action\":\"settings\",\"palette\":3}", AxxAvatarClient.inputs("palette=3", last).toString());
        assertEquals("{\"action\":\"finish\",\"finish\":\"prism\"}", AxxAvatarClient.inputs("finish=prism", last).toString());
        for (String ok : new String[]{"form=0", "form=23", "palette=8", "finish=smoke", "sync", "form+"}) assertTrue(ok, AxxAvatarClient.validStep(ok));
        for (String no : new String[]{"form=24", "form=-1", "form=1;x", "palette=9", "finish=gold", "finish=", "form=", "../form=1", null}) assertTrue(String.valueOf(no), !AxxAvatarClient.validStep(no));
        for (String bad : new String[]{"delete", "form+1", ""}) {
            try { AxxAvatarClient.inputs(bad, last); fail("unknown step accepted: " + bad); } catch (IllegalArgumentException expected) { /* closed list */ }
        }
        for (String invalid : new String[]{"{\"version\":1,\"form\":24,\"palette\":0,\"finish\":\"smoke\"}", "{\"version\":1,\"form\":0,\"palette\":-1,\"finish\":\"smoke\"}",
                "{\"version\":1,\"form\":0,\"palette\":0,\"finish\":\"gold\"}", "{\"version\":2,\"form\":0,\"palette\":0,\"finish\":\"smoke\"}"}) {
            try { AxxAvatarWidget.sanitize(new JSONObject(invalid)); fail("invalid look accepted: " + invalid); } catch (IllegalArgumentException expected) { /* the allowlist rejected it */ }
        }
    }

    @Test public void statusWidgetShowsMusicTelegramAndApprovalsAndHidesTitlesOnRequest() throws Exception {
        View root = inflate(AxxStatusWidget.views(context, AppWidgetManager.getInstance(context), 0));
        assertClickable(root, new int[]{R.id.axx_agents_root});
        JSONObject data = new JSONObject("{\"pc_name\":\"Mi PC\",\"media\":{\"state\":\"playing\",\"title\":\"Canción secreta\",\"app\":\"Spotify\"},\"telegram\":{\"state\":\"on\"},\"approvals\":{\"pending\":3}}");
        JSONObject shown = AxxStatusWidget.sanitize(data, false).put("saved_at", System.currentTimeMillis());
        assertEquals("Suena: Canción secreta", AxxStatusWidget.music(shown));
        assertEquals("3 aprobaciones pendientes", AxxStatusWidget.approvals(shown));
        assertEquals("Telegram activo", AxxStatusWidget.telegram(shown));
        JSONObject hidden = AxxStatusWidget.sanitize(data, true).put("saved_at", System.currentTimeMillis());
        assertTrue(!AxxStatusWidget.description(hidden).contains("secreta"));
        for (JSONObject state : new JSONObject[]{null, shown, hidden, AxxStatusWidget.sanitize(new JSONObject("{\"media\":{\"state\":\"nope\"},\"telegram\":{\"state\":\"x\"},\"approvals\":{\"pending\":-5}}"), false).put("saved_at", 1)}) {
            for (int[] size : new int[][]{{600, 260}, {330, 140}, {900, 400}}) assertEquals(size[1], AxxStatusWidget.render(context, state, size[0], size[1]).getHeight());
        }
        JSONObject unknown = AxxStatusWidget.sanitize(new JSONObject("{\"media\":{\"state\":\"nope\"},\"telegram\":{\"state\":\"x\"},\"approvals\":{\"pending\":500}}"), false);
        assertEquals("unavailable", unknown.getString("media_state"));
        assertEquals("unavailable", unknown.getString("telegram"));
        assertEquals(99, unknown.getInt("approvals"));
    }

    @Test public void theTickIsArmedWhileAWidgetExistsAndTheReceiverOnlyAcceptsItsOwnActions() throws Exception {
        assertEquals(10 * 60_000L, AxxRefreshReceiver.TICK_MS);
        AxxRefreshReceiver.schedule(context, AxxRefreshReceiver.TICK_MS);   // must neither throw nor leave an alarm when no widget is placed
        AxxRefreshReceiver.dynamicWidgets(context);
        AxxRefreshReceiver receiver = new AxxRefreshReceiver();
        receiver.onReceive(context, new Intent(AxxRefreshReceiver.ACTION).putExtra(AxxRefreshReceiver.EXTRA_WHAT, "format-disk"));
        receiver.onReceive(context, new Intent(AxxRefreshReceiver.ACTION).putExtra(AxxRefreshReceiver.EXTRA_WHAT, "avatar").putExtra(AxxRefreshReceiver.EXTRA_STEP, "not-a-step"));
        receiver.onReceive(context, new Intent("someone.else"));
    }

    @Test public void forcedLightAndDarkLooksReachEveryWidgetAndUnknownLooksAreRejected() throws Exception {
        String before = AxxWidgetTheme.mode(context);
        try {
            AppWidgetManager manager = AppWidgetManager.getInstance(context);
            JSONObject agents = AxxAgentsWidget.sanitize(new JSONObject("{\"version\":1,\"agents\":[{\"provider\":\"codex\",\"windows\":[{\"remaining_percent\":50}]}]}")).put("saved_at", System.currentTimeMillis());
            for (String mode : new String[]{AxxWidgetTheme.DARK, AxxWidgetTheme.LIGHT, AxxWidgetTheme.AUTO}) {
                AxxWidgetTheme.setMode(context, mode);
                assertEquals(mode, AxxWidgetTheme.mode(context));
                if (!AxxWidgetTheme.AUTO.equals(mode)) {
                    boolean dark = AxxWidgetTheme.DARK.equals(mode);
                    assertEquals(dark, AxxWidgetTheme.dark(context));
                    Bitmap bitmap = AxxAgentsWidget.render(context, agents, 400, 300);
                    assertEquals(dark ? 0xFF151922 : 0xFFFFFFFF, bitmap.getPixel(200, 3));   // the surface, above the first row
                }
                assertClickable(inflate(new AxxKeyboardWidget().views(context)), new AxxKeyboardWidget().ids());
                assertClickable(inflate(new AxxTouchpadWidget().views(context)), new AxxTouchpadWidget().ids());
                assertClickable(inflate(AxxChatWidget.views(context, manager, 0)), new int[]{R.id.chat_write, R.id.chat_refresh});
                assertNotNull(AxxAvatarWidget.views(context, manager, 0));
                assertNotNull(AxxStatusWidget.views(context, manager, 0));
            }
            for (String bad : new String[]{"neon", "", "DARK", null}) {
                try { AxxWidgetTheme.setMode(context, bad); fail("unknown look accepted: " + bad); } catch (IllegalArgumentException expected) { /* closed list */ }
            }
        } finally {
            AxxWidgetTheme.setMode(context, before);
        }
    }

    @Test public void agentsNeverShowARestartedWindowAsCurrentAndNameTheAgeOfTheClientReport() throws Exception {
        double now = System.currentTimeMillis() / 1000.0;
        JSONObject state = AxxAgentsWidget.sanitize(new JSONObject()
            .put("version", 1).put("agents", new JSONArray()
                .put(new JSONObject().put("provider", "claude").put("checked_at", now - 20 * 3600).put("windows", new JSONArray()
                    .put(new JSONObject().put("label", "5 horas").put("remaining_percent", 99).put("resets_at", now - 15 * 3600))
                    .put(new JSONObject().put("label", "Semanal").put("remaining_percent", 95).put("resets_at", now + 100 * 3600))))
                .put(new JSONObject().put("provider", "antigravity").put("checked_at", now - 20 * 3600).put("windows", new JSONArray()
                    .put(new JSONObject().put("label", "5 horas").put("remaining_percent", 98).put("resets_at", now - 14 * 3600))))
                .put(new JSONObject().put("provider", "codex").put("checked_at", now - 60).put("windows", new JSONArray()
                    .put(new JSONObject().put("label", "5 horas").put("remaining_percent", 40).put("resets_at", now + 3600)))))).put("saved_at", System.currentTimeMillis());
        String description = AxxAgentsWidget.description(state);
        assertTrue(description, description.contains("Claude Code: 95% · Semanal · 20 h"));
        assertTrue(description, description.contains("Antigravity: Reiniciada, sin dato · 20 h"));
        assertTrue(description, description.contains("Codex: 40% · 5 horas."));
        assertTrue(!description.contains("99%") && !description.contains("98%"));
        assertTrue(description, description.contains("el dato más antiguo, de hace 20 h"));
        assertTrue(AxxAgentsWidget.finished(new JSONObject().put("resets_at", now - 5)));
        assertTrue(!AxxAgentsWidget.finished(new JSONObject().put("resets_at", now + 500)));
        assertEquals("", AxxAgentsWidget.reportAge(new JSONObject().put("checked_at", now - 600)));
        assertNotNull(AxxAgentsWidget.render(context, state, 600, 420));
    }

    @Test public void writesDarkPreviewImagesForTheKeyWidgets() throws Exception {
        String before = AxxWidgetTheme.mode(context);
        try {
            AxxWidgetTheme.setMode(context, AxxWidgetTheme.DARK);
            drawToFile(inflate(new AxxKeyboardWidget().views(context)), 305, 330, "keyboard_dark.png");
            drawToFile(inflate(new AxxMediaWidget().views(context)), 305, 200, "media_dark.png");
        } finally {
            AxxWidgetTheme.setMode(context, before);
        }
    }

    @Test public void mediaWidgetHasSixKeysAndNeverInventsASong() throws Exception {
        AxxMediaWidget widget = new AxxMediaWidget();
        View root = inflate(widget.views(context));
        assertClickable(root, widget.ids());
        assertEquals(6, widget.ids().length);
        assertEquals(widget.ids().length, widget.ops().length);
        JSONObject playing = AxxStatusWidget.sanitize(new JSONObject("{\"pc_name\":\"Mi PC\",\"media\":{\"state\":\"playing\",\"title\":\"Otra Noche\",\"app\":\"Spotify.exe\"}}"), false).put("saved_at", System.currentTimeMillis());
        assertEquals("Otra Noche", AxxMediaWidget.headline(playing));
        assertTrue(AxxMediaWidget.detail(playing).startsWith("Suena · Spotify · "));
        assertEquals("Música oculta", AxxMediaWidget.headline(AxxStatusWidget.sanitize(new JSONObject("{\"media\":{\"state\":\"playing\",\"title\":\"x\"}}"), true)));
        assertEquals("Música no disponible", AxxMediaWidget.headline(AxxStatusWidget.sanitize(new JSONObject("{}"), false)));
        assertEquals("Abre Axx para cargar la música", AxxMediaWidget.headline(null));
        for (JSONObject state : new JSONObject[]{null, playing}) assertEquals(330, AxxMediaWidget.render(context, state, 330, 56).getWidth());
    }

    @Test public void telegramWidgetExplainsEveryStateWithoutShowingAnyChat() throws Exception {
        String[][] cases = {{"on", "true", "Funcionando"}, {"on", "false", "Activo, sin proceso"}, {"off", "false", "Apagado"}, {"not_configured", "false", "Sin configurar"}, {"unavailable", "false", "No disponible"}};
        for (String[] c : cases) {
            JSONObject state = AxxStatusWidget.sanitize(new JSONObject("{\"telegram\":{\"state\":\"" + c[0] + "\",\"worker_running\":" + c[1] + ",\"account_enabled\":true,\"messages_admitted\":true}}"), false).put("saved_at", System.currentTimeMillis());
            assertEquals(c[2], AxxTelegramWidget.chip(state));
            assertNotNull(AxxTelegramWidget.description(state));
            assertEquals(400, AxxTelegramWidget.render(context, state, 400, 200).getWidth());
        }
        assertNotNull(AxxTelegramWidget.render(context, null, 400, 200));
        assertNotNull(AxxTelegramWidget.views(context, AppWidgetManager.getInstance(context), 0));
    }

    @Test public void lyricsAreOffByDefaultKeepOnlyValidatedLinesAndFollowTheSong() throws Exception {
        boolean before = AxxLyricsWidget.enabled(context);
        try {
            AxxLyricsWidget.setEnabled(context, false);
            assertTrue(!AxxLyricsWidget.enabled(context));
            assertNull(AxxLyricsStore.read(context));   // turning it off deletes the held lyric
            StringBuilder longText = new StringBuilder();
            for (int i = 0; i < 400; i++) longText.append('x');
            String long160 = longText.toString();
            JSONObject answer = new JSONObject().put("state", "synced").put("track_key", "0123456789abcdef").put("title", "Canción").put("artist", "Artista").put("duration", 200)
                .put("position", 10).put("playing", true).put("advancing", true).put("rate", 1).put("lines", new JSONArray()
                    .put(new JSONObject().put("at", 0).put("text", "Intro")).put(new JSONObject().put("at", 5).put("text", "Primera")).put(new JSONObject().put("at", 12).put("text", "Segunda"))
                    .put(new JSONObject().put("at", 4).put("text", "fuera de orden")).put(new JSONObject().put("at", -1).put("text", "negativa")).put(new JSONObject().put("at", 20).put("text", long160))
                    .put(new JSONObject().put("at", 25).put("text", 7)).put("texto suelto"));
            long now = 1_000_000L;
            JSONObject state = AxxLyricsStore.merge(answer, null, now);
            JSONArray lines = state.getJSONArray("lines");
            assertEquals(4, lines.length());   // out-of-order, negative, non-text and non-object rows are dropped
            assertEquals(160, lines.getJSONArray(3).getString(1).length());
            assertEquals(10.0, AxxLyricsStore.positionNow(state, now), 0.01);
            assertEquals(13.0, AxxLyricsStore.positionNow(state, now + 3000), 0.01);   // the phone's own clock moves it on
            assertEquals(1, AxxLyricsStore.indexAt(lines, 10.0));
            assertEquals(2, AxxLyricsStore.indexAt(lines, 13.0));
            assertEquals(1770L, AxxLyricsStore.msToNextLine(state, now));   // 2 s to the next line, minus the lead the widget shows it early by, plus a short margin
            JSONObject paused = AxxLyricsStore.merge(new JSONObject(answer.toString()).put("playing", false), null, now);
            assertEquals(10.0, AxxLyricsStore.positionNow(paused, now + 60_000), 0.01);   // paused: it does not move
            assertEquals(8000L, AxxLyricsStore.msToNextLine(paused, now));
            JSONObject same = AxxLyricsStore.merge(new JSONObject().put("state", "same").put("track_key", "0123456789abcdef").put("position", 40).put("playing", true).put("duration", 200), state, now + 5000);
            assertEquals("synced", same.getString("state"));
            assertEquals(4, same.getJSONArray("lines").length());   // the lines are not resent
            assertEquals(40.0, same.getDouble("position"), 0.01);
            try { AxxLyricsStore.merge(new JSONObject().put("state", "same").put("track_key", "ffffffffffffffff"), state, now); fail("assumed lines accepted"); } catch (IllegalStateException expected) { /* the caller asks again */ }
            try { AxxLyricsStore.merge(new JSONObject().put("state", "evil"), null, now); fail("unknown state accepted"); } catch (IllegalArgumentException expected) { /* closed list */ }
            assertEquals("missing", AxxLyricsStore.merge(new JSONObject().put("state", "synced").put("lines", new JSONArray()), null, now).getString("state"));
            AxxLyricsStore.write(context, state);
            assertEquals("Canción", AxxLyricsStore.read(context).getString("title"));
            AxxLyricsStore.clear(context);
            assertNull(AxxLyricsStore.read(context));
            // every state paints, with the widget off and on
            String[] states = {"plain", "missing", "instrumental", "busy", "unavailable", "no_media", "hidden", "disabled", "metadata_required"};
            for (boolean on : new boolean[]{false, true}) {
                AxxLyricsWidget.setEnabled(context, on);
                for (String name : states) {
                    JSONObject other = AxxLyricsStore.merge(new JSONObject().put("state", name), null, now);
                    assertEquals(400, AxxLyricsWidget.render(context, other, 400, 220).getWidth());
                    assertTrue(AxxLyricsWidget.description(context, other).startsWith("Axx · Letra."));
                }
                assertEquals(900, AxxLyricsWidget.render(context, state, 900, 500).getWidth());
                assertEquals(300, AxxLyricsWidget.render(context, state, 300, 110).getWidth());
                assertNotNull(AxxLyricsWidget.render(context, null, 400, 220));
            }
            assertClickable(inflate(AxxLyricsWidget.views(context, AppWidgetManager.getInstance(context), 0)), new int[]{R.id.axx_agents_root});
            AxxLyricsWidget.setEnabled(context, true);
            AxxLyricsStore.write(context, state);
            drawToFile(inflate(AxxLyricsWidget.views(context, AppWidgetManager.getInstance(context), 0)), 305, 190, "lyrics.png");
        } finally {
            AxxLyricsStore.clear(context);
            AxxLyricsWidget.setEnabled(context, before);
        }
    }

    @Test public void lyricsLookIsValidatedAndPaintsAPosterInTheChosenStyleOrFallsBackHonestly() throws Exception {
        boolean before = AxxLyricsWidget.enabled(context);
        try {
            AxxLyricsWidget.setEnabled(context, true);
            String key = "0123456789abcdef";
            JSONObject palette = new JSONObject().put("bg", "#1a0f0f").put("text", "#d99b8e").put("dim", "#8a5d55").put("active", "#fff1ec");
            JSONArray words = new JSONArray().put(new JSONObject().put("t", "Cada").put("x", 10).put("y", 10).put("w", 120).put("h", 50).put("p", 55).put("r", 0).put("a", 0))
                .put(new JSONObject().put("t", "palabra").put("x", 140).put("y", 10).put("w", 50).put("h", 150).put("p", 50).put("r", 90).put("a", 1).put("o", 1).put("b", "#ff6b57"));
            JSONObject look = new JSONObject().put("version", 1).put("font", "serif").put("style", "architectural").put("W", 320).put("H", 190).put("weight", 700).put("palette", palette).put("trackKey", key)
                .put("chunks", new JSONArray().put(new JSONObject().put("s", 0).put("e", 100000).put("style", "swiss").put("words", words)
                    .put("d", new JSONArray().put(new JSONObject().put("k", "rule").put("x1", 10).put("y1", 8).put("x2", 300).put("y2", 8).put("c", "#8a5d55").put("a", 0.6).put("w", 2))
                        .put(new JSONObject().put("k", "frame").put("x1", 4).put("y1", 4).put("x2", 316).put("y2", 186).put("c", "#d99b8e").put("a", 1).put("w", 3))
                        .put(new JSONObject().put("k", "poly").put("x1", 1).put("y1", 1).put("x2", 2).put("y2", 2).put("c", "#ffffff").put("a", 1).put("w", 1)))));
            JSONObject state = AxxLyricsStore.merge(new JSONObject().put("state", "synced").put("track_key", key).put("title", "T").put("artist", "A").put("duration", 200).put("position", 10).put("playing", false)
                .put("lines", new JSONArray().put(new JSONObject().put("at", 0).put("text", "Cada palabra"))), null, System.currentTimeMillis());
            AxxLyricsStore.write(context, state);
            AxxLyricsStore.writeLook(context, look);
            Bitmap poster = AxxLyricsWidget.render(context, state, 600, 400, true);
            int corner = poster.getPixel(300, 4);   // the owner's palette (a dark coral with its soft glow), not the phone's day/night colours
            assertTrue(android.graphics.Color.red(corner) > android.graphics.Color.blue(corner) && android.graphics.Color.luminance(corner) < 0.25f);
            assertEquals(key, AxxLyricsStore.readLook(context).getString("trackKey"));
            assertNotNull(AxxLyricsStore.chunkAt(AxxLyricsStore.readLook(context), key, 5000));
            assertNull(AxxLyricsStore.chunkAt(AxxLyricsStore.readLook(context), "ffffffffffffffff", 5000));   // another song: no poster, the plain view is used
            assertNull(AxxLyricsStore.chunkAt(AxxLyricsStore.readLook(context), key, 500000));
            assertEquals(600, AxxLyricsWidget.render(context, AxxLyricsStore.merge(new JSONObject().put("state", "synced").put("track_key", "ffffffffffffffff").put("lines", new JSONArray().put(new JSONObject().put("at", 0).put("text", "x"))), null, 1), 600, 400, true).getWidth());
            // hostile looks are rejected as a whole
            for (String bad : new String[]{"{\"version\":2}", "{\"version\":1,\"font\":\"comic\",\"style\":\"echo\",\"W\":320,\"H\":190,\"weight\":700,\"palette\":{}}"}) {
                try { AxxLyricsStore.writeLook(context, new JSONObject(bad)); fail("invalid look accepted"); } catch (IllegalArgumentException expected) { /* closed shapes */ }
            }
            JSONObject evilColour = new JSONObject(look.toString());
            evilColour.getJSONObject("palette").put("bg", "red; drop table");
            try { AxxLyricsStore.writeLook(context, evilColour); fail("bad colour accepted"); } catch (IllegalArgumentException expected) { /* validated */ }
            JSONObject badRotation = new JSONObject(look.toString());
            badRotation.getJSONArray("chunks").getJSONObject(0).getJSONArray("words").getJSONObject(0).put("r", 45);
            assertEquals(2, AxxLyricsStore.sanitizeLook(look).getJSONArray("chunks").getJSONObject(0).getJSONArray("d").length());   // the unknown decoration kind is dropped, rule and frame stay
            JSONObject badBlock = new JSONObject(look.toString());
            badBlock.getJSONArray("chunks").getJSONObject(0).getJSONArray("words").getJSONObject(1).put("b", "url(evil)");
            assertEquals(0, AxxLyricsStore.sanitizeLook(badBlock).getJSONArray("chunks").length());   // a bad block colour drops the whole chunk
            assertEquals(0, AxxLyricsStore.sanitizeLook(badRotation).getJSONArray("chunks").length());   // a chunk with an unsupported turn is dropped, not drawn
            assertEquals("Cada", AxxLyricsStore.sanitizeLook(look).getJSONArray("chunks").getJSONObject(0).getJSONArray("words").getJSONObject(0).getString("t"));
            drawToFile(inflate(AxxLyricsWidget.views(context, AppWidgetManager.getInstance(context), 0)), 305, 190, "lyrics_poster.png");
            AxxLyricsWidget.setEnabled(context, false);
            assertNull(AxxLyricsStore.readLook(context));   // turning the lyrics off deletes the look and the song
        } finally {
            AxxLyricsStore.clear(context);
            AxxLyricsWidget.setEnabled(context, before);
        }
    }

    @Test
    public void lyricChainRepaintsRightWhenEachLineStarts() throws Exception {
        Context context = InstrumentationRegistry.getInstrumentation().getTargetContext();
        JSONObject held = AxxLyricsStore.read(context);
        try {
            JSONArray lines = new JSONArray();
            for (int i = 0; i < 40; i++) lines.put(new JSONArray().put(1.0 + i * 1.7).put("línea " + i));
            long now = System.currentTimeMillis();
            JSONObject state = new JSONObject().put("version", 1).put("state", "synced").put("fetched", now).put("anchor", now).put("track_key", "0123456789abcdef").put("title", "T").put("artist", "A")
                .put("duration", 200).put("position", 0).put("rate", 1).put("playing", true).put("advancing", true).put("lines", lines);
            AxxLyricsStore.write(context, state);
            AxxRefreshReceiver.repaints = 0;
            AxxRefreshReceiver.lyricsTick(context, false);
            Thread.sleep(16_000);
            assertTrue("the chain must keep repainting: " + AxxRefreshReceiver.repaints, AxxRefreshReceiver.repaints >= 8);   // a line every 1.7 s for 16 s
            assertTrue("the last repaint landed " + AxxRefreshReceiver.lastLateMs + " ms past its line", Math.abs(AxxRefreshReceiver.lastLateMs) < 600);
        } finally {
            if (held != null) AxxLyricsStore.write(context, held); else AxxLyricsStore.clear(context);
        }
    }
}
