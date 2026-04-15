import sys
from PySide6 import QtWidgets, QtCore, QtGui
from settings_store import load_config, save_config
from float_window import FloatWindow


class AppManager(QtWidgets.QApplication):
	def __init__(self, argv):
		super().__init__(argv)
		self.setQuitOnLastWindowClosed(False)
		self.config = load_config()
		self.windows = []
		# custom event type for add-new-window from context menu
		self.add_event_type = QtCore.QEvent.Type(10001)
		# ensure we persist state once when the application is quitting
		self.aboutToQuit.connect(self.save_all)
		# create a system tray icon for notifications
		try:
			pix = QtGui.QPixmap(16, 16)
			pix.fill(QtGui.QColor('#0078D7'))
			icon = QtGui.QIcon(pix)
			tray = QtWidgets.QSystemTrayIcon(icon, self)
			tray.setVisible(True)
			self.tray = tray
		except Exception:
			self.tray = None

	def customEvent(self, event):
		if event.type() == self.add_event_type:
			self.create_window()

	def create_window(self, cfg=None):
		cfg = cfg or {}
		win = FloatWindow(cfg)
		win.show()
		self.windows.append((win, cfg))
		self.save_all()

	def save_all(self):
		cfg = self.config
		new_windows = []
		for pair in list(self.windows):
			w, c = pair
			try:
				# widget may have been deleted; guard against RuntimeError
				if not w.isVisible():
					continue
				c['x'] = w.x()
				c['y'] = w.y()
				c['w'] = w.width()
				c['h'] = w.height()
				c['opacity'] = w.windowOpacity()
				c['interval_seconds'] = w.interval
				# 保存所有设置到c
				c['bgcolor'] = w.bgcolor
				c['font_color'] = w.font_color
				c['font_family'] = w.font_family
				c['font_size'] = w.font_size
				c['show_ts'] = w.show_ts
				c['show_frame'] = w.show_frame
				c['frame_color'] = w.frame_color
				c['frame_opacity'] = w.frame_opacity
				c['mouse_passthrough'] = w.mouse_passthrough
				c['codes'] = w.codes
				# persist per-code alerts if any
				c['alerts'] = getattr(w, 'alerts', {})
				# 保存所有设置到c
				c['bgcolor'] = w.bgcolor
				c['font_color'] = w.font_color
				c['font_family'] = w.font_family
				c['font_size'] = w.font_size
				c['show_ts'] = w.show_ts
				c['show_frame'] = w.show_frame
				c['frame_color'] = w.frame_color
				c['frame_opacity'] = w.frame_opacity
				c['mouse_passthrough'] = w.mouse_passthrough
				c['codes'] = w.codes
				new_windows.append((w, c))
			except RuntimeError:
				# widget was deleted; skip it
				continue
		# replace windows list with filtered live windows
		self.windows = new_windows
		# If there are no live windows but previously saved config had windows,
		# avoid overwriting the file with an empty list (this can happen during
		# application shutdown where windows become not visible before aboutToQuit).
		prev_windows = cfg.get('windows') or []
		if not self.windows and prev_windows:
			# keep previous cfg unchanged
			return
		# otherwise write current live windows
		cfg['windows'] = []
		for w, c in self.windows:
			cfg['windows'].append(c)
		save_config(cfg)

	def send_notification(self, title, text):
		tray = getattr(self, 'tray', None)
		if tray and isinstance(tray, QtWidgets.QSystemTrayIcon):
			try:
				tray.showMessage(title, text, QtWidgets.QSystemTrayIcon.Information, 5000)
			except Exception:
				pass



def main():
	app = AppManager(sys.argv)
	# restore windows
	cfg = app.config
	wins = cfg.get('windows') or []
	if not wins:
		# create a default single window
		app.create_window({
			'x': 200, 'y': 200, 'w': 220, 'h': 80,
			'opacity': cfg.get('global', {}).get('opacity', 0.9),
			'bgcolor': cfg.get('global', {}).get('bgcolor', '#00000080'),
			'font_family': cfg.get('global', {}).get('font_family', 'Sans'),
			'font_size': cfg.get('global', {}).get('font_size', 14),
			'font_color': cfg.get('global', {}).get('font_color', '#FFFF00'),
			'interval_seconds': cfg.get('global', {}).get('interval_seconds', 5),
		})
	else:
		for wcfg in wins:
			app.create_window(wcfg)
	sys.exit(app.exec())


if __name__ == '__main__':
	main()

