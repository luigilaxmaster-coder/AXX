package com.axx.mobile;

import static org.junit.Assert.*;
import org.junit.Test;

public class AxxMicrophoneLeaseTest {
    @Test public void onlyTheOwnerCanReleaseTheMicrophone() {
        Object first = new Object(), second = new Object();
        try {
            assertTrue(AxxMicrophoneLease.acquire(first));
            assertFalse(AxxMicrophoneLease.acquire(second));
            AxxMicrophoneLease.release(second);
            assertFalse(AxxMicrophoneLease.acquire(second));
            AxxMicrophoneLease.release(first);
            assertTrue(AxxMicrophoneLease.acquire(second));
        } finally { AxxMicrophoneLease.release(first); AxxMicrophoneLease.release(second); }
    }
}
