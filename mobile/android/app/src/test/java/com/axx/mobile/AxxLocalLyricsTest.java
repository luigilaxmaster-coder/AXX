package com.axx.mobile;

import org.junit.Test;
import java.util.List;
import static org.junit.Assert.*;

public class AxxLocalLyricsTest {
    @Test public void parsesAndSortsLineTimesAndOffsetWithoutInventingWords() {
        List<AxxLrcParser.Line> lines = AxxLrcParser.parse("[offset:-100]\n[00:02.25][00:01.5]hello\n[00:00.01]discard");
        assertEquals(2, lines.size());
        assertEquals(1400L, lines.get(0).atMs);
        assertEquals(2150L, lines.get(1).atMs);
        assertEquals("hello", lines.get(0).text);
    }
    @Test public void rejectsOversizedAndMalformedLyrics() {
        assertTrue(AxxLrcParser.parse(new String(new char[AxxLrcParser.MAX_CHARS + 1])).isEmpty());
        assertTrue(AxxLrcParser.parse("[00:69.01]not a timestamp").isEmpty());
    }
    @Test public void oldResponsesRemainStaleEvenIfOriginalTrackReturns() {
        AxxLyricsGeneration gate = new AxxLyricsGeneration();
        long first = gate.begin("A");
        gate.invalidateIfChanged("B");
        gate.invalidateIfChanged("A");
        assertFalse(gate.current(first, "A"));
        long next = gate.begin("A");
        assertTrue(gate.current(next, "A"));
        gate.invalidate();
        assertFalse(gate.current(next, "A"));
    }
    @Test public void rejectsDifferentSongAlbumAndDuration() {
        assertEquals("", AxxLyricsMatch.mismatch("Café", "Artist", "Album", 180_000,
            "Cafe\u0301", "artist", "Album", 181.5));
        assertEquals("metadata_mismatch", AxxLyricsMatch.mismatch("Song", "Artist", "", 180_000,
            "Other", "Artist", "", 180));
        assertEquals("album_mismatch", AxxLyricsMatch.mismatch("Song", "Artist", "Album", 180_000,
            "Song", "Artist", "Live", 180));
        assertEquals("duration_mismatch", AxxLyricsMatch.mismatch("Song", "Artist", "", 180_000,
            "Song", "Artist", "", 183));
        assertEquals("duration_mismatch", AxxLyricsMatch.mismatch("Song", "Artist", "", 180_000,
            "Song", "Artist", "", Double.NaN));
    }
    @Test public void localWidgetTimersStopWhenNoNextLineOrScreenSleeps() {
        assertTrue(AxxLyricsGeneration.shouldSchedule(true, true, true, -1, 2));
        assertTrue(AxxLyricsGeneration.shouldSchedule(true, true, true, 0, 2));
        assertFalse(AxxLyricsGeneration.shouldSchedule(true, true, true, 1, 2));
        assertFalse(AxxLyricsGeneration.shouldSchedule(false, true, true, 0, 2));
        assertFalse(AxxLyricsGeneration.shouldSchedule(true, false, true, 0, 2));
        assertFalse(AxxLyricsGeneration.shouldSchedule(true, true, false, 0, 2));
        assertFalse(AxxLyricsGeneration.shouldSchedule(true, true, true, -1, 0));
    }
}
