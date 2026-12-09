package org.nx2a;

import android.app.Activity;
import android.content.ClipData;
import android.content.Intent;
import android.database.Cursor;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Bundle;
import android.os.ParcelFileDescriptor;
import android.os.StatFs;
import android.provider.OpenableColumns;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.Window;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.TextView;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.util.ArrayList;
import java.util.List;

/**
 * First-run & incremental Update/DLC setup launcher for Sonic Origins (01009FB016286000).
 * Supports Base NSP/XCI + prod.keys + optional Update NSP (BKTR) + optional multiple DLC NSPs (AoC).
 */
public final class LauncherActivity extends Activity {
    private static final int REQ_PICK_BASE = 1001;
    private static final int REQ_PICK_KEYS = 1002;
    private static final int REQ_PICK_UPDATE = 1003;
    private static final int REQ_PICK_DLCS = 1004;

    private static final String MARKER_UNPACKING = ".origins_unpacking";
    private static final long REQUIRED_TOTAL_BYTES = 6_000_000_000L; // ~6 GB for Base + Update + DLCs

    private Uri baseUri;
    private Uri updateUri;
    private final List<Uri> dlcUris = new ArrayList<>();
    private Uri keysUri;
    private volatile boolean running;
    private boolean baseAlreadyReady;

    private Button pickBaseBtn;
    private Button pickUpdateBtn;
    private Button pickDlcBtn;
    private Button clearDlcBtn;
    private Button pickKeysBtn;
    private Button unpackBtn;
    private Button launchExistingBtn;

    private TextView baseLabel;
    private TextView updateLabel;
    private TextView dlcLabel;
    private TextView keysLabel;
    private ProgressBar progressBar;
    private TextView progressLabel;
    private TextView errorLabel;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        requestWindowFeature(Window.FEATURE_NO_TITLE);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_FULLSCREEN);

        File root = dataRoot();
        baseAlreadyReady = isDataReady(root);
        boolean manageMode = getIntent() != null && getIntent().getBooleanExtra("manage_content", false);
        if (baseAlreadyReady && !manageMode) {
            launchGame();
            return;
        }
        buildUi();
    }

    private File dataRoot() {
        File ext = getExternalFilesDir(null);
        return ext != null ? ext : getFilesDir();
    }

    static boolean isDataReady(File dir) {
        if (dir == null || new File(dir, MARKER_UNPACKING).exists()) return false;
        if (!new File(dir, "RomFS").isDirectory()) return false;
        final String[] required = {
            "mods/main.patched.bin",
            "mods/main.fixups.tsv",
            "mods/subsdk0.patched.bin",
            "mods/sdk.patched.bin",
        };
        for (String rel : required) {
            File f = new File(dir, rel);
            if (!f.isFile() || f.length() <= 0L) return false;
        }
        return true;
    }

    private void launchGame() {
        Intent intent = new Intent(this, GameActivity.class);
        intent.addFlags(Intent.FLAG_ACTIVITY_REORDER_TO_FRONT | Intent.FLAG_ACTIVITY_NO_ANIMATION);
        startActivity(intent);
        overridePendingTransition(0, 0);
        finish();
    }

    private int dp(int v) {
        return Math.round(TypedValue.applyDimension(
                TypedValue.COMPLEX_UNIT_DIP, v, getResources().getDisplayMetrics()));
    }

    private Button makeButton(String text, int bgColor) {
        Button b = new Button(this);
        b.setText(text);
        b.setAllCaps(false);
        b.setTextColor(Color.WHITE);
        b.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
        b.setTypeface(Typeface.DEFAULT_BOLD);
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(bgColor);
        bg.setCornerRadius(dp(10));
        b.setBackground(bg);
        b.setPadding(dp(16), dp(10), dp(16), dp(10));
        return b;
    }

    private LinearLayout makeRow(Button btn, TextView label, int bottomPadDp) {
        LinearLayout r = new LinearLayout(this);
        r.setOrientation(LinearLayout.HORIZONTAL);
        r.setGravity(Gravity.CENTER_VERTICAL);
        r.setPadding(0, 0, 0, dp(bottomPadDp));
        label.setTextColor(0xFFC5D0E0);
        label.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        label.setPadding(dp(14), 0, 0, 0);
        r.addView(btn);
        r.addView(label, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        return r;
    }

    private void buildUi() {
        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(0xFF0E1117);
        scroll.setFillViewport(true);

        LinearLayout outer = new LinearLayout(this);
        outer.setOrientation(LinearLayout.VERTICAL);
        outer.setGravity(Gravity.CENTER);
        outer.setPadding(dp(24), dp(18), dp(24), dp(18));

        LinearLayout card = new LinearLayout(this);
        card.setOrientation(LinearLayout.VERTICAL);
        GradientDrawable cardBg = new GradientDrawable();
        cardBg.setColor(0xFF171C26);
        cardBg.setCornerRadius(dp(16));
        cardBg.setStroke(dp(1), 0xFF2B3447);
        card.setBackground(cardBg);
        card.setPadding(dp(22), dp(18), dp(22), dp(18));
        LinearLayout.LayoutParams cardLp = new LinearLayout.LayoutParams(dp(580), LinearLayout.LayoutParams.WRAP_CONTENT);
        card.setLayoutParams(cardLp);

        TextView title = new TextView(this);
        title.setText("Sonic Origins");
        title.setTextColor(Color.WHITE);
        title.setTextSize(TypedValue.COMPLEX_UNIT_SP, 20);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        card.addView(title);

        TextView subtitle = new TextView(this);
        subtitle.setText(baseAlreadyReady
                ? "Add DLCs or apply a Base + Update NSP dump and prod.keys"
                : "Select your Base NSP/XCI, prod.keys, and optional Update / DLC NSPs");
        subtitle.setTextColor(0xFF9AA7BD);
        subtitle.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        subtitle.setPadding(0, dp(4), 0, dp(14));
        card.addView(subtitle);

        // Row 1: Base NSP/XCI
        pickBaseBtn = makeButton("Base NSP / XCI", 0xFF28354A);
        pickBaseBtn.setOnClickListener(new View.OnClickListener() {
            @Override public void onClick(View v) { openPicker(REQ_PICK_BASE, false); }
        });
        baseLabel = new TextView(this);
        baseLabel.setText(baseAlreadyReady ? "Already installed (optional unless applying Update)" : "No file selected (required)");
        card.addView(makeRow(pickBaseBtn, baseLabel, 10));

        // Row 2: Update NSP (optional)
        pickUpdateBtn = makeButton("Update NSP (Opt.)", 0xFF28354A);
        pickUpdateBtn.setOnClickListener(new View.OnClickListener() {
            @Override public void onClick(View v) { openPicker(REQ_PICK_UPDATE, false); }
        });
        updateLabel = new TextView(this);
        updateLabel.setText("None (v1.00 base)");
        card.addView(makeRow(pickUpdateBtn, updateLabel, 10));

        // Row 3: DLC NSPs (optional multi-select)
        LinearLayout dlcRow = new LinearLayout(this);
        dlcRow.setOrientation(LinearLayout.HORIZONTAL);
        dlcRow.setGravity(Gravity.CENTER_VERTICAL);
        dlcRow.setPadding(0, 0, 0, dp(10));
        pickDlcBtn = makeButton("Add DLC NSPs (Opt.)", 0xFF28354A);
        pickDlcBtn.setOnClickListener(new View.OnClickListener() {
            @Override public void onClick(View v) { openPicker(REQ_PICK_DLCS, true); }
        });
        clearDlcBtn = makeButton("Clear", 0xFF3A2830);
        clearDlcBtn.setVisibility(View.GONE);
        clearDlcBtn.setOnClickListener(new View.OnClickListener() {
            @Override public void onClick(View v) {
                if (running) return;
                dlcUris.clear();
                updateDlcLabel();
                updateButtons();
            }
        });
        dlcLabel = new TextView(this);
        dlcLabel.setText(existingDlcSummary());
        dlcLabel.setTextColor(0xFFC5D0E0);
        dlcLabel.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        dlcLabel.setPadding(dp(14), 0, dp(8), 0);
        dlcRow.addView(pickDlcBtn);
        dlcRow.addView(dlcLabel, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        dlcRow.addView(clearDlcBtn);
        card.addView(dlcRow);

        // Row 4: prod.keys
        pickKeysBtn = makeButton("Select prod.keys", 0xFF28354A);
        pickKeysBtn.setOnClickListener(new View.OnClickListener() {
            @Override public void onClick(View v) { openPicker(REQ_PICK_KEYS, false); }
        });
        keysLabel = new TextView(this);
        keysLabel.setText("No file selected (required)");
        card.addView(makeRow(pickKeysBtn, keysLabel, 14));

        // Action button: Unpack / Install
        unpackBtn = makeButton(baseAlreadyReady ? "Install Update / DLCs" : "Unpack & Launch", 0xFF1E78FF);
        unpackBtn.setEnabled(false);
        unpackBtn.setAlpha(0.45f);
        unpackBtn.setOnClickListener(new View.OnClickListener() {
            @Override public void onClick(View v) { startUnpack(); }
        });
        card.addView(unpackBtn, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT));

        if (baseAlreadyReady) {
            launchExistingBtn = makeButton("Launch Installed Game", 0xFF2A6F4E);
            launchExistingBtn.setOnClickListener(new View.OnClickListener() {
                @Override public void onClick(View v) {
                    if (!running) launchGame();
                }
            });
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
            lp.topMargin = dp(8);
            card.addView(launchExistingBtn, lp);
        }

        progressBar = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        progressBar.setMax(1000);
        progressBar.setProgress(0);
        progressBar.setVisibility(View.GONE);
        LinearLayout.LayoutParams pbLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        pbLp.topMargin = dp(12);
        card.addView(progressBar, pbLp);

        progressLabel = new TextView(this);
        progressLabel.setTextColor(0xFF9EC5FF);
        progressLabel.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        progressLabel.setPadding(0, dp(6), 0, 0);
        progressLabel.setVisibility(View.GONE);
        card.addView(progressLabel);

        errorLabel = new TextView(this);
        errorLabel.setTextColor(0xFFFF7B7B);
        errorLabel.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        errorLabel.setPadding(0, dp(6), 0, 0);
        errorLabel.setVisibility(View.GONE);
        card.addView(errorLabel);

        outer.addView(card);
        scroll.addView(outer);
        setContentView(scroll);
        updateButtons();
    }

    private String existingDlcSummary() {
        File aoc = new File(dataRoot(), "aoc");
        File[] kids = aoc.listFiles();
        int count = 0;
        if (kids != null) {
            for (File k : kids) {
                if (k.isDirectory()) count++;
            }
        }
        return count > 0 ? String.format("Installed: %d DLC(s) (pick more to add)", count) : "None selected";
    }

    private void updateDlcLabel() {
        if (dlcUris.isEmpty()) {
            dlcLabel.setText(existingDlcSummary());
            clearDlcBtn.setVisibility(View.GONE);
        } else if (dlcUris.size() == 1) {
            dlcLabel.setText(displayName(dlcUris.get(0)));
            clearDlcBtn.setVisibility(View.VISIBLE);
        } else {
            dlcLabel.setText(String.format("%d DLC file(s) selected", dlcUris.size()));
            clearDlcBtn.setVisibility(View.VISIBLE);
        }
    }

    private void openPicker(int requestCode, boolean allowMultiple) {
        if (running) return;
        Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        intent.addCategory(Intent.CATEGORY_OPENABLE);
        intent.setType("*/*");
        if (allowMultiple) {
            intent.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
        }
        startActivityForResult(intent, requestCode);
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (resultCode != RESULT_OK || data == null) return;

        if (requestCode == REQ_PICK_DLCS) {
            ClipData clip = data.getClipData();
            if (clip != null && clip.getItemCount() > 0) {
                for (int i = 0; i < clip.getItemCount(); i++) {
                    Uri u = clip.getItemAt(i).getUri();
                    if (u != null && !dlcUris.contains(u)) dlcUris.add(u);
                }
            } else if (data.getData() != null) {
                Uri u = data.getData();
                if (!dlcUris.contains(u)) dlcUris.add(u);
            }
            updateDlcLabel();
        } else if (data.getData() != null) {
            Uri uri = data.getData();
            String name = displayName(uri);
            if (requestCode == REQ_PICK_BASE) {
                baseUri = uri;
                baseLabel.setText(name);
            } else if (requestCode == REQ_PICK_UPDATE) {
                updateUri = uri;
                updateLabel.setText(name);
            } else if (requestCode == REQ_PICK_KEYS) {
                keysUri = uri;
                keysLabel.setText(name);
            }
        }
        errorLabel.setVisibility(View.GONE);
        updateButtons();
    }

    private String displayName(Uri uri) {
        String name = null;
        long size = -1;
        Cursor c = null;
        try {
            c = getContentResolver().query(uri, new String[]{OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE}, null, null, null);
            if (c != null && c.moveToFirst()) {
                int ni = c.getColumnIndex(OpenableColumns.DISPLAY_NAME);
                int si = c.getColumnIndex(OpenableColumns.SIZE);
                if (ni >= 0) name = c.getString(ni);
                if (si >= 0 && !c.isNull(si)) size = c.getLong(si);
            }
        } catch (RuntimeException ignored) {
        } finally {
            if (c != null) c.close();
        }
        if (name == null) name = uri.getLastPathSegment();
        if (name == null) name = "selected";
        if (size > 0) {
            double gb = size / (1024.0 * 1024.0 * 1024.0);
            if (gb >= 0.1) return String.format("%s (%.2f GB)", name, gb);
            double mb = size / (1024.0 * 1024.0);
            if (mb >= 0.1) return String.format("%s (%.1f MB)", name, mb);
            return String.format("%s (%.1f KB)", name, size / 1024.0);
        }
        return name;
    }

    private void updateButtons() {
        boolean dlcOnlyReady = baseAlreadyReady && baseUri == null && updateUri == null && !dlcUris.isEmpty() && keysUri != null;
        boolean fullReady = baseUri != null && keysUri != null;
        boolean ready = !running && (fullReady || dlcOnlyReady);
        pickBaseBtn.setEnabled(!running);
        pickUpdateBtn.setEnabled(!running);
        pickDlcBtn.setEnabled(!running);
        clearDlcBtn.setEnabled(!running);
        pickKeysBtn.setEnabled(!running);
        if (launchExistingBtn != null) launchExistingBtn.setEnabled(!running);
        unpackBtn.setEnabled(ready);
        unpackBtn.setAlpha(ready ? 1.0f : 0.45f);
    }

    private static long folderSize(File f) {
        if (f == null || !f.exists()) return 0L;
        if (f.isFile()) return f.length();
        long total = 0L;
        File[] kids = f.listFiles();
        if (kids != null) {
            for (File k : kids) total += folderSize(k);
        }
        return total;
    }

    private void startUnpack() {
        final boolean dlcOnly = (baseAlreadyReady && baseUri == null && updateUri == null && !dlcUris.isEmpty());
        if (running || keysUri == null || (!dlcOnly && baseUri == null)) return;

        final File root = dataRoot();
        root.mkdirs();

        if (!dlcOnly) {
            try {
                StatFs sf = new StatFs(root.getAbsolutePath());
                long avail = sf.getAvailableBytes();
                long existing = folderSize(new File(root, "RomFS"))
                        + folderSize(new File(root, "mods"))
                        + folderSize(new File(root, "aoc"))
                        + folderSize(new File(root, "shaders.dmsv"));
                if (avail + existing < REQUIRED_TOTAL_BYTES) {
                    showError(String.format(
                            "Not enough free space: %.1f GB available, about %.1f GB required.",
                            avail / (1024.0 * 1024.0 * 1024.0),
                            (REQUIRED_TOTAL_BYTES - existing) / (1024.0 * 1024.0 * 1024.0)));
                    return;
                }
            } catch (RuntimeException ignored) {
            }
        }

        running = true;
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        updateButtons();
        errorLabel.setVisibility(View.GONE);
        progressBar.setVisibility(View.VISIBLE);
        progressBar.setProgress(0);
        progressLabel.setVisibility(View.VISIBLE);
        progressLabel.setText(dlcOnly ? "Installing DLCs..." : "Preparing to unpack...");

        final Uri pickedBase = baseUri;
        final Uri pickedUpdate = updateUri;
        final List<Uri> pickedDlcs = new ArrayList<>(dlcUris);
        final Uri pickedKeys = keysUri;

        new Thread(new Runnable() {
            @Override public void run() {
                String errorMsg = null;
                ParcelFileDescriptor basePfd = null;
                ParcelFileDescriptor updatePfd = null;
                List<ParcelFileDescriptor> dlcPfds = new ArrayList<>();
                try {
                    File marker = new File(root, MARKER_UNPACKING);
                    if (!dlcOnly) {
                        try (FileOutputStream fos = new FileOutputStream(marker)) {
                            fos.write('1');
                        }
                    }

                    byte[] keysBytes = readKeys(pickedKeys);
                    int baseFd = -1;
                    if (!dlcOnly) {
                        basePfd = getContentResolver().openFileDescriptor(pickedBase, "r");
                        if (basePfd == null) throw new IOException("Failed to open the Base NSP/XCI file.");
                        baseFd = basePfd.getFd();
                    }

                    int updateFd = -1;
                    if (!dlcOnly && pickedUpdate != null) {
                        updatePfd = getContentResolver().openFileDescriptor(pickedUpdate, "r");
                        if (updatePfd == null) throw new IOException("Failed to open the Update NSP file.");
                        updateFd = updatePfd.getFd();
                    }

                    int[] dlcFdArray = new int[pickedDlcs.size()];
                    for (int i = 0; i < pickedDlcs.size(); i++) {
                        ParcelFileDescriptor pfd = getContentResolver().openFileDescriptor(pickedDlcs.get(i), "r");
                        if (pfd == null) throw new IOException("Failed to open DLC NSP file #" + (i + 1));
                        dlcPfds.add(pfd);
                        dlcFdArray[i] = pfd.getFd();
                    }

                    errorMsg = NspExtractor.nativeExtractOrigins(
                            baseFd,
                            updateFd,
                            dlcFdArray,
                            keysBytes,
                            getAssets(),
                            root.getAbsolutePath(),
                            dlcOnly,
                            new NspExtractor.Progress() {
                                private long lastUiMs = 0L;
                                @Override
                                public void onProgress(final String stage, final long doneBytes, final long totalBytes,
                                                       final int doneFiles, final int totalFiles) {
                                    long now = System.currentTimeMillis();
                                    if (doneBytes < totalBytes && now - lastUiMs < 120L) return;
                                    lastUiMs = now;
                                    final int pct = (totalBytes > 0)
                                            ? (int) Math.min(1000L, (doneBytes * 1000L) / totalBytes)
                                            : 0;
                                    final String msg;
                                    if (totalBytes > (100L << 20)) {
                                        msg = String.format("%s — %d/%d files (%.2f / %.2f GB)",
                                                stage, doneFiles, totalFiles,
                                                doneBytes / (1024.0 * 1024.0 * 1024.0),
                                                totalBytes / (1024.0 * 1024.0 * 1024.0));
                                    } else if (totalBytes > (1L << 20)) {
                                        msg = String.format("%s — %.1f / %.1f MB",
                                                stage, doneBytes / (1024.0 * 1024.0), totalBytes / (1024.0 * 1024.0));
                                    } else {
                                        msg = stage;
                                    }
                                    runOnUiThread(new Runnable() {
                                        @Override public void run() {
                                            progressBar.setProgress(pct);
                                            progressLabel.setText(msg);
                                        }
                                    });
                                }
                            });

                    if (errorMsg == null) {
                        if (marker.exists()) marker.delete();
                        if (!isDataReady(root)) {
                            errorMsg = "Extraction finished, but not all required Sonic Origins files were found.";
                        }
                    }
                } catch (Exception e) {
                    errorMsg = e.getMessage() != null ? e.getMessage() : e.toString();
                } finally {
                    if (basePfd != null) try { basePfd.close(); } catch (IOException ignored) {}
                    if (updatePfd != null) try { updatePfd.close(); } catch (IOException ignored) {}
                    for (ParcelFileDescriptor pfd : dlcPfds) {
                        try { pfd.close(); } catch (IOException ignored) {}
                    }
                }

                final String finalError = errorMsg;
                runOnUiThread(new Runnable() {
                    @Override public void run() {
                        getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
                        running = false;
                        updateButtons();
                        if (finalError == null) {
                            launchGame();
                        } else {
                            showError(finalError);
                        }
                    }
                });
            }
        }, "origins-unpack").start();
    }

    private byte[] readKeys(Uri uri) throws IOException {
        try (InputStream is = getContentResolver().openInputStream(uri)) {
            if (is == null) throw new IOException("Failed to read prod.keys.");
            ByteArrayOutputStream bos = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            int n;
            int total = 0;
            while ((n = is.read(buf)) >= 0) {
                total += n;
                if (total > (1 << 20)) throw new IOException("Key file is too large (> 1 MB).");
                bos.write(buf, 0, n);
            }
            return bos.toByteArray();
        }
    }

    private void showError(String msg) {
        errorLabel.setText(msg);
        errorLabel.setVisibility(View.VISIBLE);
    }

    @Override
    public void onBackPressed() {
        if (!running) super.onBackPressed();
    }
}
