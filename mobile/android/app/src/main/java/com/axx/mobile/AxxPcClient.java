package com.axx.mobile;

import android.content.Context;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;
import java.io.ByteArrayOutputStream;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.security.cert.CertificateException;
import java.security.cert.X509Certificate;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;
import javax.net.ssl.HostnameVerifier;
import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLSocketFactory;
import javax.net.ssl.TrustManager;
import javax.net.ssl.X509TrustManager;
import org.json.JSONObject;

/**
 * The single holder of the encrypted pairing and the PC's pinned TLS identity. The Capacitor plugin and the
 * home-screen remote keys both go through here, so there is one implementation of the pin check.
 */
final class AxxPcClient {
    private static final String ALIAS = "axx.mobile.credentials.v1";
    private static JSONObject cachedProfile;
    private static String tlsIdentity = "";
    private static SSLSocketFactory socketFactory;
    private static HostnameVerifier hostnameVerifier;

    private AxxPcClient() {}

    static synchronized void invalidate() { cachedProfile = null; }

    private static synchronized SecretKey key() throws Exception {
        KeyStore store = KeyStore.getInstance("AndroidKeyStore");
        store.load(null);
        if (!store.containsAlias(ALIAS)) {
            KeyGenerator generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore");
            generator.init(new KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build());
            generator.generateKey();
        }
        return (SecretKey) store.getKey(ALIAS, null);
    }

    static synchronized void save(Context context, JSONObject profile) throws Exception {
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.ENCRYPT_MODE, key());
        String encrypted = Base64.encodeToString(cipher.doFinal(profile.toString().getBytes(StandardCharsets.UTF_8)), Base64.NO_WRAP);
        boolean saved = context.getSharedPreferences("axx_trust", Context.MODE_PRIVATE).edit()
            .putString("data", encrypted).putString("iv", Base64.encodeToString(cipher.getIV(), Base64.NO_WRAP)).commit();
        if (!saved) throw new IllegalStateException("Could not save pairing");
        cachedProfile = new JSONObject(profile.toString());
    }

    static synchronized JSONObject load(Context context) throws Exception {
        if (cachedProfile != null) return cachedProfile;
        var prefs = context.getSharedPreferences("axx_trust", Context.MODE_PRIVATE);
        String data = prefs.getString("data", null);
        if (data == null) return null;
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.DECRYPT_MODE, key(), new GCMParameterSpec(128, Base64.decode(prefs.getString("iv", ""), Base64.NO_WRAP)));
        cachedProfile = new JSONObject(new String(cipher.doFinal(Base64.decode(data, Base64.NO_WRAP)), StandardCharsets.UTF_8));
        return cachedProfile;
    }

    private static synchronized void configureTls(String pin, String host, HttpsURLConnection connection) throws Exception {
        if (!pin.matches("[a-f0-9]{64}")) throw new IllegalArgumentException("Invalid PC fingerprint");
        String identity=pin+"@"+host;
        if (!identity.equals(tlsIdentity)) {
        SSLContext tls = SSLContext.getInstance("TLS");
        tls.init(null, new TrustManager[]{new X509TrustManager() {
            public X509Certificate[] getAcceptedIssuers() { return new X509Certificate[0]; }
            public void checkClientTrusted(X509Certificate[] chain, String type) throws CertificateException { throw new CertificateException("No client certificate"); }
            public void checkServerTrusted(X509Certificate[] chain, String type) throws CertificateException {
                try {
                    if (chain.length == 0) throw new CertificateException("Empty certificate chain");
                    AxxTransportPlugin.checkPin(chain[0], pin);
                } catch (Exception e) { throw new CertificateException("PC identity could not be verified", e); }
            }
        }}, null);
        socketFactory=tls.getSocketFactory();
        hostnameVerifier=(name,session)->name.equals(host);
        tlsIdentity=identity;
        }
        connection.setSSLSocketFactory(socketFactory);
        connection.setHostnameVerifier(hostnameVerifier);
    }

    static JSONObject exchange(JSONObject profile, String path, String method, JSONObject body) throws Exception {
        URI endpoint = AxxTransportPlugin.validateEndpoint(profile.getString("endpoint"));
        AxxTransportPlugin.validateOperation(path, method);
        var connection = (HttpsURLConnection) new URI(endpoint.getScheme(), null, endpoint.getHost(), endpoint.getPort(), null, null, null).resolve(path).toURL().openConnection();
        boolean reusable=false;
        long started=android.os.SystemClock.elapsedRealtime();
        String stage="setup";
        try {
            // The QR certificate pin is the authority, independent of DHCP address changes.
            configureTls(profile.getString("fingerprint"),endpoint.getHost(),connection);
            connection.setInstanceFollowRedirects(false);
            boolean control=path.startsWith("/v1/control/") || path.startsWith("/v1/avatar/");
            connection.setConnectTimeout(control?1500:6000);
            connection.setReadTimeout(AxxTransportPlugin.readTimeout(path,method));
            connection.setRequestMethod(method);
            connection.setRequestProperty("Accept", "application/json");
            if (profile.has("credential")) connection.setRequestProperty("Authorization", "Bearer " + profile.getString("credential"));
            if (body != null) {
                stage="send";
                byte[] bytes = body.toString().getBytes(StandardCharsets.UTF_8);
                if (bytes.length > 2*1024*1024) throw new IllegalArgumentException("Request is too large");
                connection.setDoOutput(true);
                connection.setRequestProperty("Content-Type", "application/json");
                connection.setFixedLengthStreamingMode(bytes.length);
                try (var output = connection.getOutputStream()) { output.write(bytes); }
            }
            stage="read";
            int status = connection.getResponseCode();
            if (status >= 300 && status < 400) throw new IllegalStateException("The PC tried to redirect the connection");
            var input = status < 400 ? connection.getInputStream() : connection.getErrorStream();
            if (input == null) throw new IllegalStateException("The PC did not return a valid response");
            try (input) {
                ByteArrayOutputStream buffer = new ByteArrayOutputStream();
                byte[] chunk = new byte[8192];
                int count;
                while ((count = input.read(chunk)) != -1) {
                    if (buffer.size() + count > 8*1024*1024) throw new IllegalStateException("Response is too large");
                    buffer.write(chunk, 0, count);
                }
                byte[] bytes = buffer.toByteArray();
                JSONObject response = new JSONObject(new String(bytes, StandardCharsets.UTF_8));
                if (status >= 400 || !response.optBoolean("ok", true)) {
                    JSONObject error = response.optJSONObject("error");
                    throw new IllegalStateException(error == null ? "PC error ("+status+")" : error.optString("message", error.optString("code", "PC error")));
                }
                String basePath = path.contains("?") ? path.substring(0, path.indexOf('?')) : path;
                reusable = basePath.equals("/v1/control/events") || basePath.equals("/v1/control/status")
                    || basePath.equals("/v1/control/renew") || basePath.equals("/v1/status")
                    || basePath.equals("/v1/snapshot") || basePath.equals("/v1/tasks")
                    || basePath.equals("/v1/events") || basePath.equals("/v1/voice/poll")
                    || basePath.equals("/v1/files/status");
                stage="close";
                return response;
            }
        } catch (java.io.IOException e) {
            if (path.startsWith("/v1/control/")) {
                String operation=path.substring(path.lastIndexOf('/')+1);
                if (operation.length()>16) operation="other";
                android.util.Log.w("AxxInput", "op="+operation+" stage="+stage+" elapsed_ms="+(android.os.SystemClock.elapsedRealtime()-started)+" error="+e.getClass().getSimpleName());
            }
            throw e;
        } finally { if (!reusable) connection.disconnect(); }
    }
}
