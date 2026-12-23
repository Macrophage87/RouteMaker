package org.routemaker.phone;

import android.app.Activity;
import android.os.SystemClock;
import android.view.ViewGroup;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.WebView;
import com.getcapacitor.WebViewListener;

/**
 * The WebView's page process (its renderer) was stopped, most often by Android to free memory on a long ride. Without
 * an answer Capacitor's BridgeWebViewClient tells the WebView it was not handled, and Android then ends the whole app.
 * Here the dead WebView, which can never be used again, is taken off the screen and destroyed, and the activity is made
 * again: a new bridge and WebView load the site, and the site's own Resume (frontend/src/lib/rideResume.ts, kept in
 * localStorage) offers the ride back. Android 8 (API 26) and later; older phones never call it.
 *
 * A renderer gone again within {@link #LOOP_MS} of the last recovery is a page that cannot load: the app closes, as it did
 * before, rather than reload over and over.
 */
final class RendererGone extends WebViewListener {

    static final long LOOP_MS = 60_000;

    /** The last recovery (elapsed realtime), for the whole process: a recreated activity keeps it. */
    private static long lastRecovery = Long.MIN_VALUE;

    private final Activity activity;

    RendererGone(Activity activity) {
        this.activity = activity;
    }

    /** Whether to recover now, given the last recovery (Long.MIN_VALUE for none). */
    static boolean recovers(long now, long last) {
        return last == Long.MIN_VALUE || now - last >= LOOP_MS || now < last;
    }

    @Override
    public boolean onRenderProcessGone(WebView webView, RenderProcessGoneDetail detail) {
        long now = SystemClock.elapsedRealtime();
        if (!recovers(now, lastRecovery)) return false;
        lastRecovery = now;
        // The WebView cannot be reused: off the screen and destroyed before anything else touches it.
        if (webView.getParent() instanceof ViewGroup) {
            ((ViewGroup) webView.getParent()).removeView(webView);
        }
        webView.destroy();
        if (!activity.isFinishing() && !activity.isDestroyed()) activity.recreate();
        return true;
    }
}
