package org.routemaker.phone;

import android.app.PictureInPictureParams;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.res.Configuration;
import android.os.Build;
import android.os.Bundle;
import android.util.Rational;
import androidx.annotation.RequiresApi;
import androidx.core.app.NotificationManagerCompat;
import com.getcapacitor.BridgeActivity;
import com.getcapacitor.CapConfig;
import com.getcapacitor.PluginHandle;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * The site, in Capacitor's WebView. Opened by SetupActivity once a site address is kept on this phone;
 * the address goes into the bridge's config here, since a test build carries none (mobile/README.md).
 */
public class MainActivity extends BridgeActivity {

    /** The site's "Latest cue" notification (frontend/src/lib/nativeShell.ts CUE_NOTICE_ID). */
    static final int CUE_NOTICE_ID = 8080;

    /** Whether the page on screen is the site's (handToPage gives a link only to it). */
    private SiteWebViewClient siteClient;

    /** A ride is going (the turn card is up, RideCuePlugin): leaving the app shrinks it to a corner window (RidePip). */
    private volatile boolean riding;

    @Override
    public void onCreate(Bundle savedInstanceState) {
        // A cue left on the shade by a ride the app did not end (killed, or swiped away): never stale.
        cancelCueNotice();
        // Before super.onCreate: the bridge loads its plugins, then the site.
        registerPlugin(RideCompatPlugin.class);
        registerPlugin(FilesPlugin.class);
        registerPlugin(AppsPlugin.class);
        registerPlugin(SharePlugin.class);
        registerPlugin(SpeechPlugin.class);
        registerPlugin(VoiceFocusPlugin.class);
        registerPlugin(BatteryPlugin.class);
        registerPlugin(RideCuePlugin.class);
        JSONObject json = SiteStore.readConfig(this);
        String address = SiteStore.address(this, json);
        if (json == null) {
            // No capacitor.config.json (a build without `cap sync`): no site can be opened properly.
            address = null;
        }
        if (address != null) {
            try {
                JSONObject server = json.optJSONObject("server");
                if (server == null) {
                    server = new JSONObject();
                    json.put("server", server);
                }
                server.put("url", address);
                config = new CapConfig(getAssets(), json);
            } catch (JSONException e) {
                address = null;
            }
        }
        super.onCreate(savedInstanceState);
        if (address == null || bridge == null) {
            // No address (the app's storage was cleared while it ran): ask for it again.
            startActivity(new Intent(this, SetupActivity.class));
            finish();
            return;
        }
        SiteWebViewClient client = new SiteWebViewClient(bridge, this, address);
        siteClient = client;
        bridge.setWebViewClient(client);
        // Same UI turn as the bridge's first load, so before any page commits: bridge calls from the site only.
        GuardedBridge.install(bridge, client);
        // The page's process stopped for memory: the activity is made again, not the whole app closed (RendererGone).
        bridge.addWebViewListener(new RendererGone(this));
        // A recreated activity (back from recents after the process was killed, say) keeps its
        // first intent: the shared link was opened then, and the page the rider has moved on to stays.
        if (savedInstanceState == null) openShared(getIntent());
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        handToPage(intent);
    }

    /** A link shared to the app (SetupActivity, SharedLink): already checked to be on the kept site. */
    private void openShared(Intent intent) {
        String link = intent == null ? null : intent.getStringExtra(SetupActivity.EXTRA_LINK);
        if (link != null && bridge != null) bridge.getWebView().loadUrl(link);
    }

    /**
     * A link while the app is already open: handed to the page (frontend/src/lib/rideLinks.ts), which opens it at
     * once, or during a ride or Roam asks first, so a link tapped mid-ride never ends the ride unasked. A page that
     * does not take it (an older site) gets the link opened here, as before; so does any page that is not the site's.
     */
    private void handToPage(Intent intent) {
        String link = intent == null ? null : intent.getStringExtra(SetupActivity.EXTRA_LINK);
        if (link == null || bridge == null) return;
        if (siteClient == null || !siteClient.topLevelIsSite()) {
            openShared(intent);
            return;
        }
        String quoted = JSONObject.quote(link);
        String script = "(function(){var e=new CustomEvent('routemaker:open-link',{detail:" + quoted
                + ",cancelable:true});if(window.dispatchEvent(e))location.assign(" + quoted + ");})();";
        bridge.getWebView().evaluateJavascript(script, null);
    }

    @Override
    public void onDestroy() {
        // The page that kept the cue notification up is going: so is the notification.
        cancelCueNotice();
        riding = false;
        super.onDestroy();
    }

    private RidePip.Way pipWay() {
        boolean feature = Build.VERSION.SDK_INT >= RidePip.FIRST_SDK
                && getPackageManager().hasSystemFeature(PackageManager.FEATURE_PICTURE_IN_PICTURE);
        return RidePip.way(Build.VERSION.SDK_INT, feature);
    }

    /** From RideCuePlugin, on the UI thread: the card went up (a ride is going) or down (End ride, arrived). */
    void setRiding(boolean on) {
        if (riding == on) return;
        riding = on;
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S && pipWay() == RidePip.Way.AUTO) {
            try {
                setPictureInPictureParams(pipParams(on));
            } catch (IllegalStateException | IllegalArgumentException e) {
                // Picture-in-picture not allowed here: the ride goes on in the background as before.
            }
        }
    }

    @RequiresApi(Build.VERSION_CODES.O)
    private PictureInPictureParams pipParams(boolean auto) {
        PictureInPictureParams.Builder params = new PictureInPictureParams.Builder()
                .setAspectRatio(new Rational(RidePip.WIDE, RidePip.TALL));
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            // Words, not a video: no cross-fade of a stretched picture while it resizes.
            params.setAutoEnterEnabled(auto).setSeamlessResizeEnabled(false);
        }
        return params.build();
    }

    /** Home or the home gesture, Android 8 to 11: into the corner window with a ride going (12+ goes on its own). */
    @Override
    protected void onUserLeaveHint() {
        super.onUserLeaveHint();
        if (!riding || Build.VERSION.SDK_INT < Build.VERSION_CODES.O || pipWay() != RidePip.Way.ON_LEAVE) return;
        try {
            enterPictureInPictureMode(pipParams(false));
        } catch (IllegalStateException | IllegalArgumentException e) {
            // Turned off in Android's settings for this app: the ride goes on in the background as before.
        }
    }

    /**
     * An app RouteMaker opens itself mid-ride (Send to Garmin, a share sheet, speech input, a link, a settings page) is
     * not the rider leaving: no corner window over it. Every startActivity from here and its plugins comes through this;
     * the flag stops onUserLeaveHint (Android 8 to 11) and the auto-enter (12+) for this one start.
     */
    @Override
    @SuppressWarnings("deprecation")
    public void startActivityForResult(Intent intent, int requestCode, Bundle options) {
        if (riding && intent != null) intent.addFlags(Intent.FLAG_ACTIVITY_NO_USER_ACTION);
        super.startActivityForResult(intent, requestCode, options);
    }

    /** The corner window started or ended: the page shows the next turn alone in it, and the full ride again after. */
    @Override
    public void onPictureInPictureModeChanged(boolean inPictureInPictureMode, Configuration newConfig) {
        super.onPictureInPictureModeChanged(inPictureInPictureMode, newConfig);
        PluginHandle handle = bridge == null ? null : bridge.getPlugin("RouteMakerRideCue");
        if (handle != null && handle.getInstance() instanceof RideCuePlugin) {
            ((RideCuePlugin) handle.getInstance()).pictureInPicture(inPictureInPictureMode);
        }
    }

    private void cancelCueNotice() {
        try {
            NotificationManagerCompat.from(this).cancel(CUE_NOTICE_ID);
        } catch (RuntimeException e) {
            // Nothing shown, or notifications off: nothing to clear.
        }
        // The live turn card (RideCuePlugin) too.
        RideCuePlugin.cancel(this);
    }
}
