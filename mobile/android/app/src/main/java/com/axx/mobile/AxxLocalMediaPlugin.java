package com.axx.mobile;

import android.content.Context;
import android.content.Intent;
import android.provider.Settings;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import java.lang.ref.WeakReference;

@CapacitorPlugin(name = "AxxLocalMedia")
public class AxxLocalMediaPlugin extends Plugin {
    private static WeakReference<AxxLocalMediaPlugin> instance = new WeakReference<>(null);
    @Override public void load() { instance = new WeakReference<>(this); }
    @Override protected void handleOnDestroy() {
        AxxLocalLyrics.cancel();
        if (instance.get() == this) instance.clear();
    }
    static void sessionChanged(Context context) {
        AxxLocalLyrics.mediaChanged(context);
        AxxLocalMediaPlugin plugin = instance.get();
        if (plugin == null) return;
        try { plugin.notifyListeners("mediaChanged", JSObject.fromJSONObject(AxxLocalMedia.snapshot(context))); }
        catch (Exception ignored) { /* the next explicit snapshot remains available */ }
    }
    @PluginMethod public void permission(PluginCall call) {
        call.resolve(new JSObject().put("granted", AxxLocalMedia.permitted(getContext()))
            .put("source", AxxLocalMedia.source(getContext())));
    }
    @PluginMethod public void openPermissionSettings(PluginCall call) {
        try {
            getActivity().startActivity(new Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS));
            call.resolve();
        } catch (Exception error) { call.reject("No se pudo abrir el acceso a notificaciones"); }
    }
    @PluginMethod public void setSource(PluginCall call) {
        try {
            String source = call.getString("source");
            AxxLocalMedia.setSource(getContext(), source);
            AxxLocalLyrics.mediaChanged(getContext());
            call.resolve(new JSObject().put("source", source).put("granted", AxxLocalMedia.permitted(getContext())));
        } catch (Exception error) { call.reject(error.getMessage()); }
    }
    @PluginMethod public void snapshot(PluginCall call) {
        try { call.resolve(JSObject.fromJSONObject(AxxLocalMedia.snapshot(getContext()))); }
        catch (Exception error) { call.reject("No se pudo leer la sesión multimedia"); }
    }
    /** Explicit request only: sends track metadata, never credentials, to LRCLIB. */
    @PluginMethod public void lookupLyrics(PluginCall call) { AxxLocalLyrics.lookup(getContext(), call); }
    @PluginMethod public void cancelLyrics(PluginCall call) {
        AxxLocalLyrics.cancel();
        call.resolve();
    }
    @PluginMethod public void control(PluginCall call) {
        try {
            if (!AxxLocalMedia.PHONE.equals(AxxLocalMedia.source(getContext()))) throw new IllegalStateException("Selecciona el teléfono primero");
            AxxLocalMedia.control(getContext(), call.getString("action", ""), call.getLong("position_ms"));
            call.resolve(new JSObject().put("submitted", true));
        } catch (Exception error) { call.reject(error.getMessage()); }
    }
    @PluginMethod public void openSpotify(PluginCall call) {
        Intent intent = getContext().getPackageManager().getLaunchIntentForPackage("com.spotify.music");
        if (intent == null) { call.reject("Spotify no está instalado"); return; }
        try { getActivity().startActivity(intent); call.resolve(); }
        catch (Exception error) { call.reject("No se pudo abrir Spotify"); }
    }
}
