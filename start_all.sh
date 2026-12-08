#!/bin/bash
# 看板全套拉起（幂等）：服务没在跑才启，隧道断了重连。可被 watchdog 反复调用。
BOARD=/home/demo/workspace/agent-board
# 1) 看板服务
if ! curl -s -o /dev/null --max-time 5 http://127.0.0.1:8790/; then
  fuser -k 8790/tcp 2>/dev/null
  # 注意：不要用 (cmd &) 的括号形式拉起——bash 会把单条后台命令的子 shell
  # 优化成服务进程本身，导致本脚本在 do_wait 上永久等待服务退出（2026-11-26
  # 守夜实测：脚本卡住 6 分钟不输出地址）。setsid + disown 彻底脱离父进程。
  setsid nohup python3 "$BOARD/server.py" > "$BOARD/server.log" 2>&1 < /dev/null &
  disown
  sleep 1
fi
# 2) 隧道循环（自带断线重连）
if ! pgrep -f "agent-board/tunnel_loop" > /dev/null; then
  setsid nohup "$BOARD/tunnel_loop.sh" > /dev/null 2>&1 < /dev/null &
  disown
fi
# 3) 输出当前公网地址（日志里最后一个）
sleep 6
grep -o "https://[a-z0-9]*\.app\.lhr\.life" /tmp/board_tunnel.log 2>/dev/null | tail -1
