"""Guía integrada de herramientas de Craneo Studio (botón ? o F1)."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

# (categoría, [(título, ataques, descripción), ...])
GUIDE_SECTIONS: tuple[tuple[str, tuple[tuple[str, str, str], ...]], ...] = (
    (
        "Selección",
        (
            ("Mover y transformar", "V", "Arrastra la capa para moverla, usa las esquinas para escalar (Shift mantiene la proporción) y el punto superior para rotar."),
            ("Marco rectangular", "M", "Arrastra un rectángulo para seleccionar solo esa zona. El pincel, el bote y los ajustes actúan dentro de la selección."),
            ("Lazo libre", "L", "Mantén pulsado y dibuja el contorno a mano alzada. Al soltar, el polígono se cierra solo y se convierte en la máscara exacta del trazo."),
            ("Lazo poligonal", "Shift + L", "Haz clic punto por punto y el lazo une los vértices con líneas rectas. Doble clic o Enter cierra el polígono y crea la selección."),
            ("Varita mágica", "W", "Un clic selecciona los píxeles conectados de color parecido. Ajusta la tolerancia en la barra de opciones."),
            ("Recortar lienzo", "C", "Dibuja el área que quieres conservar y pulsa Enter para recortar (Esc cancela)."),
        ),
    ),
    (
        "Pintura",
        (
            ("Pincel", "B", "Pinta con el color frontal. Alt + clic captura un color del lienzo sin cambiar de herramienta."),
            ("Borrador", "E", "Borra píxeles dejando transparencia real, con tamaño, dureza y opacidad propios."),
            ("Corrector puntual", "J", "Pinta sobre una imperfección y se rellena con los colores vecinos, como un parche inteligente. Ideal para motas, cables o marcas."),
            ("Bote de pintura", "G", "Rellena un área contigua de color similar o toda la selección activa."),
            ("Degradado", "Shift + G", "Arrastra una línea del color frontal al de fondo. Con Shift el ángulo se bloquea cada 45° y ves la previsualización en vivo."),
            ("Cuentagotas", "I", "Captura el color exacto del píxel donde haces clic."),
            ("Tampón de clonar", "S", "Alt + clic fija el punto de origen en la capa y al arrastrar copia esos píxeles manteniendo el desplazamiento, con tamaño, dureza y opacidad propios."),
            ("Sobreexponer / Subexponer", "O", "Aclara o ilumina zonas para dar brillo, o las oscurece para ganar volumen y sombras. Elige el modo e intensidad en la barra superior."),
            ("Desenfocar / Enfocar local", "R", "Suaviza bordes o resalta detalles solo donde pintas, sin afectar al resto de la capa."),
        ),
    ),
    (
        "Texto y formas",
        (
            ("Texto editable", "T", "Haz clic en el lienzo para escribir. Doble clic sobre un texto existente lo vuelve a editar con la misma fuente, color y alineación."),
            ("Formas", "U", "Rectángulo, elipse, línea y flecha. Elige relleno, color y grosor de borde; Shift hace cuadrados, círculos y líneas a 45°."),
        ),
    ),
    (
        "Capas y efectos",
        (
            ("Panel de capas", "—", "El ojo muestra u oculta, ▲▼ reordenan y ✕ elimina. La miniatura se actualiza con cada trazo."),
            ("Duplicar capa", "Ctrl + J", "Copia la capa activa con su posición, rotación, texto, fusión y estilos fx. También con el botón ⧉ del panel."),
            ("Voltear", "⇋ / ⇅", "Voltea el contenido de la capa en horizontal o vertical desde el panel de capas o el menú Capa."),
            ("Modos de fusión", "—", "Normal, Multiplicar, Trama, Superponer y Luz suave, junto al control de opacidad."),
            ("Estilos fx", "fx", "Contorno, sombra, resplandor exterior e interior, superposición de color y de degradado, y bisel y relieve 3D. Todos con vista previa en vivo."),
            ("Máscaras de capa", "Máscara", "Añade una máscara blanca desde el panel: pinta negro para ocultar sin borrar, blanco para revelar y gris para semitransparencia. Clic en la miniatura alterna entre editar imagen o máscara."),
            ("Quitar fondo", "—", "Recorta el fondo conectado a los bordes de la capa con tolerancia y suavizado ajustables."),
        ),
    ),
    (
        "Imagen y archivo",
        (
            ("Ajustes", "Imagen → Ajustes", "Brillo y contraste, tono/saturación/luminosidad, desenfoque gaussiano (0–50 px), blanco y negro e invertir. Todos con vista previa en vivo y un solo paso de historial."),
            ("Niveles y filtros", "Imagen → Niveles", "Niveles con histograma (sombras, medios tonos y luces), desenfoque de movimiento con ángulo y distancia, enfocar y pixelar por bloques."),
            ("Tutorial interactivo", "F2", "Cuatro pasos guiados con práctica sobre el lienzo: capas, recorte y lazo, texto con fx, máscaras y exportación."),
            ("Guardar proyecto", "Ctrl + S", "Guarda todo el documento en un .craneo: capas, posiciones, textos, fusión y estilos, para seguir editando más tarde."),
            ("Abrir proyecto", "Ctrl + O", "Recupera un .craneo completo. También puedes volver a la pantalla de inicio desde Archivo → Inicio."),
            ("Exportar", "Ctrl + E", "Renderiza el documento compuesto a PNG (con transparencia), JPG (calidad ajustable) o WEBP."),
            ("Deshacer / Rehacer", "Ctrl + Z / Ctrl + Y", "Todo se deshace, incluidos ajustes, correcciones y cambios de fusión."),
            ("Deseleccionar / Invertir", "Ctrl + D / Ctrl + Shift + I", "Quita la selección activa o selecciona lo que está fuera de ella."),
            ("Vista", "Espacio / Ctrl + rueda", "Espacio + arrastrar desplaza el lienzo; Ctrl + rueda hace zoom continuo; Z cambia a la herramienta de zoom."),
            ("Esta guía", "F1", "Vuelve a abrir esta ventana cuando quieras."),
        ),
    ),
)


class GuideDialog(QDialog):
    """Ventana de ayuda clara y visual, organizada por categorías."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Guía de herramientas — Craneo Studio")
        self.setModal(True)
        self.resize(680, 720)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 14)
        root.setSpacing(10)

        header = QHBoxLayout()
        brand = QLabel("CRANEO", self)
        brand.setObjectName("Brand")
        accent = QLabel("STUDIO", self)
        accent.setObjectName("BrandAccent")
        header.addWidget(brand)
        header.addWidget(accent)
        header.addStretch(1)
        title = QLabel("Guía de herramientas", self)
        title.setObjectName("PanelHeader")
        header.addWidget(title)
        root.addLayout(header)

        subtitle = QLabel(
            "Cada herramienta explicada en una línea. Los atajos funcionan desde "
            "cualquier momento salvo mientras escribes texto.",
            self,
        )
        subtitle.setObjectName("MutedLabel")
        subtitle.setWordWrap(True)
        root.addWidget(subtitle)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        container = QWidget(scroll)
        content = QVBoxLayout(container)
        content.setContentsMargins(0, 0, 6, 0)
        content.setSpacing(10)

        self.items: list[tuple[str, str]] = []
        for category, entries in GUIDE_SECTIONS:
            section = QLabel(category.upper(), container)
            section.setObjectName("GuideSection")
            content.addWidget(section)
            for name, keys, description in entries:
                content.addWidget(self._card(container, name, keys, description))
        content.addStretch(1)
        scroll.setWidget(container)
        root.addWidget(scroll, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, parent=self)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText("Cerrar")
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        root.addWidget(buttons)

    def _card(self, parent, name: str, keys: str, description: str) -> QFrame:
        card = QFrame(parent)
        card.setObjectName("GuideCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 9, 12, 10)
        layout.setSpacing(3)

        head = QHBoxLayout()
        head.setSpacing(8)
        title = QLabel(name, card)
        title.setObjectName("GuideTitle")
        head.addWidget(title)
        head.addStretch(1)
        if keys and keys != "—":
            key_label = QLabel(keys, card)
            key_label.setObjectName("GuideKey")
            key_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            head.addWidget(key_label)
        layout.addLayout(head)

        text = QLabel(description, card)
        text.setObjectName("GuideText")
        text.setWordWrap(True)
        layout.addWidget(text)

        self.items.append((name, keys))
        return card
