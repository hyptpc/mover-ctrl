# web-app/callbacks.py
import dash
from dash import dcc, html, Input, Output, State, ctx
import plotly.graph_objects as go
import math
from datetime import datetime
import cv2 
import subprocess 
# import threading # No longer needed for move
from config import WEBCAM_INDEX 

# Import helper functions
from database import *
from hardware import *
import config 
from drive_upload import enqueue_snapshot, upload_status

def kvc_position(momentum):
    p = float(momentum)
    if not math.isfinite(p) or p < 0:
        raise ValueError("Invalid momentum")
    position = 4.7141e-04 * p * p - 1.05059056 * p + 729.633891
    if not math.isfinite(position):
        raise ValueError("Invalid position")
    return position


def create_status_table(status: dict) -> html.Table:
    style_red_bold = {'color': '#dc3545', 'font-weight': 'bold'}
    style_green_bold = {'color': '#28a745', 'font-weight': 'bold'}
    style_blue_bold = {'color': '#007BFF', 'font-weight': 'bold'}
    table_rows = [('Servo Power', status.get('servo')), ('Moving', status.get('move')), ('Pos (Monitor)', status.get('pos-mon')), ('Pos (Target)', status.get('pos-set')), ('Speed', status.get('speed')), ('Limit Switch', status.get('limit')), ('Alarm', status.get('alarm')), ('Zeroed', status.get('zero'))]
    rows = []
    for key_label, value in table_rows:
        if value is None: continue
        formatted_value_component = None
        if key_label == 'Servo Power': formatted_value_component = html.Span("ON", style=style_green_bold) if value == 1 else html.Span("OFF", style=style_red_bold)
        elif key_label == 'Limit Switch': formatted_value_component = html.Span("Triggered", style=style_red_bold) if value else html.Span("OK", style=style_green_bold)
        elif key_label == 'Moving': formatted_value_component = html.Span("Yes", style=style_blue_bold) if value == 1 else "No"
        elif key_label in ['Zeroed']: formatted_value_component = "Yes" if value == 1 else "No"
        elif key_label.startswith('Pos'): formatted_value_component = f"{value:.4f} mm"
        else: formatted_value_component = value
        rows.append(html.Tr([html.Td(f"{key_label}:", style={'padding': '4px', 'text-align': 'right', 'font-weight': 'bold', 'padding-right': '10px'}), html.Td(formatted_value_component, style={'padding': '4px'})]))
    return html.Table(rows)

def register_callbacks(app):
    """Registers all callbacks with the Dash app instance."""

    # (Status, Log, Stdout callbacks ... unchanged ... )
    @app.callback(
        Output('status-display-area', 'children'),
        Input('refresh-status-button', 'n_clicks'),
        Input('trigger-power', 'data'), Input('trigger-speed', 'data'),
        Input('trigger-move', 'data'), Input('trigger-reset', 'data'),
        Input('trigger-graph', 'data'),
        prevent_initial_call=False
    )
    def update_status_display(n_refresh, t_power, t_speed, t_move, t_reset, t_graph):
        if ctx.triggered_id == 'refresh-status-button' and n_refresh:
            add_log("[ACTION] Manual status refresh.")
        status = get_current_status()
        if not status:
            return html.P("Failed to retrieve status.", style={'color': 'red'})
        return create_status_table(status)
    @app.callback(
        Output('log-display-area', 'children'),
        Input('trigger-power', 'data'), Input('trigger-speed', 'data'),
        Input('trigger-move', 'data'), Input('trigger-reset', 'data'),
        Input('trigger-graph', 'data'),
        prevent_initial_call=False
    )
    def update_log_display(t_power, t_speed, t_move, t_reset, t_graph):
        all_triggers = [t_power, t_speed, t_move, t_reset, t_graph]
        if all(t is None for t in all_triggers):
             get_current_status() # Get initial status on load
        logs_from_db = get_logs(limit=100)
        log_elements = []
        for ts, msg in logs_from_db:
            style = {'margin': '2px'}
            if "[ERROR]" in msg: style['color'] = 'red'
            log_elements.append(html.P(f"{ts} - {msg}", style=style))
        return log_elements
    @app.callback(
        Output('stdout-display-area', 'children'),
        Input('trigger-power', 'data'), Input('trigger-speed', 'data'),
        Input('trigger-move', 'data'), Input('trigger-reset', 'data'),
        Input('trigger-graph', 'data'),
        Input('refresh-status-button', 'n_clicks'),
        prevent_initial_call=True
    )
    def update_stdout_display(t_power, t_speed, t_move, t_reset, t_graph, n_refresh):
        with config.stdout_lock:
            last_output = config.global_last_stdout
        return last_output

    @app.callback(
        Output('move-input-mm', 'value'),
        Input('trigger-power', 'data'),
        Input('trigger-speed', 'data'),
        Input('trigger-move', 'data'),
        Input('trigger-reset', 'data'),
        Input('trigger-graph', 'data'),
        prevent_initial_call=False,
    )
    def seed_move_input_on_load(t_power, t_speed, t_move, t_reset, t_graph):
        """On first load (all trigger stores None), set move target from current monitor position."""
        all_triggers = [t_power, t_speed, t_move, t_reset, t_graph]
        if not all(t is None for t in all_triggers):
            return dash.no_update
        status = get_current_status()
        if not status or status.get('pos-mon') is None:
            return dash.no_update
        return float(status['pos-mon'])

    # (Zoom, Focus, Pan/Tilt callbacks ... unchanged ... )
    @app.callback(
        Output('zoom-status-output', 'children'),
        Output('trigger-camera-control', 'data'), 
        Input('zoom-slider', 'value'),
        prevent_initial_call=True
    )
    def update_zoom(value):
        if value is None: return "", dash.no_update
        with config.zoom_lock: config.global_zoom_level = float(value)
        return f"Zoom set to {value}x", datetime.now()
    @app.callback(
        Output('focus-status-output', 'children'),
        Output('focus-value-slider', 'disabled'),
        Input('focus-auto-toggle', 'value'), 
        Input('focus-value-slider', 'value'),
        prevent_initial_call=True
    )
    def update_focus(toggle_value, slider_value):
        device_path = f"/dev/video{WEBCAM_INDEX}"
        autofocus_on = (len(toggle_value) == 0)
        try:
            if autofocus_on:
                subprocess.run(["v4l2-ctl", "-d", device_path, "-c", "focus_automatic_continuous=1"], check=True, capture_output=True)
                return "Autofocus Enabled", True 
            else:
                subprocess.run(["v4l2-ctl", "-d", device_path, "-c", "focus_automatic_continuous=0"], check=True, capture_output=True)
                subprocess.run(["v4l2-ctl", "-d", device_path, "-c", f"focus_absolute={slider_value}"], check=True, capture_output=True)
                return f"Manual Focus set to {slider_value}", False 
        except Exception as e:
            print(f"v4l2-ctl command failed: {e}")
            return "Error setting focus", False
    @app.callback(
        Output('zoom-center-status-output', 'children'),
        Input('pan-offset-slider', 'value'),
        Input('tilt-offset-slider', 'value'),
        prevent_initial_call=True
    )
    def update_zoom_center(pan_value, tilt_value):
        with config.zoom_lock: 
            config.global_pan_offset = float(pan_value)
            config.global_tilt_offset = float(tilt_value)
        return f"Zoom Center Offset: (X: {pan_value:0.2f}, Y: {tilt_value:0.2f})" 
    @app.callback(
        Output('pan-offset-slider', 'value'),
        Output('tilt-offset-slider', 'value'),
        Output('zoom-center-status-output', 'children', allow_duplicate=True),
        Input('reset-zoom-center-button', 'n_clicks'),
        prevent_initial_call=True
    )
    def reset_zoom_center(n_clicks):
        with config.zoom_lock:
            config.global_pan_offset = 0.0
            config.global_tilt_offset = 0.0
        return 0, 0, "Zoom Center Reset to (0, 0)"
    
    # (Reset, Power, Speed callbacks ... unchanged ... )
    @app.callback(
        Output('reset-status-output', 'children'), Output('trigger-reset', 'data'),
        Input('reset-button', 'n_clicks'), prevent_initial_call=True
    )
    def handle_reset(n_clicks):
        add_log("[ACTION] Resetting controller..."); success = reset_controller()
        if success: add_log("[ACTION] ...Reset successful."); return html.P("Controller reset successful.", style={'color': 'green'}), datetime.now()
        else: return html.P("Error: Failed to reset controller. Check logs.", style={'color': 'red'}), datetime.now()
    @app.callback(
        Output('power-dropdown', 'value'), Output('trigger-power', 'data'),
        Input('power-dropdown', 'value'), prevent_initial_call=True
    )
    def update_power(value):
        if value is None: return dash.no_update, dash.no_update
        action = "ON" if value == 'on' else "OFF"; add_log(f"[ACTION] Setting power to {action}...")
        success = set_mover_power(value == 'on')
        if success: add_log(f"[ACTION] ...Power set to {action} successfully.")
        return value, datetime.now()
    @app.callback(
        Output('speed-status-output', 'children'), Output('trigger-speed', 'data'),
        Input('set-speed-button', 'n_clicks'), State('speed-input', 'value'), prevent_initial_call=True
    )
    def handle_set_speed(n_clicks, speed):
        if speed is None: return "Please enter a speed.", dash.no_update
        add_log(f"[ACTION] Setting speed to {speed}..."); success = set_speed(int(speed))
        if success: add_log(f"[ACTION] ...Speed set to {speed} successfully."); return f"Speed set to {speed}", datetime.now()
        else: return f"Error setting speed to {speed}. Check logs.", datetime.now()

    # ★ UPDATED: Move Callback (Reverted to simple blocking call)
    @app.callback(
        Output('move-status-output', 'children'), 
        Output('trigger-move', 'data'),
        Input('move-button', 'n_clicks'), 
        State('move-input-mm', 'value'), 
        prevent_initial_call=True
    )
    def handle_move(n_clicks, target_position):
        if target_position is None: 
            return "Please enter a position.", dash.no_update
        
        add_log(f"[ACTION] Moving to {target_position} mm...")
        success = move_stage(float(target_position)) # This will block
        
        if success: 
            add_log("[ACTION] ...Move complete or interrupted."); 
            return f"Move complete/stopped.", datetime.now()
        else: 
            return f"Error moving to {target_position} mm. Check logs.", datetime.now()

    # ★ REMOVED: Stop Move Callback
    
    # (Set Zero Callback removed)

    @app.callback(
        Output('kvc-reference-graph', 'figure'),
        Output('kvc-position-result', 'children'),
        Input('kvc-momentum', 'value'),
    )
    def update_kvc_reference(momentum):
        momenta = list(range(600, 1001))
        fig = go.Figure(go.Scatter(
            x=momenta, y=[kvc_position(p) for p in momenta], mode='lines',
            hovertemplate='mom = %{x:.1f} MeV/c<br>x = %{y:.3f} mm<extra></extra>',
        ))
        fig.update_layout(
            xaxis_title="mom (MeV/c)", yaxis_title="KVC x (mm)",
            xaxis={'range': [600, 1000], 'fixedrange': True},
            yaxis={'fixedrange': True},
            template="plotly_white", height=450, showlegend=False,
            margin={'l': 55, 'r': 15, 't': 20, 'b': 50},
        )
        try:
            selected = float(momentum)
            if not 600 <= selected <= 1000:
                raise ValueError
            position = kvc_position(selected)
        except (TypeError, ValueError, OverflowError):
            return fig, "600–1000 MeV/c"
        fig.add_trace(go.Scatter(
            x=[selected], y=[position], mode='markers',
            marker={'size': 9, 'color': '#dc3545'},
            hovertemplate='mom = %{x:.1f} MeV/c<br>x = %{y:.3f} mm<extra></extra>',
        ))
        return fig, f"x = {position:.3f} mm"

    @app.callback(
        Output("download-snapshot-image", "data"),
        Output("snapshot-upload-request", "data"),
        Input("btn-snapshot", "n_clicks"),
        State("snapshot-label", "value"),
        prevent_initial_call=True,
    )
    def download_snapshot(n_clicks, label):
        add_log("[ACTION] Taking camera snapshot...")
        with config.frame_lock:
            current_frame = config.global_frame.copy() if config.global_frame is not None else None
        if current_frame is None:
            add_log("[ERROR] Snapshot failed: No camera frame available.")
            return dash.no_update, {'message': 'Snapshot failed: no camera frame.'}
        ret, buffer = cv2.imencode('.jpg', current_frame)
        if not ret:
            add_log("[ERROR] Snapshot failed: Could not encode frame.")
            return dash.no_update, {'message': 'Snapshot failed: could not encode image.'}
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        full_filename = f"snapshot_{timestamp}.jpg"
        image = buffer.tobytes()
        request = {'message': ''}
        label = (label or '').strip() or 'nolabel'
        if label:
            try:
                job_id = enqueue_snapshot(label, full_filename, image)
                request = {'id': job_id}
                add_log("[INFO] Drive upload queued.")
            except Exception:
                request = {'message': 'Drive upload could not be queued. Local download continues.'}
                add_log("[ERROR] Could not queue Drive upload.")
        add_log(f"[ACTION] ...Downloading {full_filename}")
        return dcc.send_bytes(image, full_filename), request

    @app.callback(
        Output("snapshot-upload-status", "children"),
        Output("snapshot-upload-poll", "disabled"),
        Input("snapshot-upload-request", "data"),
        Input("snapshot-upload-poll", "n_intervals"),
    )
    def update_snapshot_upload_status(request, n_intervals):
        if not request:
            return '', True
        if not request.get('id'):
            return request.get('message', ''), True
        message, done = upload_status(request['id'])
        return message, done
