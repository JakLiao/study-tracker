#!/bin/sh
# WSL Ubuntu 启动时触发 Windows 计划任务, 刷新 study-tracker 的 8876 端口转发.
# 由 /etc/wsl.conf 的 [boot] command 调用, 以 root 身份运行.
# Windows 侧任务以最高权限运行, 因为 netsh portproxy 需要管理员权限.
TASK_NAME="StudyTracker Portproxy Refresh"
PS="/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"
[ -x "$PS" ] || exit 0
"$PS" -NoProfile -NonInteractive -Command "Start-ScheduledTask -TaskName '$TASK_NAME'" >/dev/null 2>&1 || true
exit 0
