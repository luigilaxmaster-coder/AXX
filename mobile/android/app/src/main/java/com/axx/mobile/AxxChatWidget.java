package com.axx.mobile;

import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RectF;

/** Home-screen tile: one tap opens the chat. */
public class AxxChatWidget extends AxxShortcutWidget {
    @Override String target() { return "chat"; }
    @Override String title() { return "Chat"; }
    @Override String subtitle() { return "Escribe a Axx"; }
    @Override int accent() { return 0xFFE0A83A; }
    @Override int requestCode() { return 3; }
    @Override void icon(Canvas canvas, Paint paint, float cx, float cy, float size) {
        paint.setStyle(Paint.Style.STROKE);
        paint.setStrokeWidth(size * 0.09f);
        paint.setStrokeJoin(Paint.Join.ROUND);
        Path bubble = new Path();
        bubble.addRoundRect(new RectF(cx - size * 0.46f, cy - size * 0.38f, cx + size * 0.46f, cy + size * 0.22f), size * 0.16f, size * 0.16f, Path.Direction.CW);
        bubble.moveTo(cx - size * 0.22f, cy + size * 0.22f);
        bubble.lineTo(cx - size * 0.3f, cy + size * 0.42f);
        bubble.lineTo(cx - size * 0.02f, cy + size * 0.22f);
        canvas.drawPath(bubble, paint);
        paint.setStyle(Paint.Style.FILL);
        for (int i = -1; i <= 1; i++) canvas.drawCircle(cx + i * size * 0.2f, cy - size * 0.08f, size * 0.05f, paint);
    }
}
