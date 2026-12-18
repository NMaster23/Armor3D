import customtkinter as ctk
from ctypes import windll
from tkinter import Canvas, Frame, filedialog, Toplevel, StringVar, simpledialog
import sys
import re
import ezdxf
from tkinter import filedialog
from ezdxf import units
import math
import rhino3dm
from tkinter import colorchooser
import threading
import json
import queue
from PIL import Image, ImageEnhance, ImageTk, ImageDraw, ImageGrab
import aiconfig
from pathlib import Path
import os
from armor_core import ViewportRenderer

INSTALLER_CONFIG_PATH = (
    Path(os.getenv("APPDATA") or Path.home())
    / "NMCreator"
    / "Armor3D"
    / "config.json"
)
def loadinstallerconfig():
    try:
        loaded = json.loads(INSTALLER_CONFIG_PATH.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, dict) else {}
    except (OSError, json.JSONDecodeError, TypeError):
        return {}
INSTALLER_CONFIG = loadinstallerconfig()
INSTALLER_STARTUP = INSTALLER_CONFIG.get("startup") if isinstance(INSTALLER_CONFIG.get("startup"), dict) else {}
APP_VERSION = str(INSTALLER_CONFIG.get("version", "0.8.0"))

connectfirstid = None
connectfirstpoints = []
connectsecondid = None
arcstage = None
connectsecondpoints = []
ctk.set_appearance_mode('dark' if bool(INSTALLER_CONFIG.get("is_dark", True)) else 'light')
CONTROL_HOVER_BG = "#080808"
CONTROL_ACTIVE_BG = "#030303"
CONTROL_HOVER_BORDER = "#777777"
CONTROL_ACTIVE_BORDER = "#FFFFFF"
HOVER_BG = "#262626"
HOVER_BORDER = "#D8D8D8"
HOVER_TEXT = "#FFFFFF"
pending_text = ''
pendingtextfont = 'Arial'
pendingtextsize = 1.0
currentfilepath = None
importedfiles = []
circle_center = None
circle_measure_mode = None
rectanglefirstpoint = False
def updatewindowtitle():
    if currentfilepath:
        title = f"Armor 3D - {Path(currentfilepath).name}"
    elif not importedfiles:
        title=  "Armor 3D - New File"
    elif len(importedfiles) == 1:
        title = f"Armor 3D - New File ({importedfiles[0]})"
    else:
        title = (
        f"Armor 3D - New File "
        f"({len(importedfiles)} imports)"
    )
    app.title(title)

def newfilecommand():
    global activecommand
    activecommand = "confirmnew"
    command.delete(0, "end")
    command.configure(
        placeholder_text = "Create a new file? Press Y or N"
    )
    writehistory(
        "> New\nCreate a new file (Y/N)"
    )
    command.focus_set()
def cancelnewfile():
    global activecommand
    activecommand = None
    command.delete(0, "end")
    command.configure(placeholder_text="Command:")
    writehistory("New file cancelled")
    viewport.focus_set()
def createnewfile():
    global activecommand, currentfilepath
    if renderer is not None:
        renderer.clear()
        renderer.render()
    importedfiles.clear()
    currentfilepath = None
    activecommand = None
    command.delete(0, 'end')
    command.configure(placeholder_text="Command:")
    updatewindowtitle()
    writehistory("Created a new file")
    viewport.focus_set()
extrude_drag_start_y = None
def focusextrudeheight():
    if activecommand in ("extrude_select", "extrude_input"):
        command._entry.focus_force()
        command._entry.icursor("end")
def beginrevolveangleinput():
    global activecommand
    activecommand = 'revolve_input'
    command.delete(0, 'end')
    command.configure(placeholder_text='')
    command.insert(0, '360')
    command._entry.selection_range(0, 'end')
    app.after_idle(command._entry.focus_force)
def startrevolve():
    global activecommand, revolveaxissstart, revolveaxisend
    if renderer is None:
        return
    revolveaxissstart = None
    revolveaxisend = None
    command.delete(0, 'end')
    if selectedobjectcount() == 0:
        activecommand = 'revolve_select'
        writehistory("> Revolve\nClick a closed profile to revolve")
    else:
        startrevolveaxis()
    viewport.configure(cursor='crosshair')
    viewport.focus_set()
def startrevolveaxis():
    global activecommand, revolveaxisend, revolveaxissstart
    revolveaxissstart = None
    revolveaxisend = None
    activecommand = 'revolve_axis_first'
    command.delete(0, 'end')
    command.configure(placeholder_text="Pick first point of revolve axis")
    viewport.configure(cursor='crosshair')
    viewport.focus_set()

rotatemode = None
def focusrotateentry():
    if activecommand not in ("rotate_mode", "rotate_angle"):
        return

    command.configure(
        state="normal",
        placeholder_text="",
        text_color="#EAEAEA",
    )
    command._deactivate_placeholder()
    command._entry.configure(
        state="normal",
        fg="#EAEAEA",
        insertbackground="#EAEAEA",
        selectbackground="#111111",
        selectforeground="#EAEAEA",
    )
    command._entry.focus_force()
    command._entry.icursor("end")

def startrotate(event=None):
    global activecommand
    if renderer is None:
        return
    command.delete(0, 'end')
    if renderer.selected_geometry_count() == 0:
        activecommand = 'rotate_select'
        command.configure(placeholder_text='')
        writehistory("> Rotate\nSelect one or more objects, and then press Enter")
        viewport.configure(cursor='crosshair')
        viewport.focus_set()
        return
    beginrotateoptions()
def beginrotateoptions():
    global activecommand
    activecommand = 'rotate_mode'
    command.delete(0, 'end')
    command.configure(placeholder_text='', text_color="#EAEAEA")
    writehistory("> Rotate\nChoose XY or Z, then press Enter")
    app.after_idle(focusrotateentry)
    
def startextrude():
    global activecommand, extrude_drag_start_y
    if renderer is None:
        return
    extrude_drag_start_y = None
    command.delete(0, 'end')
    if selectedobjectcount() == 0:
        activecommand = 'extrude_select'
        command.configure(placeholder_text="")
        writehistory("> Extrude\nClick a closed shape, then type a positive or negative height and press Enter. Leave it blank and press Enter to drag.")
    else:
        activecommand = 'extrude_input'
        command.configure(placeholder_text="")
        writehistory("> Extrude\nType a positive or negative height and press Enter. To use drag, click and drag vertically in the viewport.")
    viewport.configure(cursor='crosshair')
    app.after_idle(focusextrudeheight)
def extrudeheightcommand():
    startextrude()
def start_circle(event=None):
    global activecommand, circle_center, circle_measure_mode
    if renderer is None:
        return
    syncgridsnaprenderer()
    renderer.cancel_circle()
    circle_center = None
    circle_measure_mode = None
    activecommand = 'circle'
    command.delete(0, 'end')
    command.configure(placeholder_text="Circle: select center point")
    writehistory("> Circle\nSelect center point")
    viewport.configure(cursor="crosshair")
    viewport.focus_set()
    
picturefirstpoint = None
picturefilename = None

def importimagecommand(event=None):
    global activecommand, picturefirstpoint, picturefilename
    if renderer is None:
        writehistory("> Import Image\nViewport is not ready")
        return
    path = filedialog.askopenfilename(
        parent=app, title="Import tracing image", filetypes=[
            ("Images", "*.png *.jpg *.jpeg *.bmp"),
            ("PNG", "*.png"),
            ("JPEG", "*.jpg *.jpeg"),
            ("Bitmap", "*.bmp"),
            ("All files", "*.*"),
        ]
    )
    if not path:
        return
    try:
        renderer.import_reference_image(path, 0.35)
        picturefirstpoint = None
        picturefilename = Path(path).name
        activecommand = "picture_first"
        command.delete(0, "end")
        command.configure(placeholder_text="Picture: pick first corner")
        writehistory("> Picture\nPick first corner")
        viewport.configure(cursor="crosshair")
        viewport.focus_set()
    except Exception as error:
        writehistory(f"> Picture\nImport failed: {error}")

def updatepicturepreview():
    if renderer is None or activecommand != "picture_second":
        return
    position = renderer.cursor_world_position()
    if position is not None and picturefirstpoint is not None:
        renderer.set_reference_image_rect(
            picturefirstpoint,
            (position[0], position[1]),
        )

def pickpicturecorner(event):
    global activecommand, picturefirstpoint, picturefilename
    renderer.mouse_move(event.x, event.y)
    position = renderer.cursor_world_position()
    if position is None:
        return
    point = (position[0], position[1])
    if activecommand == "picture_first":
        picturefirstpoint = point
        activecommand = "picture_second"
        renderer.set_reference_image_rect(point, point)
        command.configure(placeholder_text="Picture: pick opposite corner")
        writehistory("Pick opposite corner")
    elif activecommand == "picture_second":
        renderer.set_reference_image_rect(picturefirstpoint, point)
        if picturefilename:
            importedfiles.append(picturefilename)
        updatewindowtitle()
        writehistory(f"Picture placed: {picturefilename}")
        picturefirstpoint = None
        picturefilename = None
        activecommand = None
        command.configure(placeholder_text="Command:")
        viewport.configure(cursor="arrow")
def importdxcommand(event=None):
    global currentfilepath
    if renderer is None:
        writehistory("> Import DXF\nViewport is not ready")
        return
    path = filedialog.askopenfilename(
        parent=app, title="Import DXF drawing", filetypes=[("DXF drawing", "*.dxf")]
    )
    if not path:
        return
    try:
        doc = ezdxf.readfile(path)
        modelspace=  doc.modelspace()
        unit_scales = {
            0: 1.0,
            1: 25.4,
            4: 1.0,
            5: 10.0,
            6: 1000.0,
        }
        scale = unit_scales.get(doc.units, 1.0)
        imported = 0
        for entity in modelspace:
            entity_type = entity.dxftype()
            points_2d = []
            closed = False
            if entity_type == "LWPOLYLINE":
                points_2d = [
                    (float(point[0]), float(point[1]))
                    for point in entity.get_points("xy")
                ]
                closed = entity.closed
            elif entity_type == 'LINE':
                start = entity.dxf.start
                end = entity.dxf.end 
                points_2d = [
                    (float(start.x), float(start.y)),
                    (float(end.x), float(end.y))
                ]
            else:
                continue
            if len(points_2d) <2:
                continue
            armor_points = [
                (
                    x* scale,
                    0.0,
                    -y * scale
                )
                for x, y in points_2d
            ]
            rgb = getattr(entity, "rgb", None)
            if rgb is None:
                color = (0.839, 0.651, 0.251, 1.0)
            else:
                color = (
                    rgb[0] / 255,
                    rgb[1] / 255,
                    rgb[2] / 255,
                    1.0
                )
            if renderer.import_polyline(armor_points, color, closed):
                imported+= 1
        renderer.render()
        if imported > 0:
            importedfiles.append(Path(path).name)
            if currentfilepath is None:
                currentfilepath = str(Path(path).resolve())
            updatewindowtitle()
        writehistory(
            f"> Import DXF\nImported {imported} objects"
        )
    except Exception as error:
        writehistory(f"> Import DXF\nImport failed {error}")
def exporttoslicer():
    if renderer is None:
        writehistory("> 3D Print\nVieport is not ready")
        return
    try:
        path = renderer.export_model()
        if not path:
            writehistory("> 3D Print\nExport canceled or there is no printable mesh")
            return
        os.startfile(path)
        writehistory(f">3D Print\nExported and opened {Path(path).name}")
    except Exception as error:
        writehistory(f"> 3D print\nExport failed: {error}")
def save3dmcommand(path=None):
    global currentfilepath
    if renderer is None:
        writehistory("> 3DM\nViewport is not ready")
        return
    scene = renderer.scene_data()
    triangle_exporter = getattr(renderer, "scene_render_triangles", None)
    hatch_id_reader = getattr(renderer, "scene_hatched_ids", None)
    if triangle_exporter is None:
        scene_triangles = []
        writehistory(
            "> 3DM\nThe installed armor_core is outdated; rebuilding it is "
            "required to save extrusions and revolved surfaces. Saving outlines only."
        )
    else:
        scene_triangles = triangle_exporter()
    hatched_ids = set(hatch_id_reader()) if hatch_id_reader is not None else set()
    if not scene and not scene_triangles:
        writehistory("> 3DM\nThere is no supported geometry to export")
        return
    if (path is None and currentfilepath and Path(currentfilepath).suffix.lower() == '.3dm'):
        path = currentfilepath
    if path is None:
        path = filedialog.asksaveasfilename(parent=app, title="Save drawing as 3DM", defaultextension=".3dm",  filetypes=[("Rhino 3D Model", "*.3dm")], initialfile="Armor3D.3dm",)
    if not path:
        return
    try:
        model = rhino3dm.File3dm()
        model.ApplicationName = "Armor 3D"
        exported= 0
        for _object_id, vertices, _color, _height, _selected in scene:
            if len(vertices) < 2:
                continue
            points = [
                rhino3dm.Point3d(float(x), float(-z), float(y))
                for x, y, z, in vertices
            ]
            polyline = rhino3dm.Polyline.CreateFromPoints(points)
            if polyline is not None and polyline.IsValid:
                attributes = rhino3dm.ObjectAttributes()
                if _object_id in hatched_ids:
                    attributes.SetUserString("Armor3D.Hatched", "1")
                model.Objects.AddPolyline(polyline, attributes)
                exported += 1
        if scene_triangles:
            mesh = rhino3dm.Mesh()
            for triangle in scene_triangles:
                first = len(mesh.Vertices)
                for x, y, z in triangle:
                    mesh.Vertices.Add(float(x), float(-z), float(y))
                mesh.Faces.AddFace(first, first + 1, first + 2)
            if mesh.Faces.Count:
                model.Objects.AddMesh(mesh)
                exported += 1
        if exported == 0:
            writehistory("> 3DM\nNo supported polylines were exported")
            return
        if not model.Write(path, 8):
            raise RuntimeError("rhino3dm could not write the file")
        currentfilepath = str(Path(path).resolve())
        updatewindowtitle()
        writehistory(f"> 3DM\nExported {exported} geometry objects to {path}")
    except Exception as error:
        writehistory(f"> 3DM\nExport failed: {error}")

def armorpointfromrhino(point):
    return(
        float(point.X),
        float(point.Z),
        float(-point.Y),)

def polylinepointsfromrhino_curve(curve):
    if isinstance(curve, rhino3dm.LineCurve):
        return [curve.PointAtStart, curve.PointAtEnd]
    if isinstance(curve, rhino3dm.PolylineCurve):
        polyline = curve.ToPolyline()
        if polyline is not None:
            return [polyline[index] for index in range(len(polyline))]

    domain = curve.Domain
    sample_count = 64
    return [
        curve.PointAt(domain.T0 + (domain.T1 - domain.T0) * index / sample_count)
        for index in range(sample_count + 1)
    ]

def extrusionwalltriangles(geometry):
    triangles = []
    for profile_index in range(geometry.ProfileCount):
        bottom_curve = geometry.Profile3d(profile_index, 0.0)
        top_curve = geometry.Profile3d(profile_index, 1.0)
        if bottom_curve is None or top_curve is None:
            continue

        bottom = polylinepointsfromrhino_curve(bottom_curve)
        top = polylinepointsfromrhino_curve(top_curve)
        if len(bottom) != len(top) or len(bottom) < 2:
            continue

        for index in range(len(bottom) - 1):
            b0 = armorpointfromrhino(bottom[index])
            b1 = armorpointfromrhino(bottom[index + 1])
            t0 = armorpointfromrhino(top[index])
            t1 = armorpointfromrhino(top[index + 1])
            triangles.append((b0, b1, t1))
            triangles.append((b0, t1, t0))
    return triangles

def meshtrianglefrom3dmgeometry(geometry):
    mesh = None
    if isinstance(geometry, rhino3dm.Mesh):
        mesh = geometry
    else:
        if isinstance(geometry, rhino3dm.Extrusion):
            mesh = geometry.GetMesh(rhino3dm.MeshType.Any)
        brep = None
        if mesh is None and isinstance(geometry, rhino3dm.Extrusion):
            brep = geometry.ToBrep(False)
        elif isinstance(geometry, rhino3dm.Brep):
            brep = geometry
        elif mesh is None and getattr(geometry, "HasBrepForm", False):
            brep = rhino3dm.Brep.TryConvertBrep(geometry)
        if brep is not None:
            combined = rhino3dm.Mesh()
            for face in brep.Faces:
                facemesh = face.GetMesh(rhino3dm.MeshType.Any)
                if facemesh is not None:
                    combined.Append(facemesh)
            if combined.Faces.Count:
                mesh = combined
    if (mesh is None or mesh.Faces.Count == 0) and isinstance(geometry, rhino3dm.Extrusion):
        profile_triangles = extrusionwalltriangles(geometry)
        if profile_triangles:
            return profile_triangles

    if mesh is None or mesh.Faces.Count == 0:
        return []
    triangles = []
    for index in range(mesh.Faces.Count):
        face_data = mesh.Faces.GetFaceVertices(index)
        if not face_data or not face_data[0]:
            continue
        _, point_a, point_b, point_c, point_d = face_data
        a = armorpointfromrhino(point_a)
        b = armorpointfromrhino(point_b)
        c = armorpointfromrhino(point_c)
        d = armorpointfromrhino(point_d)
        triangles.append((a, b, c))
        if math.dist(c, d) > 1.0e-9:
            triangles.append((a, c, d))
    return triangles
def importmeshcommand():
    if renderer is None:
        writehistory("> Import Mesh\nViewport is not ready")
        return
    path = filedialog.askopenfilename(
    parent=app,
    title="Import 3D Mesh",
    filetypes=[
        ("All files", "*.*"),
        ("STEP files", "*.step"),
        ("STP files", "*.stp"),
        ("OBJ files", "*.obj"),
        ("STL files", "*.stl"),
        ("3MF files", "*.3mf"),
        ("PLY files", "*.ply"),
        ("glTF binary", "*.glb"),
        ("glTF scene", "*.gltf"),],
)
    if not path:
        return
    try:
        import trimesh
        loaded = trimesh.load(path, force='scene', process=False)
        if isinstance(loaded, trimesh.Trimesh):
            scene = trimesh.Scene(loaded)
        else:
            scene = loaded
        mesh = scene.to_geometry()
        if not isinstance(mesh, trimesh.Trimesh) or mesh.is_empty or len(mesh.faces) == 0:
            writehistory("> Import Mesh\nNo mesh faces found in the file")
            return
        facecount = len(mesh.faces)
        maxfaces = 750_000
        if facecount > maxfaces:
            writehistory(f"> Import Mesh\nThis has {facecount:,} triangles, which is too large. Simplify it in a mesh editor and try again")
            return
        isgltf = Path(path).suffix.lower() in (".glb", '.gltf')
        vertices = mesh.vertices
        faces = mesh.faces
        triangles = []
        for face in faces:
            triangle = []
            for vertex_index in face:
                x, y, z = vertices[vertex_index]
                if isgltf:
                    triangle.append((float(x), float(y), float(z)))
                else:
                    triangle.append((float(x), float(z), float(-y)))
            triangles.append(tuple(triangle))
        imported = renderer.import_mesh_triangles(triangles, currentlayercolor)
        renderer.render()
        if imported:
            importedfiles.append(Path(path).name)
            updatewindowtitle()
        writehistory(f"> Imported Mesh\nImported {imported} mesh triangles")
    except ImportError as error:
        missing_module = (getattr(error, "name", None) or "trimesh").split(".")[0]
        package_name = {"PIL": "pillow"}.get(missing_module, missing_module)
        is_3mf_dependency = (
            Path(path).suffix.lower() == ".3mf"
            and missing_module in {"lxml", "networkx"}
        )
        if is_3mf_dependency:
            missing_description = "3MF import dependencies: lxml and networkx"
            install_command = (
                "Install lxml and networkx in the build environment, then rebuild the EXE"
                if getattr(sys, "frozen", False)
                else f'"{sys.executable}" -m pip install lxml networkx'
            )
        else:
            missing_description = f"Python package: {package_name}"
            install_command = (
                f"Rebuild Armor3D with {package_name} included"
                if getattr(sys, "frozen", False)
                else f'"{sys.executable}" -m pip install {package_name}'
            )
        writehistory(
            f"> Import Mesh\nMissing {missing_description}\n"
            f"{install_command}"
        )
    except Exception as error:
        writehistory(f"> Imported Mesh\nImport failed: {error}")

def import3dmcommand():
    global currentfilepath
    if renderer is None:
        writehistory("> Import 3DM\nviewport is not ready")
        return
    path = filedialog.askopenfilename(
        parent=app, title="Import 3DM drawing", filetypes=[("Rhino 3D model", "*.3dm")],)
    if not path:
        return
    try:
        model= rhino3dm.File3dm.Read(path)
        if model is None:
            raise RuntimeError("Could not read this 3DM file")
        imported = 0
        skipped = 0
        for item in model.Objects:
            geometry = item.Geometry
            points = []
            if isinstance(geometry, rhino3dm.LineCurve):
                points = [geometry.PointAtStart, geometry.PointAtEnd]
            elif isinstance(geometry, rhino3dm.PolylineCurve):
                points = [  geometry.Point(index)  for index in range(geometry.PointCount)]
            if points:
                armorpoints = [armorpointfromrhino(point) for point in points ]
                closed = (len(armorpoints) >= 4 and math.dist(armorpoints[0], armorpoints[-1]) <= 0.0001 )
                existing_ids = {
                    object_id for object_id, *_ in renderer.scene_data()
                }
                if renderer.import_polyline(
                    armorpoints,
                    currentlayercolor(),
                    closed,
                ):
                    imported += 1
                    if item.Attributes.GetUserString("Armor3D.Hatched") == "1":
                        new_ids = {
                            object_id for object_id, *_ in renderer.scene_data()
                        } - existing_ids
                        if new_ids:
                            renderer.hatch_objects([min(new_ids)])
                continue
            triangles = meshtrianglefrom3dmgeometry(geometry)
            if triangles:
                imported += renderer.import_mesh_triangles( triangles, currentlayercolor(), )
            else:
                skipped += 1
        renderer.render()
        if imported > 0:
            importedfiles.append(Path(path).name)
            if currentfilepath is None:
                currentfilepath = str(Path(path).resolve())
            loadobjectmaterials()
            refreshobjectrows()
            updatewindowtitle()
        writehistory( f"> Import 3DM\nImported {imported} objects" + (f"; skipped {skipped} unsupported objects" if skipped else ""))
    except Exception as error:
        writehistory(f"> Import 3DM\nImport failed: {error}")
def savedxcommands(path=None):
    global currentfilepath
    if renderer is None:
        writehistory("> DXF\nViewport is not ready")
        return
    scene = renderer.scene_data()
    if not scene:
        writehistory("> DXF\nThere is nothing to export")
        return
    if path is None:
        path = filedialog.asksaveasfilename(
            parent =app, 
            title = "Save drawing as DXF",
            defaultextension=".dxf",
            filetypes=[("DXF drawing", "*.dxf")],
            initialfile = "Armor3D.dxf"
        )
    if not path:
        return
    try:
        doc = ezdxf.new("R2010")
        unit_map = {
            "mm": (units.MM, 1),
            "cm": (units.CM, 1),
            "m": (units.M, 1),
            "in": (units.IN, 0),
            "ft": (units.FT, 0),
        }
        dxf_unit, dxf_measurement = unit_map.get(
            str(uisettings.get("default_units", "mm")).lower(),
            (units.MM, 1),
        )
        doc.units = dxf_unit
        doc.header["$MEASUREMENT"] = dxf_measurement
        doc.layers.add(name='CUT', color=7)
        modelspace = doc.modelspace()
        for object_id, vertices, color, height, selected in scene:
            if len(vertices) <2:
                continue
            points = [
                (float(x), float(-z))
                for x, y, z in vertices]
            closed = (
                len(points) >= 3
                and abs(points[0][0] - points[-1][0]) < 0.0001
                and abs(points[0][1] - points[-1][1]) < 0.0001 )
            if closed:
                points = points[:-1]
            polyline = modelspace.add_lwpolyline(
                points,
                close=closed,
                dxfattribs={
                    "layer":"CUT"
                }
            )
            polyline.rgb=tuple(max(0, min(255, round(channel*255)))
                               for channel in color[:3])
        doc.saveas(path)
        currentfilepath = str(Path(path).resolve())
        updatewindowtitle()
        writehistory(f"> DXF\nSaved to {path}")
    except Exception as error:
        writehistory(f"> DXF\nExport failed: {error}")
def savecommand():
    if not currentfilepath:
        writehistory(
            "> Save \nNo existing file. Choose a save As format"
        )
        opensaveascommand()
        return
    if Path(currentfilepath).suffix.lower() == '.3dm':
        save3dmcommand(currentfilepath)
    else:
        savedxcommands(currentfilepath)


SETTINGSPATH = (Path(os.getenv("APPDATA") or Path.home())
                / 'Armor3D'
                / "ui_settings.json")
DEFAULTSETTINGS = {
    "grid_snap": bool(INSTALLER_STARTUP.get("grid_snap", False)),
    "grid_spacing": 0.1,
    "text_font": "Arial",
    "ortho": bool(INSTALLER_STARTUP.get("ortho", False)),
    "osnap": bool(INSTALLER_STARTUP.get("osnap", False)),
    "gumball": bool(INSTALLER_STARTUP.get("gumball", False)),
    "default_units": str(INSTALLER_STARTUP.get("default_units", "mm")),
    "snap_modes": {
        "End": False,
        "Near": False,
        "Int": False,
        "Mid": False,
        "Cen": False
    },
    "layer_color": "#FFFFFF",
    "panel_ratio": 0.5
}
def loaduisettings():
    try:
        loaded = json.loads(SETTINGSPATH.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            return DEFAULTSETTINGS.copy()
        return {
            **DEFAULTSETTINGS,
            **loaded,
            "snap_modes": {
                **DEFAULTSETTINGS['snap_modes'], 
                **loaded.get("snap_modes", {})
            }
        }
    except (OSError, json.JSONDecodeError, TypeError):
        return DEFAULTSETTINGS.copy()
uisettings= loaduisettings()

gridspacing = float(uisettings.get('grid_spacing', 0.1))
MEMORYPATH = (
    Path(os.getenv("APPDATA", Path.home()))
    / "Armor3D"
    / "chat_memory.json")
MAXMEMORYMESSAGES = 24
def loadchatmemory():
    if not MEMORYPATH.exists():
        return []
    try:
        data = json.loads(MEMORYPATH.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            return []
        return [
            {
                "role": item["role"],
                "content": str(item["content"])[:4000],
            }
            for item in data
            if isinstance(item, dict)
            and item.get("role") in ("user", "assistant")
            and isinstance(item.get("content"), str)
        ][-MAXMEMORYMESSAGES:]
    except (OSError, json.JSONDecodeError):
        return []
def savechatmemory():
    MEMORYPATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = MEMORYPATH.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(chatmemory, indent=2),
        encoding="utf-8",)
    temporary.replace(MEMORYPATH)
def rememberchatmessage(role, content):
    global chatmemory
    chatmemory.append({
        "role": role,
        "content": content[:4000]})
    chatmemory = chatmemory[-MAXMEMORYMESSAGES:]
    savechatmemory()

def getenvpath():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / ".env"
    return Path(__file__).resolve().parent.parent / ".env"
ENVPATH = getenvpath()
def loadaisettings():
    values = {}
    if ENVPATH.exists():
        for line in ENVPATH.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip('"').strip("'")
    model = values.get("ARMOR3D_AI_MODEL", "openai/gpt-5-mini")
    if model in {
        "openai/gpt-6-astra",
        "openai/gpt-6-astra-pro",
        "openai/gpt-6-sol-pro"
    }:
        model = "openai/gpt-6.2-sol"
    return values.get("OPENAI_API_KEY", ""), model
def saveaisettingsfile(api_key, model):
    api_key = api_key.replace("\n", "").strip()
    model = model.replace("\n", "").strip()
    ENVPATH.write_text( f"OPENAI_API_KEY={api_key}\n" f"ARMOR3D_AI_MODEL={model}\n", encoding="utf-8")

def getpath(relativepath):
    if getattr(sys, "frozen", False):
        basepath = Path(sys._MEIPASS)
    else:
        basepath = Path(__file__).resolve().parent.parent
    return str(basepath / relativepath)
FR_PRIVATE = 0x10
def loadfont(fontpath):
    windll.gdi32.AddFontResourceExW(fontpath, FR_PRIVATE, 0)
loadfont(getpath("Assets/Lexend-VariableFont_wght.ttf"))
loadfont(getpath("Assets/Iceland-Regular.ttf"))
try:
    windll.shell32.SetCurrentProcessExplicitAppUserModelID("NMCreator.Armor3D")
except Exception:
    pass
app = ctk.CTk()
_app_icon_photo = None
def apply_app_icon(window):
    global _app_icon_photo
    ico_path = Path(getpath("Assets/armor3d.ico"))
    png_path = Path(getpath("Assets/armor3d.png"))
    try:
        if ico_path.exists():
            window.iconbitmap(default=str(ico_path))
    except Exception:
        pass
    try:
        if png_path.exists():
            _app_icon_photo = ImageTk.PhotoImage(Image.open(png_path).convert("RGBA"))
            window.iconphoto(True, _app_icon_photo)
    except Exception:
        pass
apply_app_icon(app)
app.after(250, lambda: apply_app_icon(app))
from tkinter import font
app.title("Armor 3D - New File")
app.geometry("1100x700")
app.minsize(850, 730)
canvas = Canvas(app, bg="#0B0B0B", highlightthickness=0)
canvas.pack(fill='both', expand=True)
command = ctk.CTkEntry(canvas, placeholder_text="Command:", font=("Lexend", 12), fg_color="#111111", border_color="#383838", text_color="#EAEAEA", placeholder_text_color="#888888")
history = ctk.CTkTextbox( canvas, font=("Lexend", 11), fg_color="#111111", border_color="#383838",  border_width=2)
history_window = canvas.create_window(8, 19, window=history, anchor='nw', height=45)
history.configure(state="disabled")
command_window = canvas.create_window(8, 70, window=command, anchor='nw', height=20)
horizontal = canvas.create_line(100, 100, 1200, 100, fill="#383838", width=3)
vertical = canvas.create_line(100, 100, 100, 850, fill="#383838", width=3)
viewport = Frame(canvas, bg="#080808", bd=0, highlightthickness=0, takefocus=1)
viewport_window = canvas.create_window(101,  101,  window=viewport, anchor="nw", width=700, height=500,)
snapindicator = ctk.CTkLabel(
    viewport,
    text="End",
    width=40,
    height=18,
    corner_radius=3,
    fg_color="#111111",
    text_color="#FFFFFF",
    font=("Iceland", 12),
)

def undoaction(event=None):
    if renderer is None or activecommand not in (None, "polyline"):
        return "break"
    if renderer.undo():
        writehistory("Undo segment" if activecommand == "polyline" else "Undo")
    else:
        writehistory("No segment to undo" if activecommand == "polyline" else "Nothing to undo")
    viewport.focus_set()
    return 'break'

def redoaction(event=None):
    if renderer is None or activecommand is not None:
        return 'break'
    if renderer.redo():
        writehistory("Redo")
    else:
        writehistory("Nothing to redo")
    viewport.focus_set()
    return 'break'
app.bind_all("<Control-z>", undoaction, add="+")
app.bind_all("<Control-y>", redoaction, add="+")
app.bind_all("<Control-Shift-Z>", redoaction, add="+")

snapcursorhorizontal = Frame(viewport, bg="#FFFFFF", bd=0)
snapcursorvertical = Frame(viewport, bg="#FFFFFF", bd=0)
def hidesnapcursor():
    snapcursorhorizontal.place_forget()
    snapcursorvertical.place_forget()
def showsnapcursor(x, y):
    snapcursorhorizontal.place(x=x - 6, y=y - 1, width=12, height=2)
    snapcursorvertical.place(x=x - 1, y=y - 6, width=2, height=12)
    snapcursorhorizontal.lift()
    snapcursorvertical.lift()

def hidesnapindicator(event=None):
    snapindicator.place_forget()
def hideallsnap(event=None):
    snapindicator.place_forget()
    hidesnapcursor()
renderer = None
def initialize_renderer():
    global renderer
    app.update_idletasks()
    renderer = ViewportRenderer(viewport.winfo_id(),  max(1, viewport.winfo_width()), max(1, viewport.winfo_height()),)
    if "syncosnaprenderer" in globals():
        syncosnaprenderer()
    if "syncgridsnaprenderer" in globals():
        syncgridsnaprenderer()
    if "synclayerrenderer" in globals():
        synclayerrenderer()
    if "syncorthorenderer" in globals():
        syncorthorenderer()
    render_frame()
def render_frame():
    if renderer is not None:
        renderer.render()
        app.after(16, render_frame)
def resize_viewport(event):
    if renderer is not None:
        renderer.resize(max(1, event.width), max(1, event.height))
def viewport_mouse_move(event):
    if activecommand == 'arc' and arcstage == 'angle':
        renderer.update_arc_preview(event.x, event.y)
    if renderer is None:
        return
    snapkind = renderer.mouse_move(event.x, event.y)
    updatepicturepreview()
    if activecommand == 'rectangle' and rectanglefirstpoint:
        dimensions = renderer.update_rectangle_preview(
            event.x, event.y
        )
        if dimensions is not None:
            width, height = dimensions
            if not command.get().strip():
                command.configure(placeholder_text=(f"Rectangle: {width:.3f} x {height:.3f}"))
    if activecommand == "circle" and circle_center is not None:
        radius = renderer.update_circle_preview(event.x, event.y)
        if radius is not None and not command.get().strip():
            if circle_measure_mode == "diameter":
                circle_value = radius * 2.0
                circle_label = "Diameter"
            else:
                circle_value = radius
                circle_label = "Radius"
            command.configure(
                placeholder_text=f"{circle_label}: {circle_value:.3f}")
    if activecommand == "copy_place":
        distance = renderer.update_copy_preview(event.x, event.y)
        if distance is not None:
            command.configure(
                placeholder_text=f"Place copy  Distance: {distance:.3f}"
            )
    updatecoords()
    snapposition = renderer.snap_cursor_position()
    if snapposition and (
        activecommand in (
            'polyline', 'curve', 'copy_place', 'circle',
            'mirror_first', 'mirror_second', "distance", "rectangle", "polar_center",
        ) or gridsnapon
    ):
        snap_x, snap_y = map(round, snapposition)
        showsnapcursor(snap_x, snap_y)
        if snapkind and snapkind != 'Grid':
            snapindicator.configure(text=snapkind)
            label_x = min(snap_x+10, viewport.winfo_width()-44)
            label_y = max(2, snap_y-25)
            snapindicator.place(x=label_x, y=label_y)
            snapindicator.lift()
        else:
            hidesnapindicator()
    else:
        hideallsnap()
selection_lines = [Frame(viewport, bg=HOVER_BORDER, bd=0) for _ in range(4)]
selection_fill = Toplevel(app)
selection_fill.withdraw()
selection_fill.overrideredirect(True)
selection_fill.configure(bg=HOVER_BORDER)
selection_fill.attributes("-alpha", 0.16)
selection_fill.transient(app)
try:
    selection_fill.attributes("-disabled", True)
except Exception:
    pass
left_drag_start = None
left_dragged = False
moving_selection = False
def hide_selection_box():
    selection_fill.withdraw()
    for line in selection_lines:
        line.place_forget()
def show_selection_box(start_x, start_y, end_x, end_y):
    left, right = sorted((start_x, end_x))
    top, bottom = sorted((start_y, end_y))
    color = HOVER_BORDER
    width = max(1, right-left)
    height = max(1, bottom-top)
    if width > 4 and height > 4:
        fill_x = viewport.winfo_rootx()+left+2
        fill_y = viewport.winfo_rooty()+top+2
        selection_fill.geometry(f"{width-4}x{height-4}+{fill_x}+{fill_y}")
        selection_fill.deiconify()
        selection_fill.lift()
    else:
        selection_fill.withdraw()
    positions = (
        (left, top, width, 2),
        (left, bottom-1, width, 2),
        (left, top, 2, height),
        (right-1, top, 2, height),
    )
    for line, (x, y, line_width, line_height) in zip(selection_lines, positions):
        line.configure(bg=color)
        line.place(x=x, y=y, width=line_width, height=line_height)
        line.lift()
def viewport_mouse_down(event):
    global rectanglefirstpoint
    global left_drag_start, left_dragged, moving_selection, activecommand, extrude_drag_start_y
    global circle_center, circle_measure_mode, activecommand, pending_text, arcstage
    hidesnapindicator()
    viewport.focus_set()
    if renderer is None:
        return
    if activecommand == 'connect':
        global connectfirstid, connectfirstpoints
        global connectsecondid, connectsecondpoints
        picked = renderer.pick_imported_mesh_point(event.x, event.y)
        if picked is None:
            writehistory("Click a point on an imported mesh")
            return
        meshid, point = picked
        if connectfirstid is None:
            connectfirstid = meshid
        elif len(connectfirstpoints) == 3 and connectsecondid is None:
            connectsecondid = meshid
        if len(connectfirstpoints) < 3:
            if meshid != connectfirstid:
                writehistory("Keep picking points on the first part")
                return
            connectfirstpoints.append(point)
            remaining = 3 - len(connectfirstpoints)
            if remaining:
                writehistory(f"First hole: pick {remaining} more rim points(s)")
            else:
                writehistory("First hole recorded. Pick three points around the second hole")
                command.configure(placeholder_text='Connect: pick 3 points around the second hole')
            return
        if meshid == connectfirstid:
            writehistory("Pick the hole on a different part")
            return
        if connectsecondid is None:
            connectsecondid = meshid
        if meshid != connectsecondid:
            writehistory("Keep picking on the second part")
            return
        connectsecondpoints.append(point)
        if len(connectsecondpoints) < 3:
            writehistory(f"Second hole: pick{3 - len(connectsecondpoints)} more rim points")
            return
        if renderer.connect_mesh_holes(
            connectfirstid, connectfirstpoints, connectsecondid, connectsecondpoints
        ):
            renderer.render()
            writehistory("Connected the hole centers")
        else:
            writehistory("Could not connect those holes. Check the rim picks and hole sizes")
        activecommand = None
        command.delete(0, 'end')
        command.configure(placeholder_text='Command:')
        viewport.configure(cursor='arrow')
        viewport.focus_set()
        return
    if activecommand == 'fillet_select':
        additive = bool(event.state & 0x0001)
        renderer.select_at(event.x, event.y, additive)
        writehistory("Select the second line, then press Enter")
        return
    if activecommand == "trim":
        trimmed = renderer.trim_at(event.x, event.y)
        if trimmed:
            renderer.render()
            writehistory("Trimmed the clicked curve segment")
        else:
            writehistory("No trim intersection found there")
        return
    if activecommand == 'revolve_select':
        selected = renderer.select_at(event.x, event.y, False)
        if selected is None:
            writehistory("Click directly on a closed shape")
            return
        startrevolveaxis()
        return
    if activecommand in ("revolve_axis_first", "revolve_axis_second"):
        renderer.mouse_move(event.x, event.y)
        pickrevolveaxispoint()
        return
    if activecommand in ('explode', 'join'):
        additive = bool(event.state & 0x0001)
        selected = renderer.select_at(event.x, event.y, additive)
        name = 'Join' if activecommand == 'join' else "Explode"
        if selected is None:
            writehistory(f"Click an object to {name.lower()}")
        else:
            renderer.render()
            writehistory(f"Selected for {name}. Click more objects or press enter")
        return
    if activecommand == "text_place":
        renderer.mouse_move(event.x, event.y)
        position = renderer.cursor_world_position()
        if position is None:
            writehistory("Could not get a grid position; click in the viewport again")
            return
        created = renderer.draw_text(pending_text, tuple(position), pendingtextsize, pendingtextfont, 'sans', None)
        if created:
            renderer.render()
            writehistory(f"Placed text: {pending_text}")
            pending_text = ""
            activecommand = None
            command.configure(placeholder_text="Command:")
            viewport.configure(cursor="arrow")
        else:
            writehistory("Could not place text there")
        return
    if activecommand in ("picture_first", "picture_second"):
        pickpicturecorner(event)
        return
    if activecommand == 'rotate_select':
        additive = bool(event.state & 0x0001)
        selected = renderer.select_at(event.x, event.y, additive)
        if selected is None:
            writehistory("Click an object to select it")
        else:
            renderer.render()
            writehistory('Select more objects or press Enter to continue')
        return
    if activecommand in ('mirror_select', 'copy_select', 'polar_select'):
        hide_selection_box()
        left_drag_start = (event.x, event.y)
        left_dragged = False
        return
    if activecommand in ('mirror_first', "mirror_second"):
        renderer.mouse_move(event.x, event.y)
        pickmirrorpoint()
        return   
    if activecommand in ('copy_base', 'copy_place'):
        renderer.mouse_move(event.x, event.y)
        pickcopypoint(event.x, event.y)
        return
    if activecommand == 'polar_center':
        renderer.mouse_move(event.x, event.y)
        pickpolarcenter()
        return
    if activecommand == 'angle':
        pickanglepoint(event)
        return
    if activecommand == 'distance':
        pickdistancepoint(event)
        return
    if activecommand == 'rectangle':
        renderer.mouse_move(event.x, event.y)
        if not rectanglefirstpoint:
            if renderer.begin_rectangle(event.x, event.y):
                rectanglefirstpoint = True
                command.delete(0, 'end')
                command.configure(placeholder_text="Rectangle: select opposite corner")
                writehistory("Select opposite corner")
        else:
            renderer.update_rectangle_preview(event.x, event.y)
            if renderer.commit_rectangle():
                rectanglefirstpoint = False
                activecommand = None
                command.delete(0, 'end')
                command.configure(placeholder_text="Command:")
                writehistory("Rectangle created")
                viewport.configure(cursor='arrow')
                viewport.focus_set()
        return
    if activecommand == "circle":
        if circle_center is None:
            if renderer.begin_circle(event.x, event.y):
                circle_center = True
                circle_measure_mode = None
                command.delete(0, 'end')
                command.configure(placeholder_text="Choose Radius or Diameter")
                writehistory("Choose Radius or Diameter")
                viewport.focus_set()
        else:
            renderer.update_circle_preview(event.x, event.y)
            if renderer.commit_circle(64):
                circle_center = None
                circle_measure_mode = None
                activecommand = None
                command.delete(0, 'end')
                command.configure(placeholder_text='Command:')
                writehistory("Circle created")
                viewport.configure(cursor='arrow')
        return
    if activecommand == 'extrude_select':
        selected_shape = renderer.select_at(event.x, event.y, False)
        if selected_shape is None:
            writehistory("Click directly on a closed shape")
            command._entry.focus_set()
            return
        command.delete(0, 'end')
        command.configure(placeholder_text="")
        writehistory("Shape selected. Type a positive or negative height and press Enter, or leave it blank and press Enter to drag.")
        app.after_idle(focusextrudeheight)
        return
    if activecommand in ("extrude_input", "extrude_ready"):
        renderer.mouse_move(event.x, event.y)
        if renderer.begin_extrude_drag():
            activecommand = 'extrude_drag'
            extrude_drag_start_y = event.y
            command.configure(placeholder_text="")
            writehistory("Extruding: drag up or down, then release to finish")
            viewport.focus_set()
        else:
            writehistory("Extrude requires one selected closed shape")
            command._entry.focus_set()
        return
    if activecommand == 'arc':
        renderer.mouse_move(event.x, event.y)
        if arcstage == 'start':
            if renderer.begin_arc_start(event.x, event.y):
                arcstage = 'end'
                command.configure(placeholder_text='Arc: click end point')
                writehistory("Click the arc's end point")
            return
        if arcstage == 'end':
            if renderer.set_arc_end(event.x, event.y):
                arcstage = 'angle'
                command.delete(0, 'end')
                command.configure(placeholder_text='Arc: move cursor to choose side, type angle, press Enter')
                writehistory("Move the cursor to choose the arc side, type an angle, then press Enter")
                app.after_idle(command._entry.focus_force)
            return
    if activecommand is None:
        hide_selection_box()
        additive = bool(event.state & 0x0001)
        moving_selection = renderer.begin_move_selected( 
            event.x,
            event.y
        )
        if not moving_selection and not additive:
            selected_shape = renderer.select_at(
                event.x, event.y, False
            )
            if selected_shape is not None:
                renderer.clear_picture_selection()
                moving_selection = renderer.begin_move_selected(event.x, event.y)
        if moving_selection:
            left_drag_start = None
            left_dragged = False
            viewport.configure(cursor='fleur')
        else:
            left_drag_start = (event.x, event.y)
            left_dragged = False
    elif renderer is not None:
        renderer.mouse_move(event.x, event.y)
        closed_polyline = renderer.mouse_button(True)
        if closed_polyline:
            closecompletedpolyline()
        elif activecommand == 'polyline':
            command.delete(0, 'end')
            command.configure(
                placeholder_text="Pick next point or type distance"
            )
            renderer.set_polyline_distance(None)
            viewport.focus_set()
        elif activecommand == 'curve':
            command.delete(0, 'end')
            command.configure(placeholder_text="Pick next fit point, right click to finihs")
            viewport.focus_set()
def viewport_left_drag(event):
    global left_dragged
    if activecommand == "picture_second":
        renderer.mouse_move(event.x, event.y)
        updatepicturepreview()
        return
    if activecommand == "extrude_drag" and extrude_drag_start_y is not None:
        height = (extrude_drag_start_y-event.y) * 0.02
        renderer.preview_extrude_drag(height)
        command.configure(placeholder_text="")
        return
    if moving_selection:
        if renderer is not None:
            renderer.move_selected(event.x, event.y)
            snapposition = renderer.snap_cursor_position()
            if gridsnapon and snapposition:
                snap_x, snap_y = map(round, snapposition)
                showsnapcursor(snap_x, snap_y)
            else:
                hidesnapcursor()
        return
    if (activecommand not in (None, "mirror_select", "copy_select", "polar_select") or left_drag_start is None):
        return
    dx = event.x-left_drag_start[0]
    dy = event.y-left_drag_start[1]
    if dx*dx + dy*dy < 25:
        return
    left_dragged = True
    show_selection_box(left_drag_start[0], left_drag_start[1], event.x, event.y)
def viewport_mouse_up(event):
    global left_drag_start, left_dragged, moving_selection, activecommand, extrude_drag_start_y
    if renderer is None:
        return
    if activecommand in ("picture_first", "picture_second"):
        return
    if activecommand == "extrude_drag":
        global extrude_drag_start_y
        renderer.end_extrude_drag(True)
        extrude_drag_start_y = None
        activecommand = None
        command.delete(0, 'end')
        command.configure(placeholder_text='Command: ')
        viewport.configure(cursor='arrow')
        writehistory("Extrude finished")
        return
    if activecommand in ("mirror_select", "copy_select", "polar_select"):
        additive = bool(event.state & 0x0001)
        if left_drag_start is not None:
            if left_dragged:
                count= renderer.select_box(
                    left_drag_start[0],
                    left_drag_start[1],
                    event.x,
                    event.y,
                    additive
                )
            else:
                renderer.select_at(
                    event.x, event.y, additive
                )
                count = selectedobjectcount()
            if count:
                command.configure(
                    placeholder_text = (f'{count} selected. Press Enter')
                )
            else:
                command.configure(
                    placeholder_text=("Select objects, then press enter")
                )
        hide_selection_box()
        left_drag_start = None
        left_dragged = False
        return
    
    if moving_selection:
        hidesnapcursor()
        renderer.end_move_selected()
        moving_selection = False
        viewport.configure(cursor="arrow")
        return
    if activecommand is not None:
        renderer.mouse_button(False)
        return
    if left_drag_start is None:
        return
    additive = bool(event.state & 0x0001)
    if left_dragged:
        renderer.select_box(
            left_drag_start[0],
            left_drag_start[1],
            event.x,
            event.y,
            additive)
        renderer.select_picture_box(
            left_drag_start[0],
            left_drag_start[1],
            event.x,
            event.y,
            additive)
    else:
        selected_shape = renderer.select_at(
            event.x,
            event.y,
            additive)
        if selected_shape is None:
            renderer.select_picture_at(event.x, event.y, additive)
        elif not additive:
            renderer.clear_picture_selection()
    hide_selection_box()
    left_drag_start = None
    left_dragged = False
def viewport_right_down(event):
    global last_right_drag, rightpresspos, rightpresstime, rightdragged
    viewport.focus_set()
    hideallsnap()
    last_right_drag = (event.x, event.y)
    rightpresspos = (event.x, event.y)
    rightpresstime = event.time
    rightdragged= False
def viewport_right_drag(event):
    global last_right_drag, rightdragged
    if last_right_drag is None:
        return
    if rightpresspos is not None:
        total_x = event.x-rightpresspos[0]
        total_y = event.y - rightpresspos[1]
        if total_x * total_x + total_y * total_y > 25:
            rightdragged = True
    if renderer is not None:
        dx  = event.x- last_right_drag[0]
        dy = event.y - last_right_drag[1]
        if event.state & 0x0001:
            renderer.orbit(dx, dy)
        else:
            renderer.pan(dx, dy)
    last_right_drag = (event.x, event.y)
def viewport_right_up(event):
    global last_right_drag, rightpresspos, rightdragged
    clicktime = event.time - rightpresstime
    if not rightdragged and clicktime < 350:
        if activecommand is not None:
            finishactivecommand()
        elif lastcommand is not None:
            repeatlastcommand()
    last_right_drag = None
    rightpresspos = None
    rightdragged = False
def viewport_wheel(event):
    if renderer is not None:
        renderer.zoom(event.delta / 120)
def viewport_key(event, pressed):
    if (pressed and event.keysym == 'Return' and activecommand =='mirror_select'):
        confirmmirrorselection()
        return 'break'
    if pressed and event.keysym == 'Return' and activecommand == 'rotate_select':
        if renderer.selected_geometry_count() == 0:
            writehistory("Select at least one object first")
            return 'break'
        beginrotateoptions()
        return 'break'
    if pressed and event.keysym == 'Return' and activecommand == 'copy_select':
        confirmcopyselection()
        return 'break'
    if pressed and event.keysym == "Return" and activecommand =='polar_select':
        confirmpolarselection()
        return 'break'
    if event.keysym in ("2", "K_2"):
        return
    if pressed and event.keysym in ("Delete", "BackSpace"):
        if renderer is not None and activecommand is None:
            deleted = renderer.delete_selected()
            if deleted:
                writehistory(f"Deleted {deleted} object{'s' if deleted != 1 else ''}")
        return "break"
    if renderer is not None:
        renderer.key_event(event.keysym, pressed)
def viewport_focus_out(event):
    if renderer is not None:
        for key in ("w", "a", "s", "d", "Up", "Down", "Left", "Right"):
            renderer.key_event(key, False)
viewport.bind("<Configure>", resize_viewport)
viewport.bind("<Motion>", viewport_mouse_move)
viewport.bind("<ButtonPress-1>", viewport_mouse_down)
viewport.bind("<B1-Motion>", viewport_left_drag)
viewport.bind("<ButtonRelease-1>", viewport_mouse_up)
viewport.bind("<ButtonPress-3>", viewport_right_down)
viewport.bind("<B3-Motion>", viewport_right_drag)
viewport.bind("<ButtonRelease-3>", viewport_right_up)
viewport.bind("<MouseWheel>", viewport_wheel)
viewport.bind("<KeyPress>", lambda event: viewport_key(event, True))
viewport.bind("<KeyRelease>", lambda event: viewport_key(event, False))
viewport.bind("<FocusOut>", viewport_focus_out)
viewport.bind("<Leave>", hideallsnap)

shadow_lines = [canvas.create_line(0, 0, 0, 0, fill=color, width=2, smooth=True, splinesteps=20, state="hidden",)
    for color in ("#282828", "#1D1D1D", "#151515")]
current_offset = 16
panel_ratio = max(0.25, min(0.8, float(uisettings.get("panel_ratio", 0.5))))
animating=False
def update_shadow(width, height, offset=16):
    left = width *(1-panel_ratio) + offset
    for i, line in enumerate(shadow_lines):
        x = left - 6 + i *2
        canvas.coords(line, x+16, 0, x+5, 5, x, 16, x, height-16, x+5, height-5, x+16, height)

def resize_cmd_boxes(width):
    if sidebar.winfo_manager():
        box_width = min(width-16, width*(1-panel_ratio)+ current_offset-28)
    else:
        box_width = width-16
    canvas.itemconfig(command_window, width=box_width)
    canvas.itemconfig(history_window, width=box_width)
snapwindow = None

def resizethings(event):
    canvas.coords(horizontal, 100, 100, event.width, 100)
    canvas.coords(vertical, 100, 100, 100, event.height)
    canvas.itemconfig(viewport_window, width=max(1, event.width - 101), height=max(1, event.height - 101))
    resize_cmd_boxes(event.width)
    update_shadow(event.width, event.height, current_offset)
    if snapwindow is not None:
        canvas.itemconfig(snapwindow, height=max(25, event.height - 515))
canvas.bind("<Configure>", resizethings)
past_commands= []
history_index = 0

activecommand = None
lastcommand = None
whiteviewmode = False
pendingrendermode = False
mirrorpoint1= None
polarcenter = None

def selectedobjectcount():
    if renderer is None:
        return 0
    return sum(
        1
        for _, _, _, _, selected in renderer.scene_data()
        if selected
    )
def startmirror(event=None):
    global activecommand, mirrorpoint1
    mirrorpoint1 = None
    revolveaxisstart = None
    revolveaxisend = None
    command.delete(0, 'end')
    if selectedobjectcount() == 0:
        activecommand = "mirror_select"
        command.configure(
            placeholder_text="Select object, then press Enter"
        )
        writehistory(
            "> Mirror\nSelect object, then press Enter"
        )
    else:
        activecommand = 'mirror_first'
        renderer.set_construction_snap(True)
        renderer.start_polyline()
        command.configure(
            placeholder_text="Pick first point of mirror line"
        )
        writehistory("> Mirror\nPick first point of mirror line")
    viewport.focus_set()
def confirmmirrorselection():
    global activecommand
    if selectedobjectcount() == 0:
        writehistory("No object selected")
        command.configure(
            placeholder_text = "Select object, then press enter")
        return
    activecommand='mirror_first'
    renderer.set_construction_snap(True)
    renderer.start_polyline()
    command.configure(
        placeholder_text="Pick first point of mirror line"
    )
    writehistory("Pick first point of mirror line")
    viewport.focus_set()
def pickrevolveaxispoint():
    global activecommand, revolveaxissstart, revolveaxisend
    position= renderer.cursor_world_position()
    if position is None:
        writehistory("Could not get a point there. Click again")
        return
    point = (float(position[0]), float(position[1]), float(position[2]))
    if activecommand == 'revolve_axis_first':
        revolveaxissstart = point
        activecommand = 'revolve_axis_second'
        command.configure(placeholder_text='Pick second point of revolve axis')
        writehistory("Pick second point of revolve axis")
    elif activecommand == 'revolve_axis_second':
        if revolveaxissstart is None:
            startrevolveaxis()
            return
        if sum((point[i] - revolveaxissstart[i]) ** 2 for i in range(3)) < 0.000001:
            writehistory("The two axis points must be different. Pick the second point again")
            return
        revolveaxisend = point
        activecommand = "revolve_input"
        command.delete(0, 'end')
        command.insert(0, '360')
        command._entry.selection_range(0, 'end')
        command.configure(placeholder_text='')
        writehistory("Enter a revolve angle and press Enter (360 makes a full turn)")
        app.after_idle(command._entry.focus_force)
def pickmirrorpoint():
    global activecommand, mirrorpoint1
    position = renderer.cursor_world_position()
    if position is None:
        return
    if activecommand == 'mirror_first':
        mirrorpoint1 = (position[0], position[1])
        renderer.mouse_button(True)
        renderer.mouse_button(False)
        points = renderer.active_polyline_data()
        if points:
            mirrorpoint1 = (
                points[0][0],
                points[0][2]
            )
        activecommand = 'mirror_second'
        command.configure(placeholder_text="Pick second point of mirror line")
        writehistory("Pick second point of mirror line")
    elif activecommand == 'mirror_second':
        secondpoint = (position[0], position[1])
        renderer.cancel_polyline()
        renderer.set_construction_snap(False)
        mirrored = renderer.mirror_selected(
            mirrorpoint1,
            secondpoint
        )
        activecommand = None
        mirrorpoint1 = None
        revolveaxisstart = None
        revolveaxisend = None
        command.configure(placeholder_text='Command:')
        viewport.configure(cursor='arrow')
        writehistory(
            f"Mirrored {mirrored} object"
            f"{'s' if mirrored != 1 else ''}"
        )

def startcopy(event=None):
    global activecommand
    command.delete(0, "end")
    if selectedobjectcount() == 0:
        activecommand = "copy_select"
        command.configure(placeholder_text="Select objects, then press Enter")
        writehistory("> Copy\nSelect objects, then press Enter")
    else:
        begincopyplacement()
    viewport.focus_set()

def begincopyplacement():
    global activecommand
    count = renderer.begin_copy()
    if count == 0:
        writehistory("No objects selected")
        return
    activecommand = "copy_base"
    command.configure(placeholder_text="Pick base point")
    writehistory("Pick base point")
    viewport.configure(cursor="crosshair")
    viewport.focus_set()

def confirmcopyselection():
    if selectedobjectcount() == 0:
        writehistory("No objects selected")
        command.configure(placeholder_text="Select objects, then press Enter")
        return
    begincopyplacement()

def pickcopypoint(x, y):
    global activecommand
    if activecommand == "copy_base":
        if renderer.set_copy_base(x, y):
            activecommand = "copy_place"
            command.configure(
                placeholder_text="Place copy; right-click when finished"
            )
            writehistory("Pick destination point")
    elif activecommand == "copy_place":
        renderer.update_copy_preview(x, y)
        count = renderer.place_copy()
        if count:
            writehistory(
                f"Copied {count} object{'s' if count != 1 else ''}"
            )
def startpolararray(event=None):
    global activecommand, polarcenter
    polarcenter = None
    command.delete(0, 'end')
    if renderer is None:
        return
    if selectedobjectcount() == 0:
        activecommand = 'polar_select'
        command.configure(
            placeholder_text = "Select objects, then press Enter"
        )
        writehistory(
            "> ArrayPolar\nSelect objects, then press enter"
        )
    else:
        beginpolarcenter()
    viewport.focus_set()
def confirmpolarselection():
    if selectedobjectcount() == 0:
        writehistory("No objects selected")
        command.configure(placeholder_text="Select objects, then press enter")
        return
    beginpolarcenter()
def beginpolarcenter():
    global activecommand
    activecommand = 'polar_center'
    renderer.set_construction_snap(True)
    renderer.start_polyline()
    command.delete(0, 'end')
    command.configure(placeholder_text="Pick center of polar array")
    writehistory("Pick center of polar array")
    viewport.configure(cursor='crosshair')
    viewport.focus_set()
def pickpolarcenter():
    global activecommand, polarcenter
    position = renderer.cursor_world_position()
    if position is None:
        return
    renderer.mouse_button(True)
    renderer.mouse_button(False)
    points = renderer.active_polyline_data()
    if points:
        point = points[0]
        polarcenter  = (point[0], point[1], point[2])
    else:
        polarcenter = (position[0], position[2], position[1])
    renderer.cancel_polyline()
    renderer.set_construction_snap(False)
    activecommand = 'polar_count'
    command.delete(0, 'end')
    command.configure(placeholder_text="Number of items, including original")
    writehistory("Enter number of items")
    app.after_idle(command._entry.focus_set)
def writehistory(text):
    history.configure(state='normal')
    history.insert('end', text+ '\n')
    history.see("end")
    history.configure(state='disabled')
anglefirstline = None
def startangle(event=None):
    global activecommand, anglefirstline
    if renderer is None:
        return
    anglefirstline = None
    activecommand = 'angle'
    renderer.start_polyline()
    command.delete(0, 'end')
    command.configure(placeholder_text="Angle: pick first line start")
    writehistory("> Angle\nPick first line start")
    viewport.configure(cursor = 'crosshair')
    viewport.focus_set()
def pickanglepoint(event):
    global activecommand, anglefirstline
    if renderer is None:
        return
    renderer.mouse_move(event.x, event.y)
    renderer.mouse_button(True)
    renderer.mouse_button(False)
    points = renderer.active_polyline_data()
    if len(points) < 2:
        if anglefirstline is None:
            message = 'Angle: pick first line end'
        else:
            message = "Angle: pick second line end"
        command.configure(placeholder_text=message)
        return
    current_line = (points[-2], points[-1])
    renderer.cancel_polyline()
    if anglefirstline is None:
        anglefirstline = current_line
        renderer.start_polyline()
        command.configure(placeholder_text="Angle: pick second line start")
        writehistory("Pick second line")
        viewport.focus_set()
        return
    first_start, first_end = anglefirstline
    second_start, second_end = current_line
    first_vector = (
        first_end[0] - first_start[0],
        first_end[1] - first_start[1],
        first_end[2] - first_start[2]
    )
    second_vector= (
        second_end[0] - second_start[0],
        second_end[1] - second_start[1],
        second_end[2] - second_start[2]
    )
    first_length = math.sqrt(sum(value* value for value in second_vector))
    second_length = math.sqrt(sum(value * value for value in second_vector))
    if first_length <= 0.000001 or second_length <= 0.000001:
        writehistory("Angle failed: a line has zero length")
        anglefirstline = None
        activecommand = None
        command.configure(placeholder_text='Command:')
        viewport.configure(cursor="arrow")
        return
    dotproduct = sum(
        first*second
        for first, second in zip(first_vector, second_vector)
        )
    cosine = dotproduct / (first_length * second_length)
    cosine = max(-1.0, min(1.0, cosine))
    angle = math.degrees(math.acos(cosine))
    anglefirstline= None
    activecommand = None
    command.delete(0, 'end')
    command.configure(placeholder_text=f'Angle: {angle:.2f} degrees')
    writehistory(f"Angle = {angle:.2f} degrees")
    viewport.configure(cursor='arrow')
    viewport.focus_set()
def startdistance(event=None):
    global activecommand
    if renderer is None:
        return
    activecommand = 'distance'
    renderer.start_polyline()
    command.delete(0, 'end')
    command.configure(placeholder_text=("Distance - pick first point"))
    writehistory("> Distance\nPick first point")
    viewport.configure(cursor='crosshair')
    viewport.focus_set()
def pickdistancepoint(event):
    global activecommand
    if renderer is None:
        return
    renderer.mouse_move(event.x, event.y)
    renderer.mouse_button(True)
    renderer.mouse_button(False)
    points = renderer.active_polyline_data()
    if len(points) < 2:
        command.configure(placeholder_text="Distance: pick second point")
        writehistory("Pick second point")
        return
    first = points[-2]
    second = points[-1]
    dx = second[0] - first[0]
    dy = second[1] - first[1]
    dz = second[2] - first[2]
    distance = math.sqrt(dx * dx + dy * dy + dz * dz)
    renderer.cancel_polyline()
    activecommand = None
    command.delete(0, 'end')
    command.configure(placeholder_text=f"Distance: {distance:.3f}")
    writehistory(f"Distance = {distance:.3f}")
    viewport.configure(cursor='arrow')
    viewport.focus_set()
def startpolyline(event=None):
    global activecommand
    activecommand = 'polyline'
    if renderer is not None:
        renderer.start_polyline()
    viewport.configure(cursor="crosshair")
    command.delete(0, 'end')
    command.configure(placeholder_text = "Pick first point")
    writehistory("> Polyline\nPick first point")
    viewport.focus_set()
def startcurve(event=None):
    global activecommand
    if renderer is None:
        return
    activecommand = 'curve'
    syncgridsnaprenderer()
    renderer.start_curve()
    command.delete(0, 'end')
    command.configure(
        placeholder_text='Pick curve control points'
    )
    writehistory(
        "> Curve\nSelect curve points"
    )
    viewport.configure(cursor='crosshair')
    viewport.focus_set()
def startconnect(event=None):
    global activecommand
    global connectfirstid, connectfirstpoints
    global connectsecondid, connectsecondpoints
    connectfirstid = None
    connectfirstpoints = []
    connectsecondid = None
    connectsecondpoints = []
    activecommand = 'connect'
    command.delete(0, 'end')
    command.configure(placeholder_text='Connect: click 3 points around the first hole')
    writehistory(
        "> Connect\nClick three points aroudnt he first hole rim,"
        "then three points around the second")
    viewport.configure(cursor='crosshair')
    viewport.focus_set()
def startjoin(event=None):
    global activecommand
    activecommand = 'join'
    command.delete(0, 'end')
    command.configure(placeholder_text="Select objects to join")
    writehistory("> Join\nSelect objects to join")
    viewport.focus_set()
def startexplode(event=None):
    global activecommand
    activecommand = "explode"
    command.delete(0, "end")
    command.configure(placeholder_text = "Select objects to explode")
    writehistory("> Explode\nSelect objects to explode")
    viewport.focus_set()
def startarc(event=None):
    global activecommand, arcstage
    if renderer is None:
        return
    activecommand = 'arc'
    arcstage = 'start'
    renderer.start_arc()
    command.delete(0, 'end')
    command.configure(placeholder_text='Arc: click start point')
    writehistory("> Arc\nClick the start point")
    viewport.configure(cursor='crosshair')
    viewport.focus_set()
def startrectangle(event=None):
    global activecommand, rectanglefirstpoint
    if renderer is None:
        return
    syncgridsnaprenderer()
    renderer.cancel_rectangle()
    renderer.start_rectangle()
    rectanglefirstpoint = False
    activecommand = 'rectangle'
    command.delete(0, 'end')
    command.configure(placeholder_text="Rectangle: select first corner")
    writehistory("> Rectangle\nSelect first corner")
    viewport.configure(cursor='crosshair')
    viewport.focus_set()

def starttext(event=None):
    if renderer is None:
        return
    opentextdialog()
def opentextdialog():
    global activecommand, pending_text, pendingtextfont, pendingtextsize
    shade = Toplevel(app)
    shade.overrideredirect(True)
    shade.geometry(f"{app.winfo_width()}x{app.winfo_height()}"
                   f"+{app.winfo_rootx()}+{app.winfo_rooty()}")
    shade.attributes("-alpha", 0.55)
    shade.configure(bg='black')
    dialog = ctk.CTkToplevel(app)
    dialog.withdraw()
    dialog.overrideredirect(True)
    dialog.configure(fg_color="#0B0B0B")
    dialog.geometry(f"600x340+{app.winfo_rootx() + (app.winfo_width()-600)//2}+{app.winfo_rooty() + (app.winfo_height()-340)//2}")
    panel = ctk.CTkFrame(dialog, fg_color="#111111", border_color="#555555", border_width=2, corner_radius=8)
    panel.pack(fill='both', expand=True, padx=4, pady=4)
    ctk.CTkLabel(panel, text='Create Text', font=("Lexend", 17)).place(x=22, y=16)
    text_entry = ctk.CTkEntry(panel, width=250, placeholder_text='Type text here', text_color='#EAEAEA')
    text_entry.place(x=24, y=62)
    fonts= renderer.get_fonts() or ["Arial"]
    savedfont = uisettings.get('text_font', "Arial")
    if savedfont not in fonts:
        savedfont = 'Arial' if "Arial" in fonts else fonts[0]
    fontvar = ctk.StringVar(value=savedfont)
    fontbutton = Canvas(panel, width=250, height=34, bg='#111111', highlightthickness=0, cursor='hand2')
    fontbox = fontbutton.create_rectangle(2, 2, 248, 32, fill='#111111', outline='#383838', width=1)
    fontlabel = fontbutton.create_text(12, 17, text=savedfont, anchor='w', fill='#EAEAEA', font=("Iceland", 14))
    fontarrow = fontbutton.create_text(234, 17, text='v', fill='#EAEAEA', font=("Iceland", 12))
    fontbutton.place(x=24, y=116)
    row_height = 26
    popupheight = min(156, max(row_height, len(fonts) * row_height))
    fontpopup = Canvas(panel, width=250, height=popupheight, bg="#111111", highlightthickness=1, highlightbackground="#555555", yscrollincrement=row_height,)
    fontpopup.configure(scrollregion=(0, 0, 250, len(fonts) * row_height))
    fontrowboxes = []
    for index, name in enumerate(fonts):
        y= index * row_height
        box = fontpopup.create_rectangle(2, y, 248, y+row_height, fill='#111111', outline="")
        fontpopup.create_text(12, y+row_height //2, text=name, anchor='w', fill='#EAEAEA', font=("Iceland", 13))
        fontrowboxes.append(box)
    def choosefont(index):
        if not 0 <= index < len(fonts):
            return
        selected = fonts[index]
        fontvar.set(selected)
        uisettings['text_font'] = selected
        saveuisettings()
        fontbutton.itemconfig(fontlabel, text=selected)
        fontpopup.place_forget()
        refreshpreview()
    def fontpopupclick(event):
        index = int(fontpopup.canvasy(event.y) // row_height)
        choosefont(index)
    def fontpopupmotion(event):
        hovered = int(fontpopup.canvsy(event.y) // row_height)
        for index, box in enumerate(fontrowboxes):
            fontpopup.itemconfig(box, fill="242424" if index == hovered else "#111111")
    def togglefontpopup(_event=None):
        if fontpopup.winfo_ismapped():
            fontpopup.place_forget()
        else:
            fontpopup.place(x=24, y=151)
            fontpopup.tk.call("raise", fontpopup._w)
    fontbutton.bind("<Button-1>", togglefontpopup)
    fontpopup.bind("<Button-1>", fontpopupclick)
    fontpopup.bind("<Motion>", fontpopupmotion)
    fontpopup.bind("<MouseWheel>", lambda event: fontpopup.yview_scroll(-1 if event.delta > 0 else 1, 'units'))
    sizevar = ctk.StringVar(value='1.0')
    sizeentry = ctk.CTkEntry(panel, width=100, textvariable=sizevar, text_color="#EAEAEA")
    sizeentry.place(x=24, y=168)
    ctk.CTkLabel(panel, text='Size', font=("Lexend", 12)).place(x=135, y=170)
    preview = ctk.CTkLabel(panel, text='Text Preview', width=280, height=180, fg_color="#0B0B0B", text_color="#EAEAEA")
    preview.place(x=292, y=62)
    def refreshpreview(*_):
        text = text_entry.get() or "Text preview"
        try:
            previewsize = max(10, min(40, int(float(sizevar.get()) * 24)))
        except ValueError:
            previewsize = 16
        preview.configure(text=text, font=(fontvar.get(), previewsize))
    def close():
        dialog.destroy()
        shade.destroy()
    def placetext():
        global activecommand, pending_text, pendingtextfont, pendingtextsize
        value = text_entry.get().strip()
        try:
            size = float(sizevar.get())
        except ValueError:
            size = 0
        if not value:
            text_entry.configure(border_color='#B9533c')
            return
        if not math.isfinite(size) or size <= 0:
            sizeentry.configure(border_color='#B9533C')
            return
        pending_text = value
        pendingtextfont = fontvar.get()
        pendingtextsize = size
        activecommand = 'text_place'
        command.delete(0, 'end')
        command.configure(placeholder_text='')
        writehistory(f"> Text\\nClick in the viewport to place: {value}")
        close()
        app.after_idle(viewport.focus_force)
    def ontextchange(_event=None):
        refreshpreview()
    text_entry.bind("<KeyRelease>", ontextchange)
    sizevar.trace_add('write', refreshpreview)
    def maketextbutton(label, x, callback):
        button = Canvas(panel, width=110, height=34, bg='#111111', highlightthickness=0, cursor='hand2')
        box = button.create_rectangle(2, 2, 108, 32, fill='#111111', outline='#383838', width=1)
        text = button.create_text(55, 17, text=label, fill='#EAEAEA', font=("Iceland", 15))
        def onenter(_event):
            button.itemconfig(box, fill="#383838")
            button.itemconfig(text, fill="#FFFFFF")
        def onleave(_event):
            button.itemconfig(box, fill="#111111")
            button.itemconfig(text, fill="#EAEAEA")
        button.bind("<Enter>", onenter)
        button.bind("<Leave>", onleave)
        button.bind("<Button-1>", lambda _event: callback())
        button.place(x=x, y=275)
    maketextbutton("Cancel", 310, close)
    maketextbutton("Place", 440, placetext)
    dialog.deiconify()
    dialog.lift()
    dialog.grab_set()
    text_entry.focus_force()
    refreshpreview()
def starttrim(event=None):
    global activecommand
    activecommand = 'trim'
    command.delete(0, 'end')
    command.configure(placeholder_text='Trim: click the piece to remove')
    trim_ids = [row[0] for row in renderer.scene_data()]
    renderer.select_objects_by_ids(trim_ids)
    renderer.render()
    writehistory("> Trim\nAll drawing curves selected as cutters. Click a piece to remove.")
    viewport.configure(cursor='crosshair')
    viewport.focus_set()
def startrender():
    global activecommand, pendingrendermode
    pendingrendermode = not whiteviewmode
    activecommand = 'render_confirm'
    command.delete(0, 'end')
    command.configure(state='normal', placeholder_text='', text_color='#EAEAEA')
    command._deactivate_placeholder()
    command._entry.configure(state="normal", fg="#EAEAEA", insertbackground="#EAEAEA",)
    target = 'on' if pendingrendermode else "off"
    writehistory( f"> Render\nTurn white viewport mode {target}? Type yes or no, then press Enter")
    command._entry.focus_force()

def startplaceholdercmd(name, message):
    global activecommand
    activecommand = name.lower().replace(" ", "")
    command.delete(0, "end")
    command.configure(placeholder_text=message)
    writehistory(F"> {name}\n{message}")
    viewport.focus_set()
def starthatch(event=None):
    global activecommand
    command.delete(0, 'end')
    if renderer is None:
        return
    count = renderer.hatch_selected()
    if count: 
        writehistory(
            f"> Hatch\nHatched {count} closed object"
            f"{'s' if count != 1 else ''}"
        )
    else:
        writehistory(
            "> Hatch\nSelect a fully closed object first"
        )
    activecommand = None
    command.configure(placeholder_text='Command: ')
    viewport.focus_set()
def runnamedcommand(name):
    global lastcommand
    normalized = name.lower().replace(" ", "")
    actions = {
        "polyline": startpolyline,
        "render": startrender,
        'pline': startpolyline,
        "connect": startconnect,
        "hatch": starthatch,
        'curve': startcurve,
        "importmesh": importmeshcommand,
        "rotate": startrotate,
        'crv': startcurve,
        "extrudeheight": extrudeheightcommand,
        "extrudeh": extrudeheightcommand,
        "circle": start_circle,
        'print3d': exporttoslicer,
        '3dprint': exporttoslicer,
        'slicer': exporttoslicer,
        "join": startjoin,
        "explode": startexplode,
        'exp': startexplode,
        'rectangle': startrectangle,
        "rect": startrectangle,
        "arraypolar": startpolararray,
        "polararray": startpolararray,
        'text': starttext,
        'txt': starttext,
        'distance': startdistance,
        "angle": startangle,
        "revolve": startrevolve,
        "extrude": startextrude,
        "mirror": startmirror,
        "copy": startcopy,
        "new": newfilecommand,
        "save": savecommand,
        "picture": importimagecommand,
        "3dm": save3dmcommand,
        "dxf": savedxcommands,
        "file": open_file_menu,
        "analyze": openanalyzemenu,
        "tools": opentoolsmenu,
        'saveas': opensaveascommand,
        "png": savepngcommand,
        "fillet": startfillet,
        "trim": starttrim,
        "arc": startarc,
        "import": importdxcommand,
        "importdxf": importdxcommand,
        "import3dm": import3dmcommand,
    }
    action = actions.get(normalized)
    if action is None:
        return False
    if activecommand is not None:
        cancelactivecommand()
    if normalized not in ("file", "analyze", "tools"):
        lastcommand = name
    action()
    return True
def repeatlastcommand():
    global lastcommand
    if lastcommand is None:
        return
    previous = lastcommand
    runnamedcommand(previous)
def closeactivecommand(commit=False):
    global revolveaxissstart, revolveaxisend
    global rectanglefirstpoint
    global polarcenter
    global activecommand, circle_center, circle_measure_mode
    global picturefirstpoint, picturefilename
    global anglefirstline
    if activecommand == 'extrude_drag' and renderer is not None:
        renderer.end_extrude_drag(False)
    if activecommand is None:
        return
    if activecommand == 'polar_center' and renderer is not None:
        renderer.cancel_polyline()
        renderer.set_construction_snap(False)
    if activecommand in ("polar_select", "polar_center", 'polar_count'):
        polarcenter = None
    if activecommand == 'angle' and renderer is not None:
        renderer.cancel_polyline()
        anglefirstline = None
    if activecommand == 'distance' and renderer is not None:
        renderer.cancel_polyline()
    if activecommand in ('mirror_first', 'mirror_second') and renderer is not None:
        renderer.cancel_polyline()
        renderer.set_construction_snap(False)
    if activecommand == 'rectangle' and renderer is not None:
        renderer.cancel_rectangle()
        rectanglefirstpoint = False
    if activecommand == 'circle' and renderer is not None:
        renderer.cancel_circle()
    if activecommand in ('copy_base', 'copy_place') and renderer is not None:
        renderer.cancel_copy()
    if activecommand == 'curve' and renderer is not None:
        if commit:
            renderer.finish_curve()
            writehistory("Curve created")
        else:
            renderer.cancel_curve()
    if activecommand == "polyline" and renderer is not None:
        if commit:
            renderer.finish_polyline()
        else:
            renderer.cancel_polyline()
    if activecommand in ("picture_first", "picture_second") and renderer is not None:
        renderer.remove_reference_image()
        picturefirstpoint = None
        picturefilename = None
    circle_center = None
    circle_measure_mode = None
    writehistory("Command ended")
    if activecommand in ("revolve_select", "revolve_axis_first", 'revolve_axis_second', 'revolve_input'):
        revolveaxissstart = None
        revolveaxisend = None
    activecommand = None
    command.delete(0, 'end')
    command.configure(placeholder_text = "Command:")
    hidesnapindicator()
    viewport.configure(cursor="arrow")
    viewport.focus_set()

def closecompletedpolyline():
    global activecommand
    if activecommand != "polyline":
        return
    writehistory("Polyline closed")
    activecommand = None
    command.delete(0, 'end')
    command.configure(placeholder_text="Command:")
    hidesnapindicator()
    viewport.configure(cursor="arrow")
    viewport.focus_set()

def finishactivecommand():
    closeactivecommand(commit=True)

def cancelactivecommand(event=None):
    closeactivecommand(commit=False)
    return "break"
app.bind("<Escape>", cancelactivecommand)
command.bind("<Escape>", cancelactivecommand)
viewport.bind("<Escape>", cancelactivecommand)
def runcmd(event):
    global history_index, activecommand, arcstage
    global circle_center, circle_measure_mode
    global polarcenter
    global whiteviewmode
    global pending_text
    global rotatemode
    if activecommand == 'arc' and arcstage == 'angle':
        try:
            degrees=  float(command.get().strip())
        except ValueError:
            writehistory("Type an arc angle between 1 and 359 degrees")
            return 'break'
        if not 1.0 <= degrees <= 359.0:
            writehistory("Arc angle must be between 1 and 359 degrees")
            return 'break'
        if renderer.set_arc_degrees(degrees) and renderer.commit_arc():
            writehistory(f"Arc created: {degrees:g} degrees")
            activecommand = None
            arcstage = None
            command.delete(0, 'end')
            command.configure(placeholder_text ='Command:')
            viewport.configure(cursor='arrow')
            viewport.focus_set()
        else:
            writehistory("Could not create the arc; move the cursor to one side of the chord")
        return 'break'
    if activecommand == 'fillet_select':
        selected_count = sum(1 for row in renderer.scene_data() if row[4])
        if selected_count != 2:
            writehistory("Select exactly two lines, then press Enter")
            return 'break'
        activecommand = 'fillet_radius'
        command.delete(0, 'end')
        command.configure(placeholder_text="")
        app.after_idle(command._entry.focus_force)
        writehistory("Type the fillet radius and press Enter")
        return 'break'
    if activecommand == "fillet_radius":
        try:
            radius = float(command.get().strip())
        except ValueError:
            writehistory("Type a positive numeric radius")
            return "break"
        if radius <= 0:
            writehistory("Radius must be greater than 0")
            return 'break'
        applyfillet(radius)
        activecommand = None
        command.delete(0, 'end')
        command.configure(placeholder_text="Command:")
        viewport.configure(cursor='arrow')
        viewport.focus_set()
        return 'break'
    if activecommand == 'rotate_mode':
        typed_mode = command.get().strip().lower()
        if typed_mode not in ('xy', 'z'):
            writehistory("Type XY or Z, then press Enter")
            app.after_idle(focusrotateentry)
            return 'break'
        rotatemode = typed_mode
        activecommand = 'rotate_angle'
        command.delete(0, 'end')
        command.configure(placeholder_text='', text_color="#EAEAEA")
        writehistory(f"Rotate mode: {typed_mode.upper()}\nEnter degrees and press Enter")
        app.after_idle(focusrotateentry)
        return 'break'
    if activecommand == 'explode':
        count = renderer.explode_selected()
        renderer.render()
        if count:
            writehistory(f"Exploded into {count} line segments")
        else:
            writehistory("Select a polyline or curve first")
        activecommand = None
        command.delete(0, 'end')
        command.configure(placeholder_text='Command:')
        viewport.configure(cursor='arrow')
        viewport.focus_set()
        return 'break'
    if activecommand == 'join':
        count = renderer.join_selected()
        renderer.render()
        if count:
            writehistory(f"Joined {count} connected objects into one polyline")
        else:
            writehistory("Select at least two connected open lines or polylines")
        activecommand = None
        command.delete(0, 'end')
        command.configure(placeholder_text='Command:')
        viewport.configure(cursor='arrow')
        viewport.focus_set()
        return 'break'
    if activecommand == 'rotate_angle':
        try:
            degrees = float(command.get().strip())
        except ValueError:
            writehistory("Enter a numeric angle, such as 45 or -90")
            app.after_idle(focusrotateentry)
            return 'break'
        if not math.isfinite(degrees) or degrees == 0 or abs(degrees) > 360:
            writehistory("Angle must be between -360 and 360, and not zero")
            app.after_idle(focusrotateentry)
            return 'break'
        count = renderer.rotate_selected_objects(degrees, rotatemode)
        renderer.render()
        if count:
            writehistory(f"Rotated {count} objects(s) {degrees:g} degrees around {rotatemode.upper()}")
            activecommand = None
            rotatemode = None
            command.delete(0, 'end')
            command.configure(placeholder_text='Command:')
            viewport.configure(cursor='arrow')
            viewport.focus_set()
        else:
            writehistory("Select at least one supported object to rotate")
        return 'break'
    if activecommand == 'revolve_input':
        global revolveaxissstart, revolveaxisend
        if revolveaxissstart is None or revolveaxisend is None:
            writehistory("Pick two points for the revolve axis first")
            startrevolveaxis()
            return 'break'
        try:
            degrees = float(command.get().strip())
        except ValueError:
            writehistory("Enter a numeric angle, such as 360")
            app.after_idle(command._entry.focus_force)
            return 'break'
        if not math.isfinite(degrees) or degrees == 0 or abs(degrees) > 360:
            writehistory("Revolve angle must be between -360 and 360, and not zero")
            app.after_idle(command._entry.focus_force)
            return 'break'
        created = renderer.revolve_selected_around(
            degrees,
            revolveaxissstart, revolveaxisend
        )
        renderer.render()
        if created: 
            writehistory(f"Revolved {created} profiles(s) aroudn the picked line by {degrees:g} degrees")
            activecommand = None
            revolveaxissstart = None
            revolveaxisend = None
            command.delete(0, 'end')
            command.configure(placeholder_text='Command:')
            viewport.configure(cursor='arrow')
            viewport.focus_set()
        else:
            writehistory("Revolve needs a selected closed profile and two different axis points")
            app.after_idle(command._entry.focus_force)
        return 'break'
    if activecommand == "text_input":
        pending_text = command.get().strip()
        if not pending_text:
            writehistory("Enter some text first")
            app.after_idle(command._entry.focus_force)
            return "break"
        activecommand = "text_place"
        command.delete(0, "end")
        command.configure(placeholder_text="")
        writehistory(f"Text: {pending_text}\nClick a position in the viewport to place it")
        app.after_idle(viewport.focus_force)
        return "break"
    if activecommand == 'render_confirm':
        global pendingrendermode
        answer = command.get().strip().lower()
        if answer in ('yes', 'y', 'on'):
            if pendingrendermode is not None:
                whiteviewmode = pendingrendermode
                renderer.set_white_viewport(whiteviewmode)
                renderer.render()
            writehistory("White viewport mode on" if whiteviewmode else "White viewport mode off")
        elif answer not in ("no", 'n', 'cancel'):
            writehistory("Type yes or no, then press enter")
            command._entry.focus_force()
            return 'break'
        pendingrendermode = None
        activecommand = None
        command.delete(0, 'end')
        command.configure(placeholder_text='Command:')
        viewport.focus_set()
        return 'break'
    if activecommand in ("extrude_select", "extrude_input"):
        typed = command.get().strip()
        if not typed:
            count_selected = selectedobjectcount()
            if count_selected == 0:
                writehistory("Click a closed shape first")
                command.focus_set()
                return 'break'
            if count_selected != 1:
                writehistory("Type a height to extrude multiple selected shapes")
                command.focus_set()
                return 'break'
            if activecommand == "extrude_input":
                writehistory("Type a positive or negative height and press Enter. To use drag, drag vertically in the viewport.")
                app.after_idle(focusextrudeheight)
                return 'break'
            activecommand = 'extrude_ready'
            command.delete(0, 'end')
            command.configure(placeholder_text="")
            writehistory("Extrude ready. Drag vertically, then release to finish.")
            viewport.configure(cursor='crosshair')
            viewport.focus_set()
            return 'break'
        try:
            height = float(typed)
        except ValueError:
            writehistory("Enter a numeric extrusion height")
            command.focus_set()
            return 'break'
        if not math.isfinite(height) or abs(height) > 100_000:
            writehistory("Height must be between  -100000 and 100000")
            command.focus_set()
            return 'break'
        count = renderer.extrude(height)
        renderer.render()
        if count:
            writehistory(f"Extruded {count} closed shapes(s) to height {height:g}")
            activecommand = None
            command.delete(0, 'end')
            command.configure(placeholder_text="Command:")
            viewport.configure(cursor='arrow')
            viewport.focus_set()
        else:
            writehistory("No selected closed shapes could be extruded")
            command.focus_set()
        return 'break'
    if activecommand == 'polar_select':
        confirmpolarselection()
        return 'break'
    if activecommand == 'polar_count':
        typed = command.get().strip()
        try:
            item_count = int(typed)
        except ValueError:
            writehistory("Enter a whole number from 2 to 360")
            return 'break'
        if not 2<= item_count <= 360:
            writehistory("Array count must be from 2 to 360")
            return 'break'
        source_count = selectedobjectcount()
        created = renderer.polar_array(item_count, polarcenter)
        if created:
            writehistory(
                f"Created polar array: {item_count} items for "
                f"{source_count} selected object"
                f"{'s' if source_count != 1 else ''}"
            )
        else:
            writehistory("Polar array could not be created")
        polarcenter= None
        activecommand = None
        command.delete(0, 'end')
        command.configure(placeholder_text='Command:')
        viewport.configure(cursor='arrow')
        return 'break'
    if activecommand == "mirror_select":
        confirmmirrorselection()
        return "break"
    if activecommand == "copy_select":
        confirmcopyselection()
        return "break"
    if activecommand == 'circle':
        typed= command.get().strip()
        normalized = typed.lower()
        if circle_center is None:
            writehistory("Select the circle center first")
            return 'break'
        if normalized in ("radius", "r"):
            circle_measure_mode = 'radius'
            command.delete(0, 'end')
            command.configure(placeholder_text="Enter radius")
            writehistory("Enter radius")
            app.after_idle(viewport.focus_set)
            return 'break'
        if normalized in ('diameter', 'd'):
            circle_measure_mode = 'diameter'
            command.delete(0, 'end')
            command.configure(placeholder_text="Enter diameter")
            writehistory("Enter diameter")
            app.after_idle(viewport.focus_set)
            return 'break'
        try:
            value = float(typed)
        except ValueError:
            writehistory("Enter Radius, Diamter, or a numeric value")
            return 'break'
        if value <= 0:
            writehistory("Circle size must be greater than zero")
            return 'break'
        radius = (value/2.0 if circle_measure_mode=='diameter' else value)
        if renderer.set_circle_radius(radius):
            if renderer.commit_circle(64):
                shown_mode = circle_measure_mode or 'radius'
                writehistory(f"Circle created - {shown_mode.title()}: {value:g}")
                circle_center = None
                circle_measure_mode = None
                activecommand = None
                command.delete(0, 'end')
                command.configure(placeholder_text="Command:")
                viewport.configure(cursor='arrow')
                viewport.focus_set()
        return 'break'
    if activecommand == 'polyline':
        typed = command.get().strip()
        try: 
            distance = float(typed)
        except ValueError:
            writehistory(f"Invalid distance: {typed}")
            return 'break'
        if distance <= 0:
            writehistory("Distance must be greater than zero")
            return 'break'
        if renderer.commit_polyline_distance(distance):
            command.delete(0, 'end')
            command.configure(
                placeholder_text = f"Polyline: {distance:g} units placed"
            )
            writehistory(f"Distance: {distance:g}")
            viewport.focus_set()
        else:
            writehistory("Pick the first polyline point before entering a value")
        return 'break'
    typed = command.get().strip()
    if not typed:
        return "break"
    command.delete(0, "end")
    past_commands.append(typed)
    history_index = len(past_commands)
    if not runnamedcommand(typed):
        writehistory(
            f"> {typed}\nCommand not found")
        command.configure(
            placeholder_text="Command:")
        viewport.focus_set()
    return "break"
command.bind("<Return>", runcmd)
def viewport_return_for_explode(event):
    if activecommand in ("explode", "join", 'fillet_select'):
        return runcmd(event)
    return None
viewport.bind("<Return>", viewport_return_for_explode, add="+")
commandnames = ["Polyline", "Curve", "Join", "Explode", "Rectangle", "Text", "File", "New", "Save", "Save as", '3DM', "PNG", "DXF", "Analyze", "Distance", "Angle", "Tools", "Revolve", "Extrude", "Mirror", "Copy",
                'Circle', "Fillet", "Trim", "Arc", "Picture", "Import DXF", "Import", "hatch", "ArrayPolar", "PolarArray", "ExtrudeHeight", "Rotate", "3D Print", "Print3D", "Slicer", "Import Mesh", "Connect"]
def handlenewconfirmation(event):
    if activecommand != "confirmnew":
        return
    key = event.keysym.lower()
    if key == 'y':
        createnewfile()
    elif key == 'n':
        cancelnewfile()
    elif key == 'escape':
        cancelnewfile()
    return 'break'
command.bind("<KeyPress>", handlenewconfirmation, add="+")
command._entry.configure(selectbackground="#111111", selectforeground="#EAEAEA")
def updatepolylinedistance(event=None):
    if activecommand != 'polyline' or renderer is None:
        return
    typed= command.get().strip()
    if not typed:
        renderer.set_polyline_distance(None)
        return
    try:
        distance=  float(typed)
    except ValueError:
        renderer.set_polyline_distance(None)
        return
    renderer.set_polyline_distance(
        distance if distance >0 else None
    )
def updatecircleoptionsuggestion(event=None):
    if event is not None and event.keysym in (
        "BackSpace",
        'Delete',
        'Return',
        'Escape',
    ):
        return
    if activecommand != 'circle' or circle_center is None:
        return
    if circle_measure_mode is not None:
        return
    value = command.get()
    try: 
        if command._entry.selection_present():
            selection_start = int(command._entry.index("sel.first"))
            typed= value[:selection_start]
        else:
            typed=value
    except Exception:
        typed = value
    typed = typed.strip()
    if not typed or not typed.isalpha():
        return
    match = next((option for option in ("Radius", "Diameter")   if option.lower().startswith(typed.lower()) ), None)
    if match is None:
        return
    typed_length = len(typed)
    command.delete(0, 'end')
    command.insert(0, match)
    command._entry.selection_range(typed_length, "end")
    command._entry.icursor(typed_length)

def updaterotatemodsuggestion(event=None):
    if activecommand != 'rotate_mode':
        return
    if event is not None and event.keysym in (
        "Return", 'Escape', "BackSpace", "Delete", 'Left', 'Right', 'Up', "Down"
    ):
        return
    typed = command.get().strip().lower()
    if not typed:
        return
    if typed == "y" or typed.startswith("x") or typed.startswith("y"):
        match = "XY"
    elif typed.startswith("z"):
        match = "Z"
    else:
        return
    if command.get() != match:
        command.delete(0, 'end')
        command.insert(0, match)
        command._entry.icursor('end')

def updatecommandsuggestion(event=None):
    if activecommand == 'rotate_mode':
        updaterotatemodsuggestion(event)
        return
    if activecommand == 'circle' and circle_center is not None:
        updatecircleoptionsuggestion(event)
        return
    if activecommand is not None:
        return
    if event is not None and event.keysym in (
        "Return",
        "Up",
        "Down",
        "Left",
        "Right",
        "Escape",
        'Tab',
        "bracketright",
        "BackSpace",
        "Delete"
    ):
        return
    value = command.get()
    try:
        if command._entry.selection_present():
            selection_start = int(
                command._entry.index('sel.first')
            )
            typed = value[:selection_start]
        else:
            typed = value
    except Exception:
        typed = value
    typed = typed.strip()
    if not typed: 
        return
    typedkey = typed.lower().replace(" ", "")
    exactmatch = any(
        name.lower().replace(" ", "") == typedkey
        for name in commandnames
    )
    if exactmatch:
        command.delete(0, 'end')
        command.insert(0, typed)
        command._entry.icursor("end")
        return
    match = next(
        (
            name for name in commandnames
            if name.lower()
            .replace(" ", "")
            .startswith(typedkey)
        ), None
    )
    if match is None:
        return
    typedlength = len(typed)
    command.delete(0, "end")
    command.insert(0, match)
    command._entry.selection_range(typedlength, "end")
    command._entry.icursor(typedlength)
def commandbackspace(event):
    if activecommand == "confirmnew":
        return "break"
    return None
command._entry.bind("<KeyRelease>", updatecommandsuggestion, add='+')
command._entry.bind("<KeyPress-BackSpace>", commandbackspace, add="+")
command._entry.bind("<KeyPress>", handlenewconfirmation, add='+')
command._entry.bind("<KeyRelease>", updatepolylinedistance, add='+')
def insertextrudecharacter(char):
    if getattr(command, "_placeholder_text_active", False):
        command._deactivate_placeholder()
    try:
        if command._entry.selection_present():
            command._entry.selection_clear()
    except Exception:
        pass
    command._entry.insert("end", char)
    command._entry.icursor("end")
def handleextrudeentrykey(event):
    if activecommand not in ("extrude_select", "extrude_input"):
        return None
    if event.keysym == 'Return':
        runcmd(event)
        return 'break'
    if event.char and event.char in "0123456789+-.eE":
        insertextrudecharacter(event.char)
        return 'break'
    return None
command._entry.bind("<KeyPress>", handleextrudeentrykey, add="+")
def typecmduni(event):
    if event.state & 0x0004:
        return
    focused = app.focus_get()
    if focused is command._entry:
        if (
            activecommand == "circle"
            and circle_center is not None
            and command._placeholder_text_active
            and event.char
            and (event.char.isalpha() or event.char in "0123456789.") ):
            command.insert(0, event.char)
            app.after_idle(updatecommandsuggestion)
            return "break"
        return
    if activecommand == 'render_confirm':
        if event.keysym == 'Return':
            return runcmd(event)
        if event.keysym == 'BackSpace':
            if command.get():
                command.delete(len(command.get()) -1, 'end')
            return 'break'
        if event.char and event.char.isalpha():
            command.configure(state='normal', placeholder_text="",text_color="#EAEAEA")
            command._deactivate_placeholder()
            command._entry.configure(state='normal', fg="#EAEAEA", insertbackground="#EAEAEA")
            command._entry.focus_force()
            command._entry.insert("end", event.char)
            command._entry.icursor('end')
            return 'break'
        return 'break'
    if focused is not None:
        widget_class = focused.winfo_class()
        if widget_class in (
            "Entry",
            "TEntry",
            "Text" ):
            return
    if activecommand == 'arc' and arcstage == 'angle':
        if event.char and event.char in "0123456789.":
            command._entry.focus_set()
            command.insert("end", event.char)
            return 'break'
        return
    if activecommand == 'polyline':
        if event.char and event.char in "0123456789.":
            command._entry.focus_set()
            command.insert("end", event.char)
            app.after_idle(updatepolylinedistance)
            return 'break'
        return
    if activecommand == "circle" and circle_center is not None:
        if event.char and (
            event.char.isalpha()
            or event.char in "0123456789."):
            command._entry.focus_set()
            command.insert(0, event.char)
            command._entry.icursor("end")
            app.after_idle(updatecommandsuggestion)
            return "break"
        return
    if activecommand == 'polar_count':
        if event.char and event.char.isdigit():
            command._entry.focus_set()
            command.insert('end', event.char)
            command._entry.icursor("end")
            return 'break'
        return
    if activecommand in ("extrude_select", "extrude_input"):
        if event.keysym == "Return":
            return runcmd(event)
        if event.char and event.char in "0123456789+-.eE":
            app.after_idle(command._entry.focus_force)
            insertextrudecharacter(event.char)
            return "break"
        return
    if activecommand == 'text_input':
        if event.keysym == 'Return':
            return runcmd(event)
        if event.char and event.char.isprintable():
            command._entry.focus_force()
            if command._placeholder_text_active:
                command._deactivate_placeholder()
            command._entry.insert('end', event.char)
            command._entry.icursor("end")
            return 'break'
        return
    if activecommand in ('rotate_mode', 'rotate_angle'):
        if event.keysym == 'Return':
            return runcmd(event)
        allowed= 'xyz' if activecommand == 'rotate_mode' else "0123456789+-.eE"
        if event.char and event.char in allowed:
            command.configure(state="normal", placeholder_text="", text_color="#EAEAEA")
            command._deactivate_placeholder()
            command._entry.configure(state="normal", fg="#EAEAEA", insertbackground="#EAEAEA")
            command._entry.focus_force()
            if command._entry.selection_present():
                command._entry.delete("sel.first", 'sel.last')
            command._entry.insert("end", event.char)
            command._entry.icursor('end')
            if activecommand == 'rotate_mode':
                app.after_idle(updatecommandsuggestion)
            return 'break'
        return 'break'
    if activecommand is not None:
        return
    if event.char and event.char.isprintable():
        command._entry.focus_set()
        command.insert("end", event.char)
        app.after_idle(updatecommandsuggestion)
        return 'break'
app.bind("<KeyPress>", typecmduni, add="+")
def browse_commands(event):
    global history_index
    if not past_commands:
        return "break"
    if event.keysym == 'Up':
        history_index = max(0, history_index-1)
    else:
        history_index = min(len(past_commands), history_index+1)
    command.delete(0, "end")
    if history_index < len(past_commands):
        command.insert(0, past_commands[history_index])
    return "break"
command.bind("<Up>", browse_commands)
command.bind("<Down>", browse_commands)

def saveviewportpng():
    closefilemenu()
    app.after(250, openpngdialog)
def openpngdialog():
    app.update_idletasks()
    x = viewport.winfo_rootx()
    y= viewport.winfo_rooty()
    w, h = viewport.winfo_width(), viewport.winfo_height()
    shot = ImageGrab.grab(bbox=(x, y, x+w, y+h), all_screens=True)
    vx, vy=x - app.winfo_rootx(), y - app.winfo_rooty()
    selected = [0, 0, w, h]
    dragstart = [None]
    dragbox = [None]
    selecting = [False]
    overlay = Toplevel(app)
    overlay.overrideredirect(True)
    overlay.geometry(f"{app.winfo_width()}x{app.winfo_height()}" f"+{app.winfo_rootx()}+{app.winfo_rooty()}")
    overlay.attributes("-alpha", 0.55)
    shade = Canvas(overlay, bg='black', highlightthickness=0, cursor='arrow')
    shade.pack(fill='both', expand=True)
    diaglog  = ctk.CTkToplevel(app)
    diaglog.overrideredirect(True)
    diaglog.configure(fg_color='#0B0B0B')
    dx = app.winfo_rootx() + (app.winfo_width()-560)//2
    dy = app.winfo_rooty() + (app.winfo_height()-320)//2
    diaglog.geometry(f"560x320+{dx}+{dy}")
    panel = ctk.CTkFrame(diaglog, fg_color="#111111", corner_radius=8, border_color="#555555", border_width=2)
    panel.pack(fill='both', expand=True, padx=4, pady=4)
    diaglog.lift()
    def follow_app(event):
        if event.widget is not app:
            return
        ax, ay = app.winfo_rootx(), app.winfo_rooty()
        aw, ah = app.winfo_width(), app.winfo_height()
        overlay.geometry(f"{aw}x{ah}+{ax}+{ay}")
        diaglog.geometry(f"560x320+{ax+(aw-560)//2}+{ay+(ah-320)//2}")
    follow_id = app.bind("<Configure>", follow_app, add="+")
    def close():
        app.unbind("<Configure>", follow_id)
        diaglog.destroy()
        overlay.destroy()
    def textbutton(text, width, height, command, fontsize=18):
        button=Canvas(panel, width=width, height=height, bg="#111111", highlightthickness=0, cursor='hand2')
        label = button.create_text(width//2, height//2, text=text, fill='#EAEAEA', font=("Iceland", fontsize))
        button.label_id = label
        button.enabled = True
        button.bind("<Enter>", lambda e: button.itemconfig(label, fill='#FFFFFF' if button.enabled else "#777777"))
        button.bind("<Leave>", lambda e: button.itemconfig(label, fill='#EAEAEA' if button.enabled else "#777777"))
        button.bind("<Button-1>", lambda e: command() if button.enabled else None)
        return button
    def pixelbox():
        return (  round(selected[0] * shot.width / w),  round(selected[1] * shot.height / h),  round(selected[2] * shot.width / w),  round(selected[3] * shot.height / h))
    scale = StringVar(value="100")
    ctk.CTkLabel(panel, text="Save as PNG", font=("Lexend", 17)).place(x=22, y=15)
    textbutton("×", 40, 40, close, 24).place(x=495, y=8)
    ctk.CTkLabel(panel, text="Scale (%)", font=("Lexend", 12)).place(x=24, y=75)
    scale_entry = ctk.CTkEntry(panel, width=95, textvariable=scale)
    scale_entry.place(x=24, y=106)
    ctk.CTkLabel(panel, text="Preview", font=("Lexend", 12)).place(x=230, y=42)
    preview = ctk.CTkLabel(panel, text="", width=290, height=170, fg_color="#0B0B0B" )
    preview.place(x=230, y=70)
    dimensions = ctk.CTkLabel(panel, text='', font=("Lexend", 11))
    dimensions.place(x=230, y=245)
    def refresh(*_):
        try:
            percent = int(scale.get())
        except ValueError:
            percent = 0
        valid = 1 <= percent <= 100
        scale_entry.configure(border_color = HOVER_BORDER if valid else "#B9533C" )
        save_button.enabled = valid
        save_button.itemconfig(save_button.label_id, fill="#EAEAEA" if valid else "#777777")
        save_button.configure(cursor="hand2" if valid else "arrow")
        if not valid:
            return
        cropped = shot.crop(pixelbox())
        out_w = max(1, round(cropped.width * percent/100))
        out_h = max(1, round(cropped.height * percent / 100))
        image = cropped.resize((out_w, out_h), Image.Resampling.LANCZOS)
        image.thumbnail((280, 160), Image.Resampling.LANCZOS)
        preview.configure(image=ctk.CTkImage(light_image=image, dark_image=image, size=image.size))
        dimensions.configure(text=f"{out_w} x {out_h} px")
    def set_area():
        selecting[0] = True
        diaglog.withdraw()
        overlay.attributes("-alpha", 0.25)
        shade.focus_set()
    def position(event):
        return(max(0, min(w, event.x-vx)), max(0, min(h, event.y-vy)))
    def insideview(event):
        return vx <= event.x <= vx+w and vy <= event.y <= vy+h
    def cancel_drag():
        if dragbox[0] is not None:
            shade.delete(dragbox[0])
            dragbox[0] = None
        dragstart[0] = None

    def star_drag(event):
        if not selecting[0]:
            return
        if not (vx <= event.x<=  vx +w and vy <= event.y <= vy+h):
            return
        dragstart[0] = position(event)
        dragbox[0] = shade.create_rectangle( event.x, event.y, event.x, event.y, outline="#FFFFFF", width=3)
    def movedrag(event):
        if not selecting[0] or dragstart[0] is None:
            return
        if dragstart[0] is None:
                return
        px, py = position(event)
        sx, sy = dragstart[0]
        shade.coords(dragbox[0], vx+sx, vy+sy, vx+px, vy+py)
    def enddrag(event):
        if not selecting[0] or dragstart[0] is None:
            return
        if dragstart[0] is None:
            return
        sx, sy = dragstart[0]
        px, py = position(event)
        if abs(px-sx) >= 5 and abs(py-sy) >= 5:
            selected[:] = [min(sx, px), min(sy, py), max(sx, px), max(sy, py)]
        cancel_drag()
        selecting[0] = False
        shade.configure(cursor="arrow")
        overlay.attributes("-alpha", 0.55)
        diaglog.deiconify()
        diaglog.lift()
        refresh()
    def save():
        path = filedialog.asksaveasfilename(parent=diaglog, title='Save viewport as PNG', defaultextension=".png", filetypes=[("PNG image", "*.png")], initialfile = 'Armor3D.png')
        if not path:
            return
        cropped = shot.crop(pixelbox())
        percent = int(scale.get())
        size = (max(1, round(cropped.width * percent /100)), max(1, round(cropped.height * percent/100)))
        cropped.resize(size, Image.Resampling.LANCZOS).save(path, "PNG")
        close()
    textbutton("Set", 95, 42, set_area).place(x=18, y=164)
    save_button = textbutton("Save", 115, 42, save)
    save_button.place(x=412, y=258)
    def bringdialogfront():
        if diaglog.winfo_exists() and not selecting[0]:
            diaglog.lift()
            diaglog.focus_set()
    def shadeclick(event):
        if selecting[0]:
            star_drag(event)
        else:
            app.after_idle(bringdialogfront)
            return "break"
    shade.bind("<ButtonPress-1>", shadeclick)
    shade.bind("<ButtonRelease-1>", enddrag)
    shade.bind("<B1-Motion>", movedrag)
    shade.bind("<Escape>", lambda event: close())
    shade.bind("<Motion>", lambda e: shade.configure(cursor='crosshair' if selecting[0] and insideview(e) else "arrow"))
    shade.bind("<Leave>", lambda e: cancel_drag())
    diaglog.bind("<Escape>", lambda event: close())
    scale.trace_add("write", refresh)
    refresh()
        
filez = canvas.create_text(24, 8, text="File", font=("Lexend", 8), fill='#EAEAEA')
canvas.tag_bind(filez, "<Enter>", lambda event: canvas.itemconfig(filez, fill="#777777"))
canvas.tag_bind(filez, "<Leave>", lambda event: canvas.itemconfig(filez, fill="#EAEAEA"))
filemenu = Canvas(app, width=160, height=104, bg="#111111",  highlightthickness=1, highlightbackground="#555555")
menu_rows = []
for i, name in enumerate(("New", "Save", "Save As")): 
    y=4 + i * 32
    box = filemenu.create_rectangle(4, y, 155, y +30, fill="", outline="")
    label = filemenu.create_text(12, y+15, text=name, anchor='w', fill="#EAEAEA", font=("Iceland", 13))
    menu_rows.append((box, label))
def menu_motion(event):
    hovered = (event.y - 4) // 32
    for i, (box, label) in enumerate(menu_rows):
        active = i == hovered and 4 <= event.x <= 155
        filemenu.itemconfig(box, fill="#080808" if active else "")
        filemenu.itemconfig(label, fill=HOVER_TEXT if active else "#EAEAEA")
filemenu.bind("<Motion>", menu_motion)
filepage = "main"
def showfilepage(page):
    global filepage
    filepage = page
    names = ("New", "Save", "Save As") if page == "main" else ("3DM", "PNG", "DXF")
    for (box, label), name in zip(menu_rows, names):
        filemenu.itemconfig(box, fill='')
        filemenu.itemconfig(label, text=name, fill="#EAEAEA")
def filemenuclick(event):
    if not (4 <= event.x <= 155):
        return
    row = (event.y -4)// 32
    if row not in (0, 1, 2):
        return
    if filepage =='main':
        names=  ("New", "Save", "Save As")
        if row == 2:
            showfilepage("formats")
        else:
            closefilemenu()
            runnamedcommand(names[row])
    else:
        names = ("3DM", "PNG", "DXF")
        closefilemenu()
        runnamedcommand(names[row])
filemenu.bind("<Button-1>", filemenuclick)
file_hover_job = None
def open_file_menu():
    global file_hover_job
    closeviewmenu()
    file_hover_job = None
    slidemenu(importmenu, 48, 104, False)
    slidemenu(analyze_menu, 100, 72, False)
    showfilepage("main")
    slidemenu(filemenu, 8, 104, True)
def cancelfilehover(event=None):
    global file_hover_job
    if file_hover_job is not None:
        app.after_cancel(file_hover_job)
        file_hover_job = None
def file_enter(event):
    global file_hover_job
    cancelfilehover()
    file_hover_job = app.after(500, open_file_menu)
def file_click(event):
    cancelfilehover()
    if filemenu.winfo_manager():
        slidemenu(filemenu, 8, 104, False)
    else:
        open_file_menu()
fileclosejob = None

def pointeronfilemenu(event):
    x=  event.x_root- app.winfo_rootx()
    y = event.y_root - app.winfo_rooty()
    return (8 <= x <= 45 and 0 <= y <= 20) or (8 <= x <= 170 and 20 <= y <= 158)
def cancelfileclose():
    global fileclosejob
    if fileclosejob is not None:
        app.after_cancel(fileclosejob)
        fileclosejob = None
def closefilemenu():
    global fileclosejob
    fileclosejob = None
    slidemenu(filemenu, 8, 104, False)
def filepointermtion(event):
    if filemenu in menusliding:
        return
    global fileclosejob
    if not filemenu.winfo_manager():
        return
    if pointeronfilemenu(event):
        cancelfileclose()
    elif fileclosejob is None:
        fileclosejob = app.after(180, closefilemenu)
def file_outside_click(event):
    if filemenu.winfo_manager() and not pointeronfilemenu(event):
        cancelfileclose()
        closefilemenu()
app.bind_all("<Motion>", filepointermtion, add="+")
app.bind_all("<Button-1>", file_outside_click, add="+")
canvas.tag_bind(filez, "<Enter>", file_enter, add="+")
canvas.tag_bind(filez, "<Leave>", cancelfilehover, add="+")
canvas.tag_bind(filez, "<Button-1>", file_click)


coords_text = canvas.create_text(330, 8, text="X:  --  Y:  --  Z:  --", anchor='w', font=("Lexend", 8), fill="#EAEAEA")
def updatecoords():
    if renderer is None:
        return
    position = renderer.cursor_world_position()
    if position is None:
        return
    x, y, z = position
    canvas.itemconfig(coords_text, text=f"X: {x:.3f}   Y: {y:.3f}   Z: {z:.3f}")

importz = canvas.create_text(68, 8, text='Import', font=("Lexend", 8), fill="#EAEAEA")
importmenu = Canvas(app, width=160, height=136, bg="#111111",highlightthickness=1, highlightbackground="#555555")
importrows = []
for index, name in enumerate(("3DM", "DXF", "3D Mesh", "Picture")):
    y = 4 + index * 32
    box = importmenu.create_rectangle(4, y, 155, y+30, fill='', outline='')
    label = importmenu.create_text(12, y+15, text=name, anchor='w', fill='#EAEAEA', font=("Iceland", 13))
    importrows.append((box, label))
def importmenumotion(event):
    hovered = (event.y - 4) // 32
    for index, (box, label) in enumerate(importrows):
        active = index == hovered and 4 <= event.x <= 155
        importmenu.itemconfig( box, fill="#080808" if active else "" )
        importmenu.itemconfig( label, fill=HOVER_TEXT if active else "#EAEAEA" )
def importmenuclick(event):
    if not 4<= event.x <= 155:
        return
    row = (event.y-4) // 32
    commands = ("Import 3DM", "Import DXF", "Import Mesh", "Picture")
    if 0 <= row < len(commands):
        closeimportmenu()
        runnamedcommand(commands[row])
def openimportmenu():
    closeviewmenu()
    global importhoverjob
    importhoverjob = None
    slidemenu(filemenu, 8, 104, False)
    slidemenu(analyze_menu, 100, 72, False)
    slidemenu(toolsmenu, 150, 296, False)
    slidemenu(importmenu, 48, 104, True)
def closeimportmenu():
    global importclosejob
    importclosejob = None
    slidemenu(importmenu, 48, 104, False)
importhoverjob = None
importclosejob = None
def importenter(event):
    global importhoverjob
    canvas.itemconfig(importz, fill="#777777")
    if importhoverjob is not None:
        app.after_cancel(importhoverjob)
    importhoverjob = app.after(500, openimportmenu)
def importleave(event):
    global importhoverjob
    canvas.itemconfig(importz, fill="#EAEAEA")
    if importhoverjob is not None:
        app.after_cancel(importhoverjob)
        importhoverjob= None
def importclick(event):
    importleave(event)
    if importmenu.winfo_manager():
        closeimportmenu()
    else:
        openimportmenu()
def pointeronimportmenu(event):
    x = event.x_root - app.winfo_rootx()
    y = event.y_root - app.winfo_rooty()
    return (45 <= x <= 92 and 0 <= y <= 20) or (
        48 <= x <= 208 and 20 <= y <= 124
    )
def importpointermotion(event):
    global importclosejob
    if importmenu in menusliding:
        return
    if not importmenu.winfo_manager():
        return
    if pointeronimportmenu(event):
        if importclosejob is not None:
            app.after_cancel(importclosejob)
            importclosejob = None
    elif importclosejob is None:
        importclosejob = app.after(180, closeimportmenu)
def importoutsideclick(event):
    if (importmenu.winfo_manager() and not pointeronimportmenu(event)):
        closeimportmenu()
importmenu.bind("<Motion>", importmenumotion)
importmenu.bind("<Button-1>", importmenuclick)
canvas.tag_bind(importz, "<Enter>", importenter)
canvas.tag_bind(importz, "<Leave>", importleave)
canvas.tag_bind(importz, "<Button-1>", importclick)
app.bind_all("<Motion>", importpointermotion, add="+")
app.bind_all("<Button-1>", importoutsideclick, add="+")


analyze = canvas.create_text(120, 8, text='Analyze', font=("Lexend", 8), fill='#EAEAEA')
analyze_menu = Canvas(app, width=160, height=72, bg="#111111", highlightthickness=1, highlightbackground="#555555")
analyze_rows = []
for i, name in enumerate(("Distance", "Angle")):
    y = 4 + i *32
    box = analyze_menu.create_rectangle(4, y, 155, y +30, fill='', outline='')
    label = analyze_menu.create_text(12, y+15, text=name, anchor='w', fill='#EAEAEA', font=("Iceland", 12))
    analyze_rows.append((box, label))
def analyzemenumotion(event):
    hovered = (event.y - 4) // 32
    for i, (box, label) in enumerate(analyze_rows):
        active = i == hovered and 4 <= event.x <= 155
        analyze_menu.itemconfig(box, fill="#080808" if active else "")
        analyze_menu.itemconfig(label, fill=HOVER_TEXT if active else "#EAEAEA")
analyze_menu.bind("<Motion>", analyzemenumotion)
def analyzemenuclick(event):
    if not (4<= event.x<= 155):
        return
    row = (event.y-4)//32
    names = ("Distance", "Angle")
    if 0<= row< len(names):
        closeanalyzemenu()
        runnamedcommand(names[row])
analyze_menu.bind("<Button-1>", analyzemenuclick)
analyzehoverjob = None
analyzeclosejob = None
def openanalyzemenu():
    global analyzehoverjob
    closeviewmenu()
    analyzehoverjob = None
    slidemenu(importmenu, 48, 104, False)
    slidemenu(filemenu, 8, 104, False)
    slidemenu(toolsmenu, 150, 296, False)
    slidemenu(analyze_menu, 100, 72, True)
def analyze_enter(event):
    global analyzehoverjob
    canvas.itemconfig(analyze, fill="#777777")
    if analyzehoverjob is not None:
        app.after_cancel(analyzehoverjob)
    analyzehoverjob = app.after(500, openanalyzemenu)
def analyzeleave(event):
    global analyzehoverjob
    canvas.itemconfig(analyze, fill="#EAEAEA")
    if analyzehoverjob is not None:
        app.after_cancel(analyzehoverjob)
        analyzehoverjob = None
def analyzeclick(event):
    global analyzehoverjob
    if analyzehoverjob is not None:
        app.after_cancel(analyzehoverjob)
        analyzehoverjob= None
    if analyze_menu.winfo_manager():
        slidemenu(analyze_menu, 100, 72, False)
    else:
        openanalyzemenu()
canvas.tag_bind(analyze, "<Button-1>", analyzeclick)
def closeanalyzemenu():
    global analyzeclosejob
    analyzeclosejob = None
    slidemenu(analyze_menu, 100, 72, False)
def analyzepointermotion(event):
    if analyze_menu in menusliding:
        return
    global analyzeclosejob
    if not analyze_menu.winfo_manager():
        return
    x = event.x_root - app.winfo_rootx()
    y= event.y_root - app.winfo_rooty()
    nearby = (94 <= x <= 148 and 0 <= y <= 20) or (100 <= x <= 260 and 20 <= y <= 94)
    if nearby:
        if analyzeclosejob is not None:
            app.after_cancel(analyzeclosejob)
            analyzeclosejob = None
    elif analyzeclosejob is None:
        analyzeclosejob = app.after(180, closeanalyzemenu)
canvas.tag_bind(analyze, "<Enter>", analyze_enter, add="+")
canvas.tag_bind(analyze, "<Leave>", analyzeleave, add="+")
app.bind_all("<Motion>", analyzepointermotion, add="+")

tools = canvas.create_text(170, 8, text="Tools", font=("Lexend", 8), fill="#EAEAEA")
toolsmenu = Canvas(app, width=160, height=296, bg="#111111", highlightthickness=1, highlightbackground="#555555")
toolsrows = []
tool_name = ("Revolve", "Extrude", "Extrude Height", "Mirror", "Copy", "Rotate", "3D Print", "Connect", "Render")
for i, name in enumerate(tool_name):
    y = 4 + i * 32
    box = toolsmenu.create_rectangle(4, y, 155, y +30, fill='', outline='')
    label = toolsmenu.create_text(12, y+15, text=name, anchor='w', fill="#EAEAEA", font=("Iceland", 13))
    toolsrows.append((box, label))
def toolsmotion(event):
    hovered =(event.y - 4)// 32
    for i, (box, label) in enumerate(toolsrows):
        active = i == hovered and 4 <= event.x <=155
        toolsmenu.itemconfig(box,fill="#080808" if active else "")
        toolsmenu.itemconfig(label, fill=HOVER_TEXT if active else "#EAEAEA")
toolsmenu.bind("<Motion>", toolsmotion)
def toolsmenuclick(event):
    if not (4<= event.x <= 155):
        return
    row = (event.y-4)//32
    names = ("Revolve", "Extrude", "Extrude Height", "Mirror", "Copy", "Rotate", "3D Print", "Connect", "Render")
    if 0<= row < len(names):
        closetoolsmenu()
        runnamedcommand(names[row])
toolsmenu.bind("<Button-1>", toolsmenuclick)
toolshoverjob = None
toolsclosejob = None
def opentoolsmenu():
    closeviewmenu()
    global toolshoverjob
    toolshoverjob = None
    slidemenu(importmenu, 48, 104, False)
    slidemenu(filemenu, 8, 104, False)
    slidemenu(analyze_menu, 100, 72, False)
    slidemenu(toolsmenu, 150, 296, True)
def closetoolsmenu():
    global toolsclosejob
    toolsclosejob = None
    slidemenu(toolsmenu, 150, 296, False)
def toolsenter(event):
    global toolshoverjob
    canvas.itemconfig(tools, fill='#777777')
    if toolshoverjob is not None:
        app.after_cancel(toolshoverjob)
    toolshoverjob = app.after(500, opentoolsmenu)
def toolsleave(event):
    global toolshoverjob
    canvas.itemconfig(tools, fill='#EAEAEA')
    if toolshoverjob is not None:
        app.after_cancel(toolshoverjob)
        toolshoverjob = None
def toolsclick(event):
    toolsleave(event)
    if toolsmenu.winfo_manager():
        closetoolsmenu()
    else:
        opentoolsmenu()
def pointerontoolsmenu(event):
    x = event.x_root - app.winfo_rootx()
    y = event.y_root - app.winfo_rooty()
    return (150 <= x <= 190 and 0 <= y <= 20) or (150 <= x <= 310 and 20 <= y <= 316)
def toolspointermotion(event):
    global toolsclosejob
    if toolsmenu in menusliding or not toolsmenu.winfo_manager():
        return
    if pointerontoolsmenu(event):
        if toolsclosejob is not None:
            app.after_cancel(toolsclosejob)
            toolsclosejob = None
    elif toolsclosejob is None:
        toolsclosejob = app.after(180, closetoolsmenu)
def toolsoutsideclick(event):
    if toolsmenu.winfo_manager() and not pointerontoolsmenu(event):
        closetoolsmenu()
canvas.tag_bind(tools, "<Enter>", toolsenter)
canvas.tag_bind(tools, "<Leave>", toolsleave)
canvas.tag_bind(tools, "<Button-1>", toolsclick)
app.bind_all("<Motion>", toolspointermotion, add="+")
app.bind_all("<Button-1>", toolsoutsideclick, add="+")

AI  = canvas.create_text(226, 8, text='AI Creation', font=("Lexend", 8), fill='#EAEAEA')
def ai_creation_hover(event):
    hovering = 194 <= event.x <= 258 and 0 <= event.y <= 18
    canvas.itemconfig(AI, fill="#777777" if hovering else "#EAEAEA")
canvas.bind("<Motion>", ai_creation_hover, add="+")
canvas.bind("<Leave>", lambda event: canvas.itemconfig(AI, fill="#EAEAEA"), add="+")


sidebar = ctk.CTkFrame(app, width=520, corner_radius=16, fg_color="#111111", border_color="#555555", border_width=4)
sidebar.pack_propagate(False)
prompt_label = ctk.CTkLabel(sidebar, text="", font=("Iceland", 35), width=300, height=82, justify='center')
prompt_label.pack(pady=(24, 10))
ai_input = ctk.CTkEntry( sidebar, placeholder_text="Start typing...", font=("Lexend", 12), fg_color="#111111", border_color=HOVER_BORDER,  text_color="#EAEAEA", placeholder_text_color="#A0A0A0")
ai_input.configure(height=38)
aichat = ctk.CTkTextbox(sidebar, font=("Lexend", 12), fg_color="#0B0B0B", border_color=HOVER_BG, border_width = 2, text_color="#EAEAEA", wrap='word')
aichat.configure(state='disabled')
def roundedrectangle(canvas, x1, y1, x2, y2, radius, **options):
    points = [ x1 + radius, y1, x2 - radius, y1,  x2, y1,  x2, y1 + radius, x2, y2 - radius,  x2, y2, x2 - radius, y2, x1 + radius, y2,x1, y2,  x1, y2 - radius, x1, y1 + radius, x1, y1]
    return canvas.create_polygon(points, smooth=True, splinesteps=24, **options)
sendbutton = Canvas(sidebar, width=44, height=40, bg="#111111", highlightthickness=0, cursor='hand2')
sendbox = roundedrectangle(sendbutton, 3, 2, 41, 38, radius=9, fill='#0B0B0B', outline="#555555", width=2)
sendtext = sendbutton.create_text(22, 20, text="↑", fill="#EAEAEA", font=("Segoe UI Symbol", 18, "bold"))
senddots = [sendbutton.create_oval( x - 2, 18, x + 2, 22, fill="#FFFFFF", outline="",  state="hidden" ) for x in (15, 22, 29)]
sendanimation = {"job": None, "frame": 0}
def updatesendanimation():
    if sendanimation["job"] is None:
        return
    wave = (0, -2, -4, -2, 0, 1)
    for index, dot in enumerate(senddots):
        x = (15, 22, 29)[index]
        offset = wave[(sendanimation["frame"] + index * 2) % len(wave)]
        sendbutton.coords( dot,  x - 2, 18 + offset, x + 2, 22 + offset)
    sendanimation["frame"] += 1
    sendanimation["job"] = app.after( 110,  updatesendanimation )

MATERIALS = canvas.create_text(292, 8, text="Materials", font=("Lexend", 8), fill='#EAEAEA', anchor='center')
def materials_hover(event):
    hovering = 262 <= event.x <= 322 and 0 <= event.y <= 18
    canvas.itemconfig(MATERIALS, fill="#777777" if hovering else "#EAEAEA")
canvas.bind("<Motion>", materials_hover, add='+')
canvas.bind( "<Leave>", lambda event: canvas.itemconfig(MATERIALS, fill="#EAEAEA"), add="+")
materialspanelratio = panel_ratio
materialsresizeratio = materialspanelratio
materials_sidebar = ctk.CTkFrame(app, width=520, corner_radius=16, fg_color='#111111', border_color='#555555', border_width=4)
materials_sidebar.pack_propagate(False)
materialstitle = ctk.CTkLabel(materials_sidebar, text='Materials', font=("Iceland", 35))
materialstitle.pack(pady=(24, 12))

materials_selected = None
MATERIALS_DIR = Path(getpath("Assets/Materials"))
material_catalog = {
    "None": None,
    "Concrete 049": "Concrete049",
    "Diamond Plate": "DiamondPlate005B",
    "Fabric 004": "Fabric004",
    "Metal 050A": "Metal050A",
    "Metal 063": "Metal063",
    "Plastic 007": "Plastic007",
    "Rubber 001": "Rubber001",
    "Wood 051": "Wood051",}
materialnames = list(material_catalog) + ["Custom..."]
custommaterialpaths = {}
def getmaterialmaps(materialname):
    foldername = material_catalog.get(materialname)
    if foldername is None:
        return {}
    folder =MATERIALS_DIR / foldername
    if not folder.is_dir():
        return {}
    suffixes = {
        "color": "_Color.",
        "roughness": "_Roughness.",
        "metalness": "_Metalness.",
        "normal": "_NormalGL.",
        "ambient_occlusion": "_AmbientOcclusion.",}
    maps = {}
    for mapname, suffix in suffixes.items():
        match = next(folder.glob(f"*{suffix}*"), None)
        if match:
            maps[mapname] = str(match)
    if materialname == "Metal 050A":
        replacement_color = folder / "DiamondPlate009_2K-PNG_Color.png"
        if replacement_color.is_file():
            maps["color"] = str(replacement_color)
    return maps
MATERIAL_ROW_HEIGHT = 36
material_hovered = None

materials_list_frame = ctk.CTkFrame(materials_sidebar, fg_color="#0B0B0B", border_color="#666666", border_width=1, corner_radius=8,)
materials_list_frame.pack(fill="x", padx=18, pady=(0, 18))
materials_canvas = Canvas(
    materials_list_frame, height=280, bg="#0B0B0B", highlightthickness=0,
    yscrollincrement=15,)
materials_canvas.pack(side="left", fill="both", expand=True, padx=3, pady=3)
materials_scrollbar = ctk.CTkScrollbar(
    materials_list_frame, orientation="vertical", command=materials_canvas.yview,
    fg_color="#0B0B0B", button_color="#383838", button_hover_color="#666666",)
materials_scrollbar.pack(side="right", fill="y", padx=(0, 3), pady=3)
materials_canvas.configure(yscrollcommand=materials_scrollbar.set)

def draw_material_rows():
    materials_canvas.delete("all")
    width = max(1, materials_canvas.winfo_width())
    for index, name in enumerate(materialnames):
        top = index * MATERIAL_ROW_HEIGHT
        selected = name == materials_selected
        hovered = index == material_hovered
        fill = "#555555" if hovered else "#353535" if selected else "#0B0B0B"
        materials_canvas.create_rectangle(
            4, top + 2, width - 4, top + MATERIAL_ROW_HEIGHT - 2,
            fill=fill, outline="", tags=(f"material_{index}",), )
        materials_canvas.create_text(
            14, top + MATERIAL_ROW_HEIGHT / 2, text=name, anchor="w",
            fill="#FFFFFF" if hovered or selected else "#EAEAEA",
            font=("Lexend", 10), tags=(f"material_{index}",), )
        materials_canvas.create_text(
            width - 18, top + MATERIAL_ROW_HEIGHT / 2,
            text="✓" if selected else "", anchor="e", fill="#FFFFFF",
            font=("Lexend", 11), tags=(f"material_{index}",),)
    materials_canvas.configure(scrollregion=(0, 0, width, len(materialnames) * MATERIAL_ROW_HEIGHT))
def select_material_canvas(event):
    global materials_selected
    index = int(materials_canvas.canvasy(event.y) // MATERIAL_ROW_HEIGHT)
    if not 0 <= index < len(materialnames):
        return
    name = materialnames[index]
    if name == 'Custom...':
        path = filedialog.askopenfilename(
            parent=app,
            title="Choose a material image",
            filetypes=[
                ("Image files", "*.png *.jpg *.jpeg *.bmp *.tif *.tiff"),
                ("All files", "*.*"),
            ],
        )
        if not path:
            return
        image_path = str(Path(path).resolve())
        custom_name = Path(path).stem
        custommaterialpaths[custom_name] = image_path
        if custom_name not in materialnames:
            materialnames.insert(-1, custom_name)
        materials_selected = custom_name
    else:
        materials_selected = None if name == 'None' else name
    draw_material_rows()

def hover_material_canvas(event):
    global material_hovered
    index = int(materials_canvas.canvasy(event.y) // MATERIAL_ROW_HEIGHT)
    material_hovered = index if 0 <= index < len(materialnames) else None
    draw_material_rows()

def clear_material_hover(_event=None):
    global material_hovered
    material_hovered = None
    draw_material_rows()

def size_materials_list(event):
    available_height = max(220, event.height - 260)
    materials_canvas.configure(height=max(110, int(available_height * 0.42)))

materials_canvas.bind("<Button-1>", select_material_canvas)
materials_canvas.bind("<Motion>", hover_material_canvas)
materials_canvas.bind("<Leave>", clear_material_hover)
materials_canvas.bind( "<MouseWheel>", lambda event: materials_canvas.yview_scroll(-3 if event.delta > 0 else 3, "units"))
materials_canvas.bind("<Configure>", lambda _event: draw_material_rows())
materials_sidebar.bind("<Configure>", size_materials_list, add="+")
app.after_idle(draw_material_rows)

objectmaterials = {}
def objectmaterialspath():
    if not currentfilepath:
        return None
    return Path(currentfilepath).with_suffix(Path(currentfilepath).suffix + ".materials.json")
def save_object_materials():
    path = objectmaterialspath()
    if path is None:
        return
    path.write_text(json.dumps({str(k): v for k, v in objectmaterials.items()}, indent=2), encoding='utf-8')
def loadobjectmaterials():
    global objectmaterials
    path = objectmaterialspath()
    if path is None or not path.exists():
        objectmaterials = {}
        return
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        objectmaterials = {int(k): v for k, v in data.items()}
    except (OSError, ValueError, TypeError):
        objectmaterials = {}
    for assignment in objectmaterials.values():
        if not isinstance(assignment, dict):
            continue
        name = assignment.get('name')
        custom_path = assignment.get("custom_color_path")
        if name and custom_path and Path(custom_path).is_file():
            custommaterialpaths[name] = custom_path
            if name not in materialnames:
                materialnames.insert(-1, name)
    draw_material_rows()
    if renderer is not None:
        for object_id, assignment in objectmaterials.items():
            if not isinstance(assignment, dict):
                continue
            material_name = assignment.get('name')
            custom_path = assignment.get("custom_color_path")
            if custom_path and Path(custom_path).is_file():
                renderer.register_custom_material(material_name, custom_path)
            renderer.set_object_material(int(object_id), material_name or None)
selectedmaterialobjectid = None
objectrowheight =30
objectstitle = ctk.CTkLabel(materials_sidebar, text='Objects', font=("Segoe UI", 12), text_color="#EAEAEA")
objectstitle.pack(anchor='w', padx=18, pady=(4, 6))
objectlistframe = ctk.CTkFrame(materials_sidebar, fg_color='#0B0B0B', border_color='#666666', border_width=1, corner_radius=8)
objectlistframe.pack(fill="both", expand=True, padx=18, pady=(0, 10))
objectcanvas = Canvas(objectlistframe, bg="#0B0B0B", highlightthickness=0, yscrollincrement=30)
objectcanvas.pack(side="left", fill="both", expand=True, padx=3, pady=3)
objectscrollbar = ctk.CTkScrollbar(objectlistframe, orientation='vertical', command=objectcanvas.yview, fg_color='#0b0b0b', button_color='#383838', button_hover_color='#666666')
objectscrollbar.pack(side="right", fill="y", padx=(0, 3), pady=3)
objectcanvas.configure(yscrollcommand=objectscrollbar.set)
applymaterialcanvas = Canvas(materials_sidebar, width=150, height=40, bg='#111111', highlightthickness=0, cursor='hand2')
applymaterialcanvas.pack(anchor="center", pady=(0, 16))
applymaterialbox = applymaterialcanvas.create_rectangle(2, 2, 148, 38, fill='#111111', outline="#555555")
applymaterialtext = applymaterialcanvas.create_text(75, 20, text='Apply', fill='#EAEAEA', font=("Lexend", 11))
def refreshobjectrows():
    objectcanvas.delete('all')
    if renderer is None:
        rows = []
    else:
        rows = renderer.material_object_data()
    width = max(1, objectcanvas.winfo_width())
    for index, row in enumerate(rows):
        objectid = row[0]
        selected = objectid == selectedmaterialobjectid
        y = index * objectrowheight
        bg = '#343434' if selected else "#0b0b0b"
        tag = f"object_{objectid}"
        objectcanvas.create_rectangle(4, y+1, width-4, y+objectrowheight -1, fill=bg, outline='', tags=(tag,))
        objectcanvas.create_text(12,y + objectrowheight / 2,text=f"Object {index + 1}", anchor="w", fill="#EAEAEA", font=("Lexend", 10), tags=(tag,),)
        assignment = objectmaterials.get(objectid)
        material_name = assignment.get("name", "None") if isinstance(assignment, dict) else (assignment or "None")
        objectcanvas.create_text(
            width - 12, y + objectrowheight / 2, text=material_name,
            anchor="e", fill="#BDBDBD", font=("Lexend", 10), tags=(tag,),
        )
    objectcanvas.configure(scrollregion=(0, 0, width, len(rows) * objectrowheight))
def selectmaterialobject(event):
    global selectedmaterialobjectid
    y = objectcanvas.canvasy(event.y)
    index = int(y // objectrowheight)
    rows = renderer.material_object_data() if renderer is not None else []
    if not 0 <= index < len(rows):
        return
    selectedmaterialobjectid = rows[index][0]
    renderer.select_objects_by_ids([selectedmaterialobjectid])
    renderer.render()
    assigned = objectmaterials.get(selectedmaterialobjectid)
    refreshobjectrows()
def applyselectedmaterial(event=None):
    if selectedmaterialobjectid is None:
        return
    if materials_selected is None:
        objectmaterials.pop(selectedmaterialobjectid, None)
        renderer.set_object_material(selectedmaterialobjectid, None)
    else:
        custom_path = custommaterialpaths.get(materials_selected)
        if custom_path:
            renderer.register_custom_material(materials_selected, custom_path)
            objectmaterials[selectedmaterialobjectid] = {
                "name": materials_selected,
                "custom_color_path": custom_path,
            }
        else:
            objectmaterials[selectedmaterialobjectid] = {
                "name": materials_selected,
                "maps": getmaterialmaps(materials_selected)
            }
        renderer.set_object_material(selectedmaterialobjectid, materials_selected)
    renderer.render()
    save_object_materials()
    refreshobjectrows()
def applybuttonenter(_event):
    applymaterialcanvas.itemconfigure(applymaterialbox, fill='#444444')
    applymaterialcanvas.itemconfigure(applymaterialtext, fill='#FFFFFF')
def apply_button_leave(_event):
    applymaterialcanvas.itemconfigure(applymaterialbox, fill="#111111")
    applymaterialcanvas.itemconfigure(applymaterialtext, fill="#EAEAEA")
objectcanvas.bind("<Button-1>", selectmaterialobject)
objectcanvas.bind("<Configure>", lambda _event: refreshobjectrows())
objectcanvas.bind("<MouseWheel>", lambda event: objectcanvas.yview_scroll(-3 if event.delta > 0 else 3, 'units'))
for item in (applymaterialbox, applymaterialtext):
    applymaterialcanvas.tag_bind(item, '<Button-1>', applyselectedmaterial)
    applymaterialcanvas.tag_bind(item, "<Enter>", applybuttonenter)
    applymaterialcanvas.tag_bind(item, "<Leave>", apply_button_leave)
materials_sidebar.bind("<Configure>", lambda _event: refreshobjectrows(), add='+')
app.after_idle(refreshobjectrows)

materialsopen = False
materialsanimating = False

materialsshadowlines = [
    canvas.create_line(0, 0, 0, 0, fill=color, width=2, smooth=True, splinesteps=20, state='hidden') for color in ("#282828", "#1d1d1d", "#151515")]
def updatematerialsshadow(height, offset):
    panelleft = app.winfo_width() - int(app.winfo_width() * materialspanelratio) + offset
    for index, line in enumerate(materialsshadowlines):
        x = panelleft -6 + index * 2
        canvas.coords(line, x+16, 0, x+5, 5, x, 16, x, height-16, x+5, height-5, x+16, height)
def togglematerials(event=None):
    global materialsopen, materialsanimating
    if materialsanimating:
        return
    opening = not materialsopen
    if opening and sidebar.winfo_manager():
        toggleai()
    if opening:
        refreshobjectrows()
    materialsanimating = True
    width = max(280, int(app.winfo_width() * materialspanelratio))
    start_x, end_x = (width+16, 16) if opening else (16, width +16)
    if opening:
        materials_sidebar.place(relx=1, x=start_x, y=0, anchor='ne', relwidth=materialspanelratio, relheight=1)
        for line in materialsshadowlines:
            canvas.itemconfigure(line, state="normal")
        materials_sidebar.lift()
    def animating(step):
        global materialsopen, materialsanimating
        progress = 1 - (1-step/12) ** 3
        x = round(start_x + (end_x - start_x) * progress)
        materials_sidebar.place(relx=1, x=x, y=0, anchor='ne', relwidth=materialspanelratio, relheight=1)
        updatematerialsshadow(app.winfo_height(), x)
        if step < 12:
            app.after(16, lambda: animating(step +1))
        else:
            materialsanimating = False
            materialsopen = opening
            if not opening:
                materials_sidebar.place_forget()
                for line in materialsshadowlines:
                    canvas.itemconfigure(line, state="hidden")
    animating(0)
canvas.tag_bind(MATERIALS, "<Button-1>", togglematerials)
materialsresizehandle = Canvas(materials_sidebar, width=12, bg='#111111', highlightthickness=0, cursor='sb_h_double_arrow')
materialsresizehandle.place(x=0, y=18, relheight=1, height=-36)
def startmaterialsresize(event):
    if materialsanimating:
        return 'break'
    dragmaterialsresize(event)
    resizeguide.deiconify()
    resizeguide.lift()
    return 'break'
def dragmaterialsresize(event):
    global materialsresizeratio
    if materialsanimating:
        return
    appwidth = max(1, canvas.winfo_width())
    rightedge = app.winfo_rootx() + appwidth + 16
    newwidth = rightedge - event.x_root
    newwidth = max(320, min(appwidth-80, newwidth))
    materialsresizeratio = newwidth / appwidth
    guidex = int(rightedge - newwidth)
    resizeguide.geometry(f"2x{app.winfo_height()}+{guidex}+{app.winfo_rooty()}")
def finishmaterialsresize(event):
    global materialspanelratio, materialsresizeratio
    resizeguide.withdraw()
    materialspanelratio = materialsresizeratio
    if materials_sidebar.winfo_manager():
        materials_sidebar.place(relx=1, x=16, y=0, anchor='ne', relwidth=materialspanelratio, relheight=1)
        updatematerialsshadow(app.winfo_height(), 16)
    saveuisettings()
materialsresizehandle.bind("<ButtonPress-1>", startmaterialsresize)
materialsresizehandle.bind("<B1-Motion>", dragmaterialsresize)
materialsresizehandle.bind("<ButtonRelease-1>", finishmaterialsresize)

def startfillet(event=None):
    global activecommand
    activecommand = 'fillet_select'
    renderer.select_objects_by_ids([])
    command.delete(0, 'end')
    command.configure(placeholder_text='Fillet: select two connected lines, then press Enter')
    writehistory("> Fillet\nSelect two connected straight liners, then press Enter")
    viewport.configure(cursor='crosshair')
    viewport.focus_set()
def filletcornerpoints(line_a, line_b, radius, frtont_view=False):
    if len(line_a) != 2 or len(line_b) != 2 or radius <= 0:
        return None
    def plane(p):
        return (p[0], p[1]) if frtont_view else (p[0], p[2])
    def dist2(a, b):
        return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2
    endpoint_pairs = [ (dist2(plane(a), plane(b)), ia, ib) for ia, a in enumerate(line_a) for ib, b in enumerate(line_b)]
    gap2, ia, ib = min(endpoint_pairs)
    if gap2 > 1e-4:
        return None
    corner = tuple((line_a[ia][k] + line_b[ib][k])* 0.5 for k in range(3))
    outer_a = line_a[1-ia]
    outer_b = line_b[1-ib]
    c2 = plane(corner)
    a2 = plane(outer_a)
    b2 = plane(outer_b)
    def unitfromcorner(point):
        dx, dy = point[0] - c2[0], point[1] - c2[1]
        length = math.hypot(dx, dy)
        if length < 1e-8:
            return None
        return(dx/length, dy/length)
    u = unitfromcorner(a2)
    v = unitfromcorner(b2)
    if u is None or v is None:
        return None
    dot = max(-1.0, min(1.0, u[0] * v[0] + u[1] * v[1]))
    theta = math.acos(dot)
    if theta < 1e-4 or abs(math.pi - theta) < 1e-4:
        return None
    tangentdistance =radius/math.tan(theta * 0.5)
    if tangentdistance >= math.dist(c2, a2) or tangentdistance >= math.dist(c2, b2):
        return None
    bisector = (u[0] + v[0], u[1] + v[1])
    bisector_len  = math.hypot(*bisector)
    if bisector_len < 1e-8:
        return None
    bisector = (bisector[0] / bisector_len, bisector[1] / bisector_len)
    center_distance =radius / math.sin(theta * 0.5)
    center2 = (c2[0] + bisector[0] * center_distance, c2[1] + bisector[1] * center_distance)
    tangent_a2 = (c2[0] + u[0] * tangentdistance, c2[1] + u[1] * tangentdistance)
    tangent_b2 = (c2[0]+ v[0] * tangentdistance, c2[1] + v[1] * tangentdistance)
    def lift(point2):
        if frtont_view:
            return (point2[0], point2[1], corner[2])
        return (point2[0], corner[1], point2[1])
    startangle = math.atan2(tangent_a2[1]- center2[1], tangent_a2[0] - center2[0])
    endangle = math.atan2(tangent_b2[1] - center2[1],tangent_b2[0] - center2[0],)
    sweep  = (endangle - startangle + math.pi) % (2* math.pi) - math.pi
    segments = max(12, int(abs(sweep) * 16))
    arc = [
        lift((
            center2[0] + radius * math.cos(startangle + sweep * i / segments),
            center2[1] + radius * math.sin(startangle + sweep * i / segments),
        ))
        for i in range(segments + 1)
    ]
    arc[0] = lift(tangent_a2)
    arc[-1] = lift(tangent_b2)
    return (
        [outer_a, lift(tangent_a2)],
        arc, [lift(tangent_b2), outer_b],
    )
def applyfillet(radius):
    selected = [
        row for row in renderer.scene_data()
        if row[4]
    ]
    if len(selected) != 2:
        writehistory("Fillet needs exactly two selected line objects")
        return False
    id_a, points_a, color_a, height_a, _ = selected[0]
    id_b, points_b, color_b, height_b, _ = selected[1]
    if height_a !=0 or height_b != 0:
        writehistory("Fillet currently works on flat 2D lines only")
        return False
    front_view = globals().get("current_view", 'perspective') == 'front'
    result = filletcornerpoints(points_a, points_b, radius, front_view)
    if result is None:
        writehistory("Those lines must share a corner, and the radius must fit")
        return False
    line_a, arc, line_b = result
    beforeids = {row[0] for row in renderer.scene_data()}
    created = (
        renderer.import_polyline(line_a, color_a, False)
        and renderer.import_polyline(arc, color_a, False)
        and renderer.import_polyline(line_b, color_b, False))
    if not created:
        afterids = {row[0] for row in renderer.scene_data()}
        renderer.delete_objects(list(afterids - beforeids))
        writehistory("Could not create the fillet")
        return False
    renderer.delete_objects([id_a, id_b])
    renderer.render()
    writehistory(f"Fillet created with radius {radius:g}")
    return True

def startsendanimation():
    if sendanimation["job"] is not None:
        return
    sendanimation["frame"] = 0
    sendbutton.itemconfig(sendtext, state="hidden")
    for dot in senddots:
        sendbutton.itemconfig(dot, state="normal")
    sendanimation["job"] = app.after( 0, updatesendanimation)
def stopsendanimation():
    job = sendanimation["job"]
    sendanimation["job"] = None
    if job is not None:
        app.after_cancel(job)
    for dot in senddots:
        sendbutton.itemconfig(dot, state="hidden")
    sendbutton.itemconfig( sendtext, text="↑",  state="normal")
aichat._textbox.tag_configure( "thinkingtext", foreground="#A0A0A0", font=("Lexend", 11, "italic"), lmargin1=8)
aichat._textbox.tag_configure("thinkingdots", foreground="#FFFFFF", font=("Lexend", 12, "bold"))
thinkinganimation = {"job": None,  "dots": 1}
def updatethinkingdots():
    if thinkinganimation["job"] is None:
        return
    thinkinganimation["dots"] = ( thinkinganimation["dots"] % 3 ) + 1
    dots = "." * thinkinganimation["dots"]
    aichat.configure(state="normal")
    aichat._textbox.delete( "thinking_dots_start",  "thinking_dots_end"  )
    aichat._textbox.insert( "thinking_dots_start", dots,  ("thinkingdots",))
    aichat._textbox.mark_set( "thinking_dots_end", "end-1c")
    aichat.configure(state="disabled")
    thinkinganimation["job"] = app.after(350, updatethinkingdots )
def startthinkingmessage():
    thinkinganimation["dots"] = 1
    aichat.configure(state="normal")
    aichat.insert("end", "ARMOR AI\n", ("ailabel",))
    aichat._textbox.mark_set("thinking_message_start",  "end-1c" )
    aichat._textbox.mark_gravity( "thinking_message_start", "left"  )
    aichat.insert("end", "Thinking", ("thinkingtext",))
    aichat._textbox.mark_set("thinking_dots_start", "end-1c")
    aichat._textbox.mark_gravity("thinking_dots_start", "left")
    aichat.insert("end", ".", ("thinkingdots",))
    aichat._textbox.mark_set( "thinking_dots_end", "end-1c")
    aichat._textbox.mark_set( "thinking_message_end", "end-1c")
    aichat.see("end")
    aichat.configure(state="disabled")
    thinkinganimation["job"] = app.after( 350, updatethinkingdots)
def finishthinkingmessage(message, error=False):
    job = thinkinganimation["job"]
    thinkinganimation["job"] = None
    if job is not None:
        app.after_cancel(job)
    aichat.configure(state="normal")
    aichat._textbox.delete( "thinking_message_start", "thinking_message_end")
    if error:
        aichat.insert("end", message.strip() + "\n",  ("error",))
    else:
        insertmarkdown(message)
    for mark in (
        "thinking_message_start", "thinking_message_end", "thinking_dots_start", "thinking_dots_end"):
        aichat._textbox.mark_unset(mark)
    aichat.see("end")
    aichat.configure(state="disabled")
aichat._textbox.tag_configure("userlabel", foreground="#FFFFFF", font=("Iceland", 13), spacing1=8)
aichat._textbox.tag_configure("ailabel", foreground="#D0D0D0", font=("Iceland", 13), spacing1=8)
aichat._textbox.tag_configure("message", foreground="#EAEAEA", font=("Lexend", 11), lmargin1=8, lmargin2=8, rmargin=8, spacing3=12)
aichat._textbox.tag_configure("error", foreground=HOVER_BORDER, font=("Lexend", 11), lmargin1=8, lmargin2=8, spacing3=12)

aichat._textbox.tag_configure('mdbold', foreground="#EAEAEA", font=("Lexend", 11, 'bold'))
aichat._textbox.tag_configure('mditalic', foreground="#EAEAEA", font=("Lexend", 11, 'italic'))
aichat._textbox.tag_configure('mdheading', foreground="#FFFFFF", font=("Iceland", 16))
aichat._textbox.tag_configure('mdcode', foreground="#D0D0D0", background='#171717', font=("Consolas", 10))
aichat._textbox.tag_configure('mdcodeblock', foreground="#D0D0D0", background='#171717', font=("Consolas", 10), lmargin1=12, lmargin2=12, rmargin=12)

def positionaicomposer(event=None):
    width  = sidebar.winfo_width()
    height = sidebar.winfo_height()
    if width <= 1 or height <=1:
        return
    margin = max(16, round(width*0.06))
    gap=8
    button_width = 44
    composer_height = 40
    bottom_margin = 15
    entry_width = max(120, width- (margin*2) - gap - button_width)
    composer_y = height-bottom_margin - composer_height
    ai_input.configure(width=entry_width)
    ai_input.place(x=margin, y=composer_y+1)
    sendbutton.place(x=margin+entry_width+gap, y=composer_y)
    chat_top = 115
    chat_gap = 10
    chatwidth = max(150, width - (margin*2))
    chatheight = max(80, composer_y - chat_top-chat_gap)
    aichat.configure(width=chatwidth, height=chatheight)
    aichat.place(x=margin, y=chat_top)
sidebar.bind("<Configure>", positionaicomposer, add="+")
app.after_idle(positionaicomposer)

typingjob = None
def start_typing():
    global typingjob
    message = "What's on your\nmind today?"
    if typingjob is not None:
        app.after_cancel(typingjob)
    def type_next(count):
        global typingjob
        prompt_label.configure(text=message[:count])
        if count < len(message):
            typingjob = app.after(55, lambda: type_next(count+1))
        else:
            typingjob = None
    type_next(0)
def toggleai(event=None):
    global animating, current_offset
    if animating:
        return
    opening = not sidebar.winfo_manager()
    if opening and materials_sidebar.winfo_manager():
        togglematerials()
    offscreen = app.winfo_width() * panel_ratio + 16
    start, end = (offscreen, 16) if opening else (16, offscreen)
    animating = True
    if opening:
        sidebar.place(relx=1, x=start, y=0, anchor="ne",
                      relwidth=panel_ratio, relheight=1)
        resize_cmd_boxes(canvas.winfo_width())
        for line in materialsshadowlines:
            canvas.itemconfigure(line, state="normal")
    def animate(step):
        global animating, current_offset
        progress = 1 - (1 - step / 12) ** 3
        current_offset = start + (end - start) * progress
        sidebar.place(relx=1, x=current_offset, y=0, anchor="ne",
                      relwidth=panel_ratio, relheight=1)
        update_shadow(app.winfo_width(), app.winfo_height(), current_offset)
        resize_cmd_boxes(canvas.winfo_width())
        if step < 12:
            app.after(16, lambda: animate(step + 1))
        else:
            animating = False
            if opening:
                start_typing()
            else:
                sidebar.place_forget()
                for line in shadow_lines:
                    canvas.itemconfigure(line, state="hidden")
                resize_cmd_boxes(canvas.winfo_width())
    animate(0)
close_canvas = Canvas(sidebar, width=32, height=32, bg="#111111", highlightthickness=0)
close_canvas.place(x=12, y=12)
close_x = close_canvas.create_text(16, 16, text="×", fill='white', font=("Lexend", 20))
close_canvas.tag_bind(close_x, "<Button-1>", toggleai)
canvas.tag_bind(AI, "<Button-1>", toggleai)
resize_handle = Canvas(sidebar, width=12, bg="#111111", highlightthickness=0, cursor="sb_h_double_arrow")
resize_handle.place(x=0, y=18, relheight=1, height=-36)
resizeguide = Toplevel(app)
resizeguide.withdraw()
resizeguide.overrideredirect(True)
resizeguide.configure(bg="#FFFFFF")
resizeguide.attributes('-topmost', True)
resizeguide.transient(app)
resizepreviewratio = panel_ratio
def startsidebarresize(event):
    if animating:
        return
    dragsidebar(event)
    resizeguide.deiconify()
    resizeguide.lift()
def dragsidebar(event):
    global resizepreviewratio
    if animating:
        return
    window_width = canvas.winfo_width()
    right_edge = app.winfo_rootx()+ window_width +16
    newwidth = right_edge - event.x_root
    newwidth = max(320, min(window_width-80, newwidth))
    resizepreviewratio = newwidth/ window_width
    guide_x = int(right_edge-newwidth)
    guide_y= app.winfo_rooty()
    guide_height = app.winfo_height()
    resizeguide.geometry(f"2x{guide_height}+{guide_x}+{guide_y}")
def finishsidebarresize(event):
    global panel_ratio, current_offset
    resizeguide.withdraw()
    panel_ratio = resizepreviewratio
    current_offset = 16
    sidebar.place(relx=1, x=16, y=0, anchor='ne', relwidth= panel_ratio, relheight=1)
    update_shadow(canvas.winfo_width(), canvas.winfo_height(), 16)
    resize_cmd_boxes(canvas.winfo_width())
    saveuisettings()
resize_handle.bind("<ButtonPress-1>", startsidebarresize)
resize_handle.bind("<B1-Motion>", dragsidebar)
resize_handle.bind("<ButtonRelease-1>", finishsidebarresize)
settingsbutton = Canvas(sidebar, width=32, height=34, bg="#111111", highlightthickness=0, cursor='hand2')
settingsicon = settingsbutton.create_text(17, 17, text="⚙", fill="#EAEAEA", font=("Segoe UI Symbol", 18))
settingsbutton.place(relx=1, x=-48, y=12)
settingsbutton.bind("<Enter>", lambda event: settingsbutton.itemconfig(settingsicon, fill="#FFFFFF"))
settingsbutton.bind("<Leave>", lambda event: settingsbutton.itemconfig(settingsicon, fill="#EAEAEA"))

icon = Image.open(getpath("Assets/polylinez.png")).convert("RGBA")
bounds = icon.getbbox()
if bounds:
    icon = icon.crop(bounds)
icon.thumbnail((30, 30), Image.Resampling.LANCZOS)
polylinenormal = ImageTk.PhotoImage(icon)
polyline_hover = ImageTk.PhotoImage(ImageEnhance.Brightness(icon).enhance(1.2))
polyline_square = canvas.create_rectangle(8, 103, 52, 147, fill='', outline='')
polyline_icon = canvas.create_image(30, 125, image=polylinenormal)
canvas.tag_bind(polyline_square, "<Button-1>", lambda event: runnamedcommand("Polyline"))
canvas.tag_bind( polyline_icon, "<Button-1>",lambda event: runnamedcommand("Polyline"))
def polyline_motion(event):
    hovering = 8 <= event.x<= 52 and 103 <= event.y <= 147
    canvas.itemconfig(polyline_square, fill=HOVER_BG if hovering else  "", outline=HOVER_BORDER if hovering else "")
    canvas.itemconfig(polyline_icon, image=polyline_hover if hovering else polylinenormal)


curve_image = Image.open(getpath("Assets/curvez.png")).convert("RGBA")
bounds = curve_image.getbbox()
if bounds:
    curve_image = curve_image.crop(bounds)
curve_image.thumbnail((30, 30), Image.Resampling.LANCZOS)
curve_normal = ImageTk.PhotoImage(curve_image)
curve_hover = ImageTk.PhotoImage(ImageEnhance.Brightness(curve_image).enhance(1.2))
curve_square = canvas.create_rectangle(53, 103, 96, 147, fill='', outline='')
curve_icon = canvas.create_image(75, 125, image=curve_normal)
canvas.tag_bind( curve_square, "<Button-1>", lambda event: runnamedcommand("Curve"))
canvas.tag_bind( curve_icon, "<Button-1>", lambda event: runnamedcommand("Curve"))
def curve_motion(event):
    hovering = 53 <= event.x <=97 and 103 <= event.y <=147
    canvas.itemconfig(curve_square, fill=HOVER_BG if hovering else '', outline=HOVER_BORDER if hovering else "")
    canvas.itemconfig(curve_icon, image=curve_hover if hovering else curve_normal)


puzzle_image = Image.open(getpath("Assets/joinz.png")).convert("RGBA")
bounds = puzzle_image.getbbox()
if bounds:
    puzzle_image = puzzle_image.crop(bounds)
puzzle_image.thumbnail((30, 30), Image.Resampling.LANCZOS)
puzzle_normal = ImageTk.PhotoImage(puzzle_image)
puzzle_hover= ImageTk.PhotoImage(ImageEnhance.Brightness(puzzle_image).enhance(1.2))
puzzle_square  = canvas.create_rectangle(8, 148, 52, 192, fill='', outline='')
puzzle_icon = canvas.create_image(30, 170, image=puzzle_normal)
canvas.tag_bind(puzzle_square, "<Button-1>", lambda event: runnamedcommand("Join"))
canvas.tag_bind(puzzle_icon, "<Button-1>", lambda event: runnamedcommand("Join"))
def puzzlemotion(event):
    hovering = 8 <= event.x <= 52 and 148 <= event.y <= 192
    canvas.itemconfig(puzzle_square, fill=HOVER_BG if hovering else "", outline=HOVER_BORDER if hovering else "")
    canvas.itemconfig(puzzle_icon, image=puzzle_hover if hovering else puzzle_normal)


explode_image = Image.open(getpath("Assets/explode.png")).convert("RGBA")
bounds = explode_image.getbbox()
if bounds: 
    explode_image = explode_image.crop(bounds)
explode_image.thumbnail((30, 30), Image.Resampling.LANCZOS)
explode_normal = ImageTk.PhotoImage(explode_image)
explode_hover = ImageTk.PhotoImage(ImageEnhance.Brightness(explode_image).enhance(1.2))
explode_square = canvas.create_rectangle(53, 148, 97, 192, fill='', outline='')
explode_icon = canvas.create_image(75, 170, image=explode_normal)
canvas.tag_bind(explode_square, "<Button-1>", lambda event: runnamedcommand("Explode"))
canvas.tag_bind(explode_icon, "<Button-1>", lambda event: runnamedcommand("Explode"))
def explode_motion(event):
    hovering = 53 <= event.x <= 97 and 148 <= event.y <=192
    canvas.itemconfig(explode_square, fill=HOVER_BG if hovering else "", outline=HOVER_BORDER if hovering else "")
    canvas.itemconfig(explode_icon, image=explode_hover if hovering else explode_normal)


rectangle_image = Image.open(getpath("Assets/rectangle.png")).convert("RGBA")
bounds = rectangle_image.getbbox()
if bounds:
    rectangle_image = rectangle_image.crop(bounds)
rectangle_image.thumbnail((30, 30), Image.Resampling.LANCZOS)
rectangle_normal = ImageTk.PhotoImage(rectangle_image)
rectangle_hover = ImageTk.PhotoImage(ImageEnhance.Brightness(rectangle_image).enhance(1.2))
rectangle_sqaure = canvas.create_rectangle(8, 193, 52, 237, fill='', outline='')
rectangle_icon = canvas.create_image(30, 215, image=rectangle_normal)
canvas.tag_bind(rectangle_sqaure, "<Button-1>", lambda event: runnamedcommand("Rectangle"))
canvas.tag_bind(rectangle_icon, "<Button-1>", lambda event: runnamedcommand("Rectangle"))
def rectangle_motion(event):
    hovering = 8 <= event.x <= 52 and 193 <= event.y <= 237
    canvas.itemconfig(rectangle_sqaure, fill=HOVER_BG if hovering else "",  outline=HOVER_BORDER if hovering else "")
    canvas.itemconfig(rectangle_icon,  image=rectangle_hover if hovering else rectangle_normal)


text_image = Image.open(getpath("Assets/text.png")).convert("RGBA")
bounds = text_image.getbbox()
if bounds:
    text_image = text_image.crop(bounds)
text_image.thumbnail((30, 30), Image.Resampling.LANCZOS)
text_normal = ImageTk.PhotoImage(text_image)
text_hover = ImageTk.PhotoImage(ImageEnhance.Brightness(text_image).enhance(1.2))
text_square = canvas.create_rectangle(53, 193, 97, 237, fill="", outline="")
text_icon = canvas.create_image(75, 215, image=text_normal)
canvas.tag_bind(text_square, "<Button-1>", lambda event: runnamedcommand("Text"))
canvas.tag_bind(text_icon, "<Button-1>", lambda event: runnamedcommand("Text"))
extrabox = canvas.create_rectangle(8, 248, 92, 284, fill='#0B0B0B', outline='', width=2)
extratext = canvas.create_text(50, 266, text="Extra", font=("Iceland", 14), fill="#EAEAEA")
def extraenter(event):
    canvas.itemconfig(extrabox, fill=HOVER_BG, outline=HOVER_BORDER)
    canvas.itemconfig(extratext, fill='#FFFFFF')
def extraleave(event):
    canvas.itemconfig(extrabox, fill="#0B0B0B", outline="")
    canvas.itemconfig(extratext, fill='#EAEAEA')
for item in (extrabox, extratext):
    canvas.tag_bind(item, "<Enter>", extraenter)
    canvas.tag_bind(item, "<Leave>", extraleave)

toolbarbuttons = [(8, 103, 52, 147, polyline_square, polyline_icon,
     polylinenormal, polyline_hover), (53, 103, 97, 147, curve_square, curve_icon,
     curve_normal, curve_hover), (8, 148, 52, 192, puzzle_square, puzzle_icon,
     puzzle_normal, puzzle_hover),
    (53, 148, 97, 192, explode_square, explode_icon,
explode_normal, explode_hover), (8, 193, 52, 237, rectangle_sqaure, rectangle_icon, rectangle_normal, rectangle_hover), (53, 193, 97, 237, text_square, text_icon,text_normal, text_hover),]
def toolbarhover(event):
    overbutton = False
    for left, top, right, bottom, box, icon, normal, hover in toolbarbuttons:
        hovering = left <= event.x <= right and top <= event.y <= bottom
        canvas.itemconfig(box, fill="#4A4A4A" if hovering else "", outline="#FFFFFF" if hovering else "", width=2 if hovering else 1,)
        canvas.itemconfig(icon, image=hover if hovering else normal)
        if hovering:
            canvas.tag_raise(icon)
            overbutton = True
    canvas.configure(cursor="hand2" if overbutton else "")
canvas.bind("<Motion>", toolbarhover, add="+")
def text_motion(event):
    hovering = 53 <= event.x <= 97 and 193 <= event.y <= 237
    canvas.itemconfig(text_square, fill=HOVER_BG if hovering else "", outline=HOVER_BORDER if hovering else "")
    canvas.itemconfig(text_icon, image=text_hover if hovering else text_normal)


tooltips = [(8, 103, 52, 147, "Polyline"), (53, 103, 97, 147, "Curve"), (8, 148, 52, 192, "Join"), (53, 148, 97, 192, "Explode"), (8, 193, 52, 237, "Rectangle"), (53, 193, 97, 237, "Text")]

tooltip_job = None
tooltiptarget = None
tooltipwindow = None
def showtooltip(name, top):
    global tooltip_job, tooltipwindow
    tooltip_job = None
    tooltipwindow = ctk.CTkToplevel(app)
    tooltipwindow.overrideredirect(True)
    tooltipwindow.attributes("-topmost", True)
    tooltipwindow.configure(fg_color = "#111111")
    label = ctk.CTkLabel(tooltipwindow, text=name, font=("Iceland", 14), text_color="#EAEAEA", fg_color="#111111", corner_radius=5)
    label.pack(ipadx=9, ipady=5)
    tooltipwindow.update_idletasks()
    x = canvas.winfo_rootx() + 108
    y = canvas.winfo_rooty() + top +10
    tooltipwindow.geometry(f'+{x}+{y}')
    tooltipwindow.lift()
def hidetooltip(event=None):
    global tooltip_job, tooltiptarget, tooltipwindow
    if tooltip_job is not None:
        app.after_cancel(tooltip_job)
        tooltip_job = None
    if tooltipwindow is not None:
        tooltipwindow.destroy()
        tooltipwindow = None
    tooltiptarget = None
def tooltipmotion(event):
    global tooltip_job, tooltiptarget
    target = next(((name, top) for left, top, right, bottom, name in tooltips if left <= event.x <= right and top <= event.y <=bottom), None)
    if target == tooltiptarget:
        return
    hidetooltip()
    tooltiptarget = target
    if target is not None:
        tooltip_job = app.after(650, lambda current=target: showtooltip(*current))
canvas.bind("<Motion>", tooltipmotion, add="+")
canvas.bind("<Leave>", hidetooltip, add="+")
gridsnaptext = canvas.create_text(38, 315, text="Grid Snap",font=("Iceland", 13), fill="#EAEAEA", anchor="center")
gridarrow = canvas.create_line(80, 311,88, 319, 96, 311,fill=HOVER_BORDER,width=2, capstyle="round", joinstyle="round")
gridpopup = ctk.CTkFrame(app, width=220, height=104, corner_radius=8, fg_color="#111111", border_color="#555555", border_width=2)
gridpopup.pack_propagate(False)
ctk.CTkLabel(gridpopup, text="Grid spacing", font=("Iceland", 18), text_color="#EAEAEA").place(x=12, y=10)
gridspacingentry = ctk.CTkEntry(gridpopup, width=132, height=34, font=("Lexend", 11), fg_color="#0B0B0B", border_color="#555555")
gridspacingentry.place(x=12, y=54)
def applygridspacing(event=None):
    global gridspacing
    try:
        value= float(gridspacingentry.get())
    except ValueError:
        gridspacingentry.configure(border_color="#b84a3a")
        return 'break'
    if value != value or value <= 0 or value > 1000:
        gridspacingentry.configure(border_color="#b84a3a")
        return 'break'
    gridspacing = value
    gridspacingentry.configure(border_color="#555555")
    syncgridsnaprenderer()
    saveuisettings()
    gridpopup.place_forget()
    return 'break'
gridsetbutton = Canvas(gridpopup, height=36, bg="#111111", highlightthickness=0, cursor='hand2')
gridsetbox = gridsetbutton.create_rectangle(2, 2, 60, 34, fill="#0B0B0B", outline="#555555", width=2)
gridsettext = gridsetbutton.create_text(31, 18, text="Set", fill="#EAEAEA", font=("Iceland", 15))
gridsetbutton.place(x=146, y=53)
def togglegridpopup(event=None):
    if gridpopup.winfo_manager():
        gridpopup.place_forget()
        return
    gridspacingentry.delete(0,'end')
    gridspacingentry.insert(0, str(gridspacing))
    gridspacingentry.configure(border_color="#555555")
    gridpopup.place(x=102, y=286)
    gridpopup.lift()
    gridspacingentry.focus_set()
    gridspacingentry.select_range(0, "end")
def gridarrowmotion(event):
    hovering = 72 <= event.x <= 104 and 298 <= event.y <= 332
    canvas.itemconfig(gridarrow, fill=HOVER_TEXT if hovering else HOVER_BORDER, width=3 if hovering else 2)
def gridarrowclick(event):
    if 72 <= event.x <= 104 and 298 <= event.y <= 332:
        togglegridpopup()
canvas.bind("<Motion>", gridarrowmotion, add="+")
canvas.bind("<Button-1>", gridarrowclick, add="+")
gridsetbutton.bind("<Button-1>", applygridspacing)
gridspacingentry.bind("<Return>", applygridspacing)
gridsnapon = bool(uisettings.get("grid_snap", False))
def showgridsnap(hovering=False):
    color = "#555555" if hovering else "#777777" if gridsnapon else "#EAEAEA"
    canvas.itemconfig(gridsnaptext, fill=color)
def gridsnapmotion(event):
    hovering = 8 <= event.x <= 68 and 297 <= event.y <= 333
    showgridsnap(hovering)
def gridsnapclick(event):
    global gridsnapon
    if 8 <= event.x <= 68 and 297 <= event.y <= 333:
        gridsnapon = not gridsnapon
        syncgridsnaprenderer()
        showgridsnap()
        saveuisettings()
canvas.bind("<Motion>", gridsnapmotion, add="+")
canvas.bind("<Button-1>", gridsnapclick, add="+")
canvas.bind("<Leave>", lambda event: showgridsnap(False), add="+")
showgridsnap()

orthotext = canvas.create_text(50, 355, text='Ortho', font=("Iceland", 13), fill='#EAEAEA', anchor='center')
orthoon = bool(uisettings.get("ortho", False))
def showortho(hovering=False):
    color = "#666666" if hovering else "#FFFFFF" if orthoon else "#EAEAEA"
    canvas.itemconfig(orthotext, fill=color)
def orthomotion(event):
    showortho(8 <= event.x <= 92 and 337 <= event.y <= 373)
def orthoclick(event):
    global orthoon
    if 8 <= event.x <= 92 and 337 <= event.y <= 373:
        orthoon = not orthoon
        syncorthorenderer()
        showortho(True)
        saveuisettings()
canvas.bind("<Motion>", orthomotion, add="+")
canvas.bind("<Button-1>", orthoclick, add="+")
canvas.bind("<Leave>", lambda event: showortho(False), add="+")

osnaptext = canvas.create_text(50, 395, text='Osnap', font=("Iceland", 13), fill='#EAEAEA', anchor='center')
onsapon = bool(uisettings.get("osnap", False))
def showosnap(hovering=False):
    color = "#555555" if hovering else "#777777" if onsapon else "#EAEAEA"
    canvas.itemconfig(osnaptext, fill=color)
def onsapmotion(event):
    hovering = 8 <= event.x <= 92 and 377 <= event.y <= 413
    showosnap(hovering)
def osnapclick(event):
    global onsapon
    if 8 <= event.x <= 92 and 377 <= event.y <= 413:
        onsapon = not onsapon
        showosnap()
        refreshosnap()
        saveuisettings()
canvas.bind("<Motion>", onsapmotion, add="+")
canvas.bind("<Button-1>", osnapclick, add="+")
canvas.bind("<Leave>", lambda event: showosnap(False), add="+")
showosnap()

canvas.create_line(0, 292, 100, 292, fill="#383838", width=2)
canvas.create_line(0, 422, 100, 422, fill="#383838", width=2)
canvas.create_line(0, 510, 100, 510, fill="#383838", width=2)
canvas.create_text(50, 445, text="Layers", font=("Iceland", 15), fill="#EAEAEA", anchor="center")
def swatch_enter(event):
    canvas.itemconfig(layer_swatch, outline=HOVER_BORDER, width=2)
def swatch_leave(event):
    canvas.itemconfig(layer_swatch, outline="#383838", width=1)
colors = (
    ("White",   "#FFFFFF"),
    ("Red",     "#FF0000"),
    ("Yellow",  "#ADAD50"),
    ("Green",   "#00FF00"),
    ("Blue",    "#0000FF"),
    ("Magenta", "#FF00FF"),
    ("Black",   "#000000"),)
layer_color = str(uisettings.get("layer_color", "#FFFFFF")).upper()
if not re.fullmatch(r"#[0-9A-F]{6}", layer_color):
    layer_color = "#FFFFFF"
savelayername = next((name for name, color in colors if color == layer_color), 'Custom')
layername = canvas.create_text(60, 485, text=savelayername, font=("Iceland", 11), fill="#EAEAEA", anchor='center')
layer_swatch = canvas.create_rectangle(17, 477, 33, 493, fill=layer_color, outline="#D8D8D8", width=1)

layermenu = Canvas(app, width=152, height=254, bg="#111111", highlightthickness=1, highlightbackground="#555555")
layer_rows = []
for i, (name, color) in enumerate(colors):
    y = 4+i *30
    background = layermenu.create_rectangle(4, y, 148, y+28, fill='', outline='')
    layermenu.create_rectangle(12, y+7, 26, y+21, fill=color, outline="#D8D8D8", width=1)
    label = layermenu.create_text(36, y+14, text=name, anchor='w', fill='#EAEAEA', font=("Iceland", 12))
    layer_rows.append((background, label))
custom_background = layermenu.create_rectangle(4, 218, 148, 250, fill='', outline='')
customlabel = layermenu.create_text(12, 234, text='Custom...', anchor='w', fill='#eaeaea', font=("Iceland", 12))
def layermenumotion(event):
    hovered = (event.y-4)//30
    for i, (background, label) in enumerate(layer_rows):
        active = i == hovered and 4 <= event.x <=148
        layermenu.itemconfig(background, fill=HOVER_BG if active else "")
        layermenu.itemconfig(label, fill='#FFFFFF' if active else "#EAEAEA")
    customactive = (
        4<= event.x <= 148 and 214<=event.y <= 254)
    layermenu.itemconfig(custom_background, fill=HOVER_BG if customactive else '')
    layermenu.itemconfig(customlabel, fill='#FFFFFF' if customactive else "#EAEAEA")
def choose_layer_color():
    global layer_color
    result = colorchooser.askcolor(color=layer_color, title="Choose layer color", parent=app)
    pickedcolor = result[1]
    layermenu.place_forget()
    if not pickedcolor:
        return
    setlayercolor(pickedcolor)
def chooselayercolor(event):
    global layer_color
    if 4<= event.x <= 148 and 214 <= event.y <= 254:
        choose_layer_color()
        return
    index = (event.y-4) // 30
    if 0 <= index < len(colors):
        setlayercolor(colors[index][1])
        layermenu.place_forget()
def synclayerrenderer():
    if renderer is None:
        return
    color = layer_color.lstrip("#")
    red = int(color[0:2], 16) / 255
    green = int(color[2:4], 16) / 255
    blue = int(color[4:6], 16) / 255
    renderer.set_polyline_color(red, green, blue, 1.0)
    renderer.render()

def setlayercolor(hex_color):
    global layer_color
    if not isinstance(hex_color, str):
        return False
    hex_color = hex_color.upper()
    if not re.fullmatch(r"#[0-9A-F]{6}", hex_color):
        return False
    layer_color = hex_color
    name = next((name for name, color in colors if color == layer_color),"Custom")
    canvas.itemconfig(layer_swatch, fill=layer_color)
    canvas.itemconfig(layername, text=name)
    synclayerrenderer()
    saveuisettings()
    return True 

def toggle_layer_menu(event=None):
    if layermenu.winfo_manager():
        layermenu.place_forget()
        return
    app.update_idletasks()
    menu_height = layermenu.winfo_reqheight()
    menu_y = max(8, app.winfo_height() - menu_height - 12)
    layermenu.place(x=8, y=menu_y)
    app.tk.call("raise", layermenu._w)
def close_layer_outside(event):
    if event.widget == layermenu:
        return
    if event.widget == canvas and 17 <= event.x <= 33 and 477 <= event.y <= 493:
        return
    layermenu.place_forget()
canvas.tag_bind(layer_swatch, "<Enter>", swatch_enter)
canvas.tag_bind(layer_swatch, "<Leave>", swatch_leave)
canvas.tag_bind(layer_swatch, "<Button-1>", toggle_layer_menu)
layermenu.bind("<Motion>", layermenumotion)
layermenu.bind("<Button-1>", chooselayercolor)
app.bind_all("<Button-1>", close_layer_outside, add="+")

snapcanvas = Canvas(canvas, bg="#0B0B0B", highlightthickness=0)
snapwindow = canvas.create_window(0, 515, window=snapcanvas, anchor="nw", width=100, height=230)
snapheading = snapcanvas.create_text(50, 15, text="Osnap", fill="#EAEAEA", font=("Iceland", 14))
snapnames = ("End", "Near", "Int", "Mid", "Cen", "Disable")
snapenabled = {}
snapitems = {}
def togglesnap(name):
    global onsapon
    if name == "Disable":
        onsapon = not onsapon
        showosnap()
    elif onsapon:
        snapenabled[name] = not snapenabled[name]
    refreshosnap()
    saveuisettings()
def syncorthorenderer():
    if renderer is not None:
        renderer.set_ortho(orthoon)
def syncgridsnaprenderer():
    if renderer is not None:
        renderer.set_grid_snap(gridsnapon)
        renderer.set_grid_spacing(gridspacing)
        syncosnaprenderer()
def syncosnaprenderer():
    end_enabled = (
        onsapon and snapenabled.get("End", False)
    )
    near_enabled = (onsapon and snapenabled.get("Near", False))
    mid_enabled = (onsapon and snapenabled.get('Mid', False))
    int_enabled = (onsapon and snapenabled.get("Int", False))
    if renderer is not None:
        renderer.set_osnap_modes(
            end_enabled,
            near_enabled,
            mid_enabled,
            int_enabled
        )
    if not any((
        end_enabled,
        near_enabled,
        mid_enabled,
        int_enabled,
    )):
        hidesnapindicator()
def refreshosnap():
    snapcanvas.itemconfig(snapheading, fill="#EAEAEA" if onsapon else "#777777" )
    for name, (box, mark, label) in snapitems.items():
        available = onsapon or name == "Disable"
        snapcanvas.itemconfig( box, fill="#111111", outline=HOVER_BORDER if available else "#555555")
        snapcanvas.itemconfig(label, fill="#EAEAEA" if available else "#777777")
        if name == "Disable":snapcanvas.itemconfig( mark, state="hidden" if onsapon else "normal"  )
        else:
            snapcanvas.itemconfig( mark,  fill="#FFFFFF" if onsapon else "#777777",  state="normal" if snapenabled[name] else "hidden" )
    syncosnaprenderer()
for i, name in enumerate(snapnames):
    y = 48 + i * 30
    snapenabled[name] = ( False if name == "Disable"  else bool(uisettings["snap_modes"].get(name, False)))
    box = snapcanvas.create_rectangle( 18, y - 7, 32, y + 7, fill="#111111", outline=HOVER_BORDER, width=2)
    mark = snapcanvas.create_text(  25, y, text="✓",  fill="#FFFFFF", font=("Iceland", 13), state="hidden")
    label = snapcanvas.create_text( 60, y, text=name, fill="#EAEAEA", font=("Iceland", 13) )
    snapitems[name] = (box, mark, label)
    for item in (box, mark, label):
        snapcanvas.tag_bind( item,  "<Button-1>", lambda event, option=name: togglesnap(option))
def snapcanvasmotion(event=None):
    for i, name in enumerate(snapnames):
        box, mark, label = snapitems[name]
        center_y = 48 + i * 30
        hovering = (event is not None and 8 <= event.x <= 92 and abs(event.y - center_y) <= 13 )
        available = onsapon or name == "Disable"
        snapcanvas.itemconfig(box, fill=HOVER_BG if hovering and available else "#111111")
        snapcanvas.itemconfig(label, fill=HOVER_TEXT if hovering and available
            else "#EAEAEA" if available  else "#777777")
snapcanvas.bind("<Motion>", snapcanvasmotion)
snapcanvas.bind("<Leave>", lambda event: snapcanvasmotion())
snapcanvas.bind("<MouseWheel>", lambda event: snapcanvas.yview_scroll(-1 if event.delta > 0 else 1, "units"))
snapcanvas.configure(scrollregion=(0, 0, 100, 225))
refreshosnap()

def saveuisettings():
    data = {
        "grid_snap":gridsnapon,
        "grid_spacing": gridspacing,
        "ortho": orthoon,
        "osnap": onsapon,
        "gumball": bool(uisettings.get("gumball", False)),
        "default_units": str(uisettings.get("default_units", "mm")),
        "text_font": uisettings.get("text_font", "Arial"),
        "snap_modes": {
            name: enabled
            for name, enabled in snapenabled.items()
            if name != "Disable"
        },
        "layer_color": layer_color,
        "panel_ratio": panel_ratio
    }
    try:
        SETTINGSPATH.parent.mkdir(parents=True, exist_ok=True)
        temporary = SETTINGSPATH.with_suffix(".tmp")
        temporary.write_text(json.dumps(data, indent=2), encoding="utf-8")
        temporary.replace(SETTINGSPATH)
    except OSError as error:
        print(f'Could not save UI settings: {error}')

menujobs = {}
menusliding = set()
def slidemenu(menu, x, height, opening, top=20, start_y=None):
    oldjob = menujobs.pop(menu, None)
    if oldjob is not None:
        app.after_cancel(oldjob)
    if not opening and not menu.winfo_manager():
        return
    if menu.winfo_manager():
        start = menu.winfo_y()
    else:
        start = -height if start_y is None else start_y
    end = top if opening else -height
    menusliding.add(menu)
    def step(number):
        progress = 1 - (1-number /12) ** 3
        y = round(start + (end-start) * progress)
        menu.place(x=x, y=y)
        menu.tk.call("raise", menu._w)
        if number < 12: 
            menujobs[menu]  = app.after(16, lambda: step(number+1))
        else:
            menujobs.pop(menu, None)
            menusliding.discard(menu)
            if not opening:
                menu.place_forget()
    step(0)

current_view = 'perspective'
view_hover_job = None
view_close_job = None
viewbutton = Canvas(
    app, width=112, height=28, bg="#0B0B0B",
    highlightthickness=1, highlightbackground="#555555",
    cursor="hand2",)
viewbutton_text = viewbutton.create_text(
    56, 14, text="Perspective  v",
    fill="#EAEAEA", font=("Iceland", 12))
viewbutton.place(x=101, y=101)
viewmenu = Canvas(
    app, width=112, height=130, bg="#111111", highlightthickness=1, highlightbackground="#555555")
view_rows = []
for index, name in enumerate(("Perspective", "Top", "Front", "Right")):
    y = 3+ index * 31
    box = viewmenu.create_rectangle(
        3, y, 108, y+29, fill='', outline='')
    label = viewmenu.create_text(
        11, y+14, text=name, anchor='w', fill="#EAEAEA", font=("Iceland", 12))
    view_rows.append((box, label))
def viewmenumotion(event):
    hovered = (event.y - 3) // 31
    for index, (box, label) in enumerate(view_rows):
        active = index == hovered and 3 <= event.x <= 108
        viewmenu.itemconfig(box, fill=HOVER_BG if active else '')
        viewmenu.itemconfig(label, fill=HOVER_TEXT if active else "#EAEAEA")
def open_view_menu():
    global view_hover_job, view_close_job
    view_close_job = None
    if view_close_job is not None:
        app.after_cancel(view_close_job)
        view_close_job = None
    slidemenu(filemenu, 8, 104, False)
    slidemenu(importmenu, 48, 104, False)
    slidemenu(analyze_menu, 100, 72, False)
    slidemenu(toolsmenu, 150, 296, False)
    slidemenu(viewmenu, 101, 130, True, top=129, start_y=33)
def closeviewmenu():
    global view_close_job
    view_close_job = None
    slidemenu(viewmenu, 101, 130, False)
def viewbuttonenter(event=None):
    global view_hover_job
    if view_hover_job is not None:
        app.after_cancel(view_hover_job)
    view_hover_job = app.after(500, open_view_menu)
def viewbuttonleave(event=None):
    global view_hover_job
    if view_hover_job is not None:
        app.after_cancel(view_hover_job)
        view_hover_job = None
def view_button_click(event=None):
    viewbuttonleave()
    if viewmenu.winfo_manager():
        closeviewmenu()
    else:
        open_view_menu()
def choose_view(event):
    global current_view
    index = (event.y - 3) // 31
    views = ('perspective', 'top', 'front', 'right')
    if not 0 <= index < len(views):
        return
    view = views[index]
    if renderer is not None and renderer.set_view(view):
        current_view = view
        label = {"perspective": "Perspective", "top": "Top", "front": "Front", "right": "Right",}[view]
        viewbutton.itemconfig(viewbutton_text, text=f"{label}  v")
        renderer.render()
    closeviewmenu()
def pointeronviewmenu(event):
    x, y = event.x_root, event.y_root
    bx, by = viewbutton.winfo_rootx(), viewbutton.winfo_rooty()
    if bx <= x <= bx + viewbutton.winfo_width() and by <= y <= by + viewbutton.winfo_height():
        return True
    if viewmenu.winfo_manager():
        mx, my = viewmenu.winfo_rootx(), viewmenu.winfo_rooty()
        return (mx <= x <= mx + viewmenu.winfo_width() and my <= y <= my + viewmenu.winfo_height())
    return False
def viewpointermotion(event):
    global view_close_job
    if not viewmenu.winfo_manager():
        return
    if pointeronviewmenu(event):
        if view_close_job is not None:
            app.after_cancel(view_close_job)
            view_close_job = None
    elif view_close_job is None:
        view_close_job = app.after(180, closeviewmenu)
def viewoutsideclick(event):
    if viewmenu.winfo_manager() and not pointeronviewmenu(event):
        closeviewmenu()
viewbutton.bind("<Enter>", viewbuttonenter)
viewbutton.bind("<Leave>", viewbuttonleave)
viewbutton.bind("<Button-1>", view_button_click)
viewmenu.bind("<Motion>", viewmenumotion)
viewmenu.bind("<Button-1>", choose_view)
app.bind_all("<Motion>", viewpointermotion, add='+')
app.bind_all("<Button-1>", viewoutsideclick, add='+')

def opensaveascommand():
    global activecommand
    activecommand = None
    command.delete(0, 'end')
    command.configure(placeholder_text = "Command: ")
    writehistory("> Save As\nChoose a format")
    open_file_menu()
    showfilepage("formats")
def savepngcommand():
    global activecommand
    activecommand = None
    command.delete(0, 'end')
    command.configure(placeholder_text="Command: ")
    writehistory("> PNG\nOpening PNG export")
    saveviewportpng()

extraoverlay = Toplevel(app)
extraoverlay.withdraw()
extraoverlay.overrideredirect(True)
extraoverlay.configure(bg="black")
extraoverlay.attributes("-alpha", 0.55)
extraoverlay.transient(app)
extradialog = ctk.CTkToplevel(app)
extradialog.withdraw()
extradialog.overrideredirect(True)
extradialog.configure(fg_color="#111111")
extradialog.transient(app)
extrapanel = ctk.CTkFrame(extradialog, fg_color="#111111",  border_color="#555555", border_width=2, corner_radius=8)
extrapanel.pack(fill="both", expand=True, padx=3, pady=3)
extratitle = ctk.CTkLabel(extrapanel, text="Extra Tools", font=("Iceland", 24), text_color="#EAEAEA")
extratitle.place(x=28, y=20)
def positionextramenu(event=None):
    if event is not None and event.widget is not app:
        return
    app_x = app.winfo_rootx()
    app_y = app.winfo_rooty()
    app_width = app.winfo_width()
    app_height = app.winfo_height()
    if app_width <= 1 or app_height <= 1:
        return
    panel_width = min(720, max(360, app_width - 24))
    panel_height = min(360, max(240, app_height-24))
    panel_x  = app_x + (app_width - panel_width) // 2
    panel_y = app_y + (app_height - panel_height) //2
    extraoverlay.geometry(f"{app_width}x{app_height}+{app_x}+{app_y}")
    extradialog.geometry(f"{panel_width}x{panel_height}+{panel_x}+{panel_y}")
extracloseeenabled = False
extraclosejob = None
def enableextraclose():
    global extracloseeenabled, extraclosejob
    extracloseeenabled = True
    extraclosejob = None
def closeextramenu(event=None):
    global extracloseeenabled, extraclosejob
    if extraclosejob is not None:
        app.after_cancel(extraclosejob)
        extraclosejob = None
    extracloseeenabled = False
    extradialog.withdraw()
    extraoverlay.withdraw()
    app.after_idle(viewport.focus_set)
    return 'break'
def extraoverlayclick(event):
    if not extracloseeenabled:
        return 'break'
    return closeextramenu()
def openextramenu(event=None):
    global extracloseeenabled, extraclosejob
    if extraclosejob is not None:
        try:
            app.after_cancel(extraclosejob)
        except Exception:
            pass
        extraclosejob = None
    extracloseeenabled = False
    positionextramenu()
    extraoverlay.deiconify()
    extraoverlay.lift()
    extradialog.deiconify()
    extradialog.lift()
    extradialog.focus_set()
    extraclosejob = app.after(250, enableextraclose)
    return 'break'
def extratoolbutton(name, x, y):
    button = Canvas( extrapanel,  width=112, height=44, bg="#111111",  highlightthickness=0, cursor="hand2")
    background = button.create_rectangle(2, 2, 110, 42, fill="#0B0B0B", outline=HOVER_BG, width=2)
    label = button.create_text(56, 22, text=name, fill="#EAEAEA", font=("Iceland", 15))
    def enter(event):
        button.itemconfig(background, fill=HOVER_BG, outline=HOVER_BORDER)
        button.itemconfig(label, fill="#FFFFFF")
    def leave(event):
        button.itemconfig( background, fill="#0B0B0B", outline=HOVER_BG)
        button.itemconfig(label, fill="#EAEAEA")
    def clicked(event):
        closeextramenu()
        runnamedcommand(name)
    button.bind("<Enter>", enter)
    button.bind("<Leave>", leave)
    button.bind("<Button-1>", clicked)
    button.place(x=x, y=y)
extratools = (
    "Circle",
    "Arc",
    "Fillet",
    "Trim",
    "Array Polar"
) 
for index, tool_name in enumerate(extratools):
    column = index % 5
    row = index // 5
    extratoolbutton(
        tool_name, 
        24+ column * 132,
        85 + row * 58
    )
closeextra = Canvas(extrapanel,  width=38, height=38,  bg="#111111", highlightthickness=0, cursor="hand2")
closeextralabel = closeextra.create_text( 19, 19,  text="×", fill="#EAEAEA", font=("Iceland", 25))
closeextra.place(relx=1, x=-52, y=14)
closeextra.bind(  "<Enter>",lambda event: closeextra.itemconfig(closeextralabel, fill="#FFFFFF"))
closeextra.bind(  "<Leave>",lambda event: closeextra.itemconfig(closeextralabel, fill="#EAEAEA"))
closeextra.bind("<Button-1>", closeextramenu)
extraoverlay.bind("<Button-1>", extraoverlayclick)
extradialog.bind("<Escape>", closeextramenu)
app.bind("<Configure>", positionextramenu, add="+")
def extra_button_click(event):
    if 8 <= event.x <= 92 and 248 <= event.y <= 284:
        return openextramenu(event)

canvas.bind("<Button-1>", extra_button_click, add="+")

savedapikey, saveaimodel = loadaisettings()
chatmemory = loadchatmemory()
airesults = queue.Queue()
aibusy = False

def insertinline(text):
    pattern = re.compile(r"(\*\*.+?\*\*|`.+?`|\*[^*\n]+?\*)")
    position = 0
    for match in pattern.finditer(text):
        aichat.insert('end', text[position:match.start()],("message",))
        token = match.group()
        if token.startswith("**"):
            aichat.insert("end", token[2:-2], ("mdbold",))
        elif token.startswith("`"):
            aichat.insert("end", token[1:-1], ("mdcode",))
        else:
            aichat.insert('end', token[1:-1], ("mditalic",))
        position = match.end()
    aichat.insert('end', text[position:], ('message',))
def insertmarkdown(text):
    insidecode = False
    for line in text.strip().splitlines():
        stripped = line.strip()
        if stripped.startswith("```"):
            insidecode = not insidecode
            continue
        if insidecode:
            aichat.insert( "end", line + "\n",  ("mdcodeblock",) )
            continue
        if stripped.startswith("#"):
            heading = stripped.lstrip("#").strip()
            aichat.insert(
                "end", 
                heading + "\n",
                ("mdheading",)
            )
            continue
        if stripped.startswith(("- ", "* ")):
             aichat.insert("end", "  • ", ("ailabel",))
             insertinline(stripped[2:])
             aichat.insert('end', "\n")
             continue
        insertinline(line)
        aichat.insert('end', "\n")
    aichat.insert("end", "\n")
def addchatmessage(sender, message):
    aichat.configure(state='normal')
    if sender=='You':
        aichat.insert('end', "YOU\n", ("userlabel",))
        aichat.insert("end", message.strip() + "\n", ("message",))
    elif sender == 'Armor AI':
        aichat.insert("end", "ARMOR AI\n", ("ailabel",))
        insertmarkdown(message)
    else:
        aichat.insert('end', "NOTICE\n", ("userlabel",))
        aichat.insert('end', message.strip() + "\n", ("error",))
    aichat.see('end')
    aichat.configure(state='disabled')
def restorechat():
    for item in chatmemory:
        sender = 'You' if item ['role'] == 'user' else "Armor AI"    
        addchatmessage(sender, item['content'])
app.after_idle(restorechat)
def currentlayercolor():
    value = layer_color.lstrip("#")
    return (
        int(value[0:2], 16) / 255.0,
        int(value[2:4], 16) / 255.0,
        int(value[4:6], 16) / 255.0,
        1.0
    )
def validpoint(value):
    if not isinstance(value, list) or len(value) != 3:
        return None
    try:
        point = tuple(float(coordinate) for coordinate in value)
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(coordinate) for coordinate in point):
        return None
    if any(abs(coordinate) > 100000 for coordinate in point):
        return None
    return (point[0], point[1], -point[2])
def validconnectorpoints(value):
    if not isinstance(value, list) or len(value) != 3:
        return None
    points = [validpoint(point) for point in value]
    return None if any(point is None for point in points) else points
def executeaiactions(actions):
    if renderer is None:
        return ["Viewport is not ready"]
    if not isinstance(actions, list):
        return []
    results = []
    existing_object_ids = {object_id for object_id, *_ in renderer.scene_data()}
    newly_created_ids = []
    for action in actions[:64]:
        if not isinstance(action, dict):
            continue
        action_type = action.get("action")
        if action_type == 'set_layer_color':
            color = action.get("color")
            if setlayercolor(color):
                results.append(f"Set the active layer color to {color.upper()}")
            else:
                results.append("Color must be a hex value like #AABBCC")
            continue
        if action_type == "create_cylinder":
            origin = validpoint(action.get("origin", [0, 0, 0]))
            try:
                radius = float(action.get("radius"))
                height = float(action.get('height'))
                subdivisions = action.get('subdivisions', 32)
            except (TypeError, ValueError):
                results.append("Cylinder needs a valid radius and height")
                continue
            if (
                origin is None or not math.isfinite(radius) or not math.isfinite(height) or radius<=0
                or height <= 0 or type(subdivisions) is not int or not 8 <=subdivisions <= 128
            ):
                results.append("Ignored invalid cylinder dimensions")
                continue
            object_id = renderer.create_cylinder(origin[0], origin[1], origin[2], radius, height, subdivisions)
            newly_created_ids.append(object_id)
            results.append(f"Created cylinder (object {object_id})")
            renderer.render()
            continue
        if action_type == "set_object_material":
            material = action.get("material")
            valid_materials = set(materialnames) - {"Custom..."}
            if material not in valid_materials:
                results.append(f"Unknown material: {material}")
                continue
            available_ids = {
                object_id: selected
                for object_id, selected in renderer.material_object_data()
            }
            target = action.get('target')
            object_ids = action.get("object_ids")
            if target == 'selected':
                object_ids = [
                    object_id
                    for object_id, selected in available_ids.items()
                    if selected
                ]
            elif target == 'last_created':
                object_ids = newly_created_ids[-1:]
            elif target == 'newly_created':
                object_ids = list(newly_created_ids)
            if (
                not isinstance(object_ids, list)
                or not object_ids
                or any(type(object_id) is not int for object_id in object_ids)
                or any(object_id not in available_ids for object_id in object_ids)
            ):
                results.append("Select an object or provide valid object IDs for the material")
                continue
            applied = 0
            for object_id in object_ids:
                if material == 'None':
                    objectmaterials.pop(object_id, None)
                    renderer.set_object_material(object_id, None)
                else:
                    custom_path = custommaterialpaths.get(material)
                    if custom_path:
                        if not Path(custom_path).is_file():
                            continue
                        renderer.register_custom_material(material, custom_path)
                        objectmaterials[object_id] = {
                            "name": material,
                            "custom_color_path": custom_path
                        }
                    else:
                        objectmaterials[object_id] = {
                            "name": material,
                            "maps": getmaterialmaps(material)
                        }
                    renderer.set_object_material(object_id, material)
                    renderer.set_material_render_mode(True)
                applied += 1
            renderer.render()
            save_object_materials()
            refreshobjectrows()
            results.append(f"Applied {material} to {applied} objects(s)" if applied else "Could not apply that material")
            continue
        if action_type == 'undo':
            steps = action.get("steps", 1)
            if type(steps) is not int or not 1 <= steps <= 16:
                results.append("Ignored an invalid undo request")
                continue
            undone = 0
            for _ in range(steps):
                if not renderer.undo():
                    break
                undone += 1
            results.append(
                f"Undid {undone} changes(s)"
                if undone
                else "There was nothing to undo"
            )
            continue
        mesh_ids = {
            mesh_id
            for mesh_id, _selected, _triangle_count
            in renderer.imported_mesh_data()
        }
        if action_type == 'connect_meshes':
            object_ids = action.get("object_ids")
            if object_ids is None:
                object_ids = [
                    mesh_id
                    for mesh_id, selected, _triangle_count
                    in renderer.imported_mesh_data()
                    if selected
                ]
            if (
                not isinstance(object_ids, list)
                or len(object_ids) != 2
                or any(type(object_id) is not int for object_id in object_ids)
                or object_ids[0] == object_ids[1]
                or any(object_id not in mesh_ids for object_id in object_ids)
            ):
                results.append("Connect needs IDs for two imported meshes")
                continue
            renderer.select_objects_by_ids(object_ids)
            count = renderer.connect_selected()
            renderer.render()
            results.append(f"Connected {count} mesh objects as a group" if count >= 2 else "Could not connect those mesh objects")
            continue
        if action_type == 'connect_mesh_holes':
            first_id = action.get("first_id")
            second_id = action.get("second_id")
            first_points = validconnectorpoints(action.get("first_points"))
            second_points = validconnectorpoints(action.get("second_points"))
            if (
                type(first_id) is not int
                or type(second_id) is not int
                or first_id == second_id
                or first_id not in mesh_ids
                or second_id not in mesh_ids
                or first_points is None
                or second_points is None
            ):
                results.append("Hole connection needs two mesh IDs and three rim points per hole")
                continue
            connected = renderer.connect_mesh_holes(
                first_id, first_points, second_id, second_points)
            renderer.render()
            results.append(
                "Aligned and connected the two mesh holes"
                if connected
                else "Could not align those holes; check the rim points and hole sizes"
            )
            continue
        if action_type == 'move_objects':
            object_ids = action.get("object_ids")
            offset = validpoint(action.get('offset'))
            if (
                not isinstance(object_ids, list)
                or not object_ids
                or len(object_ids) > 64
                or any(type(object_id) is not int for object_id in object_ids)
                or offset is None
            ):
                results.append("ignored an invalid move request")
                continue
            moved = renderer.translate_objects(object_ids, offset)
            results.append(
                f"Moved {moved} objects(s) by the requested offset"
                if moved
                else "Those IDs did not match the moveable objects"
            )
            continue
        if action_type == 'rotate':
            object_ids = action.get("object_ids")
            if action.get("target") == 'last_created':
                if not newly_created_ids:
                    results.append("There is no newly created object to rotate")
                    continue
                object_ids = [newly_created_ids[-1]]
            elif type(action.get("object_id")) is int:
                object_ids = [action['object_id']]
            degrees = action.get("degrees")
            mode = action.get("mode", 'xy')
            if (
                not isinstance(object_ids, list)
                or not object_ids
                or len(object_ids) > 64
                or any(type(object_id) is not int for object_id in object_ids)
                or type(degrees) not in (int, float)
                or not math.isfinite(degrees)
                or degrees == 0
                or abs(degrees) > 360
                or mode not in ('xy', 'z')
            ):
                results.append("Ignored an invalid rotate request")
                continue
            rotated = renderer.rotate_objects(
                object_ids,
                float(degrees),
                mode,
            )
            results.append(
                f"Rotated {rotated} objects(s) {degrees:g} degrees in {mode.upper()} mode"
                if rotated
                else "Those IDs did not match rotatabke objects"
            )
            continue
        if action_type in ("explode", "join"):
            object_ids = action.get("object_ids")
            target = action.get('target')
            if target== 'last_created':
                if not newly_created_ids:
                    results.append('There is no newly created objects to target')
                    continue
                object_ids = [newly_created_ids[-1]]
            elif target == 'newly_created':
                object_ids =list(newly_created_ids)
            if(
                not isinstance(object_ids, list)
                or not object_ids
                or len(object_ids) > 64
                or any(type(object_id) is not int for object_id in object_ids)):
                results.append(f"Ignored an invalid {action_type} request")
                continue
            before_ids = {object_id for object_id, *_ in renderer.scene_data() }
            renderer.select_objects_by_ids(object_ids)
            if action_type == 'explode':
                count = renderer.explode_selected()
            else:
                count = renderer.join_selected()
            renderer.render()
            after_ids ={object_id for object_id, *_ in renderer.scene_data()}
            newly_created_ids[:] = [
                object_id for object_id in newly_created_ids
                if object_id in after_ids]
            newly_created_ids.extend(sorted(after_ids -before_ids))
            if action_type == "explode":
                results.append(
                    f"Exploded into {count} line segments"
                    if count else "No selected line or curve could be exploded" )
            else:
                results.append(
                    f"Joined {count} connected objects into one polyline"
                    if count else "The selected polylines were not connected" )
            continue
        if action_type == "delete_objects":
            object_ids = action.get("object_ids")
            if (
                not isinstance(object_ids, list)
                or not object_ids
                or len(object_ids) > 64
                or any(type(object_id) is not int for object_id in object_ids)):
                results.append("Ignored an invalid delete request")
                continue
            deleted = renderer.delete_objects(object_ids)
            results.append(
                f"Deleted {deleted} objects(s)"
                if deleted
                else "Those IDs did not match any scene objects" )
            continue
        if action_type == 'hatch_shapes':
            object_ids = action.get("object_ids")
            if (not isinstance(object_ids, list)
                or not object_ids
                or len(object_ids) > 64
                or any(type(object_id) is not int for object_id in object_ids)):
                results.append("Ignored an invalid hatch request")
                continue
            count = renderer.hatch_objects(object_ids)
            results.append(
                f"Hatched {count} closed shape(s)"
                if count
                else "Those IDs did not match any new hatchable shapes"
            )
            continue
        if action_type == 'hatch_new_shapes':
            new_closed_ids = []
            for object_id, vertices, _color, _height, _selected in renderer.scene_data():
                if object_id in existing_object_ids or len(vertices) < 4:
                    continue
                if math.dist(vertices[0], vertices[-1]) <= 0.0001:
                    new_closed_ids.append(object_id)
            count = renderer.hatch_objects(new_closed_ids)
            results.append(
                f"Hatched {count} newly created closed shapes(s)"
                if count
                else "No newly created closed shapes were available to hatch"
            )
            continue
        if action_type == 'extrude':
            target_id = action.get("object_id")
            if action.get("target") == 'last_created':
                if not newly_created_ids:
                    results.append("There is no newly created shape to extrude")
                    continue
                target_id = newly_created_ids[-1]
            height = action.get("height")
            if (
                type(target_id) is not int
                or type(height) not in (int, float)
                or not math.isfinite(height)
                or abs(height) > 100_000):
                results.append("Ignored an invalid extrusion request")
                continue
            if renderer.extrude_object(target_id, float(height)):
                results.append(f"Extruded object {target_id} to height {height}")
            else:
                results.append(f"Object {target_id} was missing or is not a closed shape")
            continue
        if action_type == "revolve":
            target_id = action.get("object_id")
            if action.get("target") == 'last_created':
                if not newly_created_ids:
                    results.append('There is no newly drawn profile to revolve')
                    continue
                target_id = newly_created_ids[-1]
            degrees = action.get('degrees')
            axis = action.get("axis", 'y')
            hascustomaxis = ('axis_start' in action or 'axis_end' in action)
            surface_before = {
                object_id
                for object_id, _center, _selected in renderer.scene_surface_data()}
            if (
                type(target_id) is not int
                or type(degrees) not in (int, float)
                or not math.isfinite(degrees)
                or degrees == 0
                or abs(degrees) > 360
            ):
                results.append("Ignored an invalid revolve request")
                continue
            if hascustomaxis:
                axis_start = validpoint(action.get("axis_start"))
                axis_end = validpoint(action.get("axis_end"))
                if (
                    axis_start is None
                    or axis_end is None
                    or math.dist(axis_start, axis_end) <= 0.0001
                ):
                    results.append("Revolve needs two different valid axis points")
                    continue
                surface_before = {
                    object_id for object_id, _center, _selected in renderer.scene_surface_data()
                }
                created = renderer.revolve_object_around(
                    target_id, float(degrees), axis_start,
                    axis_end
                )
                axisdescription = 'the specified line'
            else:
                if axis not in ('x', 'y', 'z'):
                    results.append("Revolve axis must be x, y, or z")
                    continue
                created = renderer.revolve_object(
                    target_id, float(degrees), axis
                )
                axisdescription = f"the {axis.upper()} axis"
            if created:
                surface_after = {
                    object_id
                    for object_id, _center, _selected in renderer.scene_surface_data()
                }
                newly_created_ids.extend(sorted(surface_after - surface_before))
            results.append(
                f"Revolved profile {target_id} around {axisdescription}"
                f"by {degrees:g} degrees"
                if created
                else f'Object {target_id} was missing or is not a closed profile'
            )
            continue
        if action_type == 'draw_arc':
            center = validpoint(action.get('center'))
            try:
                radius = float(action.get('radius'))
                startdegrees = float(action.get("start_degrees", 0))
                sweepdegrees = float(action.get("sweep_degrees", 90))
            except (TypeError, ValueError):
                results.append("Ignored an arc with invalid numeric values")
                continue
            if (center is None or not math.isfinite(radius) or not math.isfinite(startdegrees) or not math.isfinite(sweepdegrees) or radius <= 0
                or abs(sweepdegrees) < 1 or abs(sweepdegrees) >= 360):
                results.append("Ignored an invalid arc")
                continue
            segments = max(120, math.ceil(abs(sweepdegrees)/3))
            frontview = current_view == 'front'
            arcpoints = []
            for index in range(segments +1):
                angle = math.radians(startdegrees + sweepdegrees  *index / segments)
                u = center[0] + radius * math.cos(angle)
                v = (center[1] + radius * math.sin(angle)) if frontview else (
                    center[2] + radius * math.sin(angle))
                point = (u, v, center[2]) if frontview else (
                    u, center[1], v)
                arcpoints.append(point)
            if renderer.import_polyline(arcpoints, currentlayercolor(), False):
                results.append(f"Drew an angle with radius {radius:g} and sweep {sweepdegrees:g} degrees")
            else:
                results.append("Could not create the requested arc")
            continue
        if action_type == 'fillet':
            object_ids = action.get("object_ids")
            try:
                radius = float(action.get("radius"))
            except (TypeError, ValueError):
                results.append("Ignored a fillet with an invalid radius")
                continue
            validids = {row[0] for row in renderer.scene_data()}
            if (
                isinstance(object_ids,list)
                or len(object_ids) != 2
                or any(type(object_id) is not int for object_id in object_ids)
                or object_ids[0] == object_ids[1]
                or any(object_id not in validids for object_id in object_ids)
                or not math.isfinite(radius)
                or radius <= 0):
                results.append("fillet needs two valid line IDs and a positive radius")
                continue
            renderer.select_object_by_ids(object_ids)
            if applyfillet(radius):
                results.append(f"Filleted the two lines with radius {radius:g}")
            else:
                results.append(
                    "Could not fillet those lines, the need to shar a corner and or the radius must fit")
            continue
        if action_type == "draw_line":
            points = [
                validpoint(action.get("start")),
                validpoint(action.get("end")),

            ]
            closed = False
        elif action_type == "draw_polyline":
            raw_points = action.get("points")
            if not isinstance(raw_points, list) or not 2 <= len(raw_points) <= 128:
                results.append("Ignored  an invalid polyline")
                continue
            points = [validpoint(point) for point in raw_points]
            closed = action.get("closed", False)
            if not isinstance(closed, bool):
                results.append("Ignored an invalid polyline")
                continue
        else:
            continue
        if any(point is None for point in points):
            results.append("Ignored an invalid shape")
            continue
        if any(math.dist(start, end) <= 0.000001 for start, end in zip(points, points[1:])):
            results.append("Ignored a shape with a zero length segment")
            continue
        if closed and len(points) < 3:
            results.append("A closed shape needs at least 3 points")
            continue
        print("AI points:", points, "closed:", closed)
        before_ids = {object_id for object_id, *_ in renderer.scene_data()}
        created = renderer.import_polyline(points, currentlayercolor(), closed,)
        if created:
            after_ids = {object_id for object_id, *_ in renderer.scene_data()}
            newly_created_ids.extend(sorted(after_ids - before_ids))
            results.append("Drew a closed shape" if closed else "Drew a line")
        else:
            results.append("Could not create the requested shape")
    if results:
        renderer.render()
    return results
def finishairesponse():
    global aibusy
    try:
        response_type, response = airesults.get_nowait()
    except queue.Empty:
        app.after(50, finishairesponse)
        return
    if response_type == 'success':
        if isinstance(response, dict):
            reply = response.get("reply", "").strip()
            actions = response.get("actions", [])
        else:
            reply = str(response).strip()
            actions = []
        actions_results = executeaiactions(actions)
        if actions_results:
            writehistory("> Armor AI\n" + "\n".join(actions_results))
        if not reply:
            reply = 'Done'
        finishthinkingmessage(reply)
        rememberchatmessage("assistant", reply)
    else:
        finishthinkingmessage(str(response), error=True)
    aibusy = False
    ai_input.configure(state='normal')
    stopsendanimation()
    ai_input.focus_set()
def getaicolorname(rgba):
    red, green, blue = rgba[:3]
    def distance(hexcolor):
        value = hexcolor.lstrip("#")
        target = tuple(int(value[index:index + 2], 16) / 255 for index in (0, 2, 4))
        return sum((actual - expected) ** 2 for actual, expected in zip((red, green, blue), target))
    return min(colors, key=lambda item: distance(item[1]))[0]
def getaiscene():
    if renderer is None:
        return {"scene_version": 1, "objects": []}
    objects = []
    for object_id, vertices, color, height, selected in renderer.scene_data():
        points = [
            [round(x, 5), round(y, 5), round(-z, 5)]
            for x, y, z in vertices ]
        closed = (
            len(points) >= 3
            and points[0] == points[-1] )
        unique_points = points[:-1] if closed else points
        segment_lengths = []
        for start, end in zip(points, points[1:]):
            length = math.dist(start, end)
            segment_lengths.append(round(length, 5))
        if unique_points:
            xs = [point[0] for point in unique_points]
            ys = [point[1] for point in unique_points]
            zs = [point[2] for point in unique_points]
            minimum = [min(xs), min(ys), min(zs)]
            maximum = [max(xs), max(ys), max(zs)]
            size = [
                round(maximum[i] - minimum[i], 5)
                for i in range(3)]
            center = [
                round(sum(axis) / len(axis), 5)
                for axis in (xs, ys, zs)]
        else:
            minimum = maximum = size = center = [0, 0, 0]
        area = None
        if closed and len(unique_points) >= 3:
            doubled_area = 0
            for index, point in enumerate(unique_points):
                next_point = unique_points[
                    (index + 1) % len(unique_points)]
                doubled_area += (
                    point[0] * next_point[2]
                    - next_point[0] * point[2])
            area = round(abs(doubled_area) / 2, 5)
        objects.append({
            "id": object_id,
            "object_type": "curve",
            "geometry_type": "polyline",
            "geometry": {
                "vertices": points,
                "closed": closed,
                "vertex_count": len(unique_points),
                "segment_count": len(segment_lengths), },
            "measurements": {
                "segment_lengths": segment_lengths,
                "total_length": round(sum(segment_lengths), 5),
                "area": area,
                "layer_color_hex": layer_color,
                "bounding_box": {
                    "minimum": minimum,
                    "maximum": maximum,
                    "size": size,
                }, "center": center,},
            "appearance": {
                "color_name": getaicolorname(color),
                "color_rgba": [
                    round(value, 3)
                    for value in color],},
            "properties": { "height": round(height, 5), "selected": selected, },})
    for object_id, center, selected in renderer.scene_surface_data():
        x, y, z = center
        objects.append({
            "id": object_id,
            "object_type": 'surface',
            "geometry_type": "nurbs_surface",
            "measurements": {
                "center": [round(x, 5), round(y, 5), round(-z, 5)],
            },
            "properties": {
                'selected': selected,
            }
        })
    known_ids = {item['id'] for item in objects}
    for object_id, selected in renderer.material_object_data():
        if object_id in known_ids:
            continue
        assignment = objectmaterials.get(object_id)
        material_name = (
            assignment.get('name')
            if isinstance(assignment, dict)
            else assignment
        )
        objects.append({
            "id": object_id, "object_type": "other_renderable", "geometry_type": "not_described", "appearance": {
                "material": material_name or "None",
            },
            "properties": {
                "selected": selected
            }
        })
    for mesh_id, selected, triangle_count in renderer.imported_mesh_data():
        objects.append({
            "id": mesh_id,
            "object_type": "mesh",
            "geometry_type": "triangle_mesh",
            "geometry": {"triangle_count": triangle_count},
            "properties": {"selected": selected},
        })

    draft_points = []
    if activecommand in ("polyline", "curve"):
        draft_points = [
            [round(x, 5), round(y, 5), round(-z, 5)]
            for x, y, z in renderer.active_polyline_data()
        ]
    if draft_points:
        draft_lengths = [
            round(math.dist(start, end), 5)
            for start, end in zip(draft_points, draft_points[1:])
        ]
        xs = [point[0] for point in draft_points]
        ys = [point[1] for point in draft_points]
        zs = [point[2] for point in draft_points]
        minimum = [min(xs), min(ys), min(zs)]
        maximum = [max(xs), max(ys), max(zs)]
        center = [
            round(sum(axis) / len(axis), 5)
            for axis in (xs, ys, zs)
        ]
        objects.append({
            "id": "active-polyline",
            "object_type": "curve",
            "geometry_type": "polyline",
            "status": "in_progress",
            "geometry": {
                "vertices": draft_points,
                "closed": False,
                "vertex_count": len(draft_points),
                "segment_count": len(draft_lengths),
            },
            "measurements": {
                "segment_lengths": draft_lengths,
                "total_length": round(sum(draft_lengths), 5),
                "area": None,
                "bounding_box": {
                    "minimum": minimum,
                    "maximum": maximum,
                    "size": [
                        round(maximum[index] - minimum[index], 5)
                        for index in range(3)
                    ],
                },
                "center": center,
            },
            "properties": {
                "height": 0.0,
                "selected": False,
            },
            "appearance": {
                "color_name": next(
                    (name for name, value in colors if value == layer_color),
                    "Gold",
                ),
            },
        })
    return {
        "scene_version": 1,
        "units": {"name": "model-units",},
        "active_view": current_view,
        "coordinate_system": {
            "up_axis": "Y",
            "drawing_plane": "XY" if current_view == "front" else "XZ",
            "fixed_coordinate": "Z=0" if current_view == "front" else "Y=0",
        },
        "settings": {
            "grid_snap": gridsnapon,
            "grid_spacing": gridspacing,
            "ortho": orthoon,
            "osnap": onsapon,},
        "selection": [
            item["id"]
            for item in objects
            if item["properties"]["selected"] ],
        "object_count": len(objects), "objects": objects,}

def sendai(event=None):
    global aibusy
    if aibusy:
        return 'break'
    message = ai_input.get().strip()
    if not message:
        return 'break'
    if not savedapikey:
        addchatmessage("Error", "Add an API key in AI Settings first.")
        return 'break'
    api_key = savedapikey
    model = saveaimodel
    requesthistory = list(chatmemory)
    scene = getaiscene()
    rememberchatmessage("user", message)
    ai_input.delete(0, 'end')
    addchatmessage("You", message)
    startthinkingmessage()
    aibusy = True
    ai_input.configure(state='disabled')
    startsendanimation()
    def worker():
        try:
            response = aiconfig.sendmessage(message, api_key=api_key, model=model, history=requesthistory, scene=scene)
            airesults.put(("success", response))
        except aiconfig.HackAIError as error:
            airesults.put(("error", str(error)))
        except Exception as error:
            airesults.put(("error", f"Unexpected error: {error}"))
    threading.Thread(target=worker, daemon=True).start()
    app.after(50, finishairesponse)
    return 'break'
def sendenter(event):
    if not aibusy:
        sendbutton.itemconfig(sendbox, fill='#D6A640', outline="#FFFFFF")
        sendbutton.itemconfig(sendtext, fill="#0B0B0B")
def sendleave(event):
    sendbutton.itemconfig(sendbox, fill="#0B0B0B", outline='#555555')
    sendbutton.itemconfig(sendtext, fill="#EAEAEA")
sendbutton.bind("<Enter>", sendenter)
sendbutton.bind("<Leave>", sendleave)
sendbutton.bind("<Button-1>", sendai)
ai_input.bind("<Return>", sendai)
def clearaihistory():
    global chatmemory
    chatmemory = []
    savechatmemory()
    aichat.configure(state='normal')
    aichat.delete('1.0', 'end')
    aichat.configure(state='disabled')
settingshade  = Toplevel(app)
settingshade.withdraw()
settingshade.overrideredirect(True)
settingshade.configure(bg='black')
settingshade.attributes("-alpha", 0.55)
settingsdialog = ctk.CTkToplevel(app)
settingsdialog.withdraw()
settingsdialog.overrideredirect(True)
settingsdialog.configure(fg_color="#111111")
settingspanel = ctk.CTkFrame(settingsdialog, fg_color="#111111", border_color="#555555", border_width=2, corner_radius=8)
settingspanel.pack(fill='both', expand=True, padx=3, pady=3)
ctk.CTkLabel(settingspanel, text='AI Settings', font=("Iceland", 26), text_color="#EAEAEA").place(x=25, y=20)
ctk.CTkLabel(settingspanel, text='API key', font=("Lexend", 12), text_color="#EAEAEA").place(x=25, y=80)
apikeyentry= ctk.CTkEntry(settingspanel, width=460,height=36, show='*', placeholder_text="Enter API key", font=("Lexend", 12), fg_color="#0B0B0B", border_color=HOVER_BG)
apikeyentry.place(x=25, y=105)
ctk.CTkLabel(settingspanel, text="Model", font=("Lexend", 12), text_color="#EAEAEA").place(x=25, y=160)
modelmenu = ctk.CTkOptionMenu(settingspanel, width=220, height=36, values=["openai/gpt-5-mini","openai/gpt-4o-mini", "qwen/qwen3-32b", "google/gemini-2.5-flash", "moonshotai/kimi-k2", "anthropic/claude-sonnet-5",], font=("Lexend", 12), fg_color=HOVER_BG, button_color="#555555", button_hover_color=HOVER_BORDER, dropdown_fg_color="#111111")
modelmenu.set("openai/gpt-5-mini")
modelmenu.place(x=25, y=185)
clearhistorybutton = Canvas(settingspanel, width=180, height=38, bg="#111111", highlightthickness=0, cursor="hand2",)
clearhistorytext = clearhistorybutton.create_text(90, 19, text="Clear AI History", fill="#EAEAEA", font=("Iceland", 16))
clearhistorybutton.bind("<Enter>", lambda event: clearhistorybutton.itemconfig(clearhistorytext, fill="#FFFFFF"))
clearhistorybutton.bind("<Leave>", lambda event: clearhistorybutton.itemconfig(clearhistorytext, fill="#EAEAEA"))
clearhistorybutton.bind("<Button-1>", lambda event: clearaihistory(), )
clearhistorybutton.place(x=5, y=228)
def positionsettings(event=None):
    if event is not None and event.widget is not app:
        return
    x=app.winfo_rootx()
    y=app.winfo_rooty()
    width= app.winfo_width()
    height = app.winfo_height()
    settingshade.geometry(f"{width}x{height}+{x}+{y}")
    settingsdialog.geometry(f"520x280+{x+ (width -520)//2}+{y+(height-280)//2}")
def closesettings(event=None):
    settingsdialog.withdraw()
    settingshade.withdraw()
def savesettings():
    global savedapikey, saveaimodel
    savedapikey = apikeyentry.get().strip()
    saveaimodel = modelmenu.get()
    saveaisettingsfile(savedapikey, saveaimodel)
    closesettings()
def opensettings(event=None):
    positionsettings()
    apikeyentry.delete(0, 'end')
    apikeyentry.insert(0, savedapikey)
    modelmenu.set(saveaimodel)
    settingshade.deiconify()
    settingshade.lift()
    settingsdialog.deiconify()
    settingsdialog.lift()
    apikeyentry.focus_set()
settingsave=Canvas(settingspanel, width=100, height=38, bg="#111111", highlightthickness=0, cursor='hand2')
settingsavebox = settingsave.create_rectangle(2, 2, 98, 36, fill="#0B0B0B", outline="#555555", width=2)
settingsavetext =settingsave.create_text(50, 19, text='Save', fill='#EAEAEA', font=("Iceland", 17))
settingsave.bind("<Enter>", lambda event: (settingsave.itemconfig(settingsavebox, fill=HOVER_BG), settingsave.itemconfig(settingsavetext, fill="#FFFFFF")))
settingsave.bind("<Leave>", lambda event: (settingsave.itemconfig(settingsavebox, fill='#242823'), settingsave.itemconfig(settingsavetext, fill='#EAEAEA')))
settingsave.bind("<Button-1>", lambda event :savesettings())
settingsave.place(relx=1, x=-125, y=232)
settingsclose= Canvas(settingspanel, width=36, height=36, bg="#111111", highlightthickness=0, cursor='hand2')
settingsclosetext = settingsclose.create_text(18, 18, text='×', fill='#EAEAEA',font=("Iceland", 24) )
settingsclose.bind("<Enter>", lambda event: settingsclose.itemconfig(settingsclosetext, fill="#FFFFFF"))
settingsclose.bind("<Leave>", lambda event: settingsclose.itemconfig(settingsclosetext, fill="#EAEAEA"))
settingsclose.bind("<Button-1>", closesettings)
settingsclose.place(relx=1, x=-50, y=14)
settingsbutton.bind("<Button-1>", opensettings)
settingshade.bind("<Button-1>", closesettings)
settingsdialog.bind("<Escape>", closesettings)
app.bind("<Configure>", positionsettings, add="+")

showgridsnap()
showortho()
showosnap()
refreshosnap()
def closeapp():
    saveuisettings()
    app.destroy()
app.protocol("WM_DELETE_WINDOW", closeapp)



app.after_idle(initialize_renderer)
app.mainloop()

