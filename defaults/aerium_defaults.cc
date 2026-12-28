// Copyright 2026 Aerium Browser
// SPDX-License-Identifier: GPL-3.0-only

#include "aerium/defaults/aerium_defaults.h"

#include <iterator>
#include <set>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

#include "aerium/defaults/aerium_startup.h"
#include "base/base_switches.h"
#include "base/byte_size.h"
#include "base/command_line.h"
#include "base/strings/string_split.h"
#include "base/strings/string_util.h"
#include "base/system/sys_info.h"
#include "base/values.h"
#include "chrome/browser/preloading/preloading_prefs.h"
#include "chrome/common/pref_names.h"
#include "components/autofill/core/common/autofill_prefs.h"
#include "components/content_settings/core/browser/cookie_settings.h"
#include "components/content_settings/core/browser/website_settings_info.h"
#include "components/content_settings/core/browser/website_settings_registry.h"
#include "components/content_settings/core/common/content_settings.h"
#include "components/content_settings/core/common/content_settings_types.h"
#include "components/content_settings/core/common/pref_names.h"
#include "components/embedder_support/pref_names.h"
#include "components/metrics/metrics_pref_names.h"
#include "components/password_manager/core/common/password_manager_pref_names.h"
#include "components/payments/core/payment_prefs.h"
#include "components/pref_registry/pref_registry_syncable.h"
#include "components/prefs/pref_registry.h"
#include "components/prefs/pref_registry_simple.h"
#include "components/prefs/pref_store.h"
#include "components/safe_browsing/core/common/safe_browsing_prefs.h"

namespace aerium {

namespace {

constexpr char kCrossOriginReferrerSwitch[] = "aerium-cross-origin-referrer";
constexpr char kCrossOriginReferrerFeature[] = "AeriumCrossOriginReferrer";
constexpr char kFeaturesOffSwitch[] = "aerium-features-off";

constexpr const char* kFeaturesOff[] = {
    "AbusiveOriginNotificationPermissionRevocation",
    "AimEnabled",
    "AndroidKeyboardContextMenu",
    "AndroidTipsNotifications",
    "AndroidTipsNotificationsV2",
    "AutofillServerCommunication",
    "BrowsingTopics",
    "ConversionMeasurement",
    "DetailedLanguageSettings",
    "ExtensionsPinnedByDefault",
    "Glic",
    "InAppWindowManagerDeprecation",
    "InterestFeedV2",
    "MediaDrmPreprovisioning",
    "NTPPopularSitesBakedInContent",
    "NetworkTimeServiceQuerying",
    "OptimizationHints",
    "OptimizationHintsFetchingSRP",
    "OptimizationTargetPrediction",
    "ParallelDownloading",
    "PrefetchProxy",
    "SafetyHub",
    "SafetyHubThreeDotDetails",
    "Ttc",
    "WebGPUService",
};

constexpr const char* kFeaturesOn[] = {
    "AblateSearchProviderWarmup",
    "AndroidDevToolsFrontend",
    "CertificateTransparencyAskBeforeEnabling",
    "GlobalPrivacyControlApi",
    "HstsTopLevelNavigationsOnly",
    "LocalNetworkAccessChecksWebRTC",
    "LocalNetworkAccessChecksWebSockets",
    "LocalNetworkAccessChecksWebTransport",
    "OmniboxSiteSearch",
    "PartitionConnectionsByNetworkIsolationKey",
    "SitePerProcess",
    "SplitCacheByIncludeCredentials",
    "SplitCacheByNetworkIsolationKey",
    "SplitCodeCacheByNetworkIsolationKey",
    "SubmenusInAppMenu",
    "TaskManagerClank",
    "UniversalOptOut",
    "UniversalOptOutSettings",
};

constexpr base::ByteSize kSiteIsolationMemory = base::MiB(3200);

constexpr base::ByteSize kHighMemory = base::MiB(6656);

constexpr const char* kFeaturesOnOriginIsolation[] = {
    "OriginKeyedProcessesByDefault",
    "StrictOriginIsolation",
};

constexpr const char* kFeaturesOnTuning[] = {
    "AndroidSwapPressureTabDiscard",
    "DrawQuadSplitLimit:num_of_splits/8",
    "EnableADPFSeparateRendererMainSession",
    "EnableADPFWorkloadReset",
    "HistoryDatabaseWriteAheadLogging",
    "IncreasedCmdBufferParseSlice",
    "OffloadAcceptCHFrameCheck",
    "Path2DPaintCache",
    "PreventDuplicateImageDecodes",
    "ProcessHtmlDataImmediately:first/true/main/true/rest/true",
    "RendererProcessLimitOnAndroid",
    "ResampleScrollEventsForFling",
    "SpdyHeadersToHttpResponseUseBuilder",
    "SpeculativeImageDecodes",
    "StreamlineRendererInit",
    "V8MaxValidPolymorphicMapCount",
};

constexpr const char* kFeaturesOnSpareProcess[] = {
    "OverrideAndroidOmniboxSpareRendererDelay:omnibox_spare_renderer_delay_ms/500",
    "SpareRendererProcessPriority:lowest-ranking/true/remove-binding-no-timeout/true",
};

constexpr const char* kFeaturesOnMediumMemory[] = {
    "AndroidWarmUpSpareRendererWithTimeout:kill_when_backgrounded/true/only_for_navigation/true/spare_renderer_timeout_seconds/60",
};

constexpr const char* kFeaturesOnHighMemory[] = {
    "AndroidWarmUpSpareRendererWithTimeout:kill_when_backgrounded/true/only_for_navigation/true/spare_renderer_timeout_seconds/-1",
    "BlinkUseLargeEmptySlotSpanRingForBufferRoot",
    "PartitionAllocAdjustSizeWhenInForeground",
    "PartitionAllocLargeEmptySlotSpanRing",
};

void CollectNames(const std::string& list, std::set<std::string>* names) {
  for (std::string_view entry : base::SplitStringPiece(
           list, ",", base::TRIM_WHITESPACE, base::SPLIT_WANT_NONEMPTY)) {
    if (entry.front() == '*') {
      entry.remove_prefix(1);
    }
    names->insert(std::string(entry.substr(0, entry.find_first_of("<:"))));
  }
}

bool IsFeatureName(std::string_view name) {
  if (name.empty() || name.size() > 100) {
    return false;
  }
  for (char c : name) {
    if (!base::IsAsciiAlphaNumeric(c)) {
      return false;
    }
  }
  return true;
}

std::string Extend(std::string list,
                   const std::vector<std::string>& names,
                   const std::set<std::string>& taken) {
  for (const std::string& name : names) {
    if (taken.contains(name.substr(0, name.find(':')))) {
      continue;
    }
    if (!list.empty()) {
      list += ',';
    }
    list += name;
  }
  return list;
}

void SetDefault(PrefRegistry* registry,
                std::string_view name,
                base::Value value) {
  const base::Value* current = nullptr;
  if (!registry->defaults()->GetValue(name, &current) || !current ||
      current->type() != value.type()) {
    return;
  }
  registry->SetDefaultPrefValue(name, std::move(value));
}

void SetContentDefault(PrefRegistry* registry,
                       ContentSettingsType type,
                       ContentSetting setting) {
  const content_settings::WebsiteSettingsInfo* info =
      content_settings::WebsiteSettingsRegistry::GetInstance()->Get(type);
  if (!info) {
    return;
  }
  SetDefault(registry, info->default_value_pref_name(),
             base::Value(static_cast<int>(setting)));
}

}  // namespace

void ApplyFeatureDefaults(base::CommandLine* command_line) {
  const std::string enabled =
      command_line->GetSwitchValueASCII(switches::kEnableFeatures);
  const std::string disabled =
      command_line->GetSwitchValueASCII(switches::kDisableFeatures);
  std::set<std::string> taken;
  CollectNames(enabled, &taken);
  CollectNames(disabled, &taken);
  std::vector<std::string> on(std::begin(kFeaturesOn), std::end(kFeaturesOn));
  const base::ByteSize memory = base::SysInfo::AmountOfTotalPhysicalMemory();
  if (memory >= kHighMemory) {
    on.insert(on.end(), std::begin(kFeaturesOnOriginIsolation),
              std::end(kFeaturesOnOriginIsolation));
  }
  if (!StartupKeepsFailing()) {
    on.insert(on.end(), std::begin(kFeaturesOnTuning),
              std::end(kFeaturesOnTuning));
    if (memory > kSiteIsolationMemory) {
      on.insert(on.end(), std::begin(kFeaturesOnSpareProcess),
                std::end(kFeaturesOnSpareProcess));
      if (memory >= kHighMemory) {
        on.insert(on.end(), std::begin(kFeaturesOnHighMemory),
                  std::end(kFeaturesOnHighMemory));
      } else {
        on.insert(on.end(), std::begin(kFeaturesOnMediumMemory),
                  std::end(kFeaturesOnMediumMemory));
      }
    }
  }
  std::vector<std::string> off(std::begin(kFeaturesOff),
                               std::end(kFeaturesOff));
  const std::string features_off =
      command_line->GetSwitchValueASCII(kFeaturesOffSwitch);
  for (std::string_view name : base::SplitStringPiece(
           features_off, ",", base::TRIM_WHITESPACE,
           base::SPLIT_WANT_NONEMPTY)) {
    if (!IsFeatureName(name)) {
      continue;
    }
    std::erase_if(on, [name](const std::string& entry) {
      return std::string_view(entry).substr(0, entry.find(':')) == name;
    });
    off.emplace_back(name);
  }
  const std::string referrer_mode =
      command_line->GetSwitchValueASCII(kCrossOriginReferrerSwitch);
  if (referrer_mode == "1" || referrer_mode == "2") {
    on.push_back(std::string(kCrossOriginReferrerFeature) + ":mode/" +
                 referrer_mode);
  }
  const std::string new_enabled = Extend(enabled, on, taken);
  const std::string new_disabled = Extend(disabled, off, taken);
  if (new_enabled != enabled) {
    command_line->AppendSwitchASCII(switches::kEnableFeatures, new_enabled);
  }
  if (new_disabled != disabled) {
    command_line->AppendSwitchASCII(switches::kDisableFeatures, new_disabled);
  }
}

void RegisterProfileDefaults(user_prefs::PrefRegistrySyncable* registry) {
  SetDefault(registry, embedder_support::kAlternateErrorPagesEnabled,
             base::Value(false));
  SetDefault(registry, prefs::kNetworkPredictionOptions,
             base::Value(static_cast<int>(
                 prefetch::NetworkPredictionOptions::kDisabled)));
  SetDefault(registry, prefs::kEnableHyperlinkAuditing, base::Value(false));
  SetDefault(registry, prefs::kViewSourceLineWrappingEnabled,
             base::Value(true));
  SetDefault(registry, prefs::kEnableDoNotTrack, base::Value(true));
  SetDefault(registry, "universal_optout.enabled", base::Value(true));
  SetDefault(registry, prefs::kHttpsOnlyModeEnabled, base::Value(true));
  SetDefault(registry, prefs::kHttpsFirstBalancedMode, base::Value(true));
  SetDefault(registry, prefs::kWebRTCIPHandlingPolicy,
             base::Value("disable_non_proxied_udp"));
  SetDefault(registry, prefs::kEnableMediaRouter, base::Value(false));
  SetDefault(registry, "media_router.media_remoting.enabled",
             base::Value(false));
  SetDefault(registry, "signin.allowed", base::Value(false));
  SetDefault(registry, "signin.allowed_on_next_startup", base::Value(false));
  SetDefault(registry, prefs::kSafeBrowsingEnabled, base::Value(false));
  SetDefault(registry, prefs::kSafeBrowsingExtendedReportingOptInAllowed,
             base::Value(false));
  SetDefault(registry, payments::kCanMakePaymentEnabled, base::Value(false));
  SetDefault(registry, "extensions.ui.developer_mode", base::Value(true));
  SetDefault(registry, "ntp_snippets.enable", base::Value(false));
  SetDefault(registry, "ntp_snippets.list_visible", base::Value(false));
  SetDefault(registry, "ntp_snippets_by_dse.enable", base::Value(false));
  SetDefault(registry, autofill::prefs::kAutofillUsingPlatformAutofill,
             base::Value(true));
  SetDefault(registry, password_manager::prefs::kOfferToSavePasswordsEnabledGMS,
             base::Value(false));
  SetDefault(registry, password_manager::prefs::kAutoSignInEnabledGMS,
             base::Value(false));
  SetDefault(registry, password_manager::prefs::kPasswordLeakDetectionEnabled,
             base::Value(false));
  SetDefault(registry, prefs::kCookieControlsMode,
             base::Value(static_cast<int>(
                 content_settings::CookieControlsMode::kBlockThirdParty)));
  SetContentDefault(registry, ContentSettingsType::SENSORS,
                    CONTENT_SETTING_BLOCK);
  SetContentDefault(registry, ContentSettingsType::BACKGROUND_SYNC,
                    CONTENT_SETTING_BLOCK);
  SetContentDefault(registry, ContentSettingsType::PROTECTED_MEDIA_IDENTIFIER,
                    CONTENT_SETTING_ASK);
}

void RegisterLocalStateDefaults(PrefRegistrySimple* registry) {
  SetDefault(registry, metrics::prefs::kMetricsReportingEnabled,
             base::Value(false));
}

}  // namespace aerium
