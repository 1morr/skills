#!/bin/bash
# 造出一個只有一個空 commit 的新 repo：還沒有任何文件的新項目。
# 在空的工作資料夾裡跑；不需要參數，沒有輸出。
set -e
exec >/dev/null 2>&1
git init -q -b main
git -c user.name=fixture -c user.email=fixture@example.invalid commit -q --allow-empty -m "chore: start"
