/*
 * CORE E EDITOR for Android - (c) 2026 Corey T. Lawson for ILLAHTAINMENT. All rights reserved.
 *
 * The editor itself is the web app in assets/www. This activity hosts it in Android's WebView and adds
 * what a web page can't do on its own: picking files and taking photos, saving to the Gallery or to a
 * folder, sharing, "Open with" from other apps, and the Back button.
 */
package com.illahtainment.coreeeditor;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Intent;
import android.content.res.AssetManager;
import android.database.Cursor;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.os.Handler;
import android.os.Looper;
import android.provider.MediaStore;
import android.provider.OpenableColumns;
import android.util.Base64;
import android.view.View;
import android.view.Window;
import android.webkit.ConsoleMessage;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Toast;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.HashMap;
import java.util.Locale;
import java.util.Map;

public class MainActivity extends Activity {
    // The web app is served from this made-up https address so it gets a normal, secure web origin
    // (needed for video encoding, storage and modules). Nothing here goes to the internet.
    static final String HOST = "appassets.androidplatform.net";
    static final String BASE = "https://" + HOST + "/";

    private static final int REQ_PICK = 1, REQ_CAMERA = 2, REQ_SAVE_DOC = 3;

    private WebView web;
    private ValueCallback<Uri[]> pendingPick;
    private Uri cameraUri;
    private final Handler ui = new Handler(Looper.getMainLooper());

    // files being saved: id -> info
    private final Map<String, SaveJob> jobs = new HashMap<>();
    private SaveJob docJob;  // job waiting for the "Save to Files" folder picker
    private final Map<String, Uri> incoming = new HashMap<>();
    private int incomingCounter = 0;
    private boolean pageReady = false;
    private final java.util.List<String> pendingJs = new java.util.ArrayList<>();  // waits for the page to load

    static class SaveJob {
        String id, name, mime, dest;
        File file;
        OutputStream out;
    }

    // ---------------------------------------------------------------- lifecycle
    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        Window w = getWindow();
        w.setStatusBarColor(Color.rgb(32, 32, 35));
        w.setNavigationBarColor(Color.rgb(32, 32, 35));

        web = new WebView(this);
        web.setBackgroundColor(Color.rgb(40, 40, 43));
        setContentView(web);

        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setDatabaseEnabled(true);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setSupportZoom(false);
        s.setBuiltInZoomControls(false);
        s.setDisplayZoomControls(false);
        s.setUseWideViewPort(true);
        s.setLoadWithOverviewMode(true);
        s.setTextZoom(100);
        WebView.setWebContentsDebuggingEnabled(true);
        web.setOverScrollMode(View.OVER_SCROLL_NEVER);

        web.addJavascriptInterface(new Bridge(), "AndroidBridge");
        web.setWebViewClient(new LocalClient());
        web.setWebChromeClient(new Chrome());

        if (state != null) web.restoreState(state);
        else web.loadUrl(BASE + "index.html");
        handleIncoming(getIntent());
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        handleIncoming(intent);
    }

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        web.saveState(out);
    }

    @Override
    protected void onPause() {
        super.onPause();
        js("window.app && app.onPause && app.onPause()");  // autosave
    }

    @Override
    public void onBackPressed() {
        web.evaluateJavascript("(window.app && app.onBack) ? app.onBack() : false", new ValueCallback<String>() {
            @Override public void onReceiveValue(String value) {
                if (!"true".equals(value)) MainActivity.super.onBackPressed();
            }
        });
    }

    private void whenReady(final String code) {
        ui.post(new Runnable() { @Override public void run() {
            if (pageReady) web.evaluateJavascript(code, null); else pendingJs.add(code);
        } });
    }

    private void js(final String code) {
        ui.post(new Runnable() { @Override public void run() { web.evaluateJavascript(code, null); } });
    }

    private static String q(String s) {  // JS string literal
        if (s == null) return "null";
        StringBuilder b = new StringBuilder("'");
        for (char c : s.toCharArray()) {
            if (c == '\\' || c == '\'') b.append('\\').append(c);
            else if (c == '\n') b.append("\\n");
            else if (c < 32) b.append(' ');
            else b.append(c);
        }
        return b.append('\'').toString();
    }

    private void toast(final String msg) {
        ui.post(new Runnable() { @Override public void run() {
            Toast.makeText(MainActivity.this, msg, Toast.LENGTH_LONG).show();
        } });
    }

    // ---------------------------------------------------------------- serving the app + incoming files
    private class LocalClient extends WebViewClient {
        @Override
        public void onPageFinished(WebView view, String url) {
            pageReady = true;
            for (String code : pendingJs) view.evaluateJavascript(code, null);
            pendingJs.clear();
        }

        @Override
        public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest req) {
            Uri u = req.getUrl();
            if (!HOST.equals(u.getHost())) return null;
            String path = u.getPath() == null ? "/" : u.getPath();
            try {
                if (path.startsWith("/incoming/")) {
                    Uri src = incoming.get(path.substring("/incoming/".length()));
                    if (src == null) return notFound();
                    InputStream in = getContentResolver().openInputStream(src);
                    String mime = getContentResolver().getType(src);
                    return ok(mime == null ? "application/octet-stream" : mime, in);
                }
                if (path.equals("/")) path = "/index.html";
                String asset = "www" + path;
                if (asset.contains("..")) return notFound();
                InputStream in = getAssets().open(asset, AssetManager.ACCESS_STREAMING);
                return ok(mimeFor(path), in);
            } catch (IOException | SecurityException e) {
                return notFound();
            }
        }

        @Override
        @SuppressWarnings("deprecation")
        public boolean shouldOverrideUrlLoading(WebView view, String url) {  // newer Android routes here too
            Uri u = Uri.parse(url);
            if (HOST.equals(u.getHost())) return false;
            try { startActivity(new Intent(Intent.ACTION_VIEW, u)); } catch (ActivityNotFoundException ignored) { }
            return true;
        }
    }

    private static WebResourceResponse ok(String mime, InputStream in) {
        WebResourceResponse r = new WebResourceResponse(mime, mime.startsWith("text/") || mime.contains("javascript") ? "utf-8" : null, in);
        Map<String, String> h = new HashMap<>();
        h.put("Cache-Control", "no-cache");
        h.put("Access-Control-Allow-Origin", "*");
        r.setResponseHeaders(h);
        return r;
    }

    private static WebResourceResponse notFound() {
        WebResourceResponse r = new WebResourceResponse("text/plain", "utf-8", new java.io.ByteArrayInputStream(new byte[0]));
        r.setStatusCodeAndReasonPhrase(404, "Not Found");
        return r;
    }

    private static String mimeFor(String path) {
        String p = path.toLowerCase(Locale.ROOT);
        if (p.endsWith(".html")) return "text/html";
        if (p.endsWith(".js") || p.endsWith(".mjs")) return "application/javascript";
        if (p.endsWith(".css")) return "text/css";
        if (p.endsWith(".json")) return "application/json";
        if (p.endsWith(".svg")) return "image/svg+xml";
        if (p.endsWith(".png")) return "image/png";
        if (p.endsWith(".jpg") || p.endsWith(".jpeg")) return "image/jpeg";
        if (p.endsWith(".wasm")) return "application/wasm";
        if (p.endsWith(".ttf")) return "font/ttf";
        if (p.endsWith(".woff2")) return "font/woff2";
        return "application/octet-stream";
    }

    private void handleIncoming(Intent intent) {
        if (intent == null) return;
        String action = intent.getAction();
        Uri u = null;
        if (Intent.ACTION_VIEW.equals(action) || Intent.ACTION_EDIT.equals(action)) u = intent.getData();
        else if (Intent.ACTION_SEND.equals(action)) u = intent.getParcelableExtra(Intent.EXTRA_STREAM);
        if (u == null) return;
        String id = "f" + (++incomingCounter);
        incoming.put(id, u);
        String name = displayName(u);
        String mime = getContentResolver().getType(u);
        intent.setAction(Intent.ACTION_MAIN);  // don't reopen it after rotation
        // the page may still be loading; if so this runs as soon as it's ready
        whenReady("(window.__incoming = window.__incoming || []).push({url:" + q(BASE + "incoming/" + id) + ",name:" + q(name)
                + ",mime:" + q(mime) + "}); window.app && app.checkIncoming && app.checkIncoming();");
    }

    private String displayName(Uri u) {
        String name = null;
        try (Cursor c = getContentResolver().query(u, new String[]{OpenableColumns.DISPLAY_NAME}, null, null, null)) {
            if (c != null && c.moveToFirst()) name = c.getString(0);
        } catch (Exception ignored) { }
        if (name == null) name = u.getLastPathSegment();
        return name == null ? "image" : name;
    }

    // ---------------------------------------------------------------- file picker + camera
    private class Chrome extends WebChromeClient {
        @Override
        public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> cb, FileChooserParams params) {
            if (pendingPick != null) pendingPick.onReceiveValue(null);
            pendingPick = cb;
            try {
                if (params.isCaptureEnabled()) {
                    File f = new File(new File(getCacheDir(), "camera"), "photo_" + System.currentTimeMillis() + ".jpg");
                    f.getParentFile().mkdirs();
                    cameraUri = FilesProvider.uriFor(f);
                    Intent cam = new Intent(MediaStore.ACTION_IMAGE_CAPTURE);
                    cam.putExtra(MediaStore.EXTRA_OUTPUT, cameraUri);
                    cam.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
                    cam.setClipData(ClipData.newRawUri("photo", cameraUri));
                    startActivityForResult(cam, REQ_CAMERA);
                } else {
                    Intent i = params.createIntent();
                    i.addCategory(Intent.CATEGORY_OPENABLE);
                    String[] types = params.getAcceptTypes();
                    if (types != null && types.length > 1) {
                        i.setType("*/*");
                        i.putExtra(Intent.EXTRA_MIME_TYPES, types);
                    }
                    if (params.getMode() == FileChooserParams.MODE_OPEN_MULTIPLE) i.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
                    startActivityForResult(Intent.createChooser(i, "Choose a file"), REQ_PICK);
                }
            } catch (ActivityNotFoundException e) {
                pendingPick = null;
                toast(params.isCaptureEnabled() ? "No camera app found." : "No file picker found.");
                return false;
            }
            return true;
        }

        @Override
        public boolean onConsoleMessage(ConsoleMessage m) {
            android.util.Log.d("COREE", m.message() + " (" + m.sourceId() + ":" + m.lineNumber() + ")");
            return true;
        }
    }

    @Override
    protected void onActivityResult(int req, int result, Intent data) {
        super.onActivityResult(req, result, data);
        if (req == REQ_PICK) {
            Uri[] uris = null;
            if (result == RESULT_OK && data != null) {
                if (data.getClipData() != null) {
                    ClipData cd = data.getClipData();
                    uris = new Uri[cd.getItemCount()];
                    for (int i = 0; i < cd.getItemCount(); i++) uris[i] = cd.getItemAt(i).getUri();
                } else if (data.getData() != null) {
                    uris = new Uri[]{data.getData()};
                }
            }
            if (pendingPick != null) pendingPick.onReceiveValue(uris);
            pendingPick = null;
        } else if (req == REQ_CAMERA) {
            if (pendingPick != null) pendingPick.onReceiveValue(result == RESULT_OK && cameraUri != null ? new Uri[]{cameraUri} : null);
            pendingPick = null;
        } else if (req == REQ_SAVE_DOC) {
            final SaveJob job = docJob;
            docJob = null;
            if (job == null) return;
            if (result != RESULT_OK || data == null || data.getData() == null) {
                done(job, false, "Not saved");
                return;
            }
            final Uri target = data.getData();
            new Thread(new Runnable() { @Override public void run() {
                try (InputStream in = new FileInputStream(job.file); OutputStream out = getContentResolver().openOutputStream(target, "wt")) {
                    copy(in, out);
                    done(job, true, "Saved " + job.name);
                } catch (Exception e) {
                    done(job, false, "Could not save: " + e.getMessage());
                }
            } }).start();
        }
    }

    private static void copy(InputStream in, OutputStream out) throws IOException {
        byte[] buf = new byte[1 << 16];
        int n;
        while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
    }

    private void done(SaveJob job, boolean ok, String msg) {
        js("window.app && app.onSaveResult && app.onSaveResult(" + q(job.id) + "," + ok + "," + q(msg) + ")");
        if (!"share".equals(job.dest) && job.file != null) job.file.delete();
    }

    // ---------------------------------------------------------------- saving
    private void finishSave(SaveJob job) {
        switch (job.dest) {
            case "gallery":
                if (Build.VERSION.SDK_INT >= 29) { saveToGallery(job); return; }
                // Android 9 and older: let the person choose where (no storage permission prompt needed)
                // fall through
            case "files":
                docJob = job;
                Intent i = new Intent(Intent.ACTION_CREATE_DOCUMENT);
                i.addCategory(Intent.CATEGORY_OPENABLE);
                i.setType(job.mime);
                i.putExtra(Intent.EXTRA_TITLE, job.name);
                try {
                    startActivityForResult(i, REQ_SAVE_DOC);
                } catch (ActivityNotFoundException e) {
                    docJob = null;
                    done(job, false, "No file manager available");
                }
                return;
            case "share":
            default:
                Uri u = FilesProvider.uriFor(job.file);
                Intent send = new Intent(Intent.ACTION_SEND);
                send.setType(job.mime);
                send.putExtra(Intent.EXTRA_STREAM, u);
                send.setClipData(ClipData.newRawUri(job.name, u));
                send.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                try {
                    startActivity(Intent.createChooser(send, "Share " + job.name));
                    done(job, true, "");
                } catch (ActivityNotFoundException e) {
                    done(job, false, "No app to share with");
                }
        }
    }

    private void saveToGallery(final SaveJob job) {
        new Thread(new Runnable() { @Override public void run() {
            ContentResolver cr = getContentResolver();
            boolean video = job.mime.startsWith("video/");
            Uri collection = video ? MediaStore.Video.Media.EXTERNAL_CONTENT_URI : MediaStore.Images.Media.EXTERNAL_CONTENT_URI;
            ContentValues v = new ContentValues();
            v.put(MediaStore.MediaColumns.DISPLAY_NAME, job.name);
            v.put(MediaStore.MediaColumns.MIME_TYPE, job.mime);
            v.put("relative_path", (video ? Environment.DIRECTORY_MOVIES : Environment.DIRECTORY_PICTURES) + "/CORE E EDITOR");
            v.put("is_pending", 1);
            Uri item = null;
            try {
                item = cr.insert(collection, v);
                if (item == null) throw new IOException("Gallery refused the file");
                try (InputStream in = new FileInputStream(job.file); OutputStream out = cr.openOutputStream(item)) {
                    copy(in, out);
                }
                ContentValues fin = new ContentValues();
                fin.put("is_pending", 0);
                cr.update(item, fin, null, null);
                done(job, true, "Saved to " + (video ? "Movies" : "Pictures") + "/CORE E EDITOR");
            } catch (Exception e) {
                if (item != null) try { cr.delete(item, null, null); } catch (Exception ignored) { }
                done(job, false, "Could not save to Gallery: " + e.getMessage());
            }
        } }).start();
    }

    /** Called from JavaScript. Files arrive in base64 chunks, then go to the Gallery, a folder, or Share. */
    private class Bridge {
        @JavascriptInterface
        public boolean isAndroid() { return true; }

        @JavascriptInterface
        public int sdk() { return Build.VERSION.SDK_INT; }

        @JavascriptInterface
        public String saveBegin(String name, String mime, String dest) {
            try {
                SaveJob j = new SaveJob();
                j.id = "s" + System.nanoTime();
                j.name = name.replaceAll("[\\\\/:*?\"<>|]", "_");
                j.mime = mime;
                j.dest = dest;
                File dir = new File(getCacheDir(), "share");
                dir.mkdirs();
                j.file = new File(dir, j.name);
                j.out = new FileOutputStream(j.file);
                synchronized (jobs) { jobs.put(j.id, j); }
                return j.id;
            } catch (IOException e) {
                return "";
            }
        }

        @JavascriptInterface
        public boolean saveChunk(String id, String b64) {
            SaveJob j;
            synchronized (jobs) { j = jobs.get(id); }
            if (j == null) return false;
            try {
                j.out.write(Base64.decode(b64, Base64.DEFAULT));
                return true;
            } catch (IOException e) {
                return false;
            }
        }

        @JavascriptInterface
        public void saveEnd(String id) {
            final SaveJob j;
            synchronized (jobs) { j = jobs.remove(id); }
            if (j == null) return;
            try { j.out.close(); } catch (IOException ignored) { }
            ui.post(new Runnable() { @Override public void run() { finishSave(j); } });
        }

        @JavascriptInterface
        public void toast(String msg) { MainActivity.this.toast(msg); }

        @JavascriptInterface
        public void openUrl(final String url) {
            ui.post(new Runnable() { @Override public void run() {
                try { startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url))); } catch (Exception ignored) { }
            } });
        }

        @JavascriptInterface
        public void exitApp() {
            ui.post(new Runnable() { @Override public void run() { finish(); } });
        }
    }
}
