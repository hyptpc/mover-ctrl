# web-app/config.py
import os
import threading
from dotenv import load_dotenv

# Load .env file from the parent directory
APP_DIRECTORY = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(APP_DIRECTORY) 
load_dotenv(os.path.join(PROJECT_ROOT, ".env")) # Load .env from root

# --- Script Path (Fixed) ---
MOVER_SCRIPT = os.path.join(PROJECT_ROOT, "mover-ctrl.py")

# Stage position offset file (managed by mover-ctrl.py; status reads must not rewrite it)
OFFSET_TXT = os.path.join(PROJECT_ROOT, "offset.txt")

# --- Database Path (Configurable) ---
DATABASE_NAME = os.environ.get("DATABASE_NAME", "mover_dashboard.db")

if os.path.isabs(DATABASE_NAME):
    DB_FILE = DATABASE_NAME
else:
    DB_FILE = os.path.join(PROJECT_ROOT, DATABASE_NAME)

print(f"Using Database File at: {DB_FILE}") # Log DB path on startup

# --- Webcam Index (Configurable) ---
WEBCAM_INDEX = int(os.environ.get("WEBCAM_INDEX", 0))

# --- Error Keywords (Fixed) ---
ERROR_KEYWORDS = ["error", "fail", "failed", "traceback", "exception", "can't"]

# --- Shared Global Variables (Fixed) ---
frame_lock = threading.Lock()
global_frame = None

# For stdout logging
stdout_lock = threading.Lock()
global_last_stdout = "No commands run yet."

# For camera zoom
zoom_lock = threading.Lock()
global_zoom_level = 1.0 
global_pan_offset = 0.0
global_tilt_offset = 0.0

# For sharing the camera device object
camera_lock = threading.Lock()
global_camera = None # The cv2.VideoCapture object
