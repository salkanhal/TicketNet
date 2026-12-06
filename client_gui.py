"""
TicketNet GUI client - SE239 Network Programming

A graphical client for the TicketNet server (Tkinter, comes with Python).
It uses the same text protocol as client.py:
    HELLO <name>, VIEW, BOOK <seat>, MYBOOKING, QUIT

Network calls run in a background thread, so the window never freezes.

Usage:  python3 client_gui.py
"""

import socket
import threading
import queue
import tkinter as tk
from tkinter import messagebox

TOTAL_SEATS = 20
PURPLE = "#5E17EB"
FREE_COLOR = "#E8F5E9"     # light green
TAKEN_COLOR = "#E0E0E0"    # grey
MINE_COLOR = PURPLE


class Connection:
    """Talks to the server: one request line out, one reply line back."""

    def __init__(self):
        self.sock = None
        self.reader = None
        self.lock = threading.Lock()   # one request at a time

    def connect(self, host, port):
        self.sock = socket.create_connection((host, port), timeout=5)
        self.sock.settimeout(None)
        self.reader = self.sock.makefile("r", encoding="utf-8", newline="\n")

    def send(self, message):
        with self.lock:
            self.sock.sendall((message + "\n").encode("utf-8"))
            reply = self.reader.readline()
            if not reply:
                raise ConnectionError("server closed the connection")
            return reply.strip()

    def close(self):
        try:
            if self.reader:
                self.reader.close()
            if self.sock:
                self.sock.close()
        except OSError:
            pass
        self.sock = None
        self.reader = None


class TicketNetApp:
    def __init__(self, root):
        self.root = root
        self.root.title("TicketNet")
        self.root.geometry("560x560")
        self.conn = Connection()
        self.name = None
        self.results = queue.Queue()   # replies from background threads
        self.seat_buttons = {}
        self.closed = False

        self.build_login_screen()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.after(100, self.check_results)

    # ---------- screens ----------

    def build_login_screen(self):
        self.login_frame = tk.Frame(self.root, padx=30, pady=30)
        self.login_frame.pack(fill="both", expand=True)

        tk.Label(self.login_frame, text="TicketNet", fg=PURPLE,
                 font=("Helvetica", 28, "bold")).pack(pady=(0, 20))

        form = tk.Frame(self.login_frame)
        form.pack()
        tk.Label(form, text="Server IP:").grid(row=0, column=0, sticky="e", pady=4)
        self.host_entry = tk.Entry(form, width=22)
        self.host_entry.insert(0, "127.0.0.1")
        self.host_entry.grid(row=0, column=1, pady=4)

        tk.Label(form, text="Port:").grid(row=1, column=0, sticky="e", pady=4)
        self.port_entry = tk.Entry(form, width=22)
        self.port_entry.insert(0, "5050")
        self.port_entry.grid(row=1, column=1, pady=4)

        tk.Label(form, text="Your name:").grid(row=2, column=0, sticky="e", pady=4)
        self.name_entry = tk.Entry(form, width=22)
        self.name_entry.grid(row=2, column=1, pady=4)
        self.name_entry.bind("<Return>", lambda e: self.login())

        self.login_button = tk.Button(self.login_frame, text="Connect & Log in",
                                      command=self.login, width=20)
        self.login_button.pack(pady=16)
        self.login_status = tk.Label(self.login_frame, text="", fg="red")
        self.login_status.pack()

    def build_main_screen(self):
        self.login_frame.destroy()
        self.main_frame = tk.Frame(self.root, padx=16, pady=12)
        self.main_frame.pack(fill="both", expand=True)

        tk.Label(self.main_frame, text=f"Welcome, {self.name}", fg=PURPLE,
                 font=("Helvetica", 18, "bold")).pack(anchor="w")
        tk.Label(self.main_frame,
                 text="Click a free seat to book it.  Green = free,  grey = taken,  purple = yours"
                 ).pack(anchor="w", pady=(2, 10))

        # seat grid: 4 rows x 5 seats
        grid = tk.Frame(self.main_frame)
        grid.pack()
        for seat in range(1, TOTAL_SEATS + 1):
            b = tk.Button(grid, text=str(seat), width=6, height=2,
                          command=lambda s=seat: self.book(s))
            b.grid(row=(seat - 1) // 5, column=(seat - 1) % 5, padx=4, pady=4)
            self.seat_buttons[seat] = b

        # actions
        actions = tk.Frame(self.main_frame)
        actions.pack(pady=10)
        tk.Button(actions, text="Refresh seats (VIEW)", command=self.view).pack(side="left", padx=4)
        tk.Button(actions, text="My booking", command=self.my_booking).pack(side="left", padx=4)
        tk.Button(actions, text="Quit", command=self.quit_server).pack(side="left", padx=4)

        # log of server replies
        tk.Label(self.main_frame, text="Server replies:").pack(anchor="w")
        self.log = tk.Text(self.main_frame, height=7, state="disabled")
        self.log.pack(fill="both", expand=True)

        self.view()
        self.auto_refresh()

    # ---------- background requests ----------

    def run_in_background(self, message, on_reply):
        """Send a message in a thread; the reply is handled on the GUI thread."""
        def worker():
            try:
                reply = self.conn.send(message)
                self.results.put((on_reply, reply, None))
            except (OSError, ConnectionError) as e:
                self.results.put((on_reply, None, e))
        threading.Thread(target=worker, daemon=True).start()

    def check_results(self):
        if self.closed:
            return
        while not self.results.empty():
            on_reply, reply, error = self.results.get()
            if self.closed:
                return
            if error is not None:
                self.connection_lost(error)
            else:
                on_reply(reply)
        self.root.after(100, self.check_results)

    # ---------- actions ----------

    def login(self):
        host = self.host_entry.get().strip()
        name = self.name_entry.get().strip()
        if not name or " " in name:
            self.login_status.config(text="Name must be one word.")
            return
        try:
            port = int(self.port_entry.get().strip())
        except ValueError:
            self.login_status.config(text="Port must be a number.")
            return
        self.login_button.config(state="disabled")
        self.login_status.config(text="Connecting...", fg="gray")

        def worker():
            try:
                if self.conn.sock is None:
                    self.conn.connect(host, port)
                reply = self.conn.send(f"HELLO {name}")
                self.results.put((lambda r: self.after_login(r, name), reply, None))
            except (OSError, ConnectionError) as e:
                self.conn.close()
                self.results.put((lambda r: self.login_failed(f"Could not connect: {e}"), "", None))
        threading.Thread(target=worker, daemon=True).start()

    def after_login(self, reply, name):
        if reply.startswith("WELCOME"):
            self.name = name
            self.build_main_screen()
        else:
            self.login_failed(reply)   # e.g. ERROR name already in use

    def login_failed(self, text):
        self.login_button.config(state="normal")
        self.login_status.config(text=text, fg="red")

    def view(self):
        self.run_in_background("VIEW", self.show_seats)

    def show_seats(self, reply):
        # reply looks like "SEATS 1 2 5 ..." or "SEATS NONE"
        free = set()
        parts = reply.split()
        if parts and parts[0] == "SEATS":
            free = {int(p) for p in parts[1:] if p.isdigit()}
        # ask which seats are mine, then colour the grid
        self.run_in_background("MYBOOKING", lambda r: self.color_seats(free, r))

    def color_seats(self, free, mybooking_reply):
        mine = set()
        parts = mybooking_reply.split()
        if parts and parts[0] == "YOURS":
            mine = {int(p) for p in parts[1:] if p.isdigit()}
        for seat, button in self.seat_buttons.items():
            if seat in mine:
                button.config(text=f"{seat}\nyours", bg=MINE_COLOR, fg="white", highlightbackground=MINE_COLOR, state="disabled")
            elif seat in free:
                button.config(text=f"{seat}\nfree", bg=FREE_COLOR, fg="black", highlightbackground=FREE_COLOR, state="normal")
            else:
                button.config(text=f"{seat}\ntaken", bg=TAKEN_COLOR, fg="gray", highlightbackground=TAKEN_COLOR, state="disabled")

    def book(self, seat):
        def done(reply):
            self.add_log(f"BOOK {seat} -> {reply}")
            if reply.startswith("TAKEN"):
                messagebox.showinfo("TicketNet", f"Sorry, seat {seat} was already taken.")
            self.view()
        self.run_in_background(f"BOOK {seat}", done)

    def my_booking(self):
        self.run_in_background("MYBOOKING", lambda r: self.add_log(f"MYBOOKING -> {r}"))

    def auto_refresh(self):
        """Refresh the seat grid every 3 seconds so other clients' bookings appear."""
        if not self.closed and self.conn.sock is not None and self.name is not None:
            self.view()
            self.root.after(3000, self.auto_refresh)

    def quit_server(self):
        def done(reply):
            self.add_log(f"QUIT -> {reply}")
            self.close_window()
        if self.conn.sock is not None and self.name is not None:
            self.run_in_background("QUIT", done)
        else:
            self.close_window()

    def on_close(self):
        self.quit_server()

    # ---------- helpers ----------

    def add_log(self, text):
        self.log.config(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.config(state="disabled")

    def close_window(self):
        if self.closed:
            return
        self.closed = True
        self.conn.close()
        self.root.destroy()

    def connection_lost(self, error):
        if self.closed:
            return
        messagebox.showerror("TicketNet", f"Connection lost: {error}")
        self.close_window()


if __name__ == "__main__":
    root = tk.Tk()
    TicketNetApp(root)
    root.mainloop()
