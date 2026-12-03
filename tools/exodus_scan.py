# Copyright 2026 Aerium Browser
# SPDX-License-Identifier: GPL-3.0-only

import runpy
import sys

from exodus_core.analysis.static_analysis import StaticAnalysis

original_app_name = StaticAnalysis.get_app_name


def app_name(self):
    try:
        return original_app_name(self)
    except Exception:
        return self.get_package()


StaticAnalysis.get_app_name = app_name
sys.argv = ["/exodus_analyze.py", *sys.argv[1:]]
runpy.run_path("/exodus_analyze.py", run_name="__main__")
