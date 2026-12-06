# -*- mode: python ; coding: utf-8 -*-

import os
import setuptools

block_cipher = None
setuptools_text_dir = os.path.join(os.path.dirname(setuptools.__file__), '_vendor', 'jaraco', 'text')

a = Analysis(
    ['run_app.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('..\\..\\instance', 'instance'),
        ('..\\..\\uploads', 'uploads'),
        ('..\\..\\logs', 'logs'),
        ('.\\models', 'models'),
        ('.\\services', 'services'),
        ('.\\api', 'api'),
        (os.path.join(setuptools_text_dir, 'Lorem ipsum.txt'), 'setuptools/_vendor/jaraco/text'),
    ],
    hiddenimports=[
        'flask',
        'flask_sqlalchemy',
        'flask_jwt_extended',
        'flask_cors',
        'flask_mail',
        'werkzeug',
        'sqlalchemy',
        'pyjwt',
        'dotenv',
        'email_validator',
        'openpyxl',
        'PIL',
        'psutil',
        'markupsafe',
        'jinja2',
        'itsdangerous',
        'click',
        'colorama',
        'bcrypt',
        'cryptography',
        'python_dotenv',
        'gevent',
        'geventwebsocket',
        'flask_socketio',
        'socketio',
        'eventlet',
        'zoneinfo',
        'tzdata',
        'simple_websocket',
        'engineio.async_drivers.threading',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'tkinter',
        'test',
        'unittest',
        'numpy',
        'scipy',
        'matplotlib',
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='TOPOSystem',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='..\\..\\topo_system.ico',
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='TOPOSystem',
)
