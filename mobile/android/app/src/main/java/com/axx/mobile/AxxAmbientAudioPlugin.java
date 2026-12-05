package com.axx.mobile;

import android.Manifest;
import android.content.Intent;
import android.os.Build;
import com.getcapacitor.JSObject;
import com.getcapacitor.PermissionState;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import com.getcapacitor.annotation.Permission;
import com.getcapacitor.annotation.PermissionCallback;

/** Explicit foreground-only entry point; never starts capture on boot or a remote request. */
@CapacitorPlugin(name="AxxAmbientAudio", permissions={
    @Permission(alias="microphone", strings={Manifest.permission.RECORD_AUDIO}),
    @Permission(alias="notifications", strings={Manifest.permission.POST_NOTIFICATIONS})
})
public class AxxAmbientAudioPlugin extends Plugin {
    @PluginMethod public void permissions(PluginCall call) {
        call.resolve(new JSObject().put("microphone", getPermissionState("microphone") == PermissionState.GRANTED)
            .put("notifications", Build.VERSION.SDK_INT < 33 || getPermissionState("notifications") == PermissionState.GRANTED));
    }
    @PluginMethod public void requestAudioPermissions(PluginCall call) {
        if (!getActivity().hasWindowFocus()) { call.reject("Abre Axx Mobile para conceder permisos."); return; }
        String direction = call.getString("direction", "");
        if (!direction.equals("phone_to_pc") && !direction.equals("pc_to_phone")) { call.reject("Dirección inválida."); return; }
        if (direction.equals("pc_to_phone") && Build.VERSION.SDK_INT < 33) { permissions(call); return; }
        String[] aliases = direction.equals("phone_to_pc") ? (Build.VERSION.SDK_INT >= 33 ? new String[]{"microphone", "notifications"} : new String[]{"microphone"}) : new String[]{"notifications"};
        requestPermissionForAliases(aliases, call, "permissionsResult");
    }
    @PermissionCallback private void permissionsResult(PluginCall call) { permissions(call); }
    @PluginMethod public void start(PluginCall call) {
        String session = call.getString("session_id", ""), direction = call.getString("direction", "");
        if (!getActivity().hasWindowFocus()) { call.reject("Abre Axx Mobile para iniciar la sesión."); return; }
        if (!session.matches("[0-9a-f]{32}") || !(direction.equals("phone_to_pc") || direction.equals("pc_to_phone"))) {
            call.reject("Sesión de audio inválida."); return;
        }
        if (direction.equals("phone_to_pc") && getPermissionState("microphone") != PermissionState.GRANTED) {
            call.reject("Concede acceso al micrófono del teléfono."); return;
        }
        if (Build.VERSION.SDK_INT >= 33 && getPermissionState("notifications") != PermissionState.GRANTED) {
            call.reject("Activa las notificaciones para mostrar la sesión de audio."); return;
        }
        if (AxxAmbientAudioService.isActive()) { call.reject("Ya existe una sesión de audio."); return; }
        Intent intent = new Intent(getContext(), AxxAmbientAudioService.class)
            .setAction(AxxAmbientAudioService.START).putExtra("session_id", session).putExtra("direction", direction);
        try { getContext().startForegroundService(intent); call.resolve(new JSObject().put("requested", true)); }
        catch (RuntimeException error) { call.reject("No se pudo iniciar la sesión de audio."); }
    }
    @PluginMethod public void stop(PluginCall call) {
        getContext().stopService(new Intent(getContext(), AxxAmbientAudioService.class));
        call.resolve(new JSObject().put("requested", true));
    }
    @PluginMethod public void status(PluginCall call) { call.resolve(AxxAmbientAudioService.status()); }
}
