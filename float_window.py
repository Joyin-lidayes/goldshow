from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt, Signal, QObject
import threading
import time
import traceback
import goldapi
from settings_store import load_config, save_config

# mapping code -> display name used across the module
CODE_MAP = {
    'JO_9753': '黄金T+D', 'JO_60956': '黄金T+5', 'JO_9754': '白银T+D',
    'JO_71': '黄金9999', 'JO_70': '黄金9995', 'JO_76': '白银9999',
    'JO_74': '铂金9995', 'JO_75': '白银999', 'JO_72': '金条50g',
    'JO_73': '金条100g', 'JO_9751': '黄金T+N1', 'JO_9752': '黄金T+N2'
}


class WorkerSignals(QObject):
    result = Signal(dict)
    error = Signal(str)


class FetchThread(threading.Thread):
    def __init__(self, codes, api_url, signals, timeout=10):
        super().__init__(daemon=True)
        self.codes = codes
        self.api_url = api_url
        self.signals = signals
        self.timeout = timeout

    def run(self):
        try:
            # goldapi.get_quotes expects codes list; api_url reserved in settings (not wired deep)
            parsed = goldapi.get_quotes(self.codes)
            # find first code
            out = {}
            for top in parsed:
                for item in top.get('data', []):
                    q = item.get('quote')
                    if q:
                        code = q.get('q124')
                        price = q.get('q5')
                        ts = q.get('q59')
                        out[code] = {'price': price, 'ts': ts}
            self.signals.result.emit(out)
        except Exception as e:
            tb = traceback.format_exc()
            self.signals.error.emit(str(e) + '\n' + tb)


class FloatWindow(QtWidgets.QWidget):
    def __init__(self, cfg=None, parent=None):
        super().__init__(parent)
        self.cfg = cfg or {}
        self.setWindowFlags(Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)

        # default geometry
        w = self.cfg.get('w', 200)
        h = self.cfg.get('h', 80)
        x = self.cfg.get('x', 100)
        y = self.cfg.get('y', 100)
        self.setGeometry(x, y, w, h)

        self.opacity = float(self.cfg.get('opacity', 0.9))
        self.setWindowOpacity(self.opacity)
        self.bgcolor = self.cfg.get('bgcolor', '#00000080')

        self.font_family = self.cfg.get('font_family', 'Sans')
        self.font_size = int(self.cfg.get('font_size', 14))
        self.font_color = self.cfg.get('font_color', '#FFFFFF00')

        self.show_ts = bool(self.cfg.get('show_ts', False))
        self.show_frame = bool(self.cfg.get('show_frame', True))
        self.frame_color = self.cfg.get('frame_color', '#FFFFFF40')
        self.frame_opacity = float(self.cfg.get('frame_opacity', 0.8))
        self.mouse_passthrough = bool(self.cfg.get('mouse_passthrough', False))
        # apply mouse passthrough: when True, window will not receive mouse events
        self.setAttribute(Qt.WA_TransparentForMouseEvents, self.mouse_passthrough)

        self.api_url = self.cfg.get('api_url', '')
        self.codes = self.cfg.get('codes', ['JO_9753'])
        # per-code alerts: { 'JO_9753': {'low': float or None, 'high': float or None, 'enable_low': bool, 'enable_high': bool} }
        self.alerts = self.cfg.get('alerts', {}) or {}

        # internal state to avoid repeated notifications: {code: {'low': bool, 'high': bool}}
        self._alert_state = {}

        self.interval = int(self.cfg.get('interval_seconds', 5))

        # guard to avoid overlapping fetches
        self._fetch_running = False

        self._pressed = False
        self._resize_dir = None
        self._margin = 5

        self.signals = WorkerSignals()
        self.signals.result.connect(self.on_result)
        self.signals.error.connect(self.on_error)

        self._build_ui()

        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.fetch_once)
        ms = max(1000, int(self.interval) * 1000)
        self.timer.setInterval(ms)
        self.timer.start()

        # enable mouse tracking so mouseMoveEvent fires without pressing buttons
        self.setMouseTracking(True)
        self.label.setMouseTracking(True)

        self._last_price = None
        self._last_ts = None

    def refresh_display(self):
        if self._last_price is None:
            return
        if self.show_ts:
            text = f'{self._last_price}\n{self._last_ts}'
        else:
            text = f'{self._last_price}'
        self.label.setText(text)
        # autosize window to content with padding
        fm = QtGui.QFontMetrics(self.label.font())
        br = fm.boundingRect(0, 0, 1000, 1000, Qt.AlignCenter | Qt.TextWordWrap, text)
        padding = getattr(self, '_content_padding', 8)
        new_w = max(br.width() + padding * 2, 80)
        new_h = max(br.height() + padding * 2, 40)
        # keep top-left
        self.setFixedSize(new_w, new_h)
        self.label.setGeometry(padding, padding, new_w - padding * 2, new_h - padding * 2)

    def _build_ui(self):
        self.label = QtWidgets.QLabel('—', self)
        font = QtGui.QFont(self.font_family, self.font_size)
        self.label.setFont(font)
        self.label.setStyleSheet(f'color: {self.font_color}; background: transparent')
        self.label.setAlignment(Qt.AlignCenter)
        # do not allow label to capture mouse or text selection — let parent handle events
        self.label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.label.setTextInteractionFlags(Qt.NoTextInteraction)
        self._content_padding = 8

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        color = getattr(self, '_bg_qc', QtGui.QColor(self.bgcolor))
        p.setBrush(color)
        p.setPen(Qt.NoPen)
        rect = self.rect()
        p.drawRoundedRect(rect, 6, 6)
        if self.show_frame:
            # draw filled inner rectangle (frame as filled quadrilateral)
            fc = QtGui.QColor(self.frame_color)
            alpha = int(fc.alpha() * self.frame_opacity)
            fc.setAlpha(alpha)
            p.setPen(Qt.NoPen)
            p.setBrush(fc)
            padding = getattr(self, '_content_padding', 8)
            inner = rect.adjusted(padding, padding, -padding, -padding)
            p.drawRect(inner)

    def resizeEvent(self, event):
        padding = getattr(self, '_content_padding', 8)
        self.label.setGeometry(padding, padding, self.width() - padding * 2, self.height() - padding * 2)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            # determine if this is a resize (edge) or move (inner area)
            d = self._detect_edge(event.pos())
            if d:
                self._resize_dir = d
                self._pressed = True
                self._resize_start_geo = self.geometry()
                self._resize_start_pos = event.globalPosition().toPoint()
            else:
                self._resize_dir = None
                self._pressed = True
                self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
        elif event.button() == Qt.RightButton:
            self.show_context_menu(event.globalPosition().toPoint())

    def mouseMoveEvent(self, event):
        pos = event.pos()
        if self._pressed and self._resize_dir is None:
            # move
            gp = event.globalPosition().toPoint()
            self.move(gp - self._drag_pos)
        elif self._pressed and self._resize_dir:
            # perform resize using start geometry and movement delta
            self._perform_resize(event.globalPosition().toPoint())
        else:
            # update cursor depending on edge
            d = self._detect_edge(pos)
            cursor = Qt.ArrowCursor
            if d in ('left', 'right'):
                cursor = Qt.SizeHorCursor
            elif d in ('top', 'bottom'):
                cursor = Qt.SizeVerCursor
            elif d in ('topleft', 'bottomright'):
                cursor = Qt.SizeFDiagCursor
            elif d in ('topright', 'bottomleft'):
                cursor = Qt.SizeBDiagCursor
            self.setCursor(QtGui.QCursor(cursor))

    def enterEvent(self, event):
        # ensure cursor updates when entering widget
        d = self._detect_edge(self.mapFromGlobal(QtGui.QCursor.pos()))
        if d in ('left', 'right'):
            self.setCursor(QtGui.QCursor(Qt.SizeHorCursor))
        elif d in ('top', 'bottom'):
            self.setCursor(QtGui.QCursor(Qt.SizeVerCursor))
        else:
            self.setCursor(QtGui.QCursor(Qt.ArrowCursor))
        super().enterEvent(event)

    def mouseReleaseEvent(self, event):
        self._pressed = False
        self._resize_dir = None

    def _detect_edge(self, p):
        x, y = p.x(), p.y()
        w, h = self.width(), self.height()
        m = self._margin
        left = x <= m
        right = x >= w - m
        top = y <= m
        bottom = y >= h - m
        if top and left:
            return 'topleft'
        if top and right:
            return 'topright'
        if bottom and left:
            return 'bottomleft'
        if bottom and right:
            return 'bottomright'
        if left:
            return 'left'
        if right:
            return 'right'
        if top:
            return 'top'
        if bottom:
            return 'bottom'
        return None

    def _perform_resize(self, global_pt):
        # use the geometry at the start of resize and the delta from start pos
        start_geo = getattr(self, '_resize_start_geo', self.geometry())
        start_pos = getattr(self, '_resize_start_pos', global_pt)
        geo = QtCore.QRect(start_geo)
        gp = global_pt
        dx = gp.x() - start_pos.x()
        dy = gp.y() - start_pos.y()
        if 'left' in self._resize_dir:
            geo.setLeft(start_geo.left() + dx)
        if 'right' in self._resize_dir:
            geo.setRight(start_geo.right() + dx)
        if 'top' in self._resize_dir:
            geo.setTop(start_geo.top() + dy)
        if 'bottom' in self._resize_dir:
            geo.setBottom(start_geo.bottom() + dy)
        # enforce minimum
        if geo.width() < 80:
            geo.setWidth(80)
        if geo.height() < 40:
            geo.setHeight(40)
        self.setGeometry(geo)

    def show_context_menu(self, global_pos):
        menu = QtWidgets.QMenu()
        act_settings = menu.addAction('打开设置')
        act_close = menu.addAction('关闭控件')
        act = menu.exec(global_pos)
        if act == act_settings:
            # open simple settings dialog
            self.open_settings()
        elif act == act_close:
            # close entire application
            app = QtWidgets.QApplication.instance()
            app.save_all()
            app.quit()

    def open_settings(self):
        d = QtWidgets.QDialog(self)
        d.setWindowTitle('设置')
        layout = QtWidgets.QFormLayout(d)
        opacity = QtWidgets.QSlider(Qt.Horizontal)
        opacity.setRange(10, 100)
        opacity.setValue(int(self.windowOpacity() * 100))
        layout.addRow('透明度', opacity)
        interval = QtWidgets.QSpinBox()
        interval.setRange(1, 3600)
        interval.setValue(self.interval)
        layout.addRow('更新间隔(秒)', interval)
        chk_ts = QtWidgets.QCheckBox('显示时间戳')
        chk_ts.setChecked(self.show_ts)
        layout.addRow(chk_ts)
        # code selection
        code_combo = QtWidgets.QComboBox()
        # use module-level mapping
        code_map = CODE_MAP
        code_options = list(code_map.keys())
        for code in code_options:
            name = code_map.get(code, code)
            code_combo.addItem(f"{name} ({code})", userData=code)
        # set current
        try:
            cur = self.codes[0] if self.codes else code_options[0]
        except Exception:
            cur = code_options[0]
        if cur in code_options:
            # find index by userData
            for i in range(code_combo.count()):
                if code_combo.itemData(i) == cur:
                    code_combo.setCurrentIndex(i)
                    break
        layout.addRow('选择代码', code_combo)
        # alert settings for selected code
        chk_low = QtWidgets.QCheckBox('低于阈值提醒')
        low_spin = QtWidgets.QDoubleSpinBox()
        low_spin.setRange(-1e9, 1e9)
        low_spin.setDecimals(4)
        low_spin.setValue(0.0)
        h_low = QtWidgets.QHBoxLayout()
        h_low.addWidget(chk_low)
        h_low.addWidget(low_spin)
        layout.addRow('低阈值', h_low)

        chk_high = QtWidgets.QCheckBox('高于阈值提醒')
        high_spin = QtWidgets.QDoubleSpinBox()
        high_spin.setRange(-1e9, 1e9)
        high_spin.setDecimals(4)
        high_spin.setValue(0.0)
        h_high = QtWidgets.QHBoxLayout()
        h_high.addWidget(chk_high)
        h_high.addWidget(high_spin)
        layout.addRow('高阈值', h_high)

        def load_alert_for_code(code):
            a = self.alerts.get(code, {})
            en_low = bool(a.get('enable_low', False))
            en_high = bool(a.get('enable_high', False))
            low = a.get('low', 0.0) or 0.0
            high = a.get('high', 0.0) or 0.0
            chk_low.setChecked(en_low)
            chk_high.setChecked(en_high)
            low_spin.setValue(float(low))
            high_spin.setValue(float(high))

        def on_code_changed(idx):
            code = code_combo.itemData(idx)
            load_alert_for_code(code)

        code_combo.currentIndexChanged.connect(on_code_changed)
        # initialize alert controls
        try:
            init_code = code_combo.currentData()
            load_alert_for_code(init_code)
        except Exception:
            pass
        # font family and size
        font_combo = QtWidgets.QFontComboBox()
        font_combo.setCurrentFont(QtGui.QFont(self.font_family))
        layout.addRow('字体', font_combo)
        font_size_spin = QtWidgets.QSpinBox()
        font_size_spin.setRange(6, 72)
        font_size_spin.setValue(self.font_size)
        layout.addRow('字号', font_size_spin)
        # font color and background color
        font_color_btn = QtWidgets.QPushButton('字体颜色')
        bg_color_btn = QtWidgets.QPushButton('背景颜色')
        def _hex_with_alpha(c):
            # return AARRGGBB hex like '#AARRGGBB' which QColor accepts
            return '#%02X%02X%02X%02X' % (c.alpha(), c.red(), c.green(), c.blue())

        def _rgba_str(c):
            return f'rgba({c.red()},{c.green()},{c.blue()},{c.alpha()/255.0})'

        def pick_font_color():
            c = QtWidgets.QColorDialog.getColor(QtGui.QColor(self.font_color), self)
            if c.isValid():
                self.font_color = _hex_with_alpha(c)
                font_color_btn.setStyleSheet(f'background:{_rgba_str(c)}')

        def pick_bg_color():
            c = QtWidgets.QColorDialog.getColor(QtGui.QColor(self.bgcolor), self)
            if c.isValid():
                self.bgcolor = _hex_with_alpha(c)
                # keep frame color in sync with background by default
                self.frame_color = self.bgcolor
                bg_color_btn.setStyleSheet(f'background:{_rgba_str(c)}')
        font_color_btn.clicked.connect(pick_font_color)
        bg_color_btn.clicked.connect(pick_bg_color)
        font_color_btn.setStyleSheet(f'background:{self.font_color}')
        bg_color_btn.setStyleSheet(f'background:{self.bgcolor}')
        hcol = QtWidgets.QHBoxLayout()
        hcol.addWidget(font_color_btn)
        hcol.addWidget(bg_color_btn)
        layout.addRow(hcol)
        chk_frame = QtWidgets.QCheckBox('显示外框')
        chk_frame.setChecked(self.show_frame)
        layout.addRow(chk_frame)
        frame_opacity = QtWidgets.QSlider(Qt.Horizontal)
        frame_opacity.setRange(0, 100)
        frame_opacity.setValue(int(self.frame_opacity * 100))
        layout.addRow('外框透明度', frame_opacity)
        chk_passthrough = QtWidgets.QCheckBox('启用鼠标穿透（允许点击穿透到后台）')
        chk_passthrough.setChecked(self.mouse_passthrough)
        layout.addRow(chk_passthrough)
        btn = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        # test notification button
        test_btn = QtWidgets.QPushButton('测试提醒')
        layout.addRow(test_btn)
        layout.addRow(btn)
        btn.accepted.connect(d.accept)
        btn.rejected.connect(d.reject)

        def on_test_clicked():
            try:
                code = code_combo.currentData()
                disp = CODE_MAP.get(code, code)
                en_low = chk_low.isChecked()
                en_high = chk_high.isChecked()
                low_v = float(low_spin.value())
                high_v = float(high_spin.value())
                parts = []
                if en_low:
                    parts.append(f"低阈={low_v}")
                if en_high:
                    parts.append(f"高阈={high_v}")
                if not parts:
                    parts_text = '未设置阈值'
                else:
                    parts_text = '；'.join(parts)
                msg = f"{disp} ({code}) 测试提醒：{parts_text}"
                app = QtWidgets.QApplication.instance()
                if hasattr(app, 'send_notification'):
                    app.send_notification('测试提醒', msg)
                else:
                    QtWidgets.QMessageBox.information(self, '测试提醒', msg)
            except Exception as e:
                try:
                    QtWidgets.QMessageBox.warning(self, '测试提醒', f'测试失败: {e}')
                except Exception:
                    pass

        test_btn.clicked.connect(on_test_clicked)
        if d.exec() == QtWidgets.QDialog.Accepted:
            self.setWindowOpacity(opacity.value() / 100.0)
            self.interval = int(interval.value())
            ms = max(1000, int(self.interval) * 1000)
            try:
                self.timer.setInterval(ms)
                self.timer.start()
            except Exception:
                self.timer.start(ms)
            self.show_ts = chk_ts.isChecked()
            self.show_frame = chk_frame.isChecked()
            self.frame_opacity = frame_opacity.value() / 100.0
            self.mouse_passthrough = chk_passthrough.isChecked()
            self.setAttribute(Qt.WA_TransparentForMouseEvents, self.mouse_passthrough)
            # apply font choices
            self.font_family = font_combo.currentFont().family()
            self.font_size = font_size_spin.value()
            self.font_color = getattr(self, 'font_color', self.font_color)
            self.bgcolor = getattr(self, 'bgcolor', self.bgcolor)
            # selected code
            sel_code = code_combo.currentData()
            self.codes = [sel_code]
            # clear current display immediately and reset last values
            self._last_price = None
            self._last_ts = None
            self.label.setText('-')
            # trigger immediate fetch for the new code
            QtCore.QTimer.singleShot(50, self.fetch_once)
            # if frame shown, keep frame_color synced to bgcolor
            if self.show_frame:
                self.frame_color = self.bgcolor
            # update label font and styles (use rgba string for color)
            f = QtGui.QFont(self.font_family, self.font_size)
            self.label.setFont(f)
            # create QColor instances for immediate use
            try:
                    qc_font = QtGui.QColor(self.font_color)
            except Exception:
                qc_font = QtGui.QColor('#FFFF00')
            try:
                    qc_bg = QtGui.QColor(self.bgcolor)
            except Exception:
                qc_bg = QtGui.QColor('#00000080')
            self._font_qc = qc_font
            self._bg_qc = qc_bg
            self.label.setStyleSheet(f'color: {_rgba_str(qc_font)}; background: transparent')
            # ensure paintEvent uses updated QColor
            self.update()
            self.setAttribute(Qt.WA_TranslucentBackground, True)
            self.refresh_display()
            self.update()
            # persist current settings to config file (global defaults)
            try:
                cfg = load_config()
                g = cfg.get('global', {})
                g['opacity'] = self.windowOpacity()
                g['bgcolor'] = self.bgcolor
                g['font_family'] = self.font_family
                g['font_size'] = self.font_size
                g['font_color'] = self.font_color
                g['interval_seconds'] = self.interval
                g['show_ts'] = self.show_ts
                g['show_frame'] = self.show_frame
                g['frame_color'] = self.frame_color
                g['frame_opacity'] = self.frame_opacity
                g['mouse_passthrough'] = self.mouse_passthrough
                cfg['global'] = g
                save_config(cfg)
                # also sync to running AppManager and persist current windows
                app = QtWidgets.QApplication.instance()
                if hasattr(app, 'config'):
                    app.config = cfg
                # update this window's stored cfg in AppManager.windows if present
                try:
                    if hasattr(app, 'windows'):
                        for idx, (w, c) in enumerate(list(app.windows)):
                            if w is self:
                                # update the dict c with current settings
                                c.update({
                                    'opacity': self.windowOpacity(),
                                    'bgcolor': self.bgcolor,
                                    'font_family': self.font_family,
                                    'font_size': self.font_size,
                                    'font_color': self.font_color,
                                    'interval_seconds': self.interval,
                                    'show_ts': self.show_ts,
                                    'show_frame': self.show_frame,
                                    'frame_color': self.frame_color,
                                    'frame_opacity': self.frame_opacity,
                                    'mouse_passthrough': self.mouse_passthrough,
                                    'codes': self.codes,
                                })
                                app.windows[idx] = (w, c)
                                break
                except Exception:
                    pass
                if hasattr(app, 'save_all'):
                    try:
                        app.save_all()
                    except Exception:
                        pass
            except Exception:
                pass
            # save alert settings to this window cfg too
            try:
                sel = code_combo.currentData()
                self.alerts[sel] = {
                    'enable_low': chk_low.isChecked(),
                    'low': float(low_spin.value()),
                    'enable_high': chk_high.isChecked(),
                    'high': float(high_spin.value()),
                }
                # persist into this window cfg for AppManager to pick up
                self.cfg['alerts'] = self.alerts
            except Exception:
                pass

    def fetch_once(self):
        # start subthread to fetch
        # prevent overlapping fetches
        if getattr(self, '_fetch_running', False):
            return
        self._fetch_running = True
        self._fetch_start_ts = time.time()
        try:
            t = FetchThread(self.codes, self.api_url, self.signals)
            t.start()
        except Exception as e:
            self._fetch_running = False
            self.label.setText('fetch start err')

    def on_result(self, data):
        # display first price
        if not data:
            self.label.setText('无数据')
            return
        # data is {code: {'price': p, 'ts': t}, ...}
        code = next(iter(data.keys()))
        first = data.get(code, {})
        price = first.get('price')
        ts = first.get('ts')
        self._last_price = price
        self._last_ts = ts
        self.refresh_display()
        # check alerts for this code
        try:
            a = self.alerts.get(code, {})
            if a:
                # try parse price to float
                try:
                    p = float(price)
                except Exception:
                    return
                st = self._alert_state.setdefault(code, {'low': False, 'high': False})
                app = QtWidgets.QApplication.instance()
                # low threshold
                if a.get('enable_low'):
                    low_v = float(a.get('low', 0.0))
                    if p <= low_v and not st.get('low'):
                        # trigger
                        if hasattr(app, 'send_notification'):
                            disp = CODE_MAP.get(code, code)
                            app.send_notification('价格提醒', f"{disp} ({code}) 价格 {p} ≤ 低阈值 {low_v}")
                        st['low'] = True
                    elif p > low_v:
                        st['low'] = False
                # high threshold
                if a.get('enable_high'):
                    high_v = float(a.get('high', 0.0))
                    if p >= high_v and not st.get('high'):
                        if hasattr(app, 'send_notification'):
                            disp = CODE_MAP.get(code, code)
                            app.send_notification('价格提醒', f"{disp} ({code}) 价格 {p} ≥ 高阈值 {high_v}")
                        st['high'] = True
                    elif p < high_v:
                        st['high'] = False
        except Exception:
            pass
        finally:
            # mark fetch finished
            try:
                dur = None
                if hasattr(self, '_fetch_start_ts'):
                    dur = time.time() - self._fetch_start_ts
                self._fetch_running = False
            except Exception:
                pass

    def on_error(self, text):
        self.label.setText('错误')
        try:
            dur = None
            if hasattr(self, '_fetch_start_ts'):
                dur = time.time() - self._fetch_start_ts
            self._fetch_running = False
        except Exception:
            pass

    def closeEvent(self, event):
        # save geometry to cfg for persistence externally
        self.cfg['x'] = self.x()
        self.cfg['y'] = self.y()
        self.cfg['w'] = self.width()
        self.cfg['h'] = self.height()
        self.cfg['opacity'] = self.windowOpacity()
        self.cfg['bgcolor'] = self.bgcolor
        self.cfg['font_family'] = self.font_family
        self.cfg['font_size'] = self.font_size
        self.cfg['font_color'] = self.font_color
        self.cfg['show_ts'] = self.show_ts
        self.cfg['show_frame'] = self.show_frame
        self.cfg['frame_color'] = self.frame_color
        self.cfg['frame_opacity'] = self.frame_opacity
        self.cfg['mouse_passthrough'] = self.mouse_passthrough
        self.cfg['interval_seconds'] = self.interval
        super().closeEvent(event)
