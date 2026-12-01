import customtkinter as ctk
import tkinter as tk
from tkinter import messagebox, ttk
from PIL import Image
import cv2
import face_recognition
import os
import numpy as np
from datetime import datetime
import time
from scipy.spatial import distance as dist

from database import AttendanceDatabase

# --- LOAD ENVIRONMENT VARIABLES (.env) ---
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


# --- SAFE AUDIO HELPER (Cross-Platform) ---
def play_beep(freq, duration):
    try:
        import winsound
        winsound.Beep(freq, duration)
    except Exception:
        pass


# --- CONFIGURATION ---
ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")

# --- SETTINGS (Loaded dynamically from .env with safe defaults) ---
ADMIN_PIN = os.getenv("ADMIN_PIN", "1234")
CAMERA_INDEX = int(os.getenv("CAMERA_INDEX", "0"))
MIN_MINUTES_BEFORE_EXIT = float(os.getenv("MIN_MINUTES_BEFORE_EXIT", "1"))
EYE_ASPECT_RATIO_THRESHOLD = float(os.getenv("EYE_ASPECT_RATIO_THRESHOLD", "0.30"))
EYE_ASPECT_RATIO_CONSEC_FRAMES = int(os.getenv("EYE_ASPECT_RATIO_CONSEC_FRAMES", "2"))
FEEDBACK_DURATION = int(os.getenv("FEEDBACK_DURATION", "40"))
FRAME_PROCESS_INTERVAL = int(os.getenv("FRAME_PROCESS_INTERVAL", "2"))
DB_FILE = os.getenv("DB_FILE", "attendance.db")
CACHE_FILE = os.getenv("CACHE_FILE", "encodings_cache.pkl")
PUNCH_COOLDOWN_SECONDS = int(os.getenv("PUNCH_COOLDOWN_SECONDS", "8"))


class FaceAttendanceApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("Face Attendance System - Privacy & Liveness V2.2 (SQLite)")
        self.geometry("1100x720")

        # Cleanly release camera and close window on [X] button click
        self.protocol("WM_DELETE_WINDOW", self.close_app)

        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=0)
        self.grid_rowconfigure(0, weight=1)

        # --- LEFT FRAME: Camera ---
        self.camera_frame = ctk.CTkFrame(self, corner_radius=10)
        self.camera_frame.grid(row=0, column=0, padx=15, pady=15, sticky="nsew")

        self.cam_label = ctk.CTkLabel(self.camera_frame, text="")
        self.cam_label.pack(expand=True, fill="both", padx=10, pady=10)

        # --- RIGHT FRAME: Controls & Tabs ---
        self.control_frame = ctk.CTkFrame(self, width=350, corner_radius=10)
        self.control_frame.grid(row=0, column=1, padx=15, pady=15, sticky="nsew")

        # --- TABVIEW (Separates Attendance Mode and PIN-Protected Admin Panel) ---
        self.tabview = ctk.CTkTabview(self.control_frame, width=320, command=self.on_tab_change)
        self.tabview.pack(expand=True, fill="both", padx=10, pady=(10, 5))

        self.tab_attendance = self.tabview.add("📌 Attendance")
        self.tab_admin = self.tabview.add("🔒 Admin Panel")
        self.tabview.set("📌 Attendance")

        # ==========================================
        # TAB 1: ATTENDANCE MODE (Public / Kiosk UI)
        # ==========================================
        self.lbl_title = ctk.CTkLabel(
            self.tab_attendance,
            text="Secure Attendance",
            font=("Roboto", 20, "bold"),
            text_color="#00E676",
        )
        self.lbl_title.pack(pady=(12, 2))

        self.lbl_user_count = ctk.CTkLabel(
            self.tab_attendance,
            text="👥 Registered: Loading...",
            font=("Roboto", 13),
            text_color="#90CAF9",
        )
        self.lbl_user_count.pack(pady=2)

        self.lbl_instruction = ctk.CTkLabel(
            self.tab_attendance,
            text="ℹ Blink eyes to verify & mark attendance",
            font=("Roboto", 12),
            text_color="cyan",
        )
        self.lbl_instruction.pack(pady=4)

        self.divider = ctk.CTkFrame(self.tab_attendance, height=2, fg_color="gray")
        self.divider.pack(fill="x", padx=15, pady=8)

        self.status_label = ctk.CTkLabel(
            self.tab_attendance,
            text="Scanning...",
            font=("Roboto", 18, "bold"),
            text_color="yellow",
        )
        self.status_label.pack(pady=4)

        # Spacious live punch log feed (Records cannot be opened from here)
        self.log_box = ctk.CTkTextbox(self.tab_attendance, width=280, height=270)
        self.log_box.pack(pady=8, padx=5)
        self.log_box.configure(state="disabled")

        # ==========================================
        # TAB 2: ADMIN PANEL (PIN-Protected)
        # ==========================================
        self.is_admin_authenticated = False

        # --- Sub-frame 1: Locked State (PIN Prompt) ---
        self.frame_admin_locked = ctk.CTkFrame(self.tab_admin, fg_color="transparent")
        self.frame_admin_locked.pack(fill="both", expand=True, padx=5, pady=25)

        self.lbl_lock_icon = ctk.CTkLabel(
            self.frame_admin_locked,
            text="🔒",
            font=("Roboto", 42),
        )
        self.lbl_lock_icon.pack(pady=(15, 5))

        self.lbl_admin_auth = ctk.CTkLabel(
            self.frame_admin_locked,
            text="Admin Authorization",
            font=("Roboto", 18, "bold"),
            text_color="#64B5F6",
        )
        self.lbl_admin_auth.pack(pady=2)

        self.lbl_admin_desc = ctk.CTkLabel(
            self.frame_admin_locked,
            text="Enter Admin PIN to manage users\nand access attendance records.",
            font=("Roboto", 12),
            text_color="#B0BEC5",
        )
        self.lbl_admin_desc.pack(pady=6)

        self.entry_pin = ctk.CTkEntry(
            self.frame_admin_locked,
            placeholder_text="Enter PIN",
            show="*",
            width=220,
            justify="center",
            font=("Roboto", 14),
        )
        self.entry_pin.pack(pady=10)
        self.entry_pin.bind("<Return>", self.verify_admin_pin)

        self.btn_unlock = ctk.CTkButton(
            self.frame_admin_locked,
            text="🔓 Unlock Admin Panel",
            command=self.verify_admin_pin,
            fg_color="#1976D2",
            hover_color="#1565C0",
            width=220,
            height=34,
            font=("Roboto", 13, "bold"),
        )
        self.btn_unlock.pack(pady=5)

        self.lbl_pin_error = ctk.CTkLabel(
            self.frame_admin_locked,
            text="",
            text_color="#FF5252",
            font=("Roboto", 13),
        )
        self.lbl_pin_error.pack(pady=5)

        # --- Sub-frame 2: Unlocked State (Admin Dashboard) ---
        self.frame_admin_unlocked = ctk.CTkFrame(self.tab_admin, fg_color="transparent")

        self.lbl_admin_title = ctk.CTkLabel(
            self.frame_admin_unlocked,
            text="👑 Admin Dashboard",
            font=("Roboto", 18, "bold"),
            text_color="#00E676",
        )
        self.lbl_admin_title.pack(pady=(4, 1))

        self.lbl_reg_instruction = ctk.CTkLabel(
            self.frame_admin_unlocked,
            text="Enroll faces, manage users, or view SQLite records.",
            font=("Roboto", 11),
            text_color="#B0BEC5",
        )
        self.lbl_reg_instruction.pack(pady=2)

        self.divider_reg = ctk.CTkFrame(self.frame_admin_unlocked, height=2, fg_color="gray")
        self.divider_reg.pack(fill="x", padx=10, pady=5)

        self.lbl_name_tag = ctk.CTkLabel(self.frame_admin_unlocked, text="Full Name:", font=("Roboto", 12, "bold"), anchor="w")
        self.lbl_name_tag.pack(fill="x", padx=20, pady=(2, 0))

        self.entry_name = ctk.CTkEntry(self.frame_admin_unlocked, placeholder_text="Enter Name (e.g. John Doe)", width=250)
        self.entry_name.pack(pady=(0, 4))

        self.lbl_id_tag = ctk.CTkLabel(self.frame_admin_unlocked, text="Unique ID (Auto-Generated):", font=("Roboto", 12, "bold"), anchor="w")
        self.lbl_id_tag.pack(fill="x", padx=20, pady=(2, 0))

        self.entry_id = ctk.CTkEntry(self.frame_admin_unlocked, placeholder_text="Unique ID", width=250)
        self.entry_id.pack(pady=(0, 6))

        self.btn_capture = ctk.CTkButton(
            self.frame_admin_unlocked,
            text="📸 Save Face",
            command=self.register_new_face,
            fg_color="#388E3C",
            hover_color="#2E7D32",
            width=250,
            height=32,
            font=("Roboto", 13, "bold"),
        )
        self.btn_capture.pack(pady=4)

        self.reg_status_label = ctk.CTkLabel(
            self.frame_admin_unlocked,
            text="Ready to Enroll",
            font=("Roboto", 12, "bold"),
            text_color="gray",
        )
        self.reg_status_label.pack(pady=2)

        self.divider_admin2 = ctk.CTkFrame(self.frame_admin_unlocked, height=2, fg_color="gray")
        self.divider_admin2.pack(fill="x", padx=10, pady=5)

        # Protected View Attendance Records Button (In-App SQLite Table + CSV Export)
        self.btn_open_records = ctk.CTkButton(
            self.frame_admin_unlocked,
            text="📋 View Attendance Records",
            command=self.open_records_window,
            fg_color="#1976D2",
            hover_color="#1565C0",
            width=250,
            height=32,
            font=("Roboto", 12, "bold"),
        )
        self.btn_open_records.pack(pady=3)

        # Protected Manage Users Button
        self.btn_manage_users = ctk.CTkButton(
            self.frame_admin_unlocked,
            text="👥 Manage Registered Users",
            command=self.open_manage_users_window,
            fg_color="#6A1B9A",
            hover_color="#4A148C",
            width=250,
            height=30,
            font=("Roboto", 12, "bold"),
        )
        self.btn_manage_users.pack(pady=3)

        # Lock & Return to Attendance
        self.btn_lock_admin = ctk.CTkButton(
            self.frame_admin_unlocked,
            text="🔒 Lock & Back to Attendance",
            command=self.lock_and_return_attendance,
            fg_color="#455A64",
            hover_color="#37474F",
            width=250,
            height=30,
        )
        self.btn_lock_admin.pack(pady=3)

        # Bottom Exit Button (Always accessible)
        self.btn_quit = ctk.CTkButton(
            self.control_frame,
            text="Exit App",
            command=self.close_app,
            fg_color="#D32F2F",
            hover_color="#B71C1C",
            width=220,
        )
        self.btn_quit.pack(side="bottom", pady=10)

        # --- BACKEND STATE & SQLITE DB ---
        self.path = "images"
        self.screenshot_path = "screenshots"
        self.db = AttendanceDatabase(DB_FILE)
        self.knownEncodings = []
        self.user_records = []  # List of (uid, name) aligned with knownEncodings

        # Per-user liveness and cooldown tracking (keyed by uid)
        self.user_blink_counter = {}
        self.user_liveness_verified = set()
        self.last_punch_time = {}

        # Rendering & performance optimization state
        self.frame_count = 0
        self.cached_face_data = []  # Stores (x1, y1, x2, y2, is_verified, disp_name)

        # Variables for Live Feedback Overlay
        self.feedback_text = ""
        self.feedback_timer = 0
        self.feedback_color = (0, 200, 0)
        self.current_frame = None

        self.ensure_directory()
        self.initialize_database_and_encodings()

        self.cap = cv2.VideoCapture(CAMERA_INDEX)
        self.update_camera()

    def ensure_directory(self):
        if not os.path.exists(self.path):
            os.makedirs(self.path)
        if not os.path.exists(self.screenshot_path):
            os.makedirs(self.screenshot_path)

    def initialize_database_and_encodings(self):
        """Sync offline images/ and migrate legacy attendance.csv into SQLite, then load encodings."""
        self.status_label.configure(text="Loading SQLite DB...")
        self.update()

        self.db.sync_images_folder(self.path, legacy_cache_file=CACHE_FILE)
        self.db.migrate_from_csv("attendance.csv")
        self.refresh_in_memory_users()

        self.status_label.configure(text="System Ready", text_color="cyan")

    def refresh_in_memory_users(self):
        """Reload known face encodings and metadata directly from SQLite."""
        users = self.db.get_all_users()
        self.knownEncodings = [u["encoding"] for u in users]
        self.user_records = [(u["uid"], u["name"]) for u in users]
        self.lbl_user_count.configure(text=f"👥 Registered: {len(self.user_records)} Users")
        self.auto_fill_next_id()

    def auto_fill_next_id(self):
        """Pre-fill entry_id with next sequential ID from SQLite."""
        next_id = self.db.get_next_unique_id()
        self.entry_id.delete(0, "end")
        self.entry_id.insert(0, str(next_id))

    def on_tab_change(self):
        """Automatically lock admin panel when switching away to protect data."""
        current = self.tabview.get()
        if current == "📌 Attendance":
            self.lock_admin()

    def verify_admin_pin(self, event=None):
        """Verify the entered PIN and unlock the admin panel."""
        entered_pin = self.entry_pin.get().strip()
        if entered_pin == ADMIN_PIN:
            self.is_admin_authenticated = True
            self.lbl_pin_error.configure(text="")
            self.entry_pin.delete(0, "end")
            self.frame_admin_locked.pack_forget()
            self.frame_admin_unlocked.pack(fill="both", expand=True, padx=5, pady=5)
            self.auto_fill_next_id()
            play_beep(1500, 150)
        else:
            self.lbl_pin_error.configure(text="⚠ Incorrect PIN! Access Denied")
            self.entry_pin.delete(0, "end")
            play_beep(500, 300)

    def lock_admin(self):
        """Lock the admin panel and hide sensitive controls."""
        self.is_admin_authenticated = False
        self.frame_admin_unlocked.pack_forget()
        self.frame_admin_locked.pack(fill="both", expand=True, padx=5, pady=25)
        self.entry_pin.delete(0, "end")
        self.lbl_pin_error.configure(text="")

    def lock_and_return_attendance(self):
        """Lock admin panel and switch back to attendance mode."""
        self.lock_admin()
        self.tabview.set("📌 Attendance")

    def register_new_face(self):
        if not self.is_admin_authenticated:
            messagebox.showerror("Access Denied", "Admin authorization required to enroll users!")
            return

        name = self.entry_name.get().strip()
        uid = self.entry_id.get().strip()

        if not name:
            self.reg_status_label.configure(text="⚠ Name is Required!", text_color="orange")
            return

        if not uid:
            uid = str(self.db.get_next_unique_id())

        if self.db.user_exists(uid):
            self.reg_status_label.configure(text=f"⚠ ID {uid} Already Exists!", text_color="orange")
            return

        if self.current_frame is None:
            self.reg_status_label.configure(text="⚠ Camera not ready!", text_color="red")
            return

        clean_name = name.replace(" ", "_")
        file_path = os.path.join(self.path, f"{clean_name}-{uid}.jpg")

        cv2.imwrite(file_path, self.current_frame)
        img_rgb = cv2.cvtColor(self.current_frame, cv2.COLOR_BGR2RGB)
        try:
            encodes = face_recognition.face_encodings(img_rgb)
            if len(encodes) == 0:
                raise IndexError("No face found")

            new_encode = encodes[0]
            mtime = os.path.getmtime(file_path)
            self.db.add_user(uid, name, new_encode, image_path=file_path, image_mtime=mtime)
            self.refresh_in_memory_users()

            self.reg_status_label.configure(text=f"✔ Saved: {name} ({uid})", text_color="#00E676")
            self.status_label.configure(text=f"✔ Enrolled: {name}", text_color="#00E676")
            self.entry_name.delete(0, "end")
            play_beep(2000, 200)
        except IndexError:
            if os.path.exists(file_path):
                os.remove(file_path)
            self.reg_status_label.configure(text="⚠ Face Not Clear", text_color="red")

    def process_attendance(self, uid, name, frame_to_save):
        # Cooldown check: ignore rapid repeated attempts within cooldown seconds
        now_time = time.time()
        last_punch = self.last_punch_time.get(uid, 0)
        if now_time - last_punch < PUNCH_COOLDOWN_SECONDS:
            return

        result = self.db.record_punch(uid, name, min_minutes_before_exit=MIN_MINUTES_BEFORE_EXIT)
        action = result["action"]
        dt_string = result["time_str"]

        if action == "too_soon":
            self.status_label.configure(text=f"⚠ Just Entered: {name}", text_color="orange")
            return
        if action == "already_complete":
            self.status_label.configure(text=f"✔ Attendance Complete: {name}", text_color="cyan")
            return

        if action == "entry":
            status_msg = f"Entry: {name} ({uid})"
            color = "#00E676"
            sound_freq = 1500
            self.feedback_color = (0, 200, 0)
        else:
            status_msg = f"Exit: {name} ({uid})"
            color = "#FF5252"
            sound_freq = 1000
            self.feedback_color = (0, 0, 255)

        self.last_punch_time[uid] = now_time
        self.log_msg(f"{status_msg} ({dt_string})")
        self.status_label.configure(text=status_msg, text_color=color)

        # --- LIVE FEEDBACK & SCREENSHOT PROOF ---
        self.feedback_text = f"NAME: {name} | ID: {uid} | TIME: {dt_string}"
        self.feedback_timer = FEEDBACK_DURATION

        clean_name = name.replace(" ", "_")
        shot_name = os.path.join(
            self.screenshot_path, f"{clean_name}_{uid}_{dt_string.replace(':', '-')}.jpg"
        )

        final_img = frame_to_save.copy()
        h, w, _ = final_img.shape
        cv2.rectangle(final_img, (0, h - 60), (w, h), self.feedback_color, cv2.FILLED)
        cv2.putText(
            final_img,
            self.feedback_text,
            (20, h - 20),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (255, 255, 255),
            2,
        )

        cv2.imwrite(shot_name, final_img)
        play_beep(sound_freq, 200)

    def log_msg(self, msg):
        self.log_box.configure(state="normal")
        self.log_box.insert("0.0", msg + "\n")
        self.log_box.configure(state="disabled")

    def open_records_window(self):
        """Open an in-app SQLite Attendance Records Viewer with search, filter, and CSV export."""
        if not self.is_admin_authenticated:
            messagebox.showerror("Access Denied", "Admin authorization required to view records!")
            return

        win = ctk.CTkToplevel(self)
        win.title("Attendance Records (SQLite Database)")
        win.geometry("760x500")
        win.grab_set()

        # Top Filter & Action Bar
        top_bar = ctk.CTkFrame(win)
        top_bar.pack(fill="x", padx=12, pady=10)

        search_entry = ctk.CTkEntry(top_bar, placeholder_text="Search Name or ID...", width=220)
        search_entry.pack(side="left", padx=8, pady=8)

        today_var = tk.BooleanVar(value=False)
        chk_today = ctk.CTkCheckBox(top_bar, text="Today Only", variable=today_var)
        chk_today.pack(side="left", padx=8)

        # Dark-styled Treeview
        table_frame = ctk.CTkFrame(win)
        table_frame.pack(fill="both", expand=True, padx=12, pady=(0, 10))

        style = ttk.Style()
        style.theme_use("default")
        style.configure(
            "Dark.Treeview",
            background="#2b2b2b",
            foreground="white",
            fieldbackground="#2b2b2b",
            rowheight=28,
            borderwidth=0,
        )
        style.configure(
            "Dark.Treeview.Heading",
            background="#1f538d",
            foreground="white",
            font=("Roboto", 11, "bold"),
        )
        style.map("Dark.Treeview", background=[("selected", "#1976D2")])

        columns = ("Name", "ID", "Date", "Entry Time", "Exit Time")
        tree = ttk.Treeview(table_frame, columns=columns, show="headings", style="Dark.Treeview")
        for col in columns:
            tree.heading(col, text=col)
            tree.column(col, anchor="center", width=130)
        tree.column("Name", width=180)

        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scrollbar.set)
        tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        lbl_count = ctk.CTkLabel(win, text="", font=("Roboto", 12), text_color="#90CAF9")
        lbl_count.pack(pady=(0, 6))

        def load_rows(*_args):
            for item in tree.get_children():
                tree.delete(item)
            date_filter = datetime.now().strftime("%d-%m-%Y") if today_var.get() else None
            records = self.db.get_attendance_records(
                date_filter=date_filter, search_query=search_entry.get()
            )
            for rec in records:
                tree.insert(
                    "",
                    "end",
                    values=(
                        rec["name"],
                        rec["uid"],
                        rec["date"],
                        rec["entry_time"],
                        rec["exit_time"] or "-",
                    ),
                )
            lbl_count.configure(text=f"Showing {len(records)} record(s)")

        def export_and_open_csv():
            try:
                count = self.db.export_to_csv("attendance.csv")
                messagebox.showinfo("Exported", f"Exported {count} record(s) to attendance.csv")
                os.startfile("attendance.csv")
            except PermissionError:
                messagebox.showerror("File Locked", "Close attendance.csv in Excel before exporting!")
            except Exception as exc:
                messagebox.showerror("Export Error", f"Could not export CSV: {exc}")

        chk_today.configure(command=load_rows)
        search_entry.bind("<KeyRelease>", load_rows)

        btn_refresh = ctk.CTkButton(top_bar, text="🔄 Refresh", width=90, command=load_rows)
        btn_refresh.pack(side="left", padx=6)

        btn_export = ctk.CTkButton(
            top_bar,
            text="📥 Export CSV",
            width=120,
            fg_color="#388E3C",
            hover_color="#2E7D32",
            command=export_and_open_csv,
        )
        btn_export.pack(side="right", padx=8)

        load_rows()

    def open_manage_users_window(self):
        """Open an in-app User Manager to view or delete registered users from SQLite."""
        if not self.is_admin_authenticated:
            messagebox.showerror("Access Denied", "Admin authorization required to manage users!")
            return

        win = ctk.CTkToplevel(self)
        win.title("Manage Registered Users (SQLite)")
        win.geometry("520x420")
        win.grab_set()

        lbl_header = ctk.CTkLabel(
            win,
            text="Registered Users",
            font=("Roboto", 17, "bold"),
            text_color="#64B5F6",
        )
        lbl_header.pack(pady=10)

        scroll_frame = ctk.CTkScrollableFrame(win, width=470, height=310)
        scroll_frame.pack(fill="both", expand=True, padx=15, pady=(0, 15))

        def render_users():
            for widget in scroll_frame.winfo_children():
                widget.destroy()

            users = self.db.get_all_users()
            if not users:
                ctk.CTkLabel(scroll_frame, text="No users registered yet.", text_color="gray").pack(pady=20)
                return

            for user in users:
                row_frame = ctk.CTkFrame(scroll_frame)
                row_frame.pack(fill="x", pady=4, padx=4)

                info_text = f"{user['name']}  (ID: {user['uid']})"
                ctk.CTkLabel(row_frame, text=info_text, font=("Roboto", 13, "bold"), anchor="w").pack(
                    side="left", padx=10, pady=8
                )

                def make_delete_handler(target_uid=user["uid"], target_name=user["name"]):
                    def handle_delete():
                        if messagebox.askyesno(
                            "Confirm Delete",
                            f"Delete user '{target_name}' (ID: {target_uid}) from database?",
                            parent=win,
                        ):
                            self.db.delete_user(target_uid, remove_image_file=True)
                            self.refresh_in_memory_users()
                            render_users()

                    return handle_delete

                ctk.CTkButton(
                    row_frame,
                    text="🗑 Delete",
                    width=80,
                    fg_color="#D32F2F",
                    hover_color="#B71C1C",
                    command=make_delete_handler(),
                ).pack(side="right", padx=8, pady=6)

        render_users()

    def eye_aspect_ratio(self, eye):
        A = dist.euclidean(eye[1], eye[5])
        B = dist.euclidean(eye[2], eye[4])
        C = dist.euclidean(eye[0], eye[3])
        ear = (A + B) / (2.0 * C)
        return ear

    def update_camera(self):
        ret, frame = self.cap.read()
        if ret:
            self.current_frame = frame
            self.frame_count += 1
            current_tab = self.tabview.get()

            # --- MODE 1: ADMIN PANEL TAB (Preview alignment only when authenticated) ---
            if current_tab == "🔒 Admin Panel" and self.is_admin_authenticated:
                if self.frame_count % FRAME_PROCESS_INTERVAL == 0:
                    imgS = cv2.resize(frame, (0, 0), fx=0.25, fy=0.25)
                    imgS = cv2.cvtColor(imgS, cv2.COLOR_BGR2RGB)
                    facesCurFrame = face_recognition.face_locations(imgS)
                    new_cached_faces = []
                    for faceLoc in facesCurFrame:
                        y1, x2, y2, x1 = faceLoc
                        new_cached_faces.append((x1 * 4, y1 * 4, x2 * 4, y2 * 4, True, "Ready to Save"))
                    self.cached_face_data = new_cached_faces
                    if facesCurFrame:
                        self.reg_status_label.configure(text="✔ Face Detected - Click Save Face", text_color="#00E676")
                    else:
                        self.reg_status_label.configure(text="⚠ No Face Detected - Center Face", text_color="orange")

            # --- MODE 2: ATTENDANCE TAB (Privacy Mode + Liveness + Attendance) ---
            else:
                if self.frame_count % FRAME_PROCESS_INTERVAL == 0:
                    imgS = cv2.resize(frame, (0, 0), fx=0.25, fy=0.25)
                    imgS = cv2.cvtColor(imgS, cv2.COLOR_BGR2RGB)

                    facesCurFrame = face_recognition.face_locations(imgS)

                    if facesCurFrame:
                        face_landmarks_list = face_recognition.face_landmarks(imgS, face_locations=facesCurFrame)
                        encodesCurFrame = face_recognition.face_encodings(imgS, facesCurFrame)

                        new_cached_faces = []

                        for i, (encodeFace, faceLoc) in enumerate(zip(encodesCurFrame, facesCurFrame)):
                            y1, x2, y2, x1 = faceLoc
                            y1, x2, y2, x1 = y1 * 4, x2 * 4, y2 * 4, x1 * 4

                            # Calculate EAR specifically for this individual face
                            face_landmarks = face_landmarks_list[i]
                            leftEye = face_landmarks["left_eye"]
                            rightEye = face_landmarks["right_eye"]
                            leftEAR = self.eye_aspect_ratio(leftEye)
                            rightEAR = self.eye_aspect_ratio(rightEye)
                            avgEAR = (leftEAR + rightEAR) / 2.0

                            matches = face_recognition.compare_faces(self.knownEncodings, encodeFace)
                            faceDis = face_recognition.face_distance(self.knownEncodings, encodeFace)

                            if len(faceDis) > 0 and matches:
                                matchIndex = np.argmin(faceDis)
                                if matches[matchIndex]:
                                    uid, name = self.user_records[matchIndex]
                                    disp_name = f"{name.upper()} ({uid})"

                                    # Track blink per individual person (Anti-Spoofing fix)
                                    if avgEAR < EYE_ASPECT_RATIO_THRESHOLD:
                                        self.user_blink_counter[uid] = self.user_blink_counter.get(uid, 0) + 1
                                    else:
                                        if self.user_blink_counter.get(uid, 0) >= EYE_ASPECT_RATIO_CONSEC_FRAMES:
                                            self.user_liveness_verified.add(uid)
                                        self.user_blink_counter[uid] = 0

                                    # Verified Real Person
                                    if uid in self.user_liveness_verified:
                                        new_cached_faces.append((x1, y1, x2, y2, True, disp_name))
                                        self.process_attendance(uid, name, frame)
                                        self.user_liveness_verified.discard(uid)
                                    else:
                                        # Locked Privacy Mode: Red box, Name & ID hidden
                                        new_cached_faces.append((x1, y1, x2, y2, False, ""))
                                        self.status_label.configure(text="Waiting for Blink...", text_color="orange")
                                else:
                                    new_cached_faces.append((x1, y1, x2, y2, False, ""))
                            else:
                                new_cached_faces.append((x1, y1, x2, y2, False, ""))

                        self.cached_face_data = new_cached_faces
                    else:
                        self.cached_face_data = []
                        self.status_label.configure(text="Scanning...", text_color="yellow")

            # --- RENDER DETECTIONS ONTO FRAME ---
            for (x1, y1, x2, y2, is_verified, disp_name) in self.cached_face_data:
                if current_tab == "🔒 Admin Panel":
                    if self.is_admin_authenticated:
                        cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 230, 118), 2)
                        cv2.putText(frame, disp_name, (x1 + 6, y2 - 8), cv2.FONT_HERSHEY_COMPLEX, 0.7, (255, 255, 255), 2)
                else:
                    if is_verified:
                        # Verified: Green box + Name
                        cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2)
                        cv2.putText(frame, disp_name, (x1 + 6, y2 - 8), cv2.FONT_HERSHEY_COMPLEX, 0.75, (255, 255, 255), 2)
                    else:
                        # Locked: Red box only, No text shown
                        cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 0, 255), 2)

            # --- RENDER FEEDBACK BANNER (IF ACTIVE) ---
            if self.feedback_timer > 0:
                h, w, _ = frame.shape
                cv2.rectangle(frame, (0, h - 60), (w, h), self.feedback_color, cv2.FILLED)
                cv2.putText(frame, self.feedback_text, (20, h - 20), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
                self.feedback_timer -= 1

            # Convert OpenCV BGR to Tkinter Image
            img = cv2.cvtColor(frame, cv2.COLOR_BGR2RGBA)
            img_pil = Image.fromarray(img)
            ctk_img = ctk.CTkImage(light_image=img_pil, dark_image=img_pil, size=(640, 480))
            self.cam_label.configure(image=ctk_img)
            self.cam_label.image = ctk_img

        self.after(10, self.update_camera)

    def close_app(self):
        """Safely release webcam and destroy window without hanging."""
        try:
            if hasattr(self, "cap") and self.cap.isOpened():
                self.cap.release()
        except Exception:
            pass
        self.destroy()


if __name__ == "__main__":
    app = FaceAttendanceApp()
    app.mainloop()
