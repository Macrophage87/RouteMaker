package org.routemaker.phone;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

public class RendererGoneTest {
    @Test
    public void theFirstRendererLossRecovers() {
        // The first: no recovery yet, from the start of elapsed realtime (the phone's boot).
        assertTrue(RendererGone.recovers(0, -RendererGone.LOOP_MS));
        assertTrue(RendererGone.recovers(5_000, -RendererGone.LOOP_MS));
    }

    @Test
    public void aLossLongAfterTheLastRecovers() {
        assertTrue(RendererGone.recovers(1_000_000 + RendererGone.LOOP_MS, 1_000_000));
    }

    @Test
    public void aLossSoonAfterTheLastClosesTheAppRatherThanReloadingOverAndOver() {
        assertFalse(RendererGone.recovers(1_000_000, 1_000_000));
        assertFalse(RendererGone.recovers(1_000_000 + RendererGone.LOOP_MS - 1, 1_000_000));
    }
}
