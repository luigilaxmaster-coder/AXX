package com.axx.mobile;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

import android.content.Context;
import android.graphics.Bitmap;
import android.view.View;
import android.widget.FrameLayout;
import android.widget.RemoteViews;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;
import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.Test;
import org.junit.runner.RunWith;

/**
 * Runs on a real device or emulator (`gradlew connectedDebugAndroidTest`). It inflates every widget the way a launcher does,
 * so a layout RemoteViews refuses (a plain View, for example) fails here instead of on the home screen.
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

    @Test public void touchpadWidgetInflatesAndEveryButtonIsATapTarget() {
        AxxTouchpadWidget widget = new AxxTouchpadWidget();
        View root = inflate(widget.views(context));
        assertClickable(root, widget.ids());
        assertClickable(root, new int[]{R.id.pad_full});
        assertEquals(widget.ids().length, widget.ops().length);
    }

    @Test public void keyboardWidgetInflatesAndEveryKeyIsATapTarget() {
        AxxKeyboardWidget widget = new AxxKeyboardWidget();
        assertClickable(inflate(widget.views(context)), widget.ids());
        assertEquals(widget.ids().length, widget.ops().length);
    }

    @Test public void everyRemoteOperationMapsToATypedPacketAndUnknownOnesDoNot() throws Exception {
        for (AxxRemoteWidget widget : new AxxRemoteWidget[]{new AxxTouchpadWidget(), new AxxKeyboardWidget()}) {
            for (String op : widget.ops()) {
                JSONArray events = AxxRemoteReceiver.events(op);
                assertNotNull(op, events);
                assertTrue(op, events.length() >= 1 && events.length() <= 16);
            }
        }
        for (String bad : new String[]{null, "", "evil", "key:Format", "key:Control", "key:F4", "mv:X", "click:middle", "scroll:left", "mv:" + "L".repeat(40)})
            assertNull(String.valueOf(bad), AxxRemoteReceiver.events(bad));
        JSONObject first = AxxRemoteReceiver.events("mv:R").getJSONObject(0);
        assertEquals("move", first.getString("type"));
        assertEquals(10, first.getInt("x"));
    }

    @Test public void shortcutTilesInflateAndRenderBitmaps() {
        for (AxxShortcutWidget tile : new AxxShortcutWidget[]{new AxxChatWidget()}) {
            assertNotNull(inflate(AxxShortcutWidget.views(context, android.appwidget.AppWidgetManager.getInstance(context), 0, tile)));
            Bitmap bitmap = AxxShortcutWidget.render(context, tile, 480, 180);
            assertEquals(480, bitmap.getWidth());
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
            throw new AssertionError("unknown provider accepted");
        } catch (IllegalArgumentException expected) { /* the allowlist rejected it */ }
    }
}
