# Armor3D
### Armor3D is an attempt at re-making Rhinoceros 8, a CAD drawing software. Armor3D is built with Python (main UI with CTK) and Rust (grid drawing + all 3D calculations).

## NOTICE
Armor3D is a work in progress. Some tools are incomplete, and bugs are expected. Feedback and bug reports are appreciated! Also please only test on a native windows 11 install, as compatibility with wine or any other such compatibility layers has not been tested.

## Rust Side
The Rust core uses wgpu for viewport rendering and geometry, and is exposed to the Python interface through PyO3. The viewport handles drawing, snapping, selection, and editing operations. Some newer tools and rendering work are still being developed.

## Week 1 Progress
- Main workspace with a command input and history
- Left toolbar with hover effects and tooltips
- AI sidebar with a typing animation
- Visual toggles for Grid Snap, Ortho, and Osnap
- HARVEST THEMED UI FOR WEEK 1 

## Week 2 Progress
- AI chat - only chatbot for now with ability to switch between models
- Polyline drawing - w/ osnap, delete, drag, and the ability to move
- Save drawing feature added.
- Command line typing commands added

## Week 3 Progress
- Added save and importing DXF drawings
- Added two-click circle creation using Rust geometry.
- Added mirroring, selected-object duplication, and arrow-key movement.
- Added undo and redo, including undoing the most recent segment while drawing a polyline.
- Improved grid snapping with adjustable spacing and added a live coordinate readout.
- Added DXF import and export, supporting LINE and LWPOLYLINE entities.
- Added New and Save workflows, file names in the window title, and JSON-backed settings.
- Improved coordinate awareness and response behavior in the AI sidebar.
- Added text-rendering support and began work on curve drawing and a textured renderer.
- Added ability to copy objects
- Control Z and Control Y capabilities

## Week 4 Progress
- added and improved curve drawing
- added circle and rectangle drawing tools
- added radius and diameter input for circles
- added ortho mode 
- added distance input feature
- added image importing
- added hatch

Additional smaller improvements and bug fixes are most likely documented in the commit history.

## Week 5 Progress
- added extrude
- added AI creation ability
- added revolve
- added text
- improved hatch

Additional smaller improvements and bug fixes are most likely documented in the commit history.

## Week 6 Progress
- added 3dm saving
- more AI capabilities
- new color theme
- front viewport
- gumball (beta needs fixes)

Additional smaller improvements and bug fixes are most likely documented in the commit history.

## Week 7 Progress
- added fillet 
- added model importing
- added connect (used for connected to models)
- added arc
- widened AI capabilites

Additional smaller improvements and bug fixes are most likely documented in the commit history.

## Week 8 FINAL 
- added render mode
- improved text adding
- material selection
- added texture support for materials in the viewport's render mode
- viewport textured floor and scene lighting
- improved 3d mesh importing support

## Extra week bug fixes/improvments
- added custom material capabilities
- added AI control object material
- added Armor3D installer (still testing stages)

## Current limitations
Armor3D is an early release, and some tools or AI actions may be incomplete or behave unexpectedly. Imported meshes and reference images are not yet fully understood by Armor AI. Check AI-generated changes before relying on them. In addition, this does not currently include the full feature-set of the actual Rhino CAD software, only a few important ones. 

## Download
Download the EXE from the [latest Armor3D release](https://github.com/NMaster23/Armor3D/releases/tag/v10.5). After that is completed, ignore the Windows security feature, and then you're in the app!

## Run locally
This version is specifically built for Windows.

The UI imports the compiled `armor_core` Python extension, so build and install it before running the app. In PowerShell, from the project root:

```powershell
$py = "$env:LOCALAPPDATA\Python\pythoncore-3.14-64\python.exe"
$env:Path = "$HOME\.cargo\bin;$env:Path"
& $py -m pip install customtkinter pillow maturin ezdxf
& $py -m maturin build --release --manifest-path "armor-core\Cargo.toml" --interpreter $py
$wheel = Get-ChildItem "armor-core\target\wheels\armor_core-*.whl" | Sort-Object LastWriteTime -Descending | Select-Object -First 1
& $py -m pip install --force-reinstall $wheel.FullName
& $py "CTK UI\ui.py"
```

Use the path to your own `python.exe` if it differs. After the wheel is installed, only the last command is needed to run the app. Rebuild the wheel after changing Rust code. Keep the Assets folder in the project root so the fonts and icons can load.

## CONTROLS
- Right click to pan
- Scroll wheel to zoom
- Type your command to execute - command line
- Press the button at the top left of the grid screen to switch perspectives
- Shift + right drag to orbit
- Press polyline to create shapes and drawings - only drawing ability for week two.
- Use two of the osnap features to snap onto objects - near and end
- Right click to end command - press right click again to run previous command
- Click AI sidebar and enter HACKAI API key at the top right to use the quick chat feature - only chatbot for week 2

## The Project Structure
- `CTK UI/ui.py` - CustomTkinter interface and controls
- `armor-core/` - Rust/wgpu viewport and camera
- `Assets/` - Fonts and toolbar images
- `Armor3D.spec` - Windows executable packaging

## Rust Core and Viewport
The viewport and 3D handling is implemented in Rust through the use of the WGPU crate in rust. The Rust renderer is passed to the frontend using a python extension through PyO3 and was compiled via maturin.
The Rust side provides the 2D and 3D grid, camera, polyline drawing and preview, tessellation, end and near snapping, selection, and shape movement. Python forwards viewport input and manages the surrounding controls. More CAD tools are still in progress.

## AI assistant and privacy

#### Armor AI can answer questions about the drawing and run actions currently supported boy Armor3D. AI generated geometry may need extra review. 
#### When you send a message, Armor3D sends it and relevant drawing data, such as object coordinates and selection state - to HACKAI. The app does not send a screenshot of the viewport. Your API key is stored locally in a .env file, and make sure to NOT commit it. 

## Next Steps
- add more materials
- more features
- test large complex objects
- increase selection of available models

## Week 1 theme
Week 1 used a harvest-inspired palette of orange and green.

## Week 2 theme: Treasure
This week we could not implement the theme but next week we will try to include it in our project.

## Known Issues
- Some drawing and editing tools are still experimental
- Complex curves may behave weird
- DXF importing and exporting currently supports a limited set of entities
- Large drawings may reduce the overall viewport performance

## Use AI features
### To use the AI features, get a HACKAI API key, and input it into the settings page of the AI bar. 

## Where AI assistance has been used
- Creating some of the UI animations
- Fix/find bugs
- Ideas/inspiration
- Merging Rust grid and Python UI - AI was used here because of the time concern
- Merging controls between Python and Rust - and adding binds
- Fixing Rust features
- Fix curve logic - this part has been re-made with AI assistance
- Fix revolve logic
- Part of connect feature was made using AI assistance
- Part of AI system prompt has been made with AI assistance
- Improve render graphics
- Implementing render textures
- Rest of AI usage that has not been mentioned here is most likely in the commits

## AI-Updates.md
- Any mention of this file is just an update log of all github commits. It is added to the gitignore. It just auto pulls the latest updates and adds an ai summary of it in the file. This is only on the main machine working on the rust backend. This is on no other machine.

## Render objects
Configure all objects to your liking first, using the materials side bar. After that, use the **Render** command to view your object with professional lighting, and textured floor. 

## Credits
- Nishanth Prabhu - UI, design, and app integration
- Nihaal Mysore Bharath - Rust viewport and grid work

## DEMO
<img width="1917" height="1016" alt="image" src="https://github.com/user-attachments/assets/ce717b7a-3042-4193-83d5-b353d44d0ea5" />
<img width="1919" height="1027" alt="image" src="https://github.com/user-attachments/assets/0d434bfd-1ef0-4037-873e-fd576948d7cc" />
<img width="1919" height="1022" alt="Screenshot 2026-12-17 190917" src="https://github.com/user-attachments/assets/483265ee-6906-4ee1-9259-a597b5e2afd3" />




