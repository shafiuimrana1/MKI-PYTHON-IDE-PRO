[app]
title = MKI Python IDE Pro
package.name = mkipythonide
package.domain = org.imrana
source.dir = .
source.include_exts = py,kv,png,jpg,atlas,txt,json
version = 8.0
requirements = python3,kivy
orientation = portrait
fullscreen = 0

# Permissions for the app's current shared-storage project folders.
android.permissions = READ_EXTERNAL_STORAGE,WRITE_EXTERNAL_STORAGE
android.api = 33
android.minapi = 23
android.archs = arm64-v8a
android.accept_sdk_license = True

[buildozer]
log_level = 2
warn_on_root = 1
