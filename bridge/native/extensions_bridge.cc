// Copyright 2026 Aerium Browser
// SPDX-License-Identifier: GPL-3.0-only

#include <optional>
#include <string>
#include <utility>
#include <vector>

#include "base/android/callback_android.h"
#include "base/android/jni_android.h"
#include "base/android/jni_array.h"
#include "base/android/jni_string.h"
#include "base/android/scoped_java_ref.h"
#include "base/files/file_path.h"
#include "base/files/file_util.h"
#include "base/functional/bind.h"
#include "base/memory/scoped_refptr.h"
#include "base/strings/utf_string_conversions.h"
#include "base/task/sequenced_task_runner.h"
#include "chrome/browser/extensions/chrome_zipfile_installer.h"
#include "chrome/browser/extensions/extension_install_prompt.h"
#include "chrome/browser/extensions/extension_install_prompt_show_params.h"
#include "chrome/browser/extensions/extension_util.h"
#include "chrome/browser/profiles/profile.h"
#include "chrome/browser/ui/toolbar/toolbar_actions_model.h"
#include "extensions/browser/crx_installer.h"
#include "extensions/browser/disable_reason.h"
#include "extensions/browser/extension_file_task_runner.h"
#include "extensions/browser/extension_registrar.h"
#include "extensions/browser/extension_registry.h"
#include "extensions/browser/extension_util.h"
#include "extensions/browser/install/crx_install_error.h"
#include "extensions/browser/install_prompt_data.h"
#include "extensions/browser/ui_util.h"
#include "extensions/browser/uninstall_reason.h"
#include "extensions/browser/zipfile_installer.h"
#include "extensions/common/extension.h"
#include "extensions/common/file_util.h"
#include "extensions/common/manifest_handlers/options_page_info.h"
#include "extensions/common/mojom/manifest.mojom-shared.h"
#include "url/gurl.h"

#include "chrome/android/chrome_jni_headers/ExtensionsImpl_jni.h"

namespace {

const extensions::Extension* Find(Profile* profile, const std::string& id) {
  return extensions::ExtensionRegistry::Get(profile)->GetInstalledExtension(id);
}

const char* Flag(bool value) {
  return value ? "1" : "0";
}

constexpr int kInstalled = 0;
constexpr int kCanceled = 1;
constexpr int kFailed = 2;

void Answer(std::unique_ptr<extensions::InstallPromptData> prompt,
            ExtensionInstallPrompt::DoneCallback done,
            bool allowed) {
  if (allowed) {
    prompt->OnDialogAccepted();
  } else {
    prompt->OnDialogCanceled();
  }
  std::move(done).Run(ExtensionInstallPrompt::DoneCallbackPayload(
      allowed ? ExtensionInstallPrompt::Result::ACCEPTED
              : ExtensionInstallPrompt::Result::USER_CANCELED));
}

void ShowAsk(const base::android::ScopedJavaGlobalRef<jobject>& activity,
             std::unique_ptr<ExtensionInstallPromptShowParams> show_params,
             ExtensionInstallPrompt::DoneCallback done,
             std::unique_ptr<extensions::InstallPromptData> prompt) {
  std::vector<std::string> permissions;
  const auto listed = prompt->GetPermissions();
  for (size_t i = 0; i < listed.permissions.size(); ++i) {
    std::u16string line = listed.permissions[i];
    for (const std::u16string& details :
         {listed.visible_details[i], listed.collapsed_details[i]}) {
      if (!details.empty()) {
        line += u"\n";
        line += details;
      }
    }
    permissions.push_back(base::UTF16ToUTF8(line));
  }
  const std::string title = base::UTF16ToUTF8(prompt->GetDialogTitle());
  const std::string heading =
      base::UTF16ToUTF8(prompt->GetPermissionsHeading());
  const std::string accept = base::UTF16ToUTF8(prompt->GetAcceptButtonLabel());
  const std::string cancel = base::UTF16ToUTF8(prompt->GetAbortButtonLabel());
  JNIEnv* env = base::android::AttachCurrentThread();
  Java_ExtensionsImpl_ask(
      env, activity, title, heading, permissions, accept, cancel,
      base::android::ToJniCallback(
          env, base::BindOnce(&Answer, std::move(prompt), std::move(done))));
}

class AskPrompt : public ExtensionInstallPrompt {
 public:
  AskPrompt(Profile* profile, const base::android::JavaRef<jobject>& activity)
      : ExtensionInstallPrompt(
            profile,
            gfx::NativeWindow(),
            std::make_unique<extensions::InstallPromptData>(
                extensions::InstallPromptData::INSTALL_PROMPT)),
        activity_(activity) {}

  void Ask(DoneCallback done, const extensions::Extension* extension) {
    ShowDialog(std::move(done), extension, nullptr,
               base::BindRepeating(&ShowAsk, activity_));
  }

  void ConfirmInstall(DoneCallback done,
                      const extensions::Extension* extension) override {
    Ask(std::move(done), extension);
  }

  void OnInstallSuccess(scoped_refptr<const extensions::Extension> extension,
                        SkBitmap* icon) override {}

  void OnInstallFailure(const extensions::CrxInstallError& error) override {}

 private:
  base::android::ScopedJavaGlobalRef<jobject> activity_;
};

void OnCrxInstalled(const base::android::ScopedJavaGlobalRef<jobject>& done,
                    const std::optional<extensions::CrxInstallError>& error) {
  int result = kInstalled;
  if (error) {
    const extensions::CrxInstallErrorDetail detail = error->detail();
    result = detail == extensions::CrxInstallErrorDetail::USER_CANCELED ||
                     detail == extensions::CrxInstallErrorDetail::USER_ABORTED
                 ? kCanceled
                 : kFailed;
  }
  base::android::RunIntCallbackAndroid(done, result);
}

void DropUnpacked(const base::FilePath& unzip_dir) {
  extensions::GetExtensionFileTaskRunner()->PostTask(
      FROM_HERE, base::GetDeletePathRecursivelyCallback(unzip_dir));
}

void OnZipAnswered(extensions::ZipFileInstaller::DoneCallback load,
                   const base::android::ScopedJavaGlobalRef<jobject>& done,
                   const base::FilePath& zip_file,
                   const base::FilePath& unzip_dir,
                   std::unique_ptr<AskPrompt> prompt,
                   ExtensionInstallPrompt::DoneCallbackPayload payload) {
  if (payload.result == ExtensionInstallPrompt::Result::ACCEPTED ||
      payload.result ==
          ExtensionInstallPrompt::Result::ACCEPTED_WITH_WITHHELD_PERMISSIONS) {
    std::move(load).Run(zip_file, unzip_dir, std::string());
    base::android::RunIntCallbackAndroid(done, kInstalled);
    return;
  }
  DropUnpacked(unzip_dir);
  base::android::RunIntCallbackAndroid(
      done, payload.result == ExtensionInstallPrompt::Result::USER_CANCELED
                ? kCanceled
                : kFailed);
}

void OnZipLoaded(Profile* profile,
                 const base::android::ScopedJavaGlobalRef<jobject>& activity,
                 extensions::ZipFileInstaller::DoneCallback load,
                 const base::android::ScopedJavaGlobalRef<jobject>& done,
                 const base::FilePath& zip_file,
                 const base::FilePath& unzip_dir,
                 scoped_refptr<const extensions::Extension> extension) {
  if (!extension) {
    DropUnpacked(unzip_dir);
    base::android::RunIntCallbackAndroid(done, kFailed);
    return;
  }
  auto prompt = std::make_unique<AskPrompt>(profile, activity);
  AskPrompt* asking = prompt.get();
  asking->Ask(base::BindOnce(&OnZipAnswered, std::move(load), done, zip_file,
                             unzip_dir, std::move(prompt)),
              extension.get());
}

void OnZipUnpacked(Profile* profile,
                   const base::android::ScopedJavaGlobalRef<jobject>& activity,
                   extensions::ZipFileInstaller::DoneCallback load,
                   const base::android::ScopedJavaGlobalRef<jobject>& done,
                   const base::FilePath& zip_file,
                   const base::FilePath& unzip_dir,
                   const std::string& error) {
  if (!error.empty()) {
    std::move(load).Run(zip_file, unzip_dir, error);
    base::android::RunIntCallbackAndroid(done, kFailed);
    return;
  }
  extensions::GetExtensionFileTaskRunner()->PostTaskAndReplyWithResult(
      FROM_HERE,
      base::BindOnce(
          [](const base::FilePath& dir)
              -> scoped_refptr<const extensions::Extension> {
            std::u16string load_error;
            return extensions::file_util::LoadExtension(
                dir, extensions::mojom::ManifestLocation::kUnpacked,
                extensions::Extension::FOLLOW_SYMLINKS_ANYWHERE, &load_error);
          },
          unzip_dir),
      base::BindOnce(&OnZipLoaded, profile, activity, std::move(load), done,
                     zip_file, unzip_dir));
}

}  // namespace

static std::vector<std::string> JNI_ExtensionsImpl_List(JNIEnv* env,
                                                        Profile* profile) {
  std::vector<std::string> fields;
  extensions::ExtensionRegistry* registry =
      extensions::ExtensionRegistry::Get(profile);
  ToolbarActionsModel* toolbar = ToolbarActionsModel::Get(profile);
  for (const auto& extension : registry->GenerateInstalledExtensionsSet()) {
    if (!extensions::ui_util::ShouldDisplayInExtensionSettings(*extension)) {
      continue;
    }
    const std::string& id = extension->id();
    fields.push_back(id);
    fields.push_back(extension->name());
    fields.push_back(extension->VersionString());
    fields.push_back(Flag(registry->enabled_extensions().Contains(id)));
    fields.push_back(Flag(extensions::util::IsIncognitoEnabled(id, profile)));
    fields.push_back(Flag(toolbar && toolbar->IsActionPinned(id)));
    fields.push_back(
        Flag(extensions::OptionsPageInfo::HasOptionsPage(extension.get())));
  }
  return fields;
}

static void JNI_ExtensionsImpl_SetEnabled(JNIEnv* env,
                                          Profile* profile,
                                          const std::string& id,
                                          bool enabled) {
  if (!Find(profile, id)) {
    return;
  }
  extensions::ExtensionRegistrar* registrar =
      extensions::ExtensionRegistrar::Get(profile);
  if (enabled) {
    registrar->EnableExtension(id);
  } else {
    registrar->DisableExtension(
        id, {extensions::disable_reason::DISABLE_USER_ACTION});
  }
}

static void JNI_ExtensionsImpl_SetAllowedInAerogel(JNIEnv* env,
                                                   Profile* profile,
                                                   const std::string& id,
                                                   bool allowed) {
  const extensions::Extension* extension = Find(profile, id);
  if (!extension || !extensions::util::CanBeIncognitoEnabled(extension)) {
    return;
  }
  extensions::util::SetIsIncognitoEnabled(id, profile, allowed);
}

static void JNI_ExtensionsImpl_SetPinned(JNIEnv* env,
                                         Profile* profile,
                                         const std::string& id,
                                         bool pinned) {
  ToolbarActionsModel* toolbar = ToolbarActionsModel::Get(profile);
  if (!toolbar || !toolbar->actions_initialized() || !toolbar->HasAction(id)) {
    return;
  }
  toolbar->SetActionVisibility(id, pinned);
}

static void JNI_ExtensionsImpl_Remove(JNIEnv* env,
                                      Profile* profile,
                                      const std::string& id) {
  if (!Find(profile, id)) {
    return;
  }
  std::u16string error;
  extensions::ExtensionRegistrar::Get(profile)->UninstallExtension(
      id, extensions::UNINSTALL_REASON_USER_INITIATED, &error);
}

static std::string JNI_ExtensionsImpl_OptionsUrl(JNIEnv* env,
                                                 Profile* profile,
                                                 const std::string& id) {
  const extensions::Extension* extension = Find(profile, id);
  if (!extension || !extensions::OptionsPageInfo::HasOptionsPage(extension)) {
    return std::string();
  }
  return extensions::OptionsPageInfo::GetOptionsPage(extension).spec();
}

static void JNI_ExtensionsImpl_Install(
    JNIEnv* env,
    Profile* profile,
    const base::android::JavaRef<jobject>& activity,
    const std::string& path,
    const base::android::JavaRef<jobject>& done) {
  const base::FilePath file(path);
  base::android::ScopedJavaGlobalRef<jobject> window(activity);
  base::android::ScopedJavaGlobalRef<jobject> callback(done);
  if (file.MatchesExtension(FILE_PATH_LITERAL(".zip"))) {
    extensions::ZipFileInstaller::Create(
        extensions::GetExtensionFileTaskRunner(),
        base::BindOnce(
            &OnZipUnpacked, profile, window,
            extensions::MakeRegisterInExtensionServiceCallback(profile),
            std::move(callback)))
        ->InstallZipFileToUnpackedExtensionsDir(
            file, extensions::ExtensionRegistrar::Get(profile)
                      ->unpacked_install_directory());
    return;
  }
  scoped_refptr<extensions::CrxInstaller> installer =
      extensions::CrxInstaller::Create(
          profile, std::make_unique<AskPrompt>(profile, window));
  installer->set_off_store_install_allow_reason(
      extensions::CrxInstaller::OffStoreInstallAllowedFromSettingsPage);
  installer->set_error_on_unsupported_requirements(true);
  installer->AddInstallerCallback(
      base::BindOnce(&OnCrxInstalled, std::move(callback)));
  installer->InstallCrx(file);
}

DEFINE_JNI(ExtensionsImpl)
