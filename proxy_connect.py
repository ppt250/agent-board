#!/usr/bin/env python3
"""SSH ProxyCommand: 经环境变量里的 HTTP 出口代理 CONNECT 到目标主机。"""
import os, socket, sys, threading
from urllib.parse import urlparse

def main():
    host, port = sys.argv[1], int(sys.argv[2])
    proxy = urlparse(os.environ.get("https_proxy") or os.environ.get("HTTPS_PROXY"))
    s = socket.create_connection((proxy.hostname, proxy.port), timeout=30)
    auth = ""
    if proxy.username:
        import base64
        cred = base64.b64encode(f"{proxy.username}:{proxy.password}".encode()).decode()
        auth = f"Proxy-Authorization: Basic {cred}\r\n"
    s.sendall(f"CONNECT {host}:{port} HTTP/1.1\r\nHost: {host}:{port}\r\n{auth}\r\n".encode())
    buf = b""
    while b"\r\n\r\n" not in buf:
        chunk = s.recv(4096)
        if not chunk:
            sys.exit("proxy closed")
        buf += chunk
    if b" 200 " not in buf.split(b"\r\n", 1)[0]:
        sys.exit(f"CONNECT failed: {buf.splitlines()[0]!r}")
    rest = buf.split(b"\r\n\r\n", 1)[1]
    if rest:
        os.write(1, rest)

    def pump_in():
        try:
            while True:
                d = os.read(0, 65536)
                if not d:
                    break
                s.sendall(d)
        except OSError:
            pass
        try:
            s.shutdown(socket.SHUT_WR)
        except OSError:
            pass

    t = threading.Thread(target=pump_in, daemon=True)
    t.start()
    try:
        while True:
            d = s.recv(65536)
            if not d:
                break
            os.write(1, d)
    except OSError:
        pass

if __name__ == "__main__":
    main()
