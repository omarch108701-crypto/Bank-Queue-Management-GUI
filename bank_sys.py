import heapq
import json
import os
import subprocess
import threading
import tkinter as tk
from tkinter import ttk, messagebox
from datetime import datetime

try:
    import winsound
except ImportError:
    winsound = None


class SoundManager:
    """Handles UI click beeps, timer chimes, and voice announcements."""

    @staticmethod
    def play_click():
        def _beep():
            if winsound:
                winsound.Beep(950, 65)
            else:
                print("\a", end="", flush=True)

        threading.Thread(target=_beep, daemon=True).start()

    @staticmethod
    def play_ready_chime():
        def _chime():
            if winsound:
                winsound.Beep(1100, 120)

        threading.Thread(target=_chime, daemon=True).start()

    @staticmethod
    def announce_token(token_id, counter_id):
        def _speak():
            if winsound:
                winsound.Beep(784, 150)
                winsound.Beep(1046, 250)

            spoken_token = token_id.replace("-", ", ")
            message = f"Token number {spoken_token}, please proceed to Counter {counter_id}."

            if os.name == "nt":
                ps_command = (
                    "Add-Type -AssemblyName System.Speech; "
                    "$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                    "$synth.Rate = -1; "
                    f"$synth.Speak('{message}');"
                )
                subprocess.run(
                    ["powershell", "-NoProfile", "-Command", ps_command],
                    creationflags=subprocess.CREATE_NO_WINDOW
                )

        threading.Thread(target=_speak, daemon=True).start()


class BankQueueBackend:
    def __init__(self, data_file="bank_data.json"):
        self.data_file = data_file
        self.priority_map = {
            "VIP": 1,
            "Senior Citizen": 2,
            "Regular": 3
        }
        self.service_prefixes = {
            "Cash Deposit / Withdrawal": "C",
            "Account Opening / KYC": "A",
            "Loan & Credit Inquiry": "L",
            "General Customer Support": "G"
        }
        self.waiting_queue = []
        self.served_history = []
        self.counters = {1: None, 2: None, 3: None}
        self.sequence_counter = 0
        self.load_data()

    def load_data(self):
        if os.path.exists(self.data_file):
            try:
                with open(self.data_file, "r") as f:
                    data = json.load(f)
                    self.sequence_counter = data.get("sequence_counter", 0)
                    self.served_history = data.get("served_history", [])
                    self.counters = {
                        int(k): v for k, v in data.get("counters", {1: None, 2: None, 3: None}).items()
                    }
                    for item in data.get("waiting_queue", []):
                        heapq.heappush(
                            self.waiting_queue,
                            (item["priority_rank"], item["arrival_order"], item)
                        )
            except (json.JSONDecodeError, KeyError):
                pass

    def save_data(self):
        waiting_list = [entry[2] for entry in sorted(self.waiting_queue)]
        data = {
            "sequence_counter": self.sequence_counter,
            "counters": self.counters,
            "waiting_queue": waiting_list,
            "served_history": self.served_history
        }
        with open(self.data_file, "w") as f:
            json.dump(data, f, indent=4)

    def generate_token(self, name, service_name, customer_type):
        prefix = self.service_prefixes[service_name]
        self.sequence_counter += 1
        token_id = f"{prefix}-{self.sequence_counter:03d}"
        priority_rank = self.priority_map.get(customer_type, 3)

        ticket = {
            "token_id": token_id,
            "name": name,
            "service": service_name,
            "customer_type": customer_type,
            "priority_rank": priority_rank,
            "arrival_order": self.sequence_counter,
            "issued_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "served_at": None,
            "counter": None
        }

        heapq.heappush(self.waiting_queue, (priority_rank, self.sequence_counter, ticket))
        self.save_data()
        return ticket, len(self.waiting_queue) - 1

    def call_next_customer(self, counter_id):
        if self.counters[counter_id] is not None:
            prev = self.counters[counter_id]
            prev["completed_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self.served_history.append(prev)
            self.counters[counter_id] = None

        if not self.waiting_queue:
            self.save_data()
            return None

        _, _, next_ticket = heapq.heappop(self.waiting_queue)
        next_ticket["served_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        next_ticket["counter"] = counter_id
        self.counters[counter_id] = next_ticket
        self.save_data()
        return next_ticket

    def complete_counter_service(self, counter_id):
        if self.counters[counter_id] is None:
            return None
        finished = self.counters[counter_id]
        finished["completed_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.served_history.append(finished)
        self.counters[counter_id] = None
        self.save_data()
        return finished

    def cancel_token(self, token_id):
        token_id = token_id.strip().upper()
        updated_queue = []
        found = False

        for entry in self.waiting_queue:
            if entry[2]["token_id"] == token_id:
                found = True
            else:
                updated_queue.append(entry)

        if found:
            heapq.heapify(updated_queue)
            self.waiting_queue = updated_queue
            self.save_data()
        return found


class BankQueueManagementGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Bank Customer Queue Management System")
        self.root.geometry("1040x690")
        self.root.configure(bg="#EEF2F6")

        self.bank = BankQueueBackend()
        self.counter_timers = {1: 0, 2: 0, 3: 0}
        self.timer_jobs = {1: None, 2: None, 3: None}

        self.setup_styles()
        self.build_ui()
        self.refresh_dashboard()

    def setup_styles(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("Treeview", font=("Segoe UI", 10), rowheight=28)
        style.configure("Treeview.Heading", font=("Segoe UI", 10, "bold"), background="#0F172A", foreground="white")

    def make_button(self, parent, text, command, bg, fg="white", font=("Segoe UI", 10, "bold"), **kwargs):
        """Creates a button that automatically plays a beep sound on every click."""
        def wrapped_command():
            SoundManager.play_click()
            command()

        return tk.Button(
            parent,
            text=text,
            command=wrapped_command,
            bg=bg,
            fg=fg,
            font=font,
            relief="flat",
            cursor="hand2",
            **kwargs
        )

    def build_ui(self):
        # Header Banner
        header = tk.Frame(self.root, bg="#0F172A", height=64)
        header.pack(fill="x")
        tk.Label(
            header,
            text="🏦 BANK CUSTOMER QUEUE MANAGEMENT SYSTEM",
            font=("Segoe UI", 15, "bold"),
            bg="#0F172A",
            fg="white"
        ).pack(side="left", padx=20, pady=15)

        self.announcement_banner = tk.Label(
            header,
            text="🔊 Voice System Ready",
            font=("Segoe UI", 10, "bold"),
            bg="#1E293B",
            fg="#38BDF8",
            padx=12,
            pady=6
        )
        self.announcement_banner.pack(side="right", padx=20, pady=15)

        # Main Container
        main_frame = tk.Frame(self.root, bg="#EEF2F6")
        main_frame.pack(fill="both", expand=True, padx=15, pady=15)

        # --- LEFT PANEL: Token Generator ---
        left_panel = tk.Frame(main_frame, bg="white", bd=1, relief="solid", padx=16, pady=16)
        left_panel.pack(side="left", fill="y", padx=(0, 15))

        tk.Label(
            left_panel, text="Issue Customer Token", font=("Segoe UI", 12, "bold"), bg="white", fg="#0F172A"
        ).pack(anchor="w", pady=(0, 12))

        tk.Label(left_panel, text="Customer Name:", font=("Segoe UI", 10), bg="white").pack(anchor="w")
        self.name_var = tk.StringVar()
        ttk.Entry(left_panel, textvariable=self.name_var, width=28, font=("Segoe UI", 10)).pack(pady=(2, 10))

        tk.Label(left_panel, text="Service Type:", font=("Segoe UI", 10), bg="white").pack(anchor="w")
        self.service_var = tk.StringVar(value="Cash Deposit / Withdrawal")
        ttk.Combobox(
            left_panel,
            textvariable=self.service_var,
            values=list(self.bank.service_prefixes.keys()),
            state="readonly",
            width=26,
            font=("Segoe UI", 10)
        ).pack(pady=(2, 10))

        tk.Label(left_panel, text="Customer Category:", font=("Segoe UI", 10), bg="white").pack(anchor="w")
        self.category_var = tk.StringVar(value="Regular")
        ttk.Combobox(
            left_panel,
            textvariable=self.category_var,
            values=["Regular", "Senior Citizen", "VIP"],
            state="readonly",
            width=26,
            font=("Segoe UI", 10)
        ).pack(pady=(2, 15))

        self.make_button(
            left_panel,
            text="Generate Token Receipt",
            command=self.handle_generate_token,
            bg="#2563EB",
            pady=8
        ).pack(fill="x", pady=(0, 15))

        self.receipt_label = tk.Label(
            left_panel,
            text="Last Issued Token:\nNone",
            font=("Consolas", 10),
            bg="#F8FAFC",
            fg="#0F172A",
            bd=1,
            relief="solid",
            padx=10,
            pady=10,
            justify="left"
        )
        self.receipt_label.pack(fill="x", pady=(0, 15))

        self.make_button(
            left_panel,
            text="📊 View Daily Branch Report",
            command=self.handle_show_report,
            bg="#0D9488",
            pady=8
        ).pack(fill="x", side="bottom")

        # --- RIGHT PANEL: Active Counters & Waiting Queue ---
        right_panel = tk.Frame(main_frame, bg="#EEF2F6")
        right_panel.pack(side="right", fill="both", expand=True)

        counters_frame = tk.Frame(right_panel, bg="#EEF2F6")
        counters_frame.pack(fill="x", pady=(0, 15))

        self.counter_labels = {}
        self.timer_labels = {}
        self.call_buttons = {}

        for cid in [1, 2, 3]:
            card = tk.Frame(counters_frame, bg="white", bd=1, relief="solid", padx=10, pady=10)
            card.pack(side="left", fill="both", expand=True, padx=(0 if cid == 1 else 8, 0))

            tk.Label(
                card, text=f"COUNTER {cid}", font=("Segoe UI", 11, "bold"), bg="white", fg="#0F172A"
            ).pack()

            lbl = tk.Label(
                card,
                text="[AVAILABLE]",
                font=("Segoe UI", 10, "bold"),
                bg="white",
                fg="#16A34A",
                height=3,
                wraplength=180
            )
            lbl.pack(pady=(4, 2))
            self.counter_labels[cid] = lbl

            # 15-Second Countdown Display per Counter
            t_lbl = tk.Label(
                card,
                text="Timer: Ready",
                font=("Consolas", 9, "bold"),
                bg="#F1F5F9",
                fg="#16A34A",
                pady=3
            )
            t_lbl.pack(fill="x", pady=(0, 8))
            self.timer_labels[cid] = t_lbl

            btn_frame = tk.Frame(card, bg="white")
            btn_frame.pack(fill="x")

            call_btn = self.make_button(
                btn_frame,
                text="📢 Call Next",
                command=lambda c=cid: self.handle_call_next(c),
                bg="#16A34A",
                font=("Segoe UI", 9, "bold"),
                pady=5
            )
            call_btn.pack(side="left", fill="x", expand=True, padx=(0, 3))
            self.call_buttons[cid] = call_btn

            self.make_button(
                btn_frame,
                text="✔ Complete",
                command=lambda c=cid: self.handle_complete(c),
                bg="#475569",
                font=("Segoe UI", 9, "bold"),
                pady=5
            ).pack(side="right", fill="x", expand=True, padx=(3, 0))

        # Waiting Queue Table Section
        queue_frame = tk.Frame(right_panel, bg="white", bd=1, relief="solid", padx=12, pady=12)
        queue_frame.pack(fill="both", expand=True)

        top_bar = tk.Frame(queue_frame, bg="white")
        top_bar.pack(fill="x", pady=(0, 8))

        self.queue_title = tk.Label(
            top_bar, text="Waiting Queue (0)", font=("Segoe UI", 12, "bold"), bg="white", fg="#0F172A"
        )
        self.queue_title.pack(side="left")

        self.make_button(
            top_bar,
            text="✖ Cancel Selected Token",
            command=self.handle_cancel_selected,
            bg="#DC2626",
            font=("Segoe UI", 9, "bold"),
            padx=10,
            pady=4
        ).pack(side="right")

        columns = ("pos", "token", "name", "category", "service", "issued")
        self.tree = ttk.Treeview(queue_frame, columns=columns, show="headings")
        self.tree.heading("pos", text="#")
        self.tree.heading("token", text="Token ID")
        self.tree.heading("name", text="Customer Name")
        self.tree.heading("category", text="Category")
        self.tree.heading("service", text="Service Type")
        self.tree.heading("issued", text="Issued Time")

        self.tree.column("pos", width=35, anchor="center")
        self.tree.column("token", width=85, anchor="center")
        self.tree.column("name", width=130)
        self.tree.column("category", width=105, anchor="center")
        self.tree.column("service", width=180)
        self.tree.column("issued", width=130, anchor="center")

        scrollbar = ttk.Scrollbar(queue_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscroll=scrollbar.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

    def start_counter_timer(self, counter_id, seconds=15):
        """Starts or restarts a 15-second service cooldown timer on a counter."""
        if self.timer_jobs[counter_id] is not None:
            self.root.after_cancel(self.timer_jobs[counter_id])
            self.timer_jobs[counter_id] = None

        self.counter_timers[counter_id] = seconds
        self.call_buttons[counter_id].config(state="disabled", bg="#94A3B8", text=f"⏳ Wait {seconds}s")
        self.update_counter_timer(counter_id)

    def update_counter_timer(self, counter_id):
        remaining = self.counter_timers[counter_id]
        if remaining > 0:
            self.timer_labels[counter_id].config(
                text=f"⏱ Next Call in: {remaining:02d}s",
                fg="#D97706",
                bg="#FEF3C7"
            )
            self.call_buttons[counter_id].config(text=f"⏳ Wait {remaining}s")
            self.counter_timers[counter_id] -= 1
            self.timer_jobs[counter_id] = self.root.after(1000, lambda: self.update_counter_timer(counter_id))
        else:
            self.timer_jobs[counter_id] = None
            self.timer_labels[counter_id].config(
                text="✔ Ready for Next",
                fg="#16A34A",
                bg="#DCFCE7"
            )
            self.call_buttons[counter_id].config(state="normal", bg="#16A34A", text="📢 Call Next")
            SoundManager.play_ready_chime()

    def reset_counter_timer(self, counter_id):
        """Cancels any running timer and unlocks the counter immediately."""
        if self.timer_jobs[counter_id] is not None:
            self.root.after_cancel(self.timer_jobs[counter_id])
            self.timer_jobs[counter_id] = None
        self.counter_timers[counter_id] = 0
        self.timer_labels[counter_id].config(text="Timer: Ready", fg="#16A34A", bg="#F1F5F9")
        self.call_buttons[counter_id].config(state="normal", bg="#16A34A", text="📢 Call Next")

    def handle_generate_token(self):
        name = self.name_var.get().strip()
        if not name:
            messagebox.showwarning("Input Required", "Please enter the customer's name.")
            return

        service = self.service_var.get()
        category = self.category_var.get()

        ticket, ahead = self.bank.generate_token(name, service, category)
        self.name_var.set("")

        self.receipt_label.config(
            text=(
                f"TOKEN RECEIPT: {ticket['token_id']}\n"
                f"Name     : {ticket['name']}\n"
                f"Category : {ticket['customer_type']}\n"
                f"Service  : {ticket['service']}\n"
                f"Ahead    : {ahead} customer(s)"
            )
        )
        self.refresh_dashboard()

    def handle_call_next(self, counter_id):
        if self.counter_timers[counter_id] > 0:
            return

        ticket = self.bank.call_next_customer(counter_id)
        self.refresh_dashboard()
        if not ticket:
            messagebox.showinfo("Queue Empty", f"Counter {counter_id}: No customers currently waiting in line.")
            return

        # Start 15-second timer for the next customer on this counter
        self.start_counter_timer(counter_id, 15)

        self.announcement_banner.config(
            text=f"🔊 Announcing: {ticket['token_id']} -> Counter {counter_id}",
            fg="#FACC15"
        )
        SoundManager.announce_token(ticket["token_id"], counter_id)

    def handle_complete(self, counter_id):
        finished = self.bank.complete_counter_service(counter_id)
        self.reset_counter_timer(counter_id)
        self.refresh_dashboard()
        if not finished:
            messagebox.showinfo("Idle Counter", f"Counter {counter_id} is currently available.")

    def handle_cancel_selected(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showwarning("Select Token", "Please click on a customer in the waiting table to cancel.")
            return
        values = self.tree.item(selected[0], "values")
        token_id = values[1]
        if messagebox.askyesno("Confirm Cancellation", f"Remove token {token_id} ({values[2]}) from the queue?"):
            self.bank.cancel_token(token_id)
            self.refresh_dashboard()

    def handle_show_report(self):
        total_served = len(self.bank.served_history)
        active_now = sum(1 for v in self.bank.counters.values() if v is not None)
        waiting_now = len(self.bank.waiting_queue)

        service_counts = {}
        for record in self.bank.served_history:
            srv = record["service"]
            service_counts[srv] = service_counts.get(srv, 0) + 1

        breakdown = "\n".join([f"  • {srv}: {cnt}" for srv, cnt in service_counts.items()])
        if not breakdown:
            breakdown = "  No completed transactions yet."

        report_text = (
            f"Total Customers Served : {total_served}\n"
            f"Currently At Counters  : {active_now}\n"
            f"Currently Waiting      : {waiting_now}\n\n"
            f"Served Breakdown by Service:\n{breakdown}"
        )
        messagebox.showinfo("Daily Branch Queue Report", report_text)

    def refresh_dashboard(self):
        for cid, ticket in self.bank.counters.items():
            if ticket:
                self.counter_labels[cid].config(
                    text=f"{ticket['token_id']}\n{ticket['name']}\n({ticket['customer_type']})",
                    fg="#DC2626"
                )
            else:
                self.counter_labels[cid].config(text="[AVAILABLE]", fg="#16A34A")

        for row in self.tree.get_children():
            self.tree.delete(row)

        ordered_queue = [entry[2] for entry in sorted(self.bank.waiting_queue)]
        self.queue_title.config(text=f"Waiting Queue ({len(ordered_queue)})")

        for idx, item in enumerate(ordered_queue, start=1):
            self.tree.insert(
                "",
                "end",
                values=(
                    idx,
                    item["token_id"],
                    item["name"],
                    item["customer_type"],
                    item["service"],
                    item["issued_at"].split(" ")[1]
                )
            )


if __name__ == "__main__":
    root = tk.Tk()
    app = BankQueueManagementGUI(root)
    root.mainloop()