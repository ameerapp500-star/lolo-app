#!/usr/bin/env python3
"""Replace the media variant's browser service with a logged, foreground-safe implementation."""
from pathlib import Path

source = Path("app/src/main/java/com/carscreens/app/AutoService.java")
if not source.is_file():
    raise SystemExit("ERROR: AutoService.java not found")

java = r'''package com.carscreens.app;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.content.ContentUris;
import android.database.Cursor;
import android.media.AudioAttributes;
import android.media.MediaDescription;
import android.media.MediaPlayer;
import android.media.browse.MediaBrowser;
import android.media.session.MediaSession;
import android.media.session.PlaybackState;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.MediaStore;
import android.service.media.MediaBrowserService;
import android.util.Log;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.List;

public class AutoService extends MediaBrowserService {
    private static final String TAG = "AmeerMediaService";
    private static final String API = "https://de1.api.radio-browser.info/json/";
    private static final String CHANNEL_ID = "ameer_media_playback";
    private static final int NOTIFICATION_ID = 4102;

    private MediaSession session;
    private MediaPlayer player;

    @Override
    public void onCreate() {
        super.onCreate();
        createNotificationChannel();
        session = new MediaSession(this, "AmeerScreensMedia");
        session.setFlags(MediaSession.FLAG_HANDLES_MEDIA_BUTTONS
                | MediaSession.FLAG_HANDLES_TRANSPORT_CONTROLS);
        session.setCallback(new MediaSession.Callback() {
            @Override public void onPlayFromMediaId(String id, Bundle extras) {
                play(id);
            }
            @Override public void onPlay() {
                if (player != null) {
                    try {
                        startPlaybackForeground();
                        player.start();
                        setPlaybackState(PlaybackState.STATE_PLAYING);
                    } catch (IllegalStateException e) {
                        Log.e(TAG, "Resume failed", e);
                        setPlaybackState(PlaybackState.STATE_ERROR);
                    }
                }
            }
            @Override public void onPause() {
                if (player != null) {
                    try {
                        if (player.isPlaying()) player.pause();
                        setPlaybackState(PlaybackState.STATE_PAUSED);
                    } catch (IllegalStateException e) {
                        Log.e(TAG, "Pause failed", e);
                        setPlaybackState(PlaybackState.STATE_ERROR);
                    }
                }
            }
            @Override public void onStop() {
                releasePlayer();
                stopForeground(true);
                setPlaybackState(PlaybackState.STATE_STOPPED);
            }
        });
        setSessionToken(session.getSessionToken());
        session.setActive(true);
        setPlaybackState(PlaybackState.STATE_NONE);
        Log.i(TAG, "Media browser service created");
    }

    private void createNotificationChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationChannel channel = new NotificationChannel(
                    CHANNEL_ID, "Ameer Screens audio", NotificationManager.IMPORTANCE_LOW);
            channel.setDescription("Audio playback from Ameer Screens Media");
            channel.setShowBadge(false);
            NotificationManager manager = getSystemService(NotificationManager.class);
            if (manager != null) manager.createNotificationChannel(channel);
        }
    }

    private Notification playbackNotification() {
        int icon = getApplicationInfo().icon;
        if (icon == 0) icon = android.R.drawable.ic_media_play;
        Notification.Builder builder = Build.VERSION.SDK_INT >= Build.VERSION_CODES.O
                ? new Notification.Builder(this, CHANNEL_ID)
                : new Notification.Builder(this);
        return builder.setSmallIcon(icon)
                .setContentTitle("Ameer Screens Media")
                .setContentText("تشغيل الصوت")
                .setCategory(Notification.CATEGORY_TRANSPORT)
                .setOngoing(true)
                .build();
    }

    private void startPlaybackForeground() {
        startForeground(NOTIFICATION_ID, playbackNotification());
    }

    private void setPlaybackState(int state) {
        if (session == null) return;
        session.setPlaybackState(new PlaybackState.Builder()
                .setActions(PlaybackState.ACTION_PLAY | PlaybackState.ACTION_PAUSE
                        | PlaybackState.ACTION_STOP | PlaybackState.ACTION_PLAY_FROM_MEDIA_ID)
                .setState(state, 0, state == PlaybackState.STATE_PLAYING ? 1f : 0f)
                .build());
    }

    private void releasePlayer() {
        if (player != null) {
            try { player.reset(); } catch (Exception ignored) {}
            try { player.release(); } catch (Exception ignored) {}
            player = null;
        }
    }

    private void play(String mediaId) {
        releasePlayer();
        try {
            startPlaybackForeground();
            player = new MediaPlayer();
            player.setAudioAttributes(new AudioAttributes.Builder()
                    .setUsage(AudioAttributes.USAGE_MEDIA)
                    .setContentType(AudioAttributes.CONTENT_TYPE_MUSIC)
                    .build());
            player.setOnPreparedListener(p -> {
                try {
                    p.start();
                    setPlaybackState(PlaybackState.STATE_PLAYING);
                    Log.i(TAG, "Playback started");
                } catch (IllegalStateException e) {
                    Log.e(TAG, "Start after prepare failed", e);
                    setPlaybackState(PlaybackState.STATE_ERROR);
                    stopForeground(true);
                }
            });
            player.setOnErrorListener((p, what, extra) -> {
                Log.e(TAG, "MediaPlayer error what=" + what + " extra=" + extra);
                setPlaybackState(PlaybackState.STATE_ERROR);
                stopForeground(true);
                return true;
            });
            player.setDataSource(this, Uri.parse(mediaId));
            setPlaybackState(PlaybackState.STATE_BUFFERING);
            player.prepareAsync();
        } catch (Exception e) {
            Log.e(TAG, "Unable to play media id: " + mediaId, e);
            releasePlayer();
            setPlaybackState(PlaybackState.STATE_ERROR);
            stopForeground(true);
        }
    }

    @Override
    public BrowserRoot onGetRoot(String clientPackageName, int clientUid, Bundle rootHints) {
        Log.i(TAG, "Media browser connected: " + clientPackageName);
        return new BrowserRoot("root", null);
    }

    private MediaBrowser.MediaItem item(String id, String title, int flags) {
        return new MediaBrowser.MediaItem(
                new MediaDescription.Builder().setMediaId(id).setTitle(title).build(), flags);
    }

    private String get(String path) throws Exception {
        HttpURLConnection connection = (HttpURLConnection)
                new URL(API + path).openConnection();
        connection.setRequestProperty("User-Agent", "AmeerScreensMedia/1.1");
        connection.setConnectTimeout(10000);
        connection.setReadTimeout(15000);
        try {
            int status = connection.getResponseCode();
            if (status < 200 || status >= 300) {
                throw new IllegalStateException("Radio API HTTP " + status);
            }
            try (BufferedReader reader = new BufferedReader(
                    new InputStreamReader(connection.getInputStream(), "UTF-8"))) {
                StringBuilder body = new StringBuilder();
                String line;
                while ((line = reader.readLine()) != null) body.append(line);
                return body.toString();
            }
        } finally {
            connection.disconnect();
        }
    }

    @Override
    public void onLoadChildren(final String parentId,
            final Result<List<MediaBrowser.MediaItem>> result) {
        result.detach();
        new Thread(() -> {
            List<MediaBrowser.MediaItem> items = new ArrayList<>();
            try {
                final int browsable = MediaBrowser.MediaItem.FLAG_BROWSABLE;
                final int playable = MediaBrowser.MediaItem.FLAG_PLAYABLE;

                if ("root".equals(parentId)) {
                    items.add(item("radio", "الراديو", browsable));
                    items.add(item("music", "الموسيقى", browsable));
                } else if ("radio".equals(parentId)) {
                    JSONArray countries = new JSONArray(get("countries?hidebroken=true"));
                    List<JSONObject> sorted = new ArrayList<>();
                    for (int i = 0; i < countries.length(); i++) {
                        sorted.add(countries.getJSONObject(i));
                    }
                    Collections.sort(sorted, (a, b) ->
                            b.optInt("stationcount") - a.optInt("stationcount"));
                    for (int i = 0; i < sorted.size() && i < 40; i++) {
                        JSONObject country = sorted.get(i);
                        String code = country.optString("iso_3166_1");
                        String name = country.optString("name");
                        if (!code.isEmpty() && !name.isEmpty()) {
                            items.add(item("c:" + code,
                                    name + " (" + country.optInt("stationcount") + ")",
                                    browsable));
                        }
                    }
                } else if (parentId.startsWith("c:")) {
                    String code = parentId.substring(2);
                    JSONArray stations = new JSONArray(get("stations/search?countrycode="
                            + code + "&hidebroken=true&order=votes&reverse=true&limit=60"));
                    for (int i = 0; i < stations.length(); i++) {
                        JSONObject station = stations.getJSONObject(i);
                        String stream = station.optString("url_resolved");
                        String name = station.optString("name").trim();
                        if (!stream.isEmpty() && !name.isEmpty()) {
                            items.add(item(stream, name, playable));
                        }
                    }
                } else if ("music".equals(parentId)) {
                    Uri audioUri = MediaStore.Audio.Media.EXTERNAL_CONTENT_URI;
                    String[] columns = {
                            MediaStore.Audio.Media._ID, MediaStore.Audio.Media.TITLE
                    };
                    try (Cursor cursor = getContentResolver().query(audioUri, columns,
                            null, null, MediaStore.Audio.Media.DATE_ADDED + " DESC")) {
                        if (cursor != null) {
                            int count = 0;
                            while (cursor.moveToNext() && count < 200) {
                                long id = cursor.getLong(0);
                                String title = cursor.getString(1);
                                items.add(item(ContentUris.withAppendedId(audioUri, id).toString(),
                                        title == null ? "ملف صوتي" : title, playable));
                                count++;
                            }
                        }
                    }
                }
                Log.i(TAG, "Loaded " + items.size() + " items for " + parentId);
            } catch (SecurityException e) {
                Log.e(TAG, "Permission denied while loading " + parentId, e);
            } catch (Exception e) {
                Log.e(TAG, "Failed loading children for " + parentId, e);
            }
            result.sendResult(items);
        }, "AmeerMediaBrowse").start();
    }

    @Override
    public void onDestroy() {
        releasePlayer();
        stopForeground(true);
        if (session != null) {
            session.setActive(false);
            session.release();
            session = null;
        }
        Log.i(TAG, "Media browser service destroyed");
        super.onDestroy();
    }
}
'''
old = source.read_text()
if "public class AutoService extends MediaBrowserService" not in old:
    raise SystemExit("ERROR: unexpected AutoService source; refusing overwrite")
if "onLoadChildren" not in old or "MediaSession" not in old:
    raise SystemExit("ERROR: AutoService markers missing; refusing overwrite")
source.write_text(java)
print("MEDIA_SERVICE_HARDENED")
print("foregroundPlayback=enabled")
print("browseErrors=logged")
print("mediaStoreCursor=closed")
