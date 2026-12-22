// Copyright 2026 Aerium Browser
// SPDX-License-Identifier: GPL-3.0-only

package com.aeriumbrowser.android.api;

public final class SavedTabGroup {
    public final String title;
    public final int color;
    public final boolean collapsed;

    public SavedTabGroup(String title, int color, boolean collapsed) {
        this.title = title;
        this.color = color;
        this.collapsed = collapsed;
    }
}
