# web-app/layout.py
from dash import dcc, html

# --- Style Definitions ---
section_style = {'padding': '10px', 'margin-bottom': '10px', 'border-radius': '8px', 'backgroundColor': '#f9f9f9'}
graph_control_section_style = {**section_style, 'padding': '8px'}
h5_style = {'margin-top': '5px', 'margin-bottom': '10px'}
graph_control_h5_style = {**h5_style, 'margin-bottom': '5px'}
input_style = {'width': '70%', 'padding': '6px', 'fontSize': '15px', 'border-radius': '5px', 'border': '1px solid #ccc'}
graph_control_input_style = {**input_style, 'width': '100%', 'margin-bottom': '8px', 'padding': '4px', 'fontSize': '14px'}
button_style = {'backgroundColor': '#007BFF', 'color': 'white', 'border': 'none', 'padding': '8px 12px', 'border-radius': '5px', 'cursor': 'pointer', 'margin-left': '5px', 'fontSize': '15px'}
graph_control_button_style = {**button_style, 'padding': '6px 10px', 'fontSize': '14px'}
danger_button_style = {'backgroundColor': '#dc3545', 'color': 'white', 'border': 'none', 'padding': '10px 12px', 'border-radius': '5px', 'cursor': 'pointer', 'fontSize': '15px', 'width': '100%', 'marginTop': '10px'}
small_button_style = {'backgroundColor': '#6c757d', 'color': 'white', 'border': 'none', 'padding': '4px 8px', 'border-radius': '5px', 'cursor': 'pointer', 'fontSize': '13px'}
graph_control_small_button_style = small_button_style
graph_control_download_style = {**graph_control_small_button_style, 'backgroundColor': '#17a2b8', 'marginTop': '8px'}
reset_pan_tilt_button_style = {**small_button_style, 'backgroundColor': '#6c757d', 'marginTop': '10px', 'width': '100%'}
# set_zero_button_style removed
# stop_move_button_style removed
snapshot_button_style = {**button_style, 'width': '100%', 'marginTop': '15px', 'marginLeft': '0'}

# --- Flexbox Layout Styles ---
left_column_style = {'flex': '1 1 33.333%', 'minWidth': 0, 'paddingRight': '1%', 'maxHeight': '95vh', 'overflowY': 'auto'}
center_column_style = {'flex': '1 1 33.333%', 'minWidth': 0, 'paddingLeft': '1%', 'paddingRight': '1%', 'display': 'flex', 'flexDirection': 'column'}
right_column_style = {'flex': '1 1 33.333%', 'minWidth': 0, 'paddingLeft': '1%'}
status_table_key_style = {'padding': '4px', 'textAlign': 'right', 'font-weight': 'bold', 'padding-right': '10px'}
status_table_value_style = {'padding': '4px'}
log_display_style = {**section_style, 'height': '250px', 'overflowY': 'scroll', 'font-family': 'monospace', 'font-size': '14px', 'marginTop': '10px'}
table_style = {'marginTop': '20px'}
stdout_pre_style = {'backgroundColor': '#f9f9f9', 'border-radius': '8px', 'padding': '10px', 'margin': '0', 'marginTop': '10px', 'height': '200px', 'width': '100%', 'maxWidth': '100%', 'overflowX': 'auto', 'overflowY': 'auto', 'whiteSpace': 'pre', 'fontFamily': 'monospace', 'fontSize': '12px', 'boxSizing': 'border-box'}
# --- End Style Definitions ---

def create_layout():
    """Generates the app's layout."""
    return html.Div(
        [
            # Hidden components
            dcc.Store(id='trigger-power'), dcc.Store(id='trigger-speed'), dcc.Store(id='trigger-move'),
            dcc.Store(id='trigger-reset'), dcc.Store(id='trigger-graph'),
            dcc.Store(id='trigger-camera-control'), 
            # dcc.Store(id='trigger-zero'), # Removed
            dcc.Download(id="download-snapshot-image"),
            dcc.Store(id="snapshot-upload-request"),
            dcc.Interval(id="snapshot-upload-poll", interval=2000, disabled=True), 

            # H1 Title Removed

            # Flexbox Parent Container
            html.Div(
                [
                    # --- Left Column (Controls) ---
                    html.Div(
                        [
                            html.H3("Mover Control"),
                            html.Div([html.H5("Current Status", style=h5_style), html.Button('Refresh Status (Manual)', id='refresh-status-button', n_clicks=0, style={**button_style, 'margin-left': '0', 'width': '100%'}), dcc.Loading(id="loading-status", type="circle", children=html.Div(id='status-display-area', style={'padding-top': '10px', 'font-size': '14px'}))], style=section_style),
                            html.Div([html.H5("Power", style=h5_style), dcc.Dropdown(id='power-dropdown', options=[{'label': 'Power ON', 'value': 'on'}, {'label': 'Power OFF', 'value': 'off'}], value='off')], style=section_style),
                            html.Div([html.H5("Speed", style=h5_style), dcc.Input(id='speed-input', type='number', value=5, style=input_style), html.Button('Set Speed', id='set-speed-button', n_clicks=0, style=button_style), dcc.Loading(id="loading-speed", type="circle", children=html.Div(id='speed-status-output'))], style=section_style),
                            
                            html.Div([
                                html.H5("Position", style=h5_style),
                                dcc.Input(id='move-input-mm', type='number', value=0, style=input_style),
                                html.Button('Execute Move', id='move-button', n_clicks=0, style=button_style),
                                # html.Button('STOP', id='stop-move-button', n_clicks=0, style=stop_move_button_style), # Removed
                                dcc.Loading(id="loading-move", type="circle", children=html.Div(id='move-status-output')),
                                # Button and Loading for 'Set Zero' removed
                            ], style=section_style),

                            html.Div([html.H5("Controller Reset", style=h5_style), html.Button('RESET CONTROLLER', id='reset-button', n_clicks=0, style=danger_button_style), dcc.Loading(id="loading-reset", type="circle", children=html.Div(id='reset-status-output'))], style=section_style),
                        ],
                        style=left_column_style,
                    ),

                    # --- Center Column (Camera + Logs) ---
                    html.Div(
                        [
                            html.H3("Webcam Feed"),
                            html.Div([html.Img(src="/video_feed", style={'width': '100%', 'maxWidth': '100%', 'border-radius': '8px', 'display': 'block'})], style=section_style),
                            html.Div([
                                html.H5("Camera Control", style=h5_style),
                                html.Label("Zoom Level:", style={'font-weight': 'bold'}),
                                dcc.Slider(id='zoom-slider', min=1, max=5, step=0.25, value=1, marks={i: f'{i}x' for i in range(1, 6)}),
                                html.Div(id='zoom-status-output', style={'font-size': '14px', 'marginTop': '5px', 'marginBottom': '10px'}),
                                dcc.Checklist(options=[{'label': ' Manual Focus', 'value': 'MANUAL'}], value=[], id='focus-auto-toggle', style={'fontWeight': 'bold'}),
                                dcc.Slider(id='focus-value-slider', min=300, max=650, step=1, value=300, marks={i: str(i) for i in range(300, 651, 50)}, disabled=True),
                                html.Div(id='focus-status-output', style={'font-size': '14px', 'marginTop': '5px'}),
                                html.Label("Zoom Center X-Offset:", style={'font-weight': 'bold', 'marginTop': '10px'}),
                                dcc.Slider(id='pan-offset-slider', min=-1, max=1, step=0.01, value=0, marks={i: f'{i:0.1f}' for i in [-1, -0.5, 0, 0.5, 1]}),
                                html.Label("Zoom Center Y-Offset:", style={'font-weight': 'bold', 'marginTop': '10px'}),
                                dcc.Slider(id='tilt-offset-slider', min=-1, max=1, step=0.01, value=0, marks={i: f'{i:0.1f}' for i in [-1, -0.5, 0, 0.5, 1]}),
                                html.Button('Reset Zoom Center', id='reset-zoom-center-button', n_clicks=0, style=reset_pan_tilt_button_style),
                                html.Div(id='zoom-center-status-output', style={'font-size': '14px', 'marginTop': '5px'}),
                                dcc.Input(id='snapshot-label', type='text', value='', placeholder='Drive folder label (blank: nolabel)', maxLength=128, persistence=True, persistence_type='session', style={**input_style, 'width': '100%', 'boxSizing': 'border-box', 'marginTop': '12px'}),
                                html.Button('Take Snapshot (.jpg)', id='btn-snapshot', n_clicks=0, style=snapshot_button_style),
                                html.Div(id='snapshot-upload-status', style={'fontSize': '13px', 'marginTop': '6px', 'overflowWrap': 'anywhere'})
                            ], style=section_style),
                            html.H3("Last Script Output", style={'marginTop': '10px'}),
                            dcc.Loading(children=[html.Pre(id='stdout-display-area', style=stdout_pre_style)]),
                            html.H3("Event Log", style={'marginTop': '10px'}),
                            html.Div(dcc.Loading(children=html.Div(id='log-display-area')), style=log_display_style),
                        ],
                        style=center_column_style,
                    ),

                    # --- Right Column (Graph) ---
                    html.Div(
                        [
                            html.H3("KVC Position"),
                            html.Div([
                                html.Label("mom (MeV/c)"),
                                dcc.Input(id='kvc-momentum', type='number', min=600, max=1000, step='any', value=1000, debounce=True, style=graph_control_input_style),
                                html.Div(id='kvc-position-result', style={'fontSize': '20px', 'fontWeight': 'bold'}),
                            ], style=graph_control_section_style),
                            dcc.Graph(id='kvc-reference-graph', config={'displayModeBar': False}, style={'height': '450px'}),
                        ],
                        style=right_column_style,
                    ),
                ],
                style={'display': 'flex', 'alignItems': 'flex-start'}
            ),
        ],
        style={'fontSize': '16px', 'padding': '10px'}
    )
