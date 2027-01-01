<div align="center">

<img src="https://aeriumbrowser.com/brand/product_logo_256.png" width="110" alt="Aerium">

# Aerium

**The Android browser that runs Chrome extensions.**

uBlock Origin Lite and Chrome Web Store extensions, on current Chromium.

<a href="https://github.com/aerium-browser/aerium-browser-core/releases/latest"><img src="https://raw.githubusercontent.com/aerium-browser/aerium-browser-core/badges/aerium.svg" height="22" alt="Aerium version"></a>
<a href="https://github.com/aerium-browser/aerium-browser-core/releases"><img src="https://raw.githubusercontent.com/aerium-browser/aerium-browser-core/badges/downloads.svg" height="22" alt="Downloads"></a>
<a href="https://chromiumdash.appspot.com/releases?platform=Android"><img src="https://raw.githubusercontent.com/aerium-browser/aerium-browser-core/badges/chromium.svg" height="22" alt="Latest Chromium"></a>
<a href="https://github.com/aerium-browser/aerium-browser-core/stargazers"><img src="https://raw.githubusercontent.com/aerium-browser/aerium-browser-core/badges/stars.svg" height="22" alt="Stars"></a>
<a href="LICENSE"><img src="https://raw.githubusercontent.com/aerium-browser/aerium-browser-core/badges/license.svg" height="22" alt="License"></a>
<a href="#checked-on-every-release"><img src="https://raw.githubusercontent.com/aerium-browser/aerium-browser-core/badges/exodus.svg" height="22" alt="Exodus Privacy trackers"></a>
<a href="https://aeriumbrowser.com/virustotal/"><img src="https://raw.githubusercontent.com/aerium-browser/aerium-browser-core/badges/virustotal.svg" height="22" alt="VirusTotal"></a>

<a href="https://play.google.com/store/apps/details?id=com.aeriumbrowser.android"><img src="badges/google-play.png" height="56" alt="Get it on Google Play"></a>&nbsp;
<a href="https://dl.aeriumbrowser.com/aerium/latest.apk"><img src="badges/download-apk.svg" height="56" alt="Download the APK"></a>&nbsp;
<a href="https://aeriumbrowser.com"><img src="badges/website.svg" height="56" alt="Visit the website"></a>

<a href="https://alternativeto.net/software/aerium-browser/about/?utm_source=badge&utm_medium=referral"><img src="https://alternativeto.net/static/badges/badge-compact-color.svg" height="48" alt="Aerium on AlternativeTo"></a>

<br>

<img src="screenshots/desktop-extensions.webp" width="23%" alt="Desktop extensions on Android">&nbsp;
<img src="screenshots/video-player.webp" width="23%" alt="Built-in video player">&nbsp;
<img src="screenshots/floating-video.webp" width="23%" alt="Keep watching while you browse">&nbsp;
<img src="screenshots/privacy.webp" width="23%" alt="Choose your privacy level">
<br><br>
<img src="screenshots/tab-switcher.webp" width="23%" alt="Switch tabs with one thumb">&nbsp;
<img src="screenshots/toolbar-position.webp" width="23%" alt="Toolbar at the top or bottom">&nbsp;
<img src="screenshots/black-theme.webp" width="23%" alt="Pure black dark theme">&nbsp;
<img src="screenshots/wallpaper.webp" width="23%" alt="Your own wallpaper and shortcuts">

</div>

<br>

## Why Aerium

Aerium is built straight from Chromium's own source, not on top of Vanadium, another browser or a fork. Nothing sits in between, so when a new Chromium version comes out, Aerium moves to it right away instead of waiting for another project to catch up first. That keeps Aerium on the same Chromium version as Chrome itself.

## Aerium Vault

A free password manager from the same team. It keeps your passwords, passkeys and two-factor codes on your own devices, with no account. Get it for Android, Windows, Linux, macOS and your browser at [vault.aeriumbrowser.com](https://vault.aeriumbrowser.com). Vault Sync, an optional add-on that keeps your devices in step, costs [$5 for one year](https://vault.aeriumbrowser.com/sync/), with no auto-renewal.

Aerium Vault is in closed testing on Google Play, and anyone can help. Join [our Google group](https://groups.google.com/g/aeriumvault) with the Google account on your phone, [become a tester](https://play.google.com/apps/testing/com.aeriumbrowser.vault), then install it [from Google Play](https://play.google.com/store/apps/details?id=com.aeriumbrowser.vault).

Vault uses quantum-safe encryption, with the latest quantum encryption updates applied as of December 2026. The app never connects to the internet, on your phone or your computer. The Android app doesn't even declare the internet permission in its manifest, and neither does the Mac app in its entitlements. On Linux, the part that holds your vault locks itself out of the network, and the Windows app has no code for connecting. Only Vault Sync, a separate app, goes online, and it connects to four places only: your own devices on your local Wi-Fi, your own server if you set one up, vault.aeriumbrowser.com to check the license and dl.aeriumbrowser.com to keep both apps up to date.

We don't recommend the password managers built into browsers. They often open together with your computer, so malware that gets in can read every saved password at once. Aerium Vault is more like a closed box: a separate app with its own lock and quantum-safe encryption.

Vault is closed source, which makes copycats and modified versions harder. That isn't what protects your passwords, though. The encryption does, and we've published [how it works](https://vault.aeriumbrowser.com/security/). You can also [check for yourself](https://vault.aeriumbrowser.com/#check) that the app never goes online. We never recommend installing modified apps, because whoever changes one can easily hide malware in it. Buying Vault Sync helps us protect people's privacy, and it supports the Aerium browser project too.

## Compared with other browsers

| | **Aerium** | Brave | Vivaldi | Cromite | Chrome |
|---|:---:|:---:|:---:|:---:|:---:|
| Chrome Web Store extensions | ✓ | ✗ | Partly | Flag only | ✗ |
| Fingerprint protection | ✓ | ✓ | ✗ | Partly | ✗ |
| No Google services or telemetry | ✓ | Usage stats | Own services | ✓ | ✗ |
| Nothing extra bundled | ✓ | ✗ | ✗ | ✓ | ✗ |
| Private tabs with per site rules | ✓ | ✗ | ✗ | ✗ | ✗ |

<sub>As of November 2026. These browsers change often, so check their own documentation.</sub>

**Extensions.** Install from the Chrome Web Store, or a `.crx` from GitHub. Open any extension from the toolbar, choose which ones also run in Aerogel, and their popups fit the screen.

**Privacy.** Aerium Guard modes in one tap, a different fingerprint every session in Privacy mode, Global Privacy Control on every request, tracking parameters stripped from links, redirect trackers and AMP skipped, cookie banners rejected when you ask, stricter site isolation, and Google's background services switched off.

**Aerogel.** Private tabs with their own window, per site rules for what gets deleted, and links from other apps can open there by default.

**Yours to customize.** Address bar on top or bottom, a toolbar you build button by button with an optional second row, your own menu order, desktop style tabs, true black dark mode, alternate app icons and a home screen widget in three sizes.

**Made for daily use.** Search shortcuts for your favorite sites, an address bar that always shows the site name in full, sleeping tabs to save battery, a mobile data saver, a video player made for phones, backup and restore with your extensions, and an update check that never installs anything without asking.

## Install

### Google Play

Aerium is available on [Google Play](https://play.google.com/store/apps/details?id=com.aeriumbrowser.android). Updates arrive automatically through the Play Store.

### APK

[Download the latest APK](https://dl.aeriumbrowser.com/aerium/latest.apk), or pick one from the [releases page](https://github.com/aerium-browser/aerium-browser-core/releases). They are the same ones Google Play delivers, so the two can update each other. New versions reach Google Play first.

Check the signing certificate's SHA-256 fingerprint, for example with [AppVerifier](https://github.com/soupslurpr/AppVerifier).

On Android 16 and older:

```
BD:ED:28:12:DF:1D:31:54:C0:1A:E7:13:89:D4:52:D9:21:00:02:00:D4:66:C1:90:4D:9A:DF:A8:45:68:5D:D4
```

On Android 17 and newer there are two, one classical and one post-quantum:

```
FC:20:0D:57:1C:59:12:E3:8D:02:A2:CB:82:21:F3:2C:F4:79:34:20:2E:61:2D:CA:76:B5:1E:07:3C:FB:27:4B
DF:97:B4:42:2A:8E:3B:D4:88:BA:31:C3:29:4A:25:91:BA:74:BC:1F:DF:CB:34:D0:AC:03:B8:81:56:69:3A:4D
```

### Checked on every release

When a release is published, a [workflow](.github/workflows/checks.yml) downloads its APK and checks it in the open:

- [Exodus Privacy](https://exodus-privacy.eu.org) scans it for trackers
- [VirusTotal](https://www.virustotal.com) scans it with dozens of antivirus engines
- the results, the APK's SHA-256 checksum and a link to the run are added to the release notes

### First start

Pick uBlock Origin Lite during setup, or add any extension from the Chrome Web Store. The store opens in its desktop layout by itself.

## How it's built

This repository is the open core: Chromium plus the engine changes Aerium is built on.

The patches go onto Chromium's own source from `chromium.googlesource.com`, pinned in [`chromium.pin`](chromium.pin). No other browser sits in between, so a new Chromium release never waits on anyone else.

```
patches/     Chromium edits, one feature per patch
defaults/    every changed default in one table
api/         the interface the app is built on
bridge/      its engine side
build.sh     fetch, patch, compile
```

Fork it and run the **Build** workflow, it builds on GitHub runners and resumes on its own. Or run `./build.sh` on Linux.

## FAQ

<details>
<summary><b>Who makes Aerium?</b></summary>
<br>

Aerium started in July 2026. Its lead developer has been making Android apps since 2017. It's made to be a stable browser for everyday use, and we plan to look after it for years.

</details>

<details>
<summary><b>What are you working on now?</b></summary>
<br>

Security updates come first. After that, we work on privacy and efficiency. We follow Chromium's stable releases closely.

</details>

<details>
<summary><b>Will there be new features?</b></summary>
<br>

We don't plan any major ones. We think Aerium already has what most people need, and you can set it up the way you like. Keeping it focused helps us bring you security updates sooner.

</details>

<details>
<summary><b>Why are GitHub issues closed?</b></summary>
<br>

We're a small team, and we'd like to spend our time on maintenance. If Aerium crashes, please write to [support@aeriumbrowser.com](mailto:support@aeriumbrowser.com). We're glad to look into it.

</details>

<details>
<summary><b>How do I report a crash?</b></summary>
<br>

Aerium has no crash reporting service built in, so we often can't tell what happened unless you tell us. After a crash, open Settings, then About Aerium, and tap "Copy last crash details". Paste them into an email to [support@aeriumbrowser.com](mailto:support@aeriumbrowser.com) and add the steps that lead to the crash. If you don't see that option, tell us your Aerium version, your phone and Android version instead. A logcat helps a lot too, but it can contain private details, so please look through it first. "It doesn't work" alone isn't enough for us to find the cause.

</details>

<details>
<summary><b>Do you offer support?</b></summary>
<br>

Aerium is free and made by a small team, so we don't have customer service. We read every crash report you send, but we can't answer every message or take requests. Kind messages and honest reviews are always welcome.

</details>

<details>
<summary><b>Is Aerium open source?</b></summary>
<br>

The engine is open source under GPLv3, on [GitHub](https://github.com/aerium-browser/aerium-browser-core). Aerium's own interface and some of its features are not.

</details>

<details>
<summary><b>Will Aerium come to iPhone or computers?</b></summary>
<br>

Aerium is for Android today. We'd like to bring it to more platforms, but we don't have a date to share.

</details>

<details>
<summary><b>Where can I download Aerium safely?</b></summary>
<br>

From [Google Play](https://play.google.com/store/apps/details?id=com.aeriumbrowser.android), [aeriumbrowser.com](https://aeriumbrowser.com) or our [GitHub page](https://github.com/aerium-browser/aerium-browser-core/releases). Please avoid copies from other places, because we can't check them.

</details>

<details>
<summary><b>Aerium is free. Am I the product?</b></summary>
<br>

No. Some free browsers belong to companies that earn most of their money from advertising, and what you do online is valuable to them. Aerium isn't built that way. We don't sell your data, and we don't need to know who you are.

</details>

<details>
<summary><b>How will Aerium be supported over the years?</b></summary>
<br>

Aerium is free, and building it often has a cost. In the future we may work with partners, such as search engines or shortcuts on the new tab page. Other browsers, like Firefox and Vivaldi, do this too.

</details>

<details>
<summary><b>Would that change my privacy?</b></summary>
<br>

No. We don't sell your data, and we wouldn't share your browsing history with partners. You would still choose your own search engine and shortcuts.

</details>

<details>
<summary><b>Can I sponsor Aerium?</b></summary>
<br>

We'd be happy to hear from you. Write to [support@aeriumbrowser.com](mailto:support@aeriumbrowser.com).

</details>

## Solid, not popular

We don't run advertising campaigns, and we won't. We aren't trying to make Aerium the most popular browser. We want it to be the most solid one, and that's where all our work goes.

## Found a bug?

Write to [support@aeriumbrowser.com](mailto:support@aeriumbrowser.com) with your Aerium version, your phone and Android version, and the steps to repeat it. If it also happens in Chrome, please report it to [Chromium](https://issues.chromium.org/issues) instead.

To send us encrypted email, use our [public PGP key](https://keys.openpgp.org/vks/v1/by-fingerprint/03FB25668A192F56881E1685BCE33214E28D61DA). Its fingerprint is `03FB 2566 8A19 2F56 881E 1685 BCE3 3214 E28D 61DA`.

### Official channels

Aerium is only published on GitHub, at [aeriumbrowser.com](https://aeriumbrowser.com) and on Google Play. We don't run ads and have no official accounts on any social networks. Posts elsewhere come from users, not from us. Download Aerium only from these sources.

## License

[GPLv3](LICENSE). Chromium keeps its BSD license. The Aerium name and logo are trademarks of Aerium Browser, see [NOTICE](NOTICE). Security reports go through [SECURITY.md](SECURITY.md).
