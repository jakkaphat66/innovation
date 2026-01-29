from flask import Flask, render_template, Response, jsonify
import cv2
import threading
import time
import numpy as np
import mediapipe as mp

# Use current directory for templates and static files
app = Flask(__name__, static_folder='.', static_url_path='', template_folder='.')

# ---------- Camera ----------
def open_camera():
    # Try DirectShow first (better for Windows)
    cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
    if cap.isOpened():
        return cap
    
    # Fallback to default
    cap = cv2.VideoCapture(0)
    if cap.isOpened():
        return cap
        
    return None

cap = open_camera()
if cap:
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
    cap.set(cv2.CAP_PROP_FPS, 30)

# Initialize with a black frame to prevent stream hanging
latest_frame = np.zeros((720, 1280, 3), dtype=np.uint8)

# Try to read the first frame immediately to avoid black screen on startup
if cap and cap.isOpened():
    ret, frame = cap.read()
    if ret:
        latest_frame = frame

# ---------- AI (MediaPipe Pose) ----------
# Import solution properly
import mediapipe as mp
mp_pose = mp.solutions.pose
mp_drawing = mp.solutions.drawing_utils
mp_drawing_styles = mp.solutions.drawing_styles

pose = mp_pose.Pose(
    min_detection_confidence=0.5,
    min_tracking_confidence=0.5,
    model_complexity=1 # 0=Lite, 1=Full, 2=Heavy
)

lock = threading.Lock()
current_status = "normal"  # Global status for API

# ---------- Fall Detection Logic (Pose-based) ----------
def detect_fall_pose(landmarks):
    # Extract key landmarks
    nose = landmarks[mp_pose.PoseLandmark.NOSE.value]
    left_shoulder = landmarks[mp_pose.PoseLandmark.LEFT_SHOULDER.value]
    right_shoulder = landmarks[mp_pose.PoseLandmark.RIGHT_SHOULDER.value]
    left_hip = landmarks[mp_pose.PoseLandmark.LEFT_HIP.value]
    right_hip = landmarks[mp_pose.PoseLandmark.RIGHT_HIP.value]
    left_ankle = landmarks[mp_pose.PoseLandmark.LEFT_ANKLE.value]
    right_ankle = landmarks[mp_pose.PoseLandmark.RIGHT_ANKLE.value]
    
    # Calculate midpoints
    shoulder_y = (left_shoulder.y + right_shoulder.y) / 2
    hip_y = (left_hip.y + right_hip.y) / 2
    ankle_y = (left_ankle.y + right_ankle.y) / 2
    
    # Heuristic 1: Horizontal Body Alignment
    # Compare shoulder-hip vertical distance vs shoulder-shoulder horizontal distance
    # If vertical distance is small compared to horizontal width, person is likely lying down
    
    body_height = abs(shoulder_y - hip_y)
    body_width = abs(left_shoulder.x - right_shoulder.x)
    
    if body_height < body_width * 0.8: # Threshold for "lying down"
        return True
        
    # Heuristic 2: Head below Hips (Inverted)
    if nose.y > hip_y:
        return True
        
    return False

# ---------- Camera Thread ----------
def camera_loop():
    global latest_frame, current_status
    
    while True:
        ret = False
        frame = None
        
        try:
            if cap and cap.isOpened():
                ret, frame = cap.read()
        except Exception as e:
            print(f"Camera error: {e}")
            ret = False
            
        if not ret:
            # Simulation Mode: Create a dynamic frame so the user sees the system is alive
            frame = np.zeros((720, 1280, 3), dtype=np.uint8)
            cv2.putText(frame, "NO CAMERA SIGNAL", (380, 360), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (0, 0, 255), 3)
            time.sleep(0.03) # ~30 FPS
            with lock:
                latest_frame = frame
            continue

        # ---------- Advanced Processing (MediaPipe Pose) ----------
        # Convert to RGB (MediaPipe requires RGB)
        image_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        image_rgb.flags.writeable = False
        
        results = pose.process(image_rgb)
        
        display_status = "NORMAL"
        color = (0, 255, 0)
        detected_fall = False
        
        if results.pose_landmarks:
            # 1. Draw Stickman (Skeleton)
            mp_drawing.draw_landmarks(
                frame,
                results.pose_landmarks,
                mp_pose.POSE_CONNECTIONS,
                landmark_drawing_spec=mp_drawing_styles.get_default_pose_landmarks_style()
            )
            
            # 2. Check for Fall
            if detect_fall_pose(results.pose_landmarks.landmark):
                detected_fall = True
                display_status = "FALL DETECTED!"
                color = (0, 0, 255)
                
                # Draw a bounding box around the pose for emphasis
                h, w, c = frame.shape
                x_min = int(min([lm.x for lm in results.pose_landmarks.landmark]) * w)
                x_max = int(max([lm.x for lm in results.pose_landmarks.landmark]) * w)
                y_min = int(min([lm.y for lm in results.pose_landmarks.landmark]) * h)
                y_max = int(max([lm.y for lm in results.pose_landmarks.landmark]) * h)
                
                cv2.rectangle(frame, (x_min, y_min), (x_max, y_max), color, 3)

        # Update global status
        current_status = "danger" if detected_fall else "normal"

        cv2.putText(
            frame,
            display_status,
            (40, 80),
            cv2.FONT_HERSHEY_SIMPLEX,
            2,
            color,
            5
        )

        with lock:
            latest_frame = frame

# ---------- Stream Generator ----------
def generate():
    global latest_frame
    while True:
        with lock:
            if latest_frame is None:
                # If no frame yet, yield a black frame to keep the stream alive
                dummy = np.zeros((720, 1280, 3), dtype=np.uint8)
                # cv2.putText(dummy, "Waiting for camera...", (100, 360), cv2.FONT_HERSHEY_SIMPLEX, 2, (255, 255, 255), 3)
                ret, jpeg = cv2.imencode(".jpg", dummy, [cv2.IMWRITE_JPEG_QUALITY, 80])
            else:
                # Encode real frame
                ret, jpeg = cv2.imencode(".jpg", latest_frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
        
        if not ret:
            # If encoding failed, create a fallback error image
            dummy = np.zeros((720, 1280, 3), dtype=np.uint8)
            cv2.putText(dummy, "Encoding Error", (100, 360), cv2.FONT_HERSHEY_SIMPLEX, 2, (0, 0, 255), 3)
            _, jpeg = cv2.imencode(".jpg", dummy, [cv2.IMWRITE_JPEG_QUALITY, 80])
            
        yield (b"--frame\r\n"
               b"Content-Type: image/jpeg\r\n\r\n" + 
               jpeg.tobytes() + b"\r\n")
        
        # Limit frame rate to prevent overwhelming the browser
        time.sleep(0.03)

# ---------- Routes ----------
@app.route("/")
def index():
    return render_template("index.html")

@app.route("/monitor.html")
def monitor():
    return render_template("monitor.html")

@app.route("/video_feed")
def video_feed():
    return Response(generate(), mimetype="multipart/x-mixed-replace; boundary=frame")

@app.route("/get_status")
def get_status_api():
    return jsonify({"status": current_status})

# ---------- Start ----------
if __name__ == "__main__":
    # Start camera thread
    t = threading.Thread(target=camera_loop, daemon=True)
    t.start()
    
    # Run Flask app
    app.run(host="0.0.0.0", port=5000, threaded=True, debug=False)
