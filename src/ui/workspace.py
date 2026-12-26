"""Wire the dockable project browser, sequence and layer views to Studio."""
from PySide6.QtCore import Qt, QPointF
from PySide6.QtGui import QIcon, QPixmap, QPen, QColor, QPainter, QPolygonF
from PySide6.QtWidgets import (QToolButton, QMenu, QStyle, QDockWidget, QScrollArea,
                               QLineEdit, QCompleter)
from .bin_panel import Bin
from .layer_view import Layers


def line_icon(paths):
    pix = QPixmap(48,48)
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.scale(2,2)
    painter.setPen(QPen(QColor("#e3eaff"),1.9,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
    for path in paths:
        painter.drawPolyline(QPolygonF([QPointF(x,y) for x,y in path]))
    painter.end()
    return QIcon(pix)


def install(st):
    w = st.w
    st.bin = Bin(st)
    st.layers = Layers(st)
    w.tabs.addTab(st.bin, "Bin")
    w.tabs.setCurrentWidget(st.bin)
    w.wave_layout.addWidget(st.layers, 4)
    st.layers.hide()
    w.timeline_title.hide()
    w.clock.setObjectName("Timecode")
    w.clock.setMinimumWidth(84)
    w.timeline_tools.setSpacing(3)
    docks = w.menuBar().addMenu("Panels")
    docks.addAction(w.browser.toggleViewAction())
    # Reuse the effects widget in either its tab or a floating inspector.
    effects = QDockWidget("Effects library", w.workspace)
    effects.setObjectName("Effects")
    effects.setAllowedAreas(Qt.RightDockWidgetArea | Qt.LeftDockWidgetArea)
    w.workspace.addDockWidget(Qt.RightDockWidgetArea, effects)
    effects.hide()
    def detach():
        if w.tabs.indexOf(st.library) >= 0:
            w.tabs.removeTab(w.tabs.indexOf(st.library))
            effects.setWidget(st.library)
            effects.show()
            st.library.show()
        else:
            effects.hide()
            st.library.setParent(None)
            w.tabs.insertTab(1, st.library, "Effects")
            w.tabs.setCurrentWidget(st.library)
    docks.addAction("Dock effects separately / return to browser", detach)
    docks.addAction("Show effects", lambda:st.browse())
    def browse():
        if w.tabs.indexOf(st.library) < 0:
            effects.show()
            effects.raise_()
        else:
            w.browser.show()
            w.tabs.setCurrentWidget(st.library)
    st.browse = browse
    st.effects_dock = effects
    def button(label, tip, fn=None):
        b = QToolButton()
        b.setText(label)
        b.setToolTip(tip)
        if fn:
            b.clicked.connect(lambda checked=False: st.guard(fn))
        w.timeline_tools.insertWidget(w.timeline_tools.count()-2, b)
        return b
    switch = button("Layers", "Toggle between sequence and independent tracks")
    switch.setCheckable(True)
    def toggle(show):
        st.layers.setVisible(show)
        w.track_scroll.setVisible(not show)
        w._waveform_widget.setVisible(not show)
        switch.setText("Sequence" if show else "Layers")
        if show:
            w.browser.show()
            w.tabs.setCurrentWidget(st.bin)
    switch.toggled.connect(toggle)
    st.switch = switch
    button("−", "Zoom out", lambda:st.zoom(.5))
    button("+", "Zoom in", lambda:st.zoom(2))
    button("Fit", "Fit timeline", lambda:st.zoom(0))
    button("Edit", "Clip or layer properties", lambda:st.inspect())
    fx = button("+ FX", "Add timed adjustment at playhead", st.layers.effect)
    fx.hide()
    switch.toggled.connect(fx.setVisible)
    menu = QMenu(w)
    for title, fn in [
        ("Split at playhead", lambda:st.edit("split",st.snap(st.t.playhead))),
        ("Remove clip", lambda:st.edit("delete")),
        ("Undo", lambda:st.undo(False)), ("Redo", lambda:st.undo(True)),
        ("Previous frame", lambda:st.jump(-1,"Frame")), ("Next frame",lambda:st.jump(1,"Frame")),
        ("Preview quality…", st.quality), ("Full screen",st.p.fullscreen)
    ]:
        st.action(menu, title, fn)
    more = button("•••", "Edit and playback commands")
    more.setMenu(menu)
    more.setPopupMode(QToolButton.InstantPopup)
    search = QLineEdit(placeholderText="Find an editing preset…")
    names = [w._preset_combo.itemText(i) for i in range(w._preset_combo.count())]
    comp = QCompleter(names, search)
    comp.setCaseSensitivity(Qt.CaseInsensitive)
    comp.setFilterMode(Qt.MatchContains)
    search.setCompleter(comp)
    comp.activated.connect(w._preset_combo.setCurrentText)
    st.bin.layout().insertWidget(0, search)
    icons = [
        (w._add_videos_btn, [[(3,5),(15,5),(15,19),(3,19),(3,5)],[(15,10),(21,6),(21,18),(15,14)]]),
        (w._add_music_btn, [[(7,17),(7,6),(19,3),(19,15)],[(7,16),(3,17),(3,20),(7,19),(7,16)],[(19,14),(15,15),(15,18),(19,17),(19,14)]]),
        (w._preview_btn, [[(6,4),(20,12),(6,20),(6,4)]]),
        (w._export_btn, [[(12,15),(12,3)],[(7,8),(12,3),(17,8)],[(3,14),(3,20),(21,20),(21,14)]]),
        (w._open_folder_btn, [[(2,5),(9,5),(12,8),(22,8),(22,19),(2,19),(2,5)]])
    ]
    for btn, paths in icons:
        btn.setIcon(line_icon(paths))
    w.browser.setMinimumWidth(286)
    w.workspace.resizeDocks([w.browser], [324], Qt.Horizontal)
