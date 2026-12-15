package org.routemaker.phone;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

public class RidePipTest {
    @Test
    public void android12AndLaterEnterOnTheirOwn() {
        assertEquals(RidePip.Way.AUTO, RidePip.way(31, true));
        assertEquals(RidePip.Way.AUTO, RidePip.way(36, true));
    }

    @Test
    public void android8To11EnterWhenTheRiderLeaves() {
        assertEquals(RidePip.Way.ON_LEAVE, RidePip.way(26, true));
        assertEquals(RidePip.Way.ON_LEAVE, RidePip.way(30, true));
    }

    @Test
    public void noWindowBeforeAndroid8OrWithoutTheFeature() {
        assertEquals(RidePip.Way.NONE, RidePip.way(25, true));
        assertEquals(RidePip.Way.NONE, RidePip.way(24, true));
        assertEquals(RidePip.Way.NONE, RidePip.way(34, false));
        assertEquals(RidePip.Way.NONE, RidePip.way(28, false));
    }

    @Test
    public void theWindowIsALittleTallerThanWideAndWithinAndroidsLimits() {
        assertTrue(RidePip.TALL > RidePip.WIDE);
        // Android refuses a ratio outside 1:2.39 to 2.39:1.
        assertTrue((double) RidePip.TALL / RidePip.WIDE < 2.39);
    }
}
