package vitaflow.com;

import android.content.Intent;
import android.content.SharedPreferences;
import android.net.ConnectivityManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.webkit.WebView;
import android.widget.Toast;
import com.getcapacitor.BridgeActivity;
import com.getcapacitor.CapConfig;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.regex.Pattern;
import org.json.JSONArray;
import org.json.JSONObject;

public class MainActivity extends BridgeActivity {
    private static final String PREFS = "vitaflow_connection";
    private static final String SERVER_URL_KEY = "server_url";
    private static final Pattern IPV4 = Pattern.compile("^(\\d{1,3}\\.){3}\\d{1,3}$");
    private ConnectivityManager.NetworkCallback networkCallback;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        registerNetworkCallback();
    }

    @Override
    protected void load() {
        try {
            JSONObject json = readConfig();
            JSONObject server = json.optJSONObject("server");
            if (server == null) {
                throw new IllegalStateException("Missing Capacitor server config");
            }

            String launchedUrl = consumeConnectionIntent(getIntent());
            SharedPreferences prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
            String serverUrl = normalizeServerUrl(launchedUrl);
            if (serverUrl == null) {
                serverUrl = normalizeServerUrl(prefs.getString(SERVER_URL_KEY, null));
            }
            if (serverUrl == null) {
                serverUrl = normalizeServerUrl(server.optString("url", null));
            }

            JSONArray allowedHosts = new JSONArray();
            if (serverUrl != null) {
                Uri uri = Uri.parse(serverUrl);
                allowedHosts.put(uri.getHost());
                prefs.edit().putString(SERVER_URL_KEY, serverUrl).apply();
            } else {
                prefs.edit().remove(SERVER_URL_KEY).apply();
            }
            server.put("url", serverUrl == null ? JSONObject.NULL : serverUrl);
            server.put("allowNavigation", allowedHosts);
            json.put("server", server);
            config = new CapConfig(getAssets(), json);
        } catch (Exception ex) {
            throw new IllegalStateException("Unable to initialize VitaFlow server connection", ex);
        }
        super.load();
    }

    @Override
    protected void onNewIntent(Intent intent) {
        setIntent(intent);
        super.onNewIntent(intent);
        String serverUrl = consumeConnectionIntent(intent);
        if (serverUrl != null) {
            getSharedPreferences(PREFS, MODE_PRIVATE).edit().putString(SERVER_URL_KEY, serverUrl).apply();
            new Handler(Looper.getMainLooper()).postDelayed(this::recreate, 250);
        }
    }

    @Override
    public void onResume() {
        super.onResume();
        retryOfflinePage();
    }

    @Override
    public void onDestroy() {
        if (networkCallback != null && Build.VERSION.SDK_INT >= Build.VERSION_CODES.N) {
            ConnectivityManager manager = getSystemService(ConnectivityManager.class);
            if (manager != null) {
                manager.unregisterNetworkCallback(networkCallback);
            }
        }
        super.onDestroy();
    }

    private void registerNetworkCallback() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.N) {
            return;
        }
        ConnectivityManager manager = getSystemService(ConnectivityManager.class);
        if (manager == null) {
            throw new IllegalStateException("Connectivity service is unavailable");
        }
        networkCallback = new ConnectivityManager.NetworkCallback() {
            @Override
            public void onAvailable(android.net.Network network) {
                runOnUiThread(MainActivity.this::retryOfflinePage);
            }
        };
        manager.registerDefaultNetworkCallback(networkCallback);
    }

    private void retryOfflinePage() {
        if (bridge == null) {
            return;
        }
        WebView webView = bridge.getWebView();
        if (webView != null && webView.getUrl() != null && webView.getUrl().contains("offline.html")) {
            new Handler(Looper.getMainLooper()).postDelayed(() -> {
                if (bridge != null) {
                    bridge.reload();
                }
            }, 350);
        }
    }

    private String consumeConnectionIntent(Intent intent) {
        Uri data = intent == null ? null : intent.getData();
        if (data == null || !"vitaflow".equalsIgnoreCase(data.getScheme())) {
            return null;
        }
        if ("retry".equalsIgnoreCase(data.getHost())) {
            return normalizeServerUrl(getSharedPreferences(PREFS, MODE_PRIVATE).getString(SERVER_URL_KEY, null));
        }
        if (!"connect".equalsIgnoreCase(data.getHost())) {
            return null;
        }
        String serverUrl = normalizePairingUrl(data.getQueryParameter("url"));
        if (serverUrl == null) {
            Toast.makeText(this, "Địa chỉ VitaFlow không hợp lệ.", Toast.LENGTH_LONG).show();
        }
        return serverUrl;
    }

    private String normalizePairingUrl(String value) {
        String serverUrl = normalizeServerUrl(value);
        if (serverUrl == null || !serverUrl.startsWith("http://")) {
            return null;
        }
        return Uri.parse(serverUrl).getHost().startsWith("127.") ? null : serverUrl;
    }

    private String normalizeServerUrl(String value) {
        if (value == null || value.trim().isEmpty()) {
            return null;
        }
        Uri uri = Uri.parse(value.trim());
        String scheme = uri.getScheme();
        String host = uri.getHost();
        String path = uri.getEncodedPath();
        if (host == null || uri.getUserInfo() != null || uri.getQuery() != null || uri.getFragment() != null) {
            return null;
        }
        if (path != null && !path.isEmpty() && !"/".equals(path)) {
            return null;
        }
        if ("https".equalsIgnoreCase(scheme) && (uri.getPort() == -1 || uri.getPort() == 443)) {
            return "https://" + host + (uri.getPort() == 443 ? ":443" : "");
        }
        if (!"http".equalsIgnoreCase(scheme) || uri.getPort() != 5000 || !IPV4.matcher(host).matches()) {
            return null;
        }
        String[] parts = host.split("\\.");
        int[] octets = new int[4];
        for (int i = 0; i < parts.length; i++) {
            try {
                octets[i] = Integer.parseInt(parts[i]);
            } catch (NumberFormatException ex) {
                return null;
            }
            if (octets[i] < 0 || octets[i] > 255) {
                return null;
            }
        }
        boolean local = octets[0] == 10 ||
            (octets[0] == 192 && octets[1] == 168) ||
            (octets[0] == 172 && octets[1] >= 16 && octets[1] <= 31) ||
            octets[0] == 127;
        return local ? "http://" + host + ":5000" : null;
    }

    private JSONObject readConfig() throws Exception {
        try (InputStream input = getAssets().open("capacitor.config.json");
             ByteArrayOutputStream output = new ByteArrayOutputStream()) {
            byte[] buffer = new byte[4096];
            int count;
            while ((count = input.read(buffer)) != -1) {
                output.write(buffer, 0, count);
            }
            return new JSONObject(new String(output.toByteArray(), StandardCharsets.UTF_8));
        }
    }
}
