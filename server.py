# server.py
# UDP "registry" / forwarder server
# Run: python server.py

import socket
import json
import time
import threading

SERVER_PORT = 9999
CLIENT_TIMEOUT = 30  # giây, nếu không heartbeat sẽ bị xóa

clients = {}  # username -> {ip, port, last_seen}

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.bind(("0.0.0.0", SERVER_PORT))
print("UDP server running on port", SERVER_PORT)

lock = threading.Lock()

def send_json(addr, obj):
    try:
        sock.sendto(json.dumps(obj).encode(), addr)
    except Exception as e:
        print("Send error:", e)

def broadcast_client_list():
    with lock:
        userlist = [{"user": u, "ip": c["ip"], "port": c["port"]} for u, c in clients.items()]
    for u,c in clients.items():
        try:
            send_json((c["ip"], c["port"]), {"type":"client_list", "clients": userlist})
        except:
            pass

def cleanup_loop():
    while True:
        time.sleep(5)
        now = time.time()
        removed = []
        with lock:
            for u,c in list(clients.items()):
                if now - c["last_seen"] > CLIENT_TIMEOUT:
                    removed.append(u)
                    del clients[u]
        if removed:
            print("Removed inactive:", removed)
            broadcast_client_list()

threading.Thread(target=cleanup_loop, daemon=True).start()

while True:
    try:
        data, addr = sock.recvfrom(65535)
        try:
            obj = json.loads(data.decode())
        except:
            continue
        t = obj.get("type")
        if t == "login":
            user = obj.get("user")
            client_port = obj.get("port", addr[1])
            if not user:
                send_json(addr, {"type":"error","msg":"no username"})
                continue
            with lock:
                clients[user] = {"ip": addr[0], "port": client_port, "last_seen": time.time()}
                print(f"LOGIN {user} from {addr[0]}:{client_port}")
            # send ack + client list
            userlist = [{"user": u, "ip": c["ip"], "port": c["port"]} for u, c in clients.items()]
            send_json((addr[0], client_port), {"type":"login_ok", "clients": userlist})
            broadcast_client_list()
        elif t == "heartbeat":
            user = obj.get("user")
            with lock:
                if user in clients:
                    clients[user]["last_seen"] = time.time()
        elif t == "logout":
            user = obj.get("user")
            with lock:
                if user in clients:
                    del clients[user]
                    print("LOGOUT", user)
            broadcast_client_list()
        elif t == "message":
            src = obj.get("from")
            dst = obj.get("to")  # username or "ALL"
            payload = obj.get("msg")
            with lock:
                if dst == "ALL":
                    # forward to all except sender
                    for u,c in clients.items():
                        if u == src: continue
                        send_json((c["ip"], c["port"]), {"type":"message", "from": src, "to": "ALL", "msg": payload})
                else:
                    if dst in clients:
                        c = clients[dst]
                        send_json((c["ip"], c["port"]), {"type":"message", "from": src, "to": dst, "msg": payload})
                    else:
                        # optionally inform sender that dest not found
                        if src in clients:
                            s = clients[src]
                            send_json((s["ip"], s["port"]), {"type":"error", "msg":"user not online"})
        else:
            # unknown
            pass
    except Exception as e:
        print("Server exception:", e)
