#!/bin/bash
while true; do
  ssh -o StrictHostKeyChecking=no -o ServerAliveInterval=20 -o ServerAliveCountMax=3 \
      -o ExitOnForwardFailure=yes \
      -o ProxyCommand="python3 /home/demo/workspace/agent-board/proxy_connect.py %h %p" \
      -R 80:127.0.0.1:8790 nokey@localhost.run >> /tmp/board_tunnel.log 2>&1
  sleep 3
done
