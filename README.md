![Gopal_101_11-36-59](https://github.com/user-attachments/assets/f8d447db-2d47-4c8f-baa8-0866c69acecf)
# 📸 Smart Face Attendance System (Privacy-First V2.2 - SQLite)

![Python](https://img.shields.io/badge/Python-3.10%2B-blue) ![License](https://img.shields.io/badge/License-MIT-green) ![Status](https://img.shields.io/badge/Status-Completed-brightgreen)

**An advanced AI-based desktop application for contactless biometric attendance. It features "Privacy Mode" (Hidden Identity), real-time Liveness Detection (Anti-Spoofing), SQLite database storage, in-app records viewer & user management, smooth 30+ FPS camera feed, and Auto-Generated Unique ID support.**

---

## 📖 About The Project

This project resolves major security and privacy flaws found in traditional face recognition systems.
1.  **🔒 Privacy First:** User identity (Name/ID) remains **HIDDEN** (Red Box) until the user is verified.
2.  **🛡️ Anti-Spoofing (Per-User Isolation):** Prevents attendance via photos/videos using **Individual Eye Blink Verification** (eliminating multi-person spoofing flaws).
3.  **💾 SQLite Database + Auto-Migration:** Stores registered users, 128-d face encodings, and daily attendance logs in `attendance.db` with zero Excel file-lock crashes and instant startup.
4.  **⚡ Smooth 30+ FPS Camera:** Uses 2-frame AI processing intervals for a smooth webcam experience.
5.  **🆔 Auto-Generated Unique IDs:** Automatically assigns sequential Unique IDs and seamlessly handles multi-word/hyphenated names.

The system automatically logs **Entry & Exit Time** in SQLite (with one-click CSV export for Excel) and captures a proof screenshot upon successful verification.

---

## ✨ Key Features

* **Privacy Mode:** The interface shows a red locked bounding box with no name until the user passes the eye-blink liveness check.
* **Per-Face Liveness Verification:** Isolated liveness tracking so static photos held alongside real people cannot trick the system.
* **SQLite Backend & In-App Viewer:** View, search, and filter attendance records directly inside the app (`Today Only`, search by Name/ID) and export to CSV anytime.
* **User Management:** View and delete registered users directly from the PIN-protected Admin Panel.
* **Live Feedback Banner:** Displays `Name | ID | Time` on a green banner instantly after verification.
* **Auto-Screenshot Proof:** Saves a proof-of-attendance image with embedded timestamped banner in the `screenshots` folder.
* **Smart Logging & Cooldown:** Prevents spam entries (minimum 1-minute interval between Entry/Exit, with 8-second punch debouncing).
* **Admin PIN Security:** Protects user enrollment, user management, and attendance records behind an Admin PIN configured in `.env` (Default: `1234`).
* **Modern UI:** Built with **CustomTkinter** with clean Tabview navigation and clean window exit handling.

---

## 📸 Screenshots

| Privacy Mode (Locked) | Verified Mode (Unlocked) |
| :---: | :---: |
| ![Locked Mode](screenshots/locked.png) | ![Verified Mode](screenshots/verified.jpg) |

*(Note: Ensure you have `locked.png` and `verified.jpg` in your screenshots folder)*

---

## ⚙️ Tech Stack

* **Language:** Python 3.x
* **GUI:** CustomTkinter & Tkinter Treeview
* **Database:** SQLite (`sqlite3`)
* **Core AI:** OpenCV, face_recognition (dlib), NumPy
* **Math/Logic:** Scipy (Euclidean distance for Blink Detection)
* **Utilities:** Winsound (Audio feedback), Pillow (PIL), python-dotenv

---

## 🚀 Getting Started

### Prerequisites
* Python 3.10 or higher.
* Visual Studio Build Tools (for dlib installation).

### Installation

1.  **Clone the Repository**
    ```bash
    git clone [https://github.com/Gopalraj248/Smart-Face-Attendance-System.git](https://github.com/Gopalraj248/Smart-Face-Attendance-System.git)
    cd Smart-Face-Attendance-System
    ```

2.  **Create Virtual Environment**
    ```bash
    python -m venv venv
    # Windows:
    venv\Scripts\activate
    ```

3.  **Install Dependencies**
    ```bash
    pip install -r requirements.txt
    ```

4.  **Configure Environment (.env)**
    ```bash
    # Windows:
    copy .env.example .env
    ```
    *Open `.env` and configure your `ADMIN_PIN` (default: 1234), `CAMERA_INDEX` (default: 0), etc.*

---

## 💡 How to Use

1.  **Run the App:**
    ```bash
    python main.py
    ```

2.  **Register / Manage Users (Admin Panel):**
    * Switch to the **"🔒 Admin Panel"** tab and unlock with your Admin PIN (from `.env`, default `1234`).
    * Enter **Name** (Unique ID is auto-generated) and click **"📸 Save Face"**.
    * Use **"📋 View Attendance Records"** to search/filter logs or export to CSV, and **"👥 Manage Registered Users"** to remove users.

3.  **Mark Attendance:**
    * Stand in front of the camera. You will see a **RED BOX** (Locked).
    * **Blink your eyes** to verify liveness.
    * The box turns **GREEN**, and your Name/ID is revealed.
    * Attendance is saved in `attendance.db` (SQLite).

---

## 📂 Project Structure

```text
├── images/                # Registered face photos
├── screenshots/           # Auto-saved proof of attendance
├── main.py                # Main GUI & camera application
├── database.py            # SQLite database manager & CSV migration/export
├── attendance.db          # SQLite database (Auto-generated)
├── .env.example           # Environment variable template
├── requirements.txt       # Dependencies list
└── README.md              # Documentation
```
