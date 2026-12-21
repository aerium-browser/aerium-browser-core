// Copyright 2026 Aerium Browser
// SPDX-License-Identifier: GPL-3.0-only

#include "aerium/defaults/aerium_startup.h"

#include <memory>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

#include "base/android/apk_info.h"
#include "base/android/application_status_listener.h"
#include "base/files/file_path.h"
#include "base/files/file_util.h"
#include "base/functional/bind.h"
#include "base/location.h"
#include "base/path_service.h"
#include "base/strings/strcat.h"
#include "base/strings/string_number_conversions.h"
#include "base/strings/string_split.h"
#include "base/task/sequenced_task_runner.h"
#include "base/task/thread_pool.h"
#include "base/time/time.h"
#include "chrome/common/chrome_paths.h"

namespace aerium {

namespace {

constexpr char kFileName[] = "Aerium Startup";
constexpr size_t kFileLimit = 64;
constexpr int kFailureLimit = 3;
constexpr base::TimeDelta kSettleTime = base::Seconds(30);

int ReadFailures(const base::FilePath& path, std::string_view version) {
  std::string text;
  if (!base::ReadFileToStringWithMaxSize(path, &text, kFileLimit)) {
    return 0;
  }
  const std::vector<std::string_view> parts = base::SplitStringPiece(
      text, " ", base::TRIM_WHITESPACE, base::SPLIT_WANT_NONEMPTY);
  int failures = 0;
  if (parts.size() != 2 || parts[0] != version ||
      !base::StringToInt(parts[1], &failures) || failures < 0) {
    return 0;
  }
  return failures;
}

bool WriteFailures(const base::FilePath& path,
                   const std::string& version,
                   int failures) {
  return base::WriteFile(
      path, base::StrCat({version, " ", base::NumberToString(failures)}));
}

class StartupWatcher {
 public:
  StartupWatcher(base::FilePath path, std::string version)
      : path_(std::move(path)), version_(std::move(version)) {
    listener_ =
        base::android::ApplicationStatusListener::New(base::BindRepeating(
            &StartupWatcher::OnStateChange, base::Unretained(this)));
    base::SequencedTaskRunner::GetCurrentDefault()->PostDelayedTask(
        FROM_HERE,
        base::BindOnce(&StartupWatcher::Settle, base::Unretained(this)),
        kSettleTime);
  }

  StartupWatcher(const StartupWatcher&) = delete;
  StartupWatcher& operator=(const StartupWatcher&) = delete;

 private:
  void OnStateChange(base::android::ApplicationState state) {
    if (state == base::android::APPLICATION_STATE_HAS_STOPPED_ACTIVITIES ||
        state == base::android::APPLICATION_STATE_HAS_DESTROYED_ACTIVITIES) {
      Settle();
    }
  }

  void Settle() {
    if (settled_) {
      return;
    }
    settled_ = true;
    base::ThreadPool::PostTask(
        FROM_HERE,
        {base::MayBlock(), base::TaskPriority::USER_VISIBLE,
         base::TaskShutdownBehavior::BLOCK_SHUTDOWN},
        base::BindOnce(
            [](const base::FilePath& path, const std::string& version) {
              WriteFailures(path, version, 0);
            },
            path_, version_));
  }

  const base::FilePath path_;
  const std::string version_;
  std::unique_ptr<base::android::ApplicationStatusListener> listener_;
  bool settled_ = false;
};

}  // namespace

bool StartupKeepsFailing() {
  base::FilePath path;
  if (!base::PathService::Get(chrome::DIR_USER_DATA, &path)) {
    return false;
  }
  path = path.Append(kFileName);
  const std::string version = base::android::apk_info::package_version_code();
  const int failures = ReadFailures(path, version);
  if (failures >= kFailureLimit) {
    return true;
  }
  if (base::android::ApplicationStatusListener::HasVisibleActivities() &&
      base::SequencedTaskRunner::HasCurrentDefault() &&
      WriteFailures(path, version, failures + 1)) {
    new StartupWatcher(path, version);
  }
  return false;
}

}  // namespace aerium
