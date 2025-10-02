# client_gui.py
# UDP P2P hybrid client with Tkinter GUI
# Run: python client_gui.py

import socket, json, threading, time, tkinter as tk, tkinter.scrolledtext as st, tkinter.messagebox as msgbox

SERVER_ADDR = ("<SERVER_IP>", 9999)  # <-- replace <SERVER_IP> with server IP or leave as localhost for testing
BROADCAST_PORT = 9998               # Dùng cho P2P announce/logout broadcast
RECV_BUFFER = 65535
HEARTBEAT_INTERVAL = 5
ANNOUNCE_INTERVAL = 5

class ClientApp:
    def __init__(self, root):
        self.root = root
        root.title("UDP P2P Chat (hybrid)")
        self.username = None
        self.server_mode = False
        self.running = True
        self.peers = {}  # username -> (ip, port)

        # GUI
        frm = tk.Frame(root)
        tk.Label(frm, text="Username:").grid(row=0, column=0)
        self.entry_user = tk.Entry(frm)
        self.entry_user.grid(row=0, column=1)
        tk.Label(frm, text="Local port:").grid(row=0, column=2)
        self.entry_port = tk.Entry(frm, width=6); self.entry_port.insert(0,"10001")
        self.entry_port.grid(row=0, column=3)
        self.btn_login = tk.Button(frm, text="Login", command=self.toggle_login)
        self.btn_login.grid(row=0, column=4)
        frm.pack(padx=5, pady=5, fill="x")

        self.txt = st.ScrolledText(root, height=15)
        self.txt.pack(fill="both", padx=5, pady=5, expand=True)
        right = tk.Frame(root)
        self.listbox = tk.Listbox(right, width=25)
        self.listbox.pack(side="top", fill="y", padx=5, pady=5)
        tk.Button(right, text="Refresh Peers", command=self.update_peer_list).pack(padx=5)
        right.pack(side="right", fill="y")

        bottom = tk.Frame(root)
        self.entry_msg = tk.Entry(bottom)
        self.entry_msg.pack(side="left", fill="x", expand=True, padx=5, pady=5)
        tk.Button(bottom, text="Send", command=self.send_message).pack(side="right", padx=5)
        bottom.pack(fill="x")

        # --- trong __init__ ---
        # UDP sockets
        try:
            port_text = self.entry_port.get().strip()
            req_port = int(port_text) if port_text else 0
        except:
            req_port = 0

        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            self.sock.bind(("0.0.0.0", req_port))
        except OSError:
            # nếu port đã bận → cho OS chọn ngẫu nhiên
            self.sock.bind(("0.0.0.0", 0))

        self.local_port = self.sock.getsockname()[1]  # port thực tế
        self.sock.settimeout(1.0)

    # cập nhật GUI cho đúng port
        self.entry_port.delete(0, tk.END)
        self.entry_port.insert(0, str(self.local_port))

    # broadcast socket for P2P announce/logout
        self.bsock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.bsock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)

    # receiver thread
        threading.Thread(target=self.recv_loop, daemon=True).start()

    # announce thread for P2P (used when server not reachable)
        threading.Thread(target=self.announce_loop, daemon=True).start()

    # heartbeat thread
        threading.Thread(target=self.heartbeat_loop, daemon=True).start()

        self.log(f"Client started, listening on port {self.local_port}")


    def log(self, s):
        self.txt.insert("end", f"{time.strftime('%H:%M:%S')} - {s}\n")
        self.txt.see("end")

    def toggle_login(self):
        if not self.username:
            user = self.entry_user.get().strip()
            if not user:
                msgbox.showerror("Input error", "Enter username")
                return
            self.username = user
            ok = self.try_login()
            if ok:
                self.btn_login.config(text="Logout")
            else:
                self.log("Server unreachable. Entering offline P2P mode.")
                self.server_mode = False
                self.btn_login.config(text="Logout (offline)")
        else:
            self.do_logout()


    def try_login(self):
        # send login to server
        pkt = {"type":"login", "user": self.username, "port": self.local_port}
        try:
            self.sock.sendto(json.dumps(pkt).encode(), SERVER_ADDR)
            # wait for ack
            self.sock.settimeout(3.0)
            data, addr = self.sock.recvfrom(RECV_BUFFER)
            obj = json.loads(data.decode())
            if obj.get("type") == "login_ok":
                self.server_mode = True
                self.log("Logged into server OK.")
                # populate peers
                for p in obj.get("clients", []):
                    u = p["user"]; ip = p["ip"]; port = p["port"]
                    if u != self.username:
                        self.peers[u] = (ip, port)
                self.update_peer_list()
                return True
            else:
                self.log("Login error: "+str(obj))
        except Exception as e:
            self.log("Login failed: " + str(e))
        finally:
            self.sock.settimeout(1.0)
        return False

    def do_logout(self):
        if self.server_mode:
            pkt = {"type":"logout", "user": self.username}
            try:
                self.sock.sendto(json.dumps(pkt).encode(), SERVER_ADDR)
            except:
                pass
        else:
            # offline: broadcast logout to peers
            pkt = {"type":"peer_logout", "user": self.username}
            self.bsock.sendto(json.dumps(pkt).encode(), ("<broadcast>", BROADCAST_PORT))
        self.log("Logged out.")
        self.username = None
        self.peers.clear()
        self.update_peer_list()
        self.btn_login.config(text="Login")

    def heartbeat_loop(self):
        while self.running:
            time.sleep(HEARTBEAT_INTERVAL)
            if self.username and self.server_mode:
                try:
                    pkt = {"type":"heartbeat", "user": self.username}
                    self.sock.sendto(json.dumps(pkt).encode(), SERVER_ADDR)
                except Exception as e:
                    # could not contact server -> server might be down
                    self.log("Lost contact with server, switching to offline mode.")
                    self.server_mode = False
            # else if offline, do nothing (announce loop handles discovery)

    def announce_loop(self):
        # periodically announce presence via broadcast when offline
        while self.running:
            time.sleep(ANNOUNCE_INTERVAL)
            if self.username and not self.server_mode:
                pkt = {"type":"peer_announce", "user": self.username, "port": self.local_port}
                try:
                    self.bsock.sendto(json.dumps(pkt).encode(), ("<broadcast>", BROADCAST_PORT))
                except Exception as e:
                    pass

    def recv_loop(self):
        bs = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        bs.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            bs.bind(("0.0.0.0", BROADCAST_PORT))
        except:
            pass  # if port in use, ignore
        bs.settimeout(1.0)
        while self.running:
            # listen on main sock and broadcast sock
            try:
                data, addr = self.sock.recvfrom(RECV_BUFFER)
                self.handle_packet(data, addr)
            except socket.timeout:
                pass
            except Exception as e:
                pass
            try:
                data, addr = bs.recvfrom(RECV_BUFFER)
                self.handle_packet(data, addr)
            except socket.timeout:
                pass
            except Exception as e:
                pass

    def handle_packet(self, data, addr):
        try:
            obj = json.loads(data.decode())
        except:
            return
        t = obj.get("type")
        if t == "login_ok":
            # handled in try_login usually
            pass
        elif t == "client_list":
            # update peers
            cl = obj.get("clients", [])
            self.peers.clear()
            for p in cl:
                u = p["user"]
                if u == self.username: continue
                self.peers[u] = (p["ip"], p["port"])
            self.update_peer_list()
            self.log("Client list updated from server.")
        elif t == "message":
            frm = obj.get("from")
            msg = obj.get("msg")
            self.log(f"[{frm}] {msg}")
        elif t == "peer_announce":
            u = obj.get("user"); port = obj.get("port")
            if u != self.username:
                self.peers[u] = (addr[0], port)
                self.update_peer_list()
                self.log(f"Peer announced: {u} @ {addr[0]}:{port}")
        elif t == "peer_logout":
            u = obj.get("user")
            if u in self.peers:
                del self.peers[u]
                self.update_peer_list()
            self.log(f"Peer logout: {u}")
        elif t == "error":
            self.log("Server error: " + obj.get("msg",""))
        else:
            pass

    def update_peer_list(self):
        self.listbox.delete(0, tk.END)
        for u in sorted(self.peers.keys()):
            self.listbox.insert(tk.END, u)

    def send_message(self):
        text = self.entry_msg.get().strip()
        if not text or not self.username:
            return
        sel = self.listbox.curselection()
        to = "ALL"
        if sel:
            to = self.listbox.get(sel[0])
        pkt = {"type":"message", "from": self.username, "to": to, "msg": text}
        if self.server_mode:
            try:
                self.sock.sendto(json.dumps(pkt).encode(), SERVER_ADDR)
                self.log(f"[me -> {to}] {text} (via server)")
            except Exception as e:
                self.log("Send via server failed: " + str(e))
                # fallback to p2p send
                self.send_direct(to, text)
        else:
            # offline: direct send to peers
            self.send_direct(to, text)
        self.entry_msg.delete(0, tk.END)

    def send_direct(self, to, text):
        pkt = {"type":"message", "from": self.username, "to": to, "msg": text}
        if to == "ALL":
            # broadcast
            try:
                self.bsock.sendto(json.dumps(pkt).encode(), ("<broadcast>", BROADCAST_PORT))
                self.log(f"[me -> ALL] {text} (broadcast)")
            except Exception as e:
                self.log("Broadcast failed: " + str(e))
        else:
            if to in self.peers:
                ip, port = self.peers[to]
                try:
                    self.sock.sendto(json.dumps(pkt).encode(), (ip, port))
                    self.log(f"[me -> {to}] {text} (direct {ip}:{port})")
                except Exception as e:
                    self.log("Direct send failed: " + str(e))
            else:
                self.log("Peer not known: " + to)

    def on_close(self):
        self.running = False
        if self.username:
            self.do_logout()
        try:
            self.sock.close()
        except:
            pass
        self.root.destroy()

if __name__ == "__main__":
    root = tk.Tk()
    app = ClientApp(root)
    root.protocol("WM_DELETE_WINDOW", app.on_close)
    root.mainloop()
