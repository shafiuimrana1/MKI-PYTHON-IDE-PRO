# MKI PYTHON IDE PRO V8.0 — Android APK build project

Wannan folder yana dauke da `main.py` da `buildozer.spec`.

## Muhimmi
Ba a samar da APK a nan ba. Wannan shi ne project da aka shirya domin Buildozer.
Ana bukatar Linux (Ubuntu/WSL2) mai internet, Java, Android SDK/NDK, da Buildozer.
Pydroid 3 a wayar Android ba shi ne hanyar da aka saba amfani da ita wajen gina Kivy APK ba.

## Gina APK a Ubuntu/WSL2
1. Shigar da Buildozer da abubuwan da yake bukata bisa umarnin Buildozer na yanzu.
2. Bude terminal a cikin wannan folder.
3. Gudanar da:
   `buildozer android debug`
4. Idan build ya yi nasara, APK zai kasance a `bin/`.

## Lura
- An sa `arm64-v8a` domin yawancin wayoyin Android na yanzu.
- App din yana amfani da `/storage/emulated/0/MKI_Python_Projects` da `/storage/emulated/0/MKI_AI_Models`.
  Saboda tsarin izinin ajiya na Android, wadannan manyan-folders na iya bukatar a sake tsara storage access
  (misali Android Storage Access Framework) kafin su yi aiki a dukkan Android versions.
- Offline AI/GGUF ba ya zuwa da model file; runtime na llama-cpp-python ma ba a saka shi ba.
- An yi syntax check na Python; ba a yi runtime test a wayar Android ko APK build ba.
