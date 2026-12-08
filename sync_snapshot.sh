#!/bin/bash
# 生成看板数据快照 → 提交 git → 有远程则推送。供定时任务调用，无变化时静默。
cd "$(dirname "$0")" || exit 1
python3 server.py --snapshot-out data-snapshot.json >/dev/null 2>&1 || exit 1
git add data-snapshot.json tasks.json 2>/dev/null
if git diff --cached --quiet; then exit 0; fi
git -c user.name='Agent' -c user.email='bot@example.com' commit -q -m "看板数据快照同步 $(date '+%F %T')"
if git remote | grep -q .; then git push -q origin HEAD 2>/dev/null || true; fi
