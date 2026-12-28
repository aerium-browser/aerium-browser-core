// Copyright 2026 Aerium Browser
// SPDX-License-Identifier: GPL-3.0-only

#include "aerium/defaults/aerium_crl_set.h"

namespace aerium {

namespace {

constexpr uint8_t kCrlSet[] = {
#include "aerium/defaults/aerium_crl_set.inc"
};

}  // namespace

base::span<const uint8_t> BuiltInCrlSet() {
  return kCrlSet;
}

}  // namespace aerium
