package org.routemaker.phone;

/**
 * The ride in a corner window (picture-in-picture), as a navigation app does: with a ride going, leaving the app
 * (Home, or the home gesture) shrinks it to a small window that shows the next turn, the same words as the lock
 * screen's turn card (frontend/src/RidePip.tsx). A tap on the window brings the app back. No new switch: Android's
 * own per-app "Picture-in-picture" setting turns it off.
 *
 * "A ride is going" is the turn card being up (RideCuePlugin show, until clear at End ride or arrival). MainActivity
 * does the asking; this class only decides how, so it is tested without a phone.
 */
final class RidePip {

    /** The window's shape, wide by tall: a little taller than wide, for the arrow over two short lines. */
    static final int WIDE = 3;
    static final int TALL = 4;

    /** Android 8 (API 26) has picture-in-picture; Android 12 (API 31) enters it on its own when asked beforehand. */
    static final int FIRST_SDK = 26;
    static final int AUTO_SDK = 31;

    enum Way {
        /** No picture-in-picture here (before Android 8, or a phone without the feature). */
        NONE,
        /** Android 8 to 11: entered from onUserLeaveHint while a ride is going. */
        ON_LEAVE,
        /** Android 12+: set to enter on its own (setAutoEnterEnabled) while a ride is going. */
        AUTO
    }

    private RidePip() {}

    static Way way(int sdk, boolean hasFeature) {
        if (!hasFeature || sdk < FIRST_SDK) {
            return Way.NONE;
        }
        return sdk >= AUTO_SDK ? Way.AUTO : Way.ON_LEAVE;
    }
}
