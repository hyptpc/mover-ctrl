# web-app/app.py
import dash
import threading
import sys
import os

# Add the web-app directory to the Python path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

# Import functions from our separated files
from database import init_db
from streaming import register_streaming, camera_capture_thread
from layout import create_layout
from callbacks import register_callbacks
from camera_api import register_camera_api

# Initialize the Dash app
app = dash.Dash(__name__)
server = app.server # Get the underlying Flask server

# Set the layout
app.layout = create_layout()

# Register all callbacks
register_callbacks(app)

# Register the video streaming route
register_streaming(server)
register_camera_api(server)

# Run the app
if __name__ == '__main__':
    # Initialize database
    print("Initializing database...")
    init_db()
    
    # Start background camera thread
    print("Starting background camera thread...")
    cam_thread = threading.Thread(target=camera_capture_thread, daemon=True)
    cam_thread.start()
    
    print("Starting Dash server...")
    # use_reloader=False prevents camera/resource conflicts
    # threaded=True is NOT needed without the STOP button
    app.run(debug=True, host='0.0.0.0', use_reloader=False)
