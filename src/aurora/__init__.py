"""Novahusk 星骸。

0.3.0 之前叫「AURORA 極光播放器」，因為撞名而改。**對外名稱**一律從這裡讀；
套件名 ``aurora`` 與 ``import Aurora`` 是內部名稱，使用者看不到，刻意不改 ——
改它只會動到上百個檔案而換不到任何好處。

版本號的單一真相來源 —— aurora.spec、README、關於視窗都從這裡讀。
"""

__version__ = "0.3.0"
APP_NAME = "Novahusk"
APP_DISPLAY_NAME = "Novahusk 星骸"
#: 改名前的資料夾名稱，只用來把舊設定接過來（見 ``core/legacy.py``）。
LEGACY_APP_NAME = "Aurora"
