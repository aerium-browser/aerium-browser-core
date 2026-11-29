// Copyright 2026 Aerium Browser
// SPDX-License-Identifier: GPL-3.0-only

package com.aeriumbrowser.android.bridge;

import android.app.Activity;

import androidx.appcompat.app.AlertDialog;

import com.aeriumbrowser.android.api.ExtensionInfo;
import com.aeriumbrowser.android.api.ExtensionsApi;
import com.aeriumbrowser.android.api.Subscription;

import org.jni_zero.CalledByNative;
import org.jni_zero.JniType;
import org.jni_zero.NativeMethods;

import org.chromium.base.ActivityState;
import org.chromium.base.ApplicationStatus;
import org.chromium.base.Callback;
import org.chromium.base.task.PostTask;
import org.chromium.base.task.TaskTraits;
import org.chromium.chrome.R;
import org.chromium.chrome.browser.app.ChromeActivity;
import org.chromium.chrome.browser.profiles.Profile;
import org.chromium.chrome.browser.profiles.ProfileManager;
import org.chromium.chrome.browser.toolbar.ToolbarManager;
import org.chromium.chrome.browser.toolbar.extensions.ExtensionsToolbarCoordinator;
import org.chromium.components.prefs.PrefChangeRegistrar;
import org.chromium.components.user_prefs.UserPrefs;

import java.io.File;
import java.util.ArrayList;
import java.util.List;
import java.util.function.Consumer;

final class ExtensionsImpl implements ExtensionsApi {
    private static final String SETTINGS_PREF = "extensions.settings";
    private static final String PINNED_PREF = "extensions.pinned_extensions";
    private static final int FIELDS = 7;

    @Override
    public List<ExtensionInfo> list() {
        String[] fields = ExtensionsImplJni.get().list(profile());
        List<ExtensionInfo> extensions = new ArrayList<>();
        for (int i = 0; i + FIELDS <= fields.length; i += FIELDS) {
            extensions.add(
                    new ExtensionInfo(
                            fields[i],
                            fields[i + 1],
                            fields[i + 2],
                            flag(fields[i + 3]),
                            flag(fields[i + 4]),
                            flag(fields[i + 5]),
                            flag(fields[i + 6])));
        }
        return extensions;
    }

    @Override
    public void setEnabled(String id, boolean enabled) {
        ExtensionsImplJni.get().setEnabled(profile(), id, enabled);
    }

    @Override
    public void setAllowedInAerogel(String id, boolean allowed) {
        ExtensionsImplJni.get().setAllowedInAerogel(profile(), id, allowed);
    }

    @Override
    public void setPinned(String id, boolean pinned) {
        ExtensionsImplJni.get().setPinned(profile(), id, pinned);
    }

    @Override
    public void remove(String id) {
        ExtensionsImplJni.get().remove(profile(), id);
    }

    @Override
    public void openOptions(String id) {
        String url = ExtensionsImplJni.get().optionsUrl(profile(), id);
        if (!url.isEmpty()) Aerium.core().tabs().launch(url);
    }

    @Override
    public boolean openPopup(Activity activity, String id) {
        if (!(activity instanceof ChromeActivity chrome)) return false;
        ToolbarManager toolbar = chrome.getToolbarManager();
        ExtensionsToolbarCoordinator extensions =
                toolbar == null ? null : toolbar.getExtensionsToolbarCoordinator();
        if (extensions == null) return false;
        extensions.runAction(id);
        return true;
    }

    @Override
    public void install(Activity activity, File file, Consumer<Integer> done) {
        Callback<Integer> result = done::accept;
        ExtensionsImplJni.get().install(profile(), activity, file.getAbsolutePath(), result);
    }

    @CalledByNative
    private static void ask(
            Activity activity,
            @JniType("std::string") String title,
            @JniType("std::string") String heading,
            @JniType("std::vector<std::string>") String[] permissions,
            @JniType("std::string") String accept,
            @JniType("std::string") String cancel,
            Callback<Boolean> answer) {
        boolean[] answered = new boolean[1];
        Callback<Boolean> once =
                allowed -> {
                    if (answered[0]) return;
                    answered[0] = true;
                    answer.onResult(allowed);
                };
        if (activity.isFinishing()
                || activity.isDestroyed()
                || ApplicationStatus.getStateForActivity(activity) == ActivityState.DESTROYED) {
            once.onResult(false);
            return;
        }
        StringBuilder message = new StringBuilder();
        if (permissions.length > 0) {
            message.append(heading);
            for (String permission : permissions) {
                message.append("\n\n\u2022 ").append(permission);
            }
        }
        AlertDialog.Builder builder =
                new AlertDialog.Builder(activity, R.style.ThemeOverlay_BrowserUI_AlertDialog)
                        .setTitle(title)
                        .setPositiveButton(accept, (dialog, which) -> once.onResult(true))
                        .setNegativeButton(cancel, (dialog, which) -> once.onResult(false));
        if (message.length() > 0) builder.setMessage(message.toString());
        AlertDialog dialog = builder.create();
        ApplicationStatus.ActivityStateListener watcher =
                (changed, state) -> {
                    if (state == ActivityState.DESTROYED) dialog.dismiss();
                };
        ApplicationStatus.registerStateListenerForActivity(watcher, activity);
        dialog.setOnDismissListener(
                closed -> {
                    ApplicationStatus.unregisterActivityStateListener(watcher);
                    once.onResult(false);
                });
        dialog.show();
    }

    @Override
    public Subscription observe(Runnable onChange) {
        PrefChangeRegistrar registrar = new PrefChangeRegistrar(UserPrefs.get(profile()));
        PrefChangeRegistrar.PrefObserver observer =
                () -> PostTask.postTask(TaskTraits.UI_DEFAULT, onChange);
        registrar.addObserver(SETTINGS_PREF, observer);
        registrar.addObserver(PINNED_PREF, observer);
        return registrar::destroy;
    }

    private static boolean flag(String value) {
        return "1".equals(value);
    }

    private static Profile profile() {
        return ProfileManager.getLastUsedRegularProfile();
    }

    @NativeMethods
    interface Natives {
        @JniType("std::vector<std::string>")
        String[] list(@JniType("Profile*") Profile profile);

        void setEnabled(
                @JniType("Profile*") Profile profile,
                @JniType("std::string") String id,
                boolean enabled);

        void setAllowedInAerogel(
                @JniType("Profile*") Profile profile,
                @JniType("std::string") String id,
                boolean allowed);

        void setPinned(
                @JniType("Profile*") Profile profile,
                @JniType("std::string") String id,
                boolean pinned);

        void remove(@JniType("Profile*") Profile profile, @JniType("std::string") String id);

        @JniType("std::string")
        String optionsUrl(@JniType("Profile*") Profile profile, @JniType("std::string") String id);

        void install(
                @JniType("Profile*") Profile profile,
                Activity activity,
                @JniType("std::string") String path,
                Callback<Integer> done);
    }
}
