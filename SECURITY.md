# Security

Aerium is a spare time project built on Chromium, not a company with its own security team. Keep that in mind when you compare it with a browser that has one.

## Reporting a vulnerability

Please don't share a security problem in public. Report it privately instead:

**[Report a vulnerability](https://github.com/aerium-browser/aerium-browser-core/security/advisories/new)**

That opens an advisory only you and the maintainers can see. Tell us the Aerium version from Settings → About Aerium, your phone and Android version, and the steps to reproduce it. A small test page that shows the problem helps a lot.

Expect an answer within a week, often sooner. Once a fix is out, the advisory is published and you are credited, unless you'd rather stay anonymous.

## What to report here

Anything Aerium adds or changes on top of Chromium. For example:

- Aerogel tabs, site rules or clear on exit leaving data behind
- a way around Aerium Guard, fingerprinting resistance or Global Privacy Control
- the extension installer, backup and restore, or the update check
- the release APKs or the build workflows in this repository

## What to report upstream

If it also happens in Chrome or another Chromium browser, it's a Chromium bug. Report it through [Chromium's security page](https://www.chromium.org/Home/chromium-security/reporting-security-bugs/).

Aerium follows Chromium's stable releases, so upstream security fixes arrive with each new Chromium version.

## Supported versions

Only the latest release gets fixes. Aerium follows Chromium's stable channel, so an older build is missing security fixes no matter what. Please update before reporting.

## Checking a download

The APKs on the releases page are the ones Google Play delivers, and they are all signed the same way. The SHA-256 fingerprint of the signing certificate depends on the Android version.

On Android 16 and older:

```
BD:ED:28:12:DF:1D:31:54:C0:1A:E7:13:89:D4:52:D9:21:00:02:00:D4:66:C1:90:4D:9A:DF:A8:45:68:5D:D4
```

On Android 17 and newer there are two, one classical and one post-quantum:

```
FC:20:0D:57:1C:59:12:E3:8D:02:A2:CB:82:21:F3:2C:F4:79:34:20:2E:61:2D:CA:76:B5:1E:07:3C:FB:27:4B
DF:97:B4:42:2A:8E:3B:D4:88:BA:31:C3:29:4A:25:91:BA:74:BC:1F:DF:CB:34:D0:AC:03:B8:81:56:69:3A:4D
```

[AppVerifier](https://github.com/soupslurpr/AppVerifier) checks it for you, or run `apksigner verify --print-certs` on the file. If an APK calls itself Aerium and shows a different fingerprint, don't install it, and please tell us where you found it.

Newer releases also carry a signed record of how they were made. It proves the APK came from this repository's public build workflow and not from someone's own computer. With the GitHub command line tool installed:

```
gh attestation verify aerium-*.apk --repo aerium-browser/aerium-browser-core
```
