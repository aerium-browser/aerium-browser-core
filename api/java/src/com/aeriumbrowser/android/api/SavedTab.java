// Copyright 2026 Aerium Browser
// SPDX-License-Identifier: GPL-3.0-only

package com.aeriumbrowser.android.api;

import androidx.annotation.Nullable;

public final class SavedTab {
    public final String url;
    public final String title;
    public final boolean pinned;
    @Nullable public final SavedTabGroup group;

    public SavedTab(String url, String title, boolean pinned, @Nullable SavedTabGroup group) {
        this.url = url;
        this.title = title;
        this.pinned = pinned;
        this.group = group;
    }
}
