# Craneo Studio

**Español** · [English](#english)

Editor de imágenes de escritorio escrito en Python con **PyQt6** y **Pillow/numpy**.
Interfaz oscura estilo Photoshop con capas, selecciones, retoque, vectores, texto,
ajustes no destructivos y transformaciones libres.

![Icono](assets/icon.png)

## Ejecutar el programa ya compilado (Windows)

El ejecutable es un build **`--onedir`**: el `.exe` **necesita la carpeta `_internal`
que está a su lado**. No muevas el `.exe` fuera de su carpeta.

1. Descarga el repositorio completo: botón verde **Code → Download ZIP**, o:
   ```
   git clone https://github.com/Slingvex/Craneo-Studio.git
   ```
2. Descomprime y ejecuta:
   ```
   dist/CraneoStudio/CraneoStudio.exe
   ```

> Descargar solo `CraneoStudio.exe` (clic derecho → Guardar como) **no funciona**:
> falla con una ventana de `Error` porque faltan las DLLs de la carpeta `_internal`.

En Linux/macOS no hay binario incluido: hay que ejecutarlo desde el código fuente.

## Ejecutar desde el código fuente

Requiere **Python 3.12**.

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# Linux/macOS
source .venv/bin/activate

pip install -r requirements.txt
python main.py
```

Dependencias: `PyQt6==6.9.1`, `Pillow>=10.4.0`, `numpy>=2.0.0`.

## Funciones principales

- **Documento y capas**: capas ráster, vectoriales, de texto y de **ajuste**
  (Niveles, Brillo/Contraste, Tono/Saturación y **Curvas RGB** por puntos), con
  máscaras, opacidad, modos de fusión, grupos e historial de deshacer/rehacer.
- **Selecciones**: rectangular, elíptica, lazo libre, poligonal y **magnético**,
  varita mágica, máscaras rápidas y refinado de bordes.
- **Retoque**: pincel, lápiz, borrador, tampón, parche, esponja, desenfoque/enfoque,
  sobreexponer/subexponer y relleno.
- **Vectores**: formas, plumas y trazados con relleno y trazo editables en vivo.
- **Texto**: fuente, tamaño, espaciado (tracking) y **texto en arco**, además de
  convertir texto en máscara.
- **Transformaciones**: escalar, rotar y `Ctrl+T` libre con **Sesgar**, **Distorsionar**
  y **Perspectiva**.
- **Degradados** lineales y radiales, efectos, exportación y guardado en formato
  propio `.craneo` con las capas intactas.

## Panel Propiedades

La cuarta pestaña del dock derecho edita en vivo la capa seleccionada: parámetros
del ajuste (incluido el punto medio de cada canal de Curvas), relleno y trazo de
formas, y fuente/espaciado/curvatura del texto.

## Pruebas

Las 9 suites cubren 939 comprobaciones sobre el motor y la UI:

```bash
for t in test_smoke test_phase2 test_phase3 test_phase4 test_phase5 \
         test_phase6 test_phase7 test_phase8 test_phase9; do
  ./.venv/Scripts/python.exe -u tests/$t.py > /tmp/$t.log 2>&1
  echo "$t EXIT:$? OK:$(grep -c '  ok' /tmp/$t.log)"
done
```

## Compilar el ejecutable

```bash
./.venv/Scripts/python.exe -m PyInstaller --onedir --windowed \
  --icon=assets/icon.ico --name CraneoStudio \
  --add-data "assets;assets" --noconfirm main.py
```

El resultado queda en `dist/CraneoStudio/`.

## Licencia

[MIT](LICENSE) © 2026 Slingvex

---

<a id="english"></a>

# Craneo Studio (English)

**English** · [Español](#craneo-studio)

A desktop image editor written in Python with **PyQt6** and **Pillow/numpy**.
Dark Photoshop-style interface with layers, selections, retouching, vectors, text,
non-destructive adjustments and free transforms.

![Icon](assets/icon.png)

## Run the prebuilt program (Windows)

The executable is an **`--onedir`** build: the `.exe` **needs the `_internal`
folder that sits next to it**. Do not move the `.exe` out of its folder.

1. Download the whole repository: green **Code → Download ZIP** button, or:
   ```
   git clone https://github.com/Slingvex/Craneo-Studio.git
   ```
2. Unzip and run:
   ```
   dist/CraneoStudio/CraneoStudio.exe
   ```

> Downloading only `CraneoStudio.exe` (right click → Save link as) **does not work**:
> it fails with an `Error` dialog because the DLLs in the `_internal` folder are missing.

There is no bundled binary for Linux/macOS: run it from source instead.

## Run from source

Requires **Python 3.12**.

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# Linux/macOS
source .venv/bin/activate

pip install -r requirements.txt
python main.py
```

Dependencies: `PyQt6==6.9.1`, `Pillow>=10.4.0`, `numpy>=2.0.0`.

## Main features

- **Document and layers**: raster, vector, text and **adjustment** layers
  (Levels, Brightness/Contrast, Hue/Saturation and point-based **RGB Curves**),
  with masks, opacity, blend modes, groups and undo/redo history.
- **Selections**: rectangular, elliptical, freehand, polygonal and **magnetic**
  lasso, magic wand, quick masks and edge refinement.
- **Retouching**: brush, pencil, eraser, clone stamp, patch, sponge, blur/sharpen,
  dodge/burn and fill.
- **Vectors**: shapes, pen tool and paths with live-editable fill and stroke.
- **Text**: font, size, tracking and **arc text**, plus converting text into a mask.
- **Transforms**: scale, rotate and free `Ctrl+T` with **Skew**, **Distort** and
  **Perspective**.
- **Gradients** (linear and radial), effects, export, and saving in the native
  `.craneo` format with layers intact.

## Properties panel

The fourth tab of the right dock edits the selected layer live: adjustment
parameters (including the midpoint of each Curves channel), shape fill and stroke,
and text font/tracking/curve.

## Tests

The 9 suites cover 939 checks over the engine and the UI:

```bash
for t in test_smoke test_phase2 test_phase3 test_phase4 test_phase5 \
         test_phase6 test_phase7 test_phase8 test_phase9; do
  ./.venv/Scripts/python.exe -u tests/$t.py > /tmp/$t.log 2>&1
  echo "$t EXIT:$? OK:$(grep -c '  ok' /tmp/$t.log)"
done
```

## Build the executable

```bash
./.venv/Scripts/python.exe -m PyInstaller --onedir --windowed \
  --icon=assets/icon.ico --name CraneoStudio \
  --add-data "assets;assets" --noconfirm main.py
```

The result is placed in `dist/CraneoStudio/`.

## License

[MIT](LICENSE) © 2026 Slingvex
