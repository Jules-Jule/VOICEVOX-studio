#!/bin/sh
# Chạy toàn bộ test (không cần Qt thật, không cần VOICEVOX): model, Undo/Redo, Ichikumi, YMM4, worker, luồng app bằng stub Qt.
cd "$(dirname "$0")" && python3 -W ignore -m unittest tests.test_core tests.test_workers tests.test_app_stub -v
