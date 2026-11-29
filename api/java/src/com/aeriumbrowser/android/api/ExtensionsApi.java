// Copyright 2026 Aerium Browser
// SPDX-License-Identifier: GPL-3.0-only

package com.aeriumbrowser.android.api;

import android.app.Activity;

import java.io.File;
import java.util.List;
import java.util.function.Consumer;

public interface ExtensionsApi {
    int INSTALLED = 0;
    int CANCELED = 1;
    int FAILED = 2;

    List<ExtensionInfo> list();

    void setEnabled(String id, boolean enabled);

    void setAllowedInAerogel(String id, boolean allowed);

    void setPinned(String id, boolean pinned);

    void remove(String id);

    void openOptions(String id);

    boolean openPopup(Activity activity, String id);

    void install(Activity activity, File file, Consumer<Integer> done);

    Subscription observe(Runnable onChange);
}
