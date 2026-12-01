package com.axx.mobile;

import android.content.Context;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.widget.RemoteViews;
import android.widget.RemoteViewsService;
import java.io.InputStream;
import org.json.JSONObject;

/**
 * The picker of "Axx · Forma": all 24 forms at once, each drawn in the palette and finish Axx has now. A tap picks that form
 * directly (an absolute `form=N` step, validated by {@link AxxAvatarClient#validStep}), so nobody has to step through them
 * one by one. The factory only reads the stored look and the packaged stills; it has no network and no credentials.
 */
public class AxxAvatarGridService extends RemoteViewsService {
    @Override public RemoteViewsFactory onGetViewFactory(Intent intent) { return new Factory(getApplicationContext()); }

    static final class Factory implements RemoteViewsFactory {
        private final Context context;
        private int form, palette;
        private String finish = AxxAvatarClient.FINISHES[0];

        Factory(Context context) { this.context = context; }

        @Override public void onCreate() { load(); }

        @Override public void onDataSetChanged() { load(); }

        private void load() {
            JSONObject state = AxxAvatarWidget.read(context);
            form = state == null ? -1 : state.optInt("form", -1);
            palette = state == null ? 0 : state.optInt("palette", 0);
            finish = state == null ? AxxAvatarClient.FINISHES[0] : state.optString("finish", AxxAvatarClient.FINISHES[0]);
        }

        @Override public void onDestroy() {}

        @Override public int getCount() { return AxxAvatarClient.FORMS; }

        /** Half-size decode: 100 px is plenty for a 46 dp cell and keeps 24 thumbnails small. */
        static Bitmap thumbnail(Context context, int form, int palette, String finish) {
            try (InputStream in = context.getAssets().open("avatar-forms/f" + form + "-p" + palette + "-" + finish + ".webp")) {
                BitmapFactory.Options options = new BitmapFactory.Options();
                options.inSampleSize = 2;
                return BitmapFactory.decodeStream(in, null, options);
            } catch (Exception missing) {
                return null;
            }
        }

        @Override public RemoteViews getViewAt(int position) {
            RemoteViews item = new RemoteViews(context.getPackageName(), R.layout.axx_avatar_grid_item);
            Bitmap thumb = position < 0 || position >= getCount() ? null : thumbnail(context, position, palette, finish);
            if (thumb != null) item.setImageViewBitmap(R.id.grid_thumb, thumb);
            item.setContentDescription(R.id.grid_item, "Forma " + (position + 1) + ": " + AxxAvatarWidget.FORMS[position] + (position == form ? ", elegida" : ""));
            item.setInt(R.id.grid_item, "setBackgroundResource", position == form ? R.drawable.axx_key_accent_bg : 0);
            item.setOnClickFillInIntent(R.id.grid_item, new Intent().putExtra(AxxRefreshReceiver.EXTRA_STEP, "form=" + position));
            return item;
        }

        @Override public RemoteViews getLoadingView() { return null; }

        @Override public int getViewTypeCount() { return 1; }

        @Override public long getItemId(int position) { return position; }

        @Override public boolean hasStableIds() { return true; }
    }
}
