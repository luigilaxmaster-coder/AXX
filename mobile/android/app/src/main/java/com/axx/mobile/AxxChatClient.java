package com.axx.mobile;

import android.content.Context;
import org.json.JSONArray;
import org.json.JSONObject;

/**
 * Chat with Axx without the app: the same /v1/snapshot, /v1/commands and /v1/command routes the in-app chat uses, over the
 * same pinned connection. A message is admitted by the PC under its own id, so asking again about that id never sends it twice.
 */
final class AxxChatClient {
    private AxxChatClient() {}

    private static JSONObject profile(Context context) throws Exception {
        JSONObject profile = AxxPcClient.load(context);
        if (profile == null) throw new IllegalStateException("Enlaza tu PC en Axx Mobile primero.");
        return profile;
    }

    /** The widget summary built from the PC's shared conversation. */
    static JSONObject state(Context context, boolean hidden, boolean pending) throws Exception {
        JSONObject data = AxxPcClient.exchange(profile(context), "/v1/snapshot", "GET", null).getJSONObject("data");
        JSONArray all = data.optJSONArray("messages"), recent = new JSONArray();
        for (int i = 0; all != null && i < all.length(); i++) {
            JSONObject message = all.optJSONObject(i);
            if (message == null) continue;
            String role = message.optString("role", "");
            if (!"user".equals(role) && !"assistant".equals(role)) continue;
            recent.put(new JSONObject().put("role", role).put("text", message.isNull("text") ? null : message.optString("text", null)).put("at", message.optDouble("at", 0)));
        }
        JSONObject state = new JSONObject().put("version", 1).put("hidden", hidden).put("pending", pending)
            .put("available", data.optBoolean("chat_available", true)).put("messages", recent);
        if (!data.isNull("chat_blocked_reason")) state.put("reason", data.optString("chat_blocked_reason"));
        if (!data.isNull("conversation_id")) state.put("conversation_id", data.optString("conversation_id"));
        return AxxChatStore.sanitize(state);
    }

    static void send(Context context, String conversationId, String text, String commandId) throws Exception {
        AxxPcClient.exchange(profile(context), "/v1/commands", "POST",
            new JSONObject().put("command_id", commandId).put("operation", "chat").put("text", text).put("conversation_id", conversationId));
    }

    static JSONObject command(Context context, String commandId) throws Exception {
        return AxxPcClient.exchange(profile(context), "/v1/command?command_id=" + commandId, "GET", null).getJSONObject("data");
    }
}
