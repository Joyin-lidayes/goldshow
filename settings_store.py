import json
import os
import sys
from pathlib import Path

# Put config in a permanent per-user config directory named 'goldshow'.
# - Windows: %APPDATA%\goldshow
# - macOS: ~/Library/Application Support/goldshow
# - Linux: $XDG_CONFIG_HOME/goldshow or ~/.config/goldshow
if sys.platform == 'win32':
    appdata = os.getenv('APPDATA')
    if appdata:
        BASE_DIR = Path(appdata) / 'goldshow'
    else:
        BASE_DIR = Path.home() / 'AppData' / 'Roaming' / 'goldshow'
elif sys.platform == 'darwin':
    BASE_DIR = Path.home() / 'Library' / 'Application Support' / 'goldshow'
else:
    xdg = os.getenv('XDG_CONFIG_HOME')
    if xdg:
        BASE_DIR = Path(xdg) / 'goldshow'
    else:
        BASE_DIR = Path.home() / '.config' / 'goldshow'

BASE_DIR.mkdir(parents=True, exist_ok=True)
CONFIG_FILE = BASE_DIR / 'float_gold_config.json'

DEFAULTS = {
    'windows': [],  # list of window dicts: {x,y,w,h,opacity,bgcolor,font,size,color,api_url,interval}
    'global': {
        'opacity': 0.9,
        'bgcolor': '#00000080',
        'font_family': 'Sans',
        'font_size': 14,
        'font_color': '#FFFFFF00',
        'interval_seconds': 5,
        'show_ts': False,
        'show_frame': True,
        'frame_color': '#FFFFFF40',
        'frame_opacity': 0.8,
        'mouse_passthrough': False,
        'api_url': '',
    }
}


def load_config():
    if not CONFIG_FILE.exists():
        return DEFAULTS.copy()
    try:
        with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
            # merge with defaults
            cfg = DEFAULTS.copy()
            cfg.update(data)
            return cfg
    except Exception:
        return DEFAULTS.copy()


def save_config(cfg):
    try:
        with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        return True
    except Exception:
        return False
