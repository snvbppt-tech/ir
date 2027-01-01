[app]
title = LG IR PIN Tester
package.name = lgirpintester
package.domain = org.example

source.dir = .
source.include_exts = py,png,jpg,kv,atlas

version = 0.1
requirements = python3,kivy,pyjnius

orientation = portrait
fullscreen = 0

# ConsumerIrManager requires an IR blaster AND this permission.
android.permissions = TRANSMIT_IR

# IR blaster is an optional hardware feature on most devices; don't
# hard-require it at install time.
android.add_uses_feature = android.hardware.consumerir:false

android.api = 33
android.minapi = 21
android.archs = arm64-v8a, armeabi-v7a

# Pin a known-stable build-tools version. Without this, buildozer can
# auto-select the newest available version, which is sometimes an
# unstable release candidate (e.g. "38.0.0rc2") that sdkmanager fails
# to install non-interactively.
android.build_tools_version = 34.0.0

[buildozer]
log_level = 2
warn_on_root = 1
