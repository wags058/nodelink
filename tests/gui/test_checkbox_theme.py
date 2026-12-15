"""Verify that sound's actual rendered indicator is visible and clickable."""
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QStyle, QStyleOptionButton

from nodelink.features.morse import MorsePanel
from nodelink.ui.feature import FeatureContext
from nodelink.ui.theme import apply_theme
from tests.fakes import FakeTransport
from tests.gui.test_morse_audio import Backend
from tests.gui.test_morse_gui import Controller

pytestmark = pytest.mark.gui


def luminance(color):
    channels = [v / 255 for v in color.getRgb()[:3]]
    linear = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4
              for v in channels]
    return sum(v * w for v, w in zip(linear, (.2126, .7152, .0722)))


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_sound_checkbox_has_visible_outline_and_checked_state(qapp, mode, tmp_path):
    old = qapp.property("nodelinkTheme") or "light"
    apply_theme(qapp, mode)
    panel = MorsePanel(FeatureContext(FakeTransport().devices[0].id, Controller()))
    panel.audio._backend_factory = Backend
    panel.resize(1000, 760)
    panel.show()
    qapp.processEvents()
    try:
        box = panel.sound_toggle
        option = QStyleOptionButton()
        box.initStyleOption(option)
        rect = box.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, option, box)
        before = box.grab().toImage()
        scale = before.devicePixelRatio()
        edge = rect.topLeft() + QPoint(1, rect.height() // 2)
        a = luminance(before.pixelColor(round(edge.x() * scale), round(edge.y() * scale)))
        b = luminance(before.pixelColor(round(rect.center().x() * scale),
                                       round(rect.center().y() * scale)))
        assert (max(a, b) + .05) / (min(a, b) + .05) >= 3
        panel.grab().save(str(tmp_path / (mode + "-unchecked.png")))
        QTest.mouseClick(box, Qt.MouseButton.LeftButton, pos=rect.center())
        assert box.isChecked() and panel.audio.enabled
        after = box.grab().toImage()
        assert before != after
        panel.grab().save(str(tmp_path / (mode + "-checked.png")))
        QTest.mouseClick(box, Qt.MouseButton.LeftButton, pos=rect.center())
        assert not box.isChecked() and not panel.audio.enabled
    finally:
        panel.close()
        panel.deleteLater()
        qapp.processEvents()
        apply_theme(qapp, old)
