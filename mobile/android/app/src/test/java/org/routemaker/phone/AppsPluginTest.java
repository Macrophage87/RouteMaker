package org.routemaker.phone;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

/** What the page may ask to open: an app by its package name, never a link. */
public class AppsPluginTest {

    @Test
    public void onlyAPackageName() {
        assertTrue(AppsPlugin.packageOk("pbsc.bikes"));
        assertTrue(AppsPlugin.packageOk("com.bicycletransit.indego"));
        for (String bad : new String[] { null, "", "bikes", "https://example.com", "pbsc.bikes&x=1", "pbsc.bikes ", "pbsc..bikes" }) {
            assertFalse(String.valueOf(bad), AppsPlugin.packageOk(bad));
        }
    }
}
