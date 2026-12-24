package app.pavan.album;

import android.app.*;
import android.content.*;
import android.graphics.*;
import android.graphics.drawable.GradientDrawable;
import android.graphics.pdf.PdfDocument;
import android.net.Uri;
import android.os.*;
import android.provider.MediaStore;
import android.view.*;
import android.widget.*;
import java.io.*;
import java.util.*;

/** Offline photo editor. No permissions, no network, no background work. */
public class Main extends Activity {
    static final int INK = 0xFF1B1630, PANEL = 0xFF2A2347, GOLD = 0xFFF2A900, PINK = 0xFFD6336C, PAPER = 0xFFFFF8EC;
    static final int MAX_SIDE = 3000, UNDO = 6;
    static final int[] COLORS = {PAPER, Color.BLACK, GOLD, PINK, 0xFFE53935, 0xFF1E9E8A, 0xFF2979FF};

    Bitmap base, ink;                       // photo layer and drawing layer
    final ArrayList<Bitmap[]> undo = new ArrayList<Bitmap[]>();
    Editor view; LinearLayout options;
    int color = GOLD, size = 14, tool = 0;  // 0 none, 1 pencil, 2 marker, 3 eraser, 4 text
    String text; boolean dirty;
    final float[] adj = {0, 0, 0, 0};       // light, contrast, colour, warmth: -100..100

    @Override public void onCreate(Bundle b) { super.onCreate(b); home(); }

    int dp(int v) { return Math.round(v * getResources().getDisplayMetrics().density); }
    void toast(String s) { Toast.makeText(this, s, Toast.LENGTH_LONG).show(); }

    TextView button(String label, int fill, final Runnable r) {
        TextView t = new TextView(this);
        t.setText(label); t.setTextSize(16); t.setGravity(Gravity.CENTER);
        t.setTextColor(fill == GOLD || fill == PAPER ? INK : PAPER);
        t.setPadding(dp(18), dp(12), dp(18), dp(12)); t.setMinWidth(dp(56));
        GradientDrawable g = new GradientDrawable(); g.setColor(fill); g.setCornerRadius(dp(24)); t.setBackground(g);
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-2, -2); p.setMargins(dp(4), dp(4), dp(4), dp(4)); t.setLayoutParams(p);
        t.setOnClickListener(new View.OnClickListener() { public void onClick(View v) { r.run(); } });
        return t;
    }

    LinearLayout column() { LinearLayout l = new LinearLayout(this); l.setOrientation(LinearLayout.VERTICAL); l.setBackgroundColor(INK); return l; }

    void home() {
        base = ink = null; undo.clear(); dirty = false;
        LinearLayout l = column(); l.setGravity(Gravity.BOTTOM); l.setPadding(dp(24), dp(24), dp(24), dp(48));
        TextView h = new TextView(this); h.setText("Rangoli\nStudio"); h.setTextSize(52); h.setTextColor(GOLD);
        h.setTypeface(Typeface.create("serif", Typeface.BOLD)); l.addView(h);
        TextView s = new TextView(this); s.setText("Your photos stay on this phone."); s.setTextColor(PAPER); s.setTextSize(16);
        s.setPadding(0, dp(8), 0, dp(32)); l.addView(s);
        TextView a = button("Edit a photo", GOLD, new Runnable() { public void run() { pick(1); } });
        TextView c = button("Make a photo album (PDF)", PINK, new Runnable() { public void run() { pick(2); } });
        l.addView(a, new LinearLayout.LayoutParams(-1, -2)); l.addView(c, new LinearLayout.LayoutParams(-1, -2));
        setContentView(l);
    }

    void pick(int req) {
        Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("image/*").addCategory(Intent.CATEGORY_OPENABLE);
        if (req == 2) i.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
        startActivityForResult(i, req);
    }

    @Override protected void onActivityResult(int req, int res, Intent d) {
        if (res != RESULT_OK || d == null) return;
        final ArrayList<Uri> u = new ArrayList<Uri>();
        ClipData c = d.getClipData();
        if (c != null) for (int i = 0; i < c.getItemCount(); i++) u.add(c.getItemAt(i).getUri());
        else if (d.getData() != null) u.add(d.getData());
        if (u.isEmpty()) return;
        if (req == 2) { album(u); return; }
        try {
            base = load(u.get(0), MAX_SIDE);
            ink = Bitmap.createBitmap(base.getWidth(), base.getHeight(), Bitmap.Config.ARGB_8888);
            undo.clear(); tool = 0; editor();
        } catch (Throwable e) { toast("Could not open this photo. Try another one."); }
    }

    /** Decode upright, longest side at most max. */
    Bitmap load(Uri u, int max) throws Exception {
        BitmapFactory.Options o = new BitmapFactory.Options(); o.inJustDecodeBounds = true;
        InputStream in = getContentResolver().openInputStream(u); BitmapFactory.decodeStream(in, null, o); in.close();
        int side = Math.max(o.outWidth, o.outHeight);
        o.inJustDecodeBounds = false; o.inSampleSize = 1;
        while (side / (o.inSampleSize * 2) >= max) o.inSampleSize *= 2;
        in = getContentResolver().openInputStream(u); Bitmap b = BitmapFactory.decodeStream(in, null, o); in.close();
        int turn = 1;
        try {   // EXIF stream reader exists from Android 7; called by reflection because we compile against API 23
            in = getContentResolver().openInputStream(u);
            Object x = android.media.ExifInterface.class.getConstructor(InputStream.class).newInstance(in);
            turn = (Integer) x.getClass().getMethod("getAttributeInt", String.class, int.class).invoke(x, "Orientation", 1);
            in.close();
        } catch (Exception ignored) { }
        Matrix m = new Matrix();
        float k = Math.min(1f, max / (float) Math.max(b.getWidth(), b.getHeight())); m.postScale(k, k);
        if (turn == 3) m.postRotate(180); if (turn == 6) m.postRotate(90); if (turn == 8) m.postRotate(270);
        Bitmap r = Bitmap.createBitmap(b, 0, 0, b.getWidth(), b.getHeight(), m, true);
        return r.copy(Bitmap.Config.ARGB_8888, true);
    }

    // ---------- editor ----------
    void editor() {
        LinearLayout l = column();
        LinearLayout top = new LinearLayout(this); top.setGravity(Gravity.CENTER_VERTICAL);
        top.addView(button("Close", PANEL, new Runnable() { public void run() { leave(); } }));
        top.addView(new View(this), new LinearLayout.LayoutParams(0, 1, 1));
        top.addView(button("Undo", PANEL, new Runnable() { public void run() { undo(); } }));
        top.addView(button("Save", GOLD, new Runnable() { public void run() { save(); } }));
        l.addView(top);
        view = new Editor(this); l.addView(view, new LinearLayout.LayoutParams(-1, 0, 1));
        options = new LinearLayout(this); options.setOrientation(LinearLayout.VERTICAL); l.addView(options);
        LinearLayout dock = new LinearLayout(this);
        String[] names = {"Draw", "Adjust", "Looks", "Turn", "Crop", "Text"};
        for (int i = 0; i < names.length; i++) { final int n = i; dock.addView(button(names[i], PANEL, new Runnable() { public void run() { open(n); } })); }
        HorizontalScrollView sc = new HorizontalScrollView(this); sc.addView(dock); l.addView(sc);
        setContentView(l);
    }

    LinearLayout row() {
        HorizontalScrollView s = new HorizontalScrollView(this); LinearLayout r = new LinearLayout(this);
        s.addView(r); options.addView(s); return r;
    }

    void chip(LinearLayout r, String s, final Runnable a) { r.addView(button(s, PANEL, a)); }

    SeekBar slider(String label, int max, int value, final SeekBar.OnSeekBarChangeListener cb) {
        TextView t = new TextView(this); t.setText(label); t.setTextColor(PAPER); t.setPadding(dp(16), 0, 0, 0); options.addView(t);
        SeekBar s = new SeekBar(this); s.setMax(max); s.setProgress(value); s.setOnSeekBarChangeListener(cb); options.addView(s); return s;
    }

    abstract static class Slide implements SeekBar.OnSeekBarChangeListener {
        public void onStartTrackingTouch(SeekBar s) { } public void onStopTrackingTouch(SeekBar s) { }
    }

    void open(int n) {
        options.removeAllViews(); tool = 0; Arrays.fill(adj, 0); view.invalidate();
        if (n == 0) {
            tool = 1;
            LinearLayout r = row();
            String[] t = {"Pencil", "Marker", "Eraser"};
            for (int i = 0; i < 3; i++) { final int k = i + 1; chip(r, t[i], new Runnable() { public void run() { tool = k; toast(k == 3 ? "Eraser removes your drawing, not the photo" : "Draw with your finger"); } }); }
            LinearLayout c = row();
            for (final int col : COLORS) c.addView(button("   ", col, new Runnable() { public void run() { color = col; if (tool == 3) tool = 1; } }));
            slider("Thickness", 60, size, new Slide() { public void onProgressChanged(SeekBar s, int p, boolean u) { size = p + 2; } });
        } else if (n == 1) {
            String[] t = {"Light", "Contrast", "Colour", "Warmth"};
            for (int i = 0; i < 4; i++) { final int k = i; slider(t[i], 200, 100, new Slide() { public void onProgressChanged(SeekBar s, int p, boolean u) { adj[k] = p - 100; view.invalidate(); } }); }
            chip(row(), "Apply", new Runnable() { public void run() { filter(matrix()); open(1); } });
        } else if (n == 2) {
            LinearLayout r = row();
            look(r, "Black & white", 0, -100, 0); look(r, "Mehendi", -10, -40, 45); look(r, "Festive", 12, 45, 15);
            look(r, "Monsoon", 8, -10, -35); look(r, "Faded", -25, -25, 10);
        } else if (n == 3) {
            LinearLayout r = row();
            chip(r, "Rotate", new Runnable() { public void run() { Matrix m = new Matrix(); m.postRotate(90); transform(m); } });
            chip(r, "Mirror", new Runnable() { public void run() { Matrix m = new Matrix(); m.postScale(-1, 1); transform(m); } });
        } else if (n == 4) {
            LinearLayout r = row();
            crop(r, "Square", 1f); crop(r, "4:5", .8f); crop(r, "3:2", 1.5f); crop(r, "16:9", 16f / 9);
        } else {
            final EditText e = new EditText(this);
            new AlertDialog.Builder(this).setTitle("Add text").setView(e).setPositiveButton("Place it", new DialogInterface.OnClickListener() {
                public void onClick(DialogInterface d, int w) { text = e.getText().toString(); if (text.length() > 0) { tool = 4; toast("Tap the photo where the text goes"); } }
            }).show();
        }
    }

    void look(LinearLayout r, String name, final int contrast, final int colour, final int warm) {
        chip(r, name, new Runnable() { public void run() { adj[0] = 0; adj[1] = contrast; adj[2] = colour; adj[3] = warm; filter(matrix()); Arrays.fill(adj, 0); } });
    }

    ColorMatrix matrix() {
        ColorMatrix m = new ColorMatrix(); m.setSaturation(1 + adj[2] / 100f);
        float c = 1 + adj[1] / 200f, t = 128 * (1 - c) + adj[0], w = adj[3] * .4f;
        m.postConcat(new ColorMatrix(new float[]{c, 0, 0, 0, t + w, 0, c, 0, 0, t, 0, 0, c, 0, t - w, 0, 0, 0, 1, 0}));
        return m;
    }

    void remember() { undo.add(new Bitmap[]{base, ink}); if (undo.size() > UNDO) undo.remove(0); dirty = true; }
    void undo() {
        if (undo.isEmpty()) { toast("Nothing to undo"); return; }
        Bitmap[] s = undo.remove(undo.size() - 1); base = s[0]; ink = s[1]; view.invalidate();
    }

    void filter(ColorMatrix m) {
        try {
            Bitmap out = Bitmap.createBitmap(base.getWidth(), base.getHeight(), Bitmap.Config.ARGB_8888);
            Paint p = new Paint(); p.setColorFilter(new ColorMatrixColorFilter(m));
            new Canvas(out).drawBitmap(base, 0, 0, p);
            remember(); base = out; view.invalidate();
        } catch (OutOfMemoryError e) { undo.clear(); toast("Low memory. Undo history cleared, try again."); }
    }

    void transform(Matrix m) { change(new Rect(0, 0, base.getWidth(), base.getHeight()), m); }
    void change(Rect c, Matrix m) {
        try {
            Bitmap b = Bitmap.createBitmap(base, c.left, c.top, c.width(), c.height(), m, true);
            Bitmap i = Bitmap.createBitmap(ink, c.left, c.top, c.width(), c.height(), m, true).copy(Bitmap.Config.ARGB_8888, true);
            remember(); base = b; ink = i; view.invalidate();
        } catch (OutOfMemoryError e) { undo.clear(); toast("Low memory. Undo history cleared, try again."); }
    }

    void crop(LinearLayout r, String name, final float ratio) {
        chip(r, name, new Runnable() { public void run() {
            int w = base.getWidth(), h = base.getHeight(), cw = Math.min(w, Math.round(h * ratio)), ch = Math.min(h, Math.round(w / ratio));
            change(new Rect((w - cw) / 2, (h - ch) / 2, (w + cw) / 2, (h + ch) / 2), new Matrix());
        } });
    }

    class Editor extends View {
        final Matrix toScreen = new Matrix(), toImage = new Matrix();
        final Paint photo = new Paint(Paint.FILTER_BITMAP_FLAG), layer = new Paint(Paint.FILTER_BITMAP_FLAG), pen = new Paint(Paint.ANTI_ALIAS_FLAG);
        float lx, ly;
        Editor(Context c) { super(c); }
        @Override protected void onDraw(Canvas c) {
            float k = Math.min(getWidth() / (float) base.getWidth(), getHeight() / (float) base.getHeight());
            toScreen.setScale(k, k); toScreen.postTranslate((getWidth() - base.getWidth() * k) / 2, (getHeight() - base.getHeight() * k) / 2);
            toScreen.invert(toImage);
            photo.setColorFilter(new ColorMatrixColorFilter(matrix()));
            c.drawBitmap(base, toScreen, photo); c.drawBitmap(ink, toScreen, layer);
        }
        @Override public boolean onTouchEvent(MotionEvent e) {
            if (tool == 0) return false;
            float[] p = {e.getX(), e.getY()}; toImage.mapPoints(p);
            float unit = Math.max(base.getWidth(), base.getHeight()) / 1000f;
            if (e.getAction() == MotionEvent.ACTION_DOWN) {
                remember(); ink = ink.copy(Bitmap.Config.ARGB_8888, true);
                pen.reset(); pen.setAntiAlias(true); pen.setColor(color); pen.setStrokeCap(Paint.Cap.ROUND);
                pen.setStrokeWidth(size * unit * (tool == 2 ? 2.5f : 1));
                if (tool == 2) pen.setAlpha(110);
                if (tool == 3) pen.setXfermode(new PorterDuffXfermode(PorterDuff.Mode.CLEAR));
                if (tool == 4) {
                    pen.setTextSize((size + 30) * unit); pen.setTextAlign(Paint.Align.CENTER);
                    new Canvas(ink).drawText(text, p[0], p[1], pen); tool = 0; invalidate(); return true;
                }
                lx = p[0]; ly = p[1];
            }
            if (tool == 4) return false;
            new Canvas(ink).drawLine(lx, ly, p[0], p[1], pen); lx = p[0]; ly = p[1]; invalidate();
            return true;
        }
    }

    // ---------- saving ----------
    Uri newFile(Uri where, String name, String mime, String folder) {
        ContentValues v = new ContentValues();
        v.put("_display_name", name); v.put("mime_type", mime); v.put("relative_path", folder);
        return getContentResolver().insert(where, v);
    }

    void save() {
        try {
            Bitmap out = base.copy(Bitmap.Config.ARGB_8888, true); new Canvas(out).drawBitmap(ink, 0, 0, null);
            Uri u = newFile(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, "rangoli-" + System.currentTimeMillis() + ".jpg", "image/jpeg", "Pictures/RangoliStudio");
            OutputStream o = getContentResolver().openOutputStream(u); boolean ok = out.compress(Bitmap.CompressFormat.JPEG, 95, o); o.close();
            if (!ok) throw new IOException();
            dirty = false; toast("Saved to Pictures/RangoliStudio");
        } catch (Throwable e) { toast("Could not save. Free some storage and try again."); }
    }

    /** A4 pages, four photos each, never stretched or cropped. */
    void album(final ArrayList<Uri> u) {
        final int n = Math.min(u.size(), 40);
        final ProgressDialog d = ProgressDialog.show(this, "Making your album", "Please keep the app open", true, false);
        new Thread() { public void run() {
            String msg;
            try {
                PdfDocument pdf = new PdfDocument(); PdfDocument.Page page = null; int skipped = 0, placed = 0, pages = 0;
                Paint p = new Paint(Paint.FILTER_BITMAP_FLAG);
                for (int i = 0; i < n; i++) {
                    Bitmap b;
                    try { b = load(u.get(i), 1400); } catch (Throwable e) { skipped++; continue; }
                    if (placed % 4 == 0) {
                        if (page != null) pdf.finishPage(page);
                        page = pdf.startPage(new PdfDocument.PageInfo.Builder(595, 842, ++pages).create());
                        page.getCanvas().drawColor(PAPER);
                    }
                    int x = 28 + (placed % 2) * 275, y = 28 + (placed % 4 / 2) * 399;
                    RectF cell = new RectF(x, y, x + 264, y + 387), dst = new RectF();
                    Matrix m = new Matrix(); m.setRectToRect(new RectF(0, 0, b.getWidth(), b.getHeight()), cell, Matrix.ScaleToFit.CENTER);
                    m.mapRect(dst, new RectF(0, 0, b.getWidth(), b.getHeight()));
                    page.getCanvas().drawBitmap(b, null, dst, p); placed++;
                }
                if (page == null) throw new IOException();
                pdf.finishPage(page);
                Uri out = newFile(MediaStore.Files.getContentUri("external"), "album-" + System.currentTimeMillis() + ".pdf", "application/pdf", "Documents/RangoliStudio");
                OutputStream o = getContentResolver().openOutputStream(out); pdf.writeTo(o); o.close(); pdf.close();
                msg = "Album saved to Documents/RangoliStudio. " + placed + " photos" + (skipped > 0 ? ", " + skipped + " could not be read" : "") + (u.size() > n ? ". Limit is 40 per album" : "");
            } catch (Throwable e) { msg = "Could not make the album. Try fewer photos."; }
            final String done = msg;
            runOnUiThread(new Runnable() { public void run() { d.dismiss(); toast(done); } });
        } }.start();
    }

    void leave() {
        if (!dirty) { home(); return; }
        new AlertDialog.Builder(this).setMessage("Discard unsaved changes?").setNegativeButton("Keep editing", null)
            .setPositiveButton("Discard", new DialogInterface.OnClickListener() { public void onClick(DialogInterface d, int w) { home(); } }).show();
    }
    @Override public void onBackPressed() { if (base != null) leave(); else super.onBackPressed(); }
}
