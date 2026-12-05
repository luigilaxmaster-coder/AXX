package com.axx.mobile;

import org.junit.Test;
import static org.junit.Assert.*;

public class AxxMediaPolicyTest {
    @Test public void sourceRequiresExplicitRecognizedChoice() {
        assertTrue(AxxMediaPolicy.validSource("PC_REMOTE"));
        assertTrue(AxxMediaPolicy.validSource("PHONE_LOCAL"));
        assertFalse(AxxMediaPolicy.validSource("AUTO"));
        assertFalse(AxxMediaPolicy.validSource(null));
    }
    @Test public void listenerPermissionMustMatchWholeComponent() {
        String full = "com.axx.mobile/com.axx.mobile.AxxMediaListenerService";
        String shortName = "com.axx.mobile/.AxxMediaListenerService";
        assertTrue(AxxMediaPolicy.listenerEnabled("other/.Listener:" + shortName, full, shortName));
        assertTrue(AxxMediaPolicy.listenerEnabled(full, full, shortName));
        assertFalse(AxxMediaPolicy.listenerEnabled("com.axx.mobile/.AxxMediaListenerServiceFake", full, shortName));
        assertFalse(AxxMediaPolicy.listenerEnabled(null, full, shortName));
    }
    @Test public void actionsAndSeekMustBeSupportedAndBounded() {
        assertTrue(AxxMediaPolicy.supports(0b1010, 0b0010));
        assertFalse(AxxMediaPolicy.supports(0b1010, 0b0100));
        assertFalse(AxxMediaPolicy.supports(0b1010, 0));
        assertTrue(AxxMediaPolicy.validSeek(100L, 100));
        assertTrue(AxxMediaPolicy.validSeek(100L, 0));
        assertFalse(AxxMediaPolicy.validSeek(101L, 100));
        assertFalse(AxxMediaPolicy.validSeek(-1L, 0));
        assertFalse(AxxMediaPolicy.validSeek(null, 100));
    }
    @Test public void projectionUsesMonotonicTimeAndClampsToDuration() {
        assertEquals(3000L, AxxMediaPolicy.projectedPosition(1000, 100, 2100, 3000, 1f, true));
        assertEquals(1000L, AxxMediaPolicy.projectedPosition(1000, 100, 2100, 3000, 1f, false));
        assertEquals(1000L, AxxMediaPolicy.projectedPosition(1000, 2200, 2100, 3000, 1f, true));
        assertEquals(1000L, AxxMediaPolicy.projectedPosition(1000, 100, 2100, 3000, Float.NaN, true));
        assertEquals(-1L, AxxMediaPolicy.projectedPosition(-1, 100, 2100, 3000, 1f, true));
    }
}
