// Copyright 2026 Aerium Browser
// SPDX-License-Identifier: GPL-3.0-only

#ifndef AERIUM_DEFAULTS_AERIUM_CRL_SET_H_
#define AERIUM_DEFAULTS_AERIUM_CRL_SET_H_

#include <stdint.h>

#include "base/containers/span.h"

namespace aerium {

base::span<const uint8_t> BuiltInCrlSet();

}  // namespace aerium

#endif  // AERIUM_DEFAULTS_AERIUM_CRL_SET_H_
