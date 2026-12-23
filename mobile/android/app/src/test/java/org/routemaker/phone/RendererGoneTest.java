package org.routemaker.phone;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

public class RendererGoneTest {
    @Test
    public void theFirstRendererLossRecovers() {
        assertTrue(RendererGone.recovers(5_000, Long.MIN_VALUE));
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
