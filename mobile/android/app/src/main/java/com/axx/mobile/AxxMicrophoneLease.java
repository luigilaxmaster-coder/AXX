package com.axx.mobile;

import java.util.concurrent.atomic.AtomicReference;

/** One in-process microphone owner; stopping one session cannot release another's lease. */
final class AxxMicrophoneLease {
    private static final AtomicReference<Object> OWNER = new AtomicReference<>();
    private AxxMicrophoneLease() {}
    static boolean acquire(Object owner) { return owner != null && OWNER.compareAndSet(null, owner); }
    static void release(Object owner) { if (owner != null) OWNER.compareAndSet(owner, null); }
}
