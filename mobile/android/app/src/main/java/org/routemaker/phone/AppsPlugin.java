package org.routemaker.phone;

import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.net.Uri;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

/**
 * The bikeshare's own app, from the button at its dock (frontend/src/lib/bikeshareApps.ts): opened when it is
 * installed, else its Google Play page. Android 11+ finds only the apps AndroidManifest.xml's <queries> names;
 * any other gets its Google Play page.
 */
@CapacitorPlugin(name = "RouteMakerApps")
public class AppsPlugin extends Plugin {

    @PluginMethod
    public void open(PluginCall call) {
        String app = call.getString("app");
        if (!packageOk(app)) {
            call.reject("An app's package name is needed");
            return;
        }
        Intent target = getContext().getPackageManager().getLaunchIntentForPackage(app);
        if (target == null) {
            target = new Intent(Intent.ACTION_VIEW, Uri.parse("https://play.google.com/store/apps/details?id=" + app));
        }
        try {
            getActivity().startActivity(target);
        } catch (ActivityNotFoundException | SecurityException e) {
            call.reject("The app could not be opened", e);
            return;
        }
        call.resolve();
    }

    /** A package name, as Android spells one: com.example.app. */
    static boolean packageOk(String app) {
        return app != null && app.length() <= 120 && app.matches("[A-Za-z]\\w*(\\.[A-Za-z]\\w*)+");
    }
}
