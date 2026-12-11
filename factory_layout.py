
import math
import plotly.graph_objects as go


# Marker name on the map -> device name used by live_state (None = not on the prototype)
MARKER_DEVICE = {
    "USB Camera": "USB camera",
    "MQ-2 Gas Sensor": "MQ-2",
    "Flame Sensor": "Flame sensor",
    "SW-420 Machine 01": "Vibration (SW-420)",
    "SW-420 Machine 02": None,
    "Temperature / Humidity": "DHT11",
    "ESP32 Control Unit": "ESP32",
}

STATUS_MARKER_COLOR = {
    "Live": "#50c878", "Fault": "#ef5350", "Simulated": "#f2a93b",
    "Offline": "#6f8392", "Not installed": "#4a5b68",
}


def create_factory_layout(device_status=None):
    """device_status: {device: (status, detail)} from live_state.device_status().
    Markers are coloured by live status; without it they keep their type colour."""
    fig = go.Figure()

    palette = {
        "background": "#101820",
        "ground": "#182630",
        "grid": "#30424e",
        "steel": "#718594",
        "steel_dark": "#344957",
        "steel_light": "#a0b1bd",
        "building": "#304655",
        "roof": "#526b7b",
        "amber": "#f2a93b",
        "cyan": "#35c5d8",
        "red": "#ef5350",
        "green": "#50c878",
        "white": "#e6edf3"
    }

    structural_lines = {}

    def add_line(start_point, end_point, line_color=None, line_width=2):
        selected_color = line_color or palette["steel"]
        line_key = (selected_color, line_width)

        if line_key not in structural_lines:
            structural_lines[line_key] = {
                "x": [],
                "y": [],
                "z": []
            }

        segment_data = structural_lines[line_key]
        segment_data["x"].extend(
            [start_point[0], end_point[0], None]
        )
        segment_data["y"].extend(
            [start_point[1], end_point[1], None]
        )
        segment_data["z"].extend(
            [start_point[2], end_point[2], None]
        )

    def add_mesh(vertices, faces, mesh_color, opacity=1.0,
                 mesh_name="Factory Structure"):
        fig.add_trace(go.Mesh3d(
            x=[vertex[0] for vertex in vertices],
            y=[vertex[1] for vertex in vertices],
            z=[vertex[2] for vertex in vertices],
            i=[face[0] for face in faces],
            j=[face[1] for face in faces],
            k=[face[2] for face in faces],
            color=mesh_color,
            opacity=opacity,
            flatshading=True,
            lighting=dict(
                ambient=0.55,
                diffuse=0.8,
                specular=0.35,
                roughness=0.65
            ),
            name=mesh_name,
            hoverinfo="name",
            showlegend=False
        ))

    def add_box(x, y, z, length, breadth, height,
                body_color, roof_color=None, box_name="Building"):

        x_end = x + length
        y_end = y + breadth
        z_top = z + height

        vertices = [
            (x, y, z),
            (x_end, y, z),
            (x_end, y_end, z),
            (x, y_end, z),
            (x, y, z_top),
            (x_end, y, z_top),
            (x_end, y_end, z_top),
            (x, y_end, z_top)
        ]

        faces = [
            (0, 1, 5), (0, 5, 4),
            (1, 2, 6), (1, 6, 5),
            (2, 3, 7), (2, 7, 6),
            (3, 0, 4), (3, 4, 7),
            (0, 2, 1), (0, 3, 2)
        ]

        add_mesh(vertices, faces, body_color, mesh_name=box_name)

        roof_vertices = [
            (x, y, z_top),
            (x_end, y, z_top),
            (x_end, y_end, z_top),
            (x, y_end, z_top)
        ]

        add_mesh(
            roof_vertices,
            [(0, 1, 2), (0, 2, 3)],
            roof_color or palette["roof"],
            mesh_name=f"{box_name} Roof"
        )

        for corner_x in (x, x_end):
            for corner_y in (y, y_end):
                add_line(
                    (corner_x, corner_y, z),
                    (corner_x, corner_y, z_top),
                    palette["steel_light"],
                    2
                )

    def add_cylinder(center_x, center_y, base_z, radius, height,
                     body_color, cylinder_name="Storage Tank"):

        segments = 32
        vertices = []

        for ring_height in (base_z, base_z + height):
            for segment_index in range(segments):
                angle = 2 * math.pi * segment_index / segments
                vertices.append((
                    center_x + radius * math.cos(angle),
                    center_y + radius * math.sin(angle),
                    ring_height
                ))

        faces = []

        for segment_index in range(segments):
            next_index = (segment_index + 1) % segments

            faces.extend([
                (
                    segment_index,
                    next_index,
                    segments + next_index
                ),
                (
                    segment_index,
                    segments + next_index,
                    segments + segment_index
                )
            ])

        for cap_index in range(1, segments - 1):
            faces.append((0, cap_index, cap_index + 1))
            faces.append((
                segments,
                segments + cap_index + 1,
                segments + cap_index
            ))

        add_mesh(
            vertices,
            faces,
            body_color,
            mesh_name=cylinder_name
        )

        for band_height in (
            base_z + height * 0.25,
            base_z + height * 0.50,
            base_z + height * 0.75,
            base_z + height
        ):
            for segment_index in range(segments):
                angle_start = 2 * math.pi * segment_index / segments
                angle_end = 2 * math.pi * (segment_index + 1) / segments

                add_line(
                    (
                        center_x + radius * math.cos(angle_start),
                        center_y + radius * math.sin(angle_start),
                        band_height
                    ),
                    (
                        center_x + radius * math.cos(angle_end),
                        center_y + radius * math.sin(angle_end),
                        band_height
                    ),
                    palette["steel_light"],
                    2
                )

    def add_tower(center_x, center_y, base_z, height, radius, tower_name):
        add_cylinder(
            center_x,
            center_y,
            base_z,
            radius,
            height,
            "#526d7d",
            tower_name
        )

        for platform_height in (
            base_z + height * 0.30,
            base_z + height * 0.60,
            base_z + height * 0.85
        ):
            platform_radius = radius * 1.4

            for platform_index in range(24):
                angle_start = 2 * math.pi * platform_index / 24
                angle_end = 2 * math.pi * (platform_index + 1) / 24

                add_line(
                    (
                        center_x + platform_radius * math.cos(angle_start),
                        center_y + platform_radius * math.sin(angle_start),
                        platform_height
                    ),
                    (
                        center_x + platform_radius * math.cos(angle_end),
                        center_y + platform_radius * math.sin(angle_end),
                        platform_height
                    ),
                    palette["amber"],
                    2
                )

        add_line(
            (center_x, center_y, base_z + height),
            (center_x, center_y, base_z + height + 2),
            palette["steel_light"],
            4
        )

    # FACTORY FOUNDATION
    add_mesh(
        [
            (0, 0, 0),
            (40, 0, 0),
            (40, 30, 0),
            (0, 30, 0)
        ],
        [(0, 1, 2), (0, 2, 3)],
        palette["ground"],
        mesh_name="Factory Ground"
    )

    for grid_x in range(0, 41, 2):
        add_line(
            (grid_x, 0, 0.03),
            (grid_x, 30, 0.03),
            palette["grid"],
            1
        )

    for grid_y in range(0, 31, 2):
        add_line(
            (0, grid_y, 0.03),
            (40, grid_y, 0.03),
            palette["grid"],
            1
        )

    perimeter = [
        (0, 0, 0.1),
        (40, 0, 0.1),
        (40, 30, 0.1),
        (0, 30, 0.1)
    ]

    for perimeter_index in range(4):
        add_line(
            perimeter[perimeter_index],
            perimeter[(perimeter_index + 1) % 4],
            palette["amber"],
            3
        )

    # PRODUCTION HALL
    add_box(
        3, 3, 0, 13, 9, 6,
        palette["building"], "#405b6d", "Production Hall"
    )

    for beam_x in range(4, 16, 3):
        add_line(
            (beam_x, 3, 6.2),
            (beam_x, 12, 6.2),
            palette["steel_light"],
            3
        )

    for vent_x in (6, 10, 14):
        add_box(
            vent_x, 6, 6, 1.2, 1.2, 1.4,
            palette["steel_dark"],
            palette["steel_light"],
            "Roof Ventilation"
        )

    for machine_x in (7, 10, 13):
        add_box(
            machine_x, 5, 0, 1.5, 2, 2,
            "#536b79", "#758c99", "Production Machine"
        )

    # PROCESSING PLANT
    add_box(
        19, 3, 0, 9, 8, 5,
        "#304b5c", "#496778", "Processing Building"
    )

    add_tower(21, 6, 5, 9, 1.2, "Processing Tower 01")
    add_tower(25, 6, 5, 12, 1.1, "Processing Tower 02")

    add_line((21, 6, 11), (25, 6, 11), palette["amber"], 4)
    add_line((25, 6, 8), (28, 6, 8), palette["cyan"], 3)

    # STORAGE TANK FARM
    add_cylinder(33, 5, 0, 2.2, 7, "#466273", "Storage Tank 01")
    add_cylinder(36, 11, 0, 2, 6, "#536c7b", "Storage Tank 02")
    add_cylinder(32, 16, 0, 2.4, 8, "#405c6d", "Storage Tank 03")

    add_line((33, 5, 5), (36, 11, 5), palette["amber"], 4)
    add_line((36, 11, 4), (32, 16, 4), palette["cyan"], 4)

    # UTILITY AREA
    add_box(
        3, 19, 0, 9, 6, 4,
        "#304655", "#526b7a", "Utility Building"
    )

    for equipment_x in (4, 7, 10):
        add_box(
            equipment_x, 20, 4, 1.5, 1.5, 1.5,
            palette["steel_dark"],
            palette["steel_light"],
            "Utility Equipment"
        )

    add_cylinder(16, 21, 0, 2.2, 5, "#405969", "Cooling Tower 01")
    add_cylinder(21, 23, 0, 2.2, 5, "#405969", "Cooling Tower 02")

    # CONTROL ROOM
    add_box(
        2, 26, 0, 6, 3, 3.5,
        "#263f50", "#527184", "Control Room"
    )

    for window_x in (3, 5, 7):
        add_mesh(
            [
                (window_x, 25.97, 1.5),
                (window_x + 0.8, 25.97, 1.5),
                (window_x + 0.8, 25.97, 2.8),
                (window_x, 25.97, 2.8)
            ],
            [(0, 1, 2), (0, 2, 3)],
            "#1b6d7d",
            mesh_name="Control Room Window"
        )

    # PIPE RACK
    for rack_x in (13, 16, 19, 22, 25, 28):
        add_line(
            (rack_x, 14, 0),
            (rack_x, 14, 5),
            palette["steel_light"],
            3
        )

    for rack_height in (2, 3, 4):
        rack_color = (
            palette["amber"] if rack_height == 3
            else palette["cyan"]
        )

        add_line(
            (13, 14, rack_height),
            (28, 14, rack_height),
            rack_color,
            3
        )

    # CONVEYOR
    add_line(
        (15, 10, 1),
        (19, 10, 1),
        palette["steel_light"],
        6
    )

    add_line(
        (15, 10, 1.3),
        (19, 10, 1.3),
        palette["amber"],
        3
    )

    for conveyor_support_x in (16, 18):
        add_line(
            (conveyor_support_x, 10, 0),
            (conveyor_support_x, 10, 1.3),
            palette["steel_light"],
            3
        )

    # SENSOR NETWORK
    sensors = [
        ("USB Camera", "Vision", (15, 15, 9), palette["cyan"]),
        ("MQ-2 Gas Sensor", "Gas / Smoke", (21, 7, 4), palette["amber"]),
        ("Flame Sensor", "Fire Detection", (25, 8, 2), palette["red"]),
        ("SW-420 Machine 01", "Vibration", (7, 6, 3), palette["amber"]),
        ("SW-420 Machine 02", "Vibration", (12, 8, 3), palette["amber"]),
        ("Temperature / Humidity", "Environmental", (9, 22, 3), palette["green"]),
        ("ESP32 Control Unit", "Controller", (5, 28, 3), palette["cyan"])
    ]

    sensor_x = []
    sensor_y = []
    sensor_z = []
    sensor_colors = []
    sensor_hover = []
    sensor_labels = []

    for sensor_name, category, sensor_position, marker_color in sensors:
        sensor_x.append(sensor_position[0])
        sensor_y.append(sensor_position[1])
        sensor_z.append(sensor_position[2])
        device = MARKER_DEVICE.get(sensor_name, sensor_name)

        if device is None:
            status, detail = "Not installed", "not on the prototype"
        elif device_status is not None:
            status, detail = device_status.get(device, ("Offline", ""))
        else:
            status, detail = "Offline", "no live data"

        sensor_colors.append(
            STATUS_MARKER_COLOR.get(status, marker_color)
            if device_status is not None else marker_color
        )
        sensor_labels.append(sensor_name)

        sensor_hover.append(
            f"<b>{sensor_name}</b><br>"
            f"Category: {category}<br>"
            f"Status: {status}" + (f" ({detail})" if detail else "")
        )

    # CAMERA FIELD OF VIEW
    fig.add_trace(go.Mesh3d(
        x=[15, 9, 22],
        y=[15, 8, 8],
        z=[9, 0, 0],
        i=[0],
        j=[1],
        k=[2],
        color=palette["cyan"],
        opacity=0.12,
        name="Camera Coverage",
        hoverinfo="name",
        showlegend=True
    ))

    # STRUCTURAL LINES
    for (group_color, group_width), group_data in structural_lines.items():
        fig.add_trace(go.Scatter3d(
            x=group_data["x"],
            y=group_data["y"],
            z=group_data["z"],
            mode="lines",
            line=dict(color=group_color, width=group_width),
            hoverinfo="skip",
            showlegend=False
        ))

    # SENSOR MARKERS
    fig.add_trace(go.Scatter3d(
        x=sensor_x,
        y=sensor_y,
        z=sensor_z,
        mode="markers+text",
        text=sensor_labels,
        textposition="top center",
        textfont=dict(size=10, color=palette["white"]),
        marker=dict(
            size=8,
            color=sensor_colors,
            symbol="diamond",
            line=dict(color="#ffffff", width=1)
        ),
        hovertext=sensor_hover,
        hoverinfo="text",
        name="Sensor Network"
    ))

    # INTERACTIVE 3D VIEW
    fig.update_layout(
        height=720,
        margin=dict(l=0, r=0, t=10, b=0),
        paper_bgcolor=palette["background"],
        plot_bgcolor=palette["background"],
        showlegend=True,
        legend=dict(
            bgcolor="rgba(16,24,32,0.8)",
            font=dict(color=palette["white"], size=10)
        ),
        hoverlabel=dict(
            bgcolor="#1d2a35",
            bordercolor=palette["cyan"],
            font=dict(color="#ffffff", size=12)
        ),
        scene=dict(
            bgcolor=palette["background"],
            xaxis=dict(
                title="Factory Length",
                backgroundcolor=palette["background"],
                gridcolor=palette["grid"],
                color=palette["steel_light"],
                showbackground=True,
                zeroline=False
            ),
            yaxis=dict(
                title="Factory Width",
                backgroundcolor=palette["background"],
                gridcolor=palette["grid"],
                color=palette["steel_light"],
                showbackground=True,
                zeroline=False
            ),
            zaxis=dict(
                title="Height",
                backgroundcolor=palette["background"],
                gridcolor=palette["grid"],
                color=palette["steel_light"],
                showbackground=True,
                zeroline=False
            ),
            aspectmode="data",
            camera=dict(
                projection=dict(type="perspective"),
                eye=dict(x=1.7, y=-1.7, z=1.3),
                center=dict(x=0, y=0, z=0),
                up=dict(x=0, y=0, z=1)
            ),
            dragmode="orbit"
        )
    )

    return fig
