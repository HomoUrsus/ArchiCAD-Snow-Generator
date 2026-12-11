# ❄️ ArchiCAD-Snow-Generator

A Python-based procedural 3D snow generator for architectural visualization in ArchiCAD 25. 99% AI.

Generate realistic snow geometry for roofs, terraces, porches, gardens, yards, and pathways using existing STL models. The generated snow is exported as a separate 3D mesh without modifying the original architecture.

## Features

- Three independent snow generation engines in a single application.
- Procedural snow distribution and accumulation.
- Adjustable snow thickness, coverage, and surface irregularity.
- Automatic STL scale detection and manual scale correction.
- Adaptive mesh resolution and polygon optimization.
- Adjustable triangle count limit.
- Reproducible generation using a random seed.
- User-friendly graphical interface.
- Multilingual support: Ukrainian, Russian, and English.
- Console-free execution on Windows.
- No additional ArchiCAD API plugins required for snow generation.

## Snow Generation Modes

### 🏠 Roof Generator — v4.3

- Snow distribution based on roof slope.
- Natural melting patterns and exposed roof areas.
- Increased snow accumulation near eaves.
- Automatic chimney detection with rounded snow caps.
- Snow accumulation around snow guards.
- Automatic icicle generation along gutters and eaves.
- Optional separate icicle export for custom ice materials.

### 🪜 Terrace Generator — v1.0

- Open terraces, porches, and stairs.
- Fully covered and partially cleared surfaces.
- Natural snow patches with irregular boundaries.
- Snow accumulation along edges and corners.
- Reduced snow thickness near building facades.
- Automatic detection of different surface elevations and steps.
- Adjustable cleared walkway position and width.

### 🌳 Yard Generator — v1.2

- Natural snow coverage on terrain.
- Automatic pathway and pavement detection.
- Partially or fully cleared pathways.
- Irregular, curved snow boundaries.
- Snow banks along pathway edges.
- Procedurally generated snowdrifts.
- Reduced snow accumulation near building footprints.
- Adaptive mesh resolution around detailed areas.

## Supported File Formats

| Format | Import | Export |
|---|:---:|:---:|
| STL (.stl) | ✅ | ✅ |
| 3D Studio (.3ds) | ❌ | ✅ |
| Wavefront OBJ (.obj) | ❌ | ✅ |
| Rhino 3DM (.3dm) | ❌ | ✅ |

## Requirements

- Python 3.10 or newer
- Windows recommended
- ArchiCAD 25 or compatible 3D modeling software
- Tkinter

### Required Python Libraries

```bash
py -m pip install numpy scipy trimesh
```

### Optional Libraries

```bash
py -m pip install fast-simplification rhino3dm
```

- `fast-simplification` — additional mesh optimization.
- `rhino3dm` — Rhino 3DM export support.

## Installation

1. Download `AC25_Snow_Generator.pyw`.
2. Install the required Python libraries.
3. Double-click the `.pyw` file to launch the application.

Alternatively, launch the application without a console:

```bash
pythonw AC25_Snow_Generator.pyw
```

The application is standalone. The individual generator scripts are not required.

## Usage

1. Select the required architectural elements in ArchiCAD.
2. Export the selected geometry as an STL file.
3. Launch ArchiCAD Snow Generator.
4. Select Roof, Terrace, or Yard mode.
5. Load the exported STL model.
6. Configure the snow generation parameters.
7. Run STL diagnostics to verify geometry and scale.
8. Generate and export the snow mesh.
9. Import the generated model into ArchiCAD using a compatible importer.
10. Assign snow or ice materials in your rendering software.

## Performance and Optimization

The application provides adjustable geometry resolution, mesh optimization, and triangle count limits to balance visual quality and performance.

Adaptive mesh generation preserves higher detail around complex snow boundaries while reducing polygon density across simpler surfaces.

## Localization

| Language | Support |
|---|:---:|
| 🇺🇦 Ukrainian | ✅ |
| 🇬🇧 English | ✅ |
| Russian | ✅ |

The interface language can be changed directly within the application without restarting.

## Important Notes

- STL files do not contain material or architectural element information. Automatic object detection is based on geometry.
- Verify model dimensions before generating snow.
- 3DS, OBJ, and 3DM exports use metres with a Z-up coordinate system.
- STL exports preserve the original coordinate system and scale.
- Large or highly detailed models may require a higher triangle limit.
- Some export formats may require additional import tools in ArchiCAD.
- This application is designed for architectural visualization, not structural snow load calculations.

## Compatibility

Primarily developed for ArchiCAD 25 and architectural visualization workflows, including Enscape.

---

**ArchiCAD Snow Generator — Bring your architectural models into winter.**
