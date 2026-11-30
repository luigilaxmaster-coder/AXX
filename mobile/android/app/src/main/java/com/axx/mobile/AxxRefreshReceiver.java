package com.axx.mobile;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.os.Handler;
import android.os.Looper;
import android.widget.Toast;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;
import org.json.JSONObject;

/** The refresh key of the chat widget and the tap on the agents widget: fetch fresh data from the PC and repaint. Not exported. */
public class AxxRefreshReceiver extends BroadcastReceiver {
    static final String ACTION = "com.axx.mobile.REFRESH_WIDGET", EXTRA_WHAT = "what";
    private static final ThreadPoolExecutor WORK = new ThreadPoolExecutor(1, 1, 0L, TimeUnit.MILLISECONDS, new ArrayBlockingQueue<>(1));

    @Override public void onReceive(Context context, Intent intent) {
        if (intent == null || !ACTION.equals(intent.getAction())) return;
        String what = intent.getStringExtra(EXTRA_WHAT);
        if (!"chat".equals(what) && !"agents".equals(what)) return;
        Context app = context.getApplicationContext();
        PendingResult pending = goAsync();
        toast(app, "chat".equals(what) ? "Actualizando el chat…" : "Actualizando agentes…");
        try {
            WORK.execute(() -> {
                try { refresh(app, what); }
                catch (Exception failure) { toast(app, AxxRemoteReceiver.describe(failure)); }
                finally { pending.finish(); }
            });
        } catch (RejectedExecutionException busy) { pending.finish(); }
    }

    /** Fetch and store the summary for one widget, then repaint it. Shared by the keys and the periodic update. */
    static void refresh(Context context, String what) throws Exception {
        if ("chat".equals(what)) {
            JSONObject old = AxxChatStore.read(context);
            AxxChatStore.write(context, AxxChatClient.state(context, old != null && old.optBoolean("hidden", false), false));
            AxxChatWidget.refreshAll(context);
        } else {
            AxxAgentsWidget.refreshFromPc(context);
        }
    }

    private static void toast(Context context, String text) {
        new Handler(Looper.getMainLooper()).post(() -> Toast.makeText(context, text, Toast.LENGTH_SHORT).show());
    }
}
