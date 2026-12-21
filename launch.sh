#!/usr/bin/env bash
set -euo pipefail

root=$(dirname -- "$(realpath -- "$0")")
app="$root/opt/signalrgb"
export LD_LIBRARY_PATH="$app/lib:$root/compat${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export QTWEBENGINEPROCESS_PATH="$app/QtWebEngineProcess"
export QTWEBENGINE_RESOURCES_PATH="$app/resources"
export QTWEBENGINE_LOCALES_PATH="$app/translations/qtwebengine_locales"
export QT_PLUGIN_PATH="$app/plugins"
export QML_IMPORT_PATH="$app/qml"
export QML2_IMPORT_PATH="$app/qml"

exec "$app/SignalRgb" "$@"
