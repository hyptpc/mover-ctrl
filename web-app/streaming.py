# web-app/streaming.py
import cv2
import threading
import time
from flask import Response
from config import frame_lock, WEBCAM_INDEX, zoom_lock 
import config 
from camera_api import publish_raw_frame

def camera_capture_thread():
    """
    Reads from the camera, applies zoom (with offsets),
    and updates config.global_frame.
    """
    print(f"Camera thread starting... opening camera (index {WEBCAM_INDEX}).")
    camera = cv2.VideoCapture(WEBCAM_INDEX) 
    
    camera.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
    
    if not camera.isOpened():
        print(f"CAMERA THREAD ERROR: Could not open webcam (index {WEBCAM_INDEX}). Thread exiting.")
        return 
    
    width = camera.get(cv2.CAP_PROP_FRAME_WIDTH)
    height = camera.get(cv2.CAP_PROP_FRAME_HEIGHT)
    print(f"Camera thread: camera opened successfully. Resolution set to: {width}x{height}")
    
    success, frame = camera.read()
    if not success:
        print("Camera thread: Error, failed to read initial frame. Thread exiting.")
        camera.release()
        return
    
    h, w, _ = frame.shape

    with config.camera_lock:
        config.global_camera = camera
    print("Camera thread: Camera object is now global.")

    while True:
        started = time.monotonic()
        success, frame = camera.read()
        if not success:
            print("Camera thread: Error, failed to read frame.")
            time.sleep(1) 
            continue
        
        publish_raw_frame(frame, started)

        current_zoom = 1.0
        pan_offset = 0.0
        tilt_offset = 0.0
        
        with zoom_lock:
            current_zoom = config.global_zoom_level
            pan_offset = config.global_pan_offset
            tilt_offset = config.global_tilt_offset

        if current_zoom > 1.0:
            new_w = int(w / current_zoom)
            new_h = int(h / current_zoom)
            max_pan_pixels = (w - new_w) / 2
            max_tilt_pixels = (h - new_h) / 2
            center_x = (w / 2) + (pan_offset * max_pan_pixels)
            center_y = (h / 2) + (tilt_offset * max_tilt_pixels)
            x1 = int(center_x - new_w / 2)
            y1 = int(center_y - new_h / 2)
            if x1 < 0: x1 = 0
            if x1 + new_w > w: x1 = w - new_w
            if y1 < 0: y1 = 0
            if y1 + new_h > h: y1 = h - new_h
            x2 = x1 + new_w
            y2 = y1 + new_h
            cropped_frame = frame[y1:y2, x1:x2]
            frame = cv2.resize(cropped_frame, (w, h), interpolation=cv2.INTER_LINEAR)
            
        with frame_lock:
            config.global_frame = frame.copy()
        
        time.sleep(0.05)
    
    print("Camera thread: Releasing camera.")
    with config.camera_lock:
        config.global_camera = None
    camera.release()


def gen_frames():  
    """
    Generator that reads from the global frame buffer
    and streams to an individual client.
    """
    print("Streamer: New client connected.")
    
    while True:
        current_frame = None
        with frame_lock:
            if config.global_frame is not None:
                current_frame = config.global_frame.copy()
        
        if current_frame is None:
            time.sleep(0.1); continue
            
        ret, buffer = cv2.imencode('.jpg', current_frame)
        if not ret: continue
        frame_bytes = buffer.tobytes()
        
        try:
            yield (b'--frame\r\n'
                   b'Content-Type: image/jpeg\r\n\r\n' + frame_bytes + b'\r\n')
        except Exception as e:
            print(f"Streamer: Client disconnected or error: {e}")
            break
            
        time.sleep(0.1)
    
    print("Streamer: Client disconnected.")

def register_streaming(server):
    """Registers the /video_feed route with the Flask server."""
    @server.route('/video_feed')
    def video_feed():
        return Response(gen_frames(),
                        mimetype='multipart/x-mixed-replace; boundary=frame')
