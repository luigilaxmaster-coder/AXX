package com.axx.mobile;

import java.text.Normalizer;
import java.util.Locale;

/** Rejects a lyric associated with another recording instead of guessing. */
final class AxxLyricsMatch {
    private AxxLyricsMatch() {}
    static String normalized(String text) {
        return Normalizer.normalize(text == null ? "" : text, Normalizer.Form.NFKC)
            .trim().replaceAll("\\s+", " ").toLowerCase(Locale.ROOT);
    }
    static String mismatch(String title, String artist, String album, long durationMs,
                           String foundTitle, String foundArtist, String foundAlbum, double foundSeconds) {
        if (normalized(title).isEmpty() || normalized(artist).isEmpty()
            || !normalized(title).equals(normalized(foundTitle)) || !normalized(artist).equals(normalized(foundArtist)))
            return "metadata_mismatch";
        String expectedAlbum = normalized(album), actualAlbum = normalized(foundAlbum);
        if (!expectedAlbum.isEmpty() && !actualAlbum.isEmpty() && !expectedAlbum.equals(actualAlbum)) return "album_mismatch";
        if (durationMs >= 1000 && durationMs <= 3_600_000
            && (!Double.isFinite(foundSeconds) || Math.abs(durationMs / 1000.0 - foundSeconds) > 2))
            return "duration_mismatch";
        return "";
    }
}
