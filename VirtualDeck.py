import sys
import os
import json
import webbrowser
import keyboard
import pyperclip
import subprocess
import random
import glob 

# Windowsでのみ winreg モジュールを使用 (自動起動機能用)
if sys.platform == 'win32':
    import winreg

# --- PyQt6 のインポート ---
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, 
    QPushButton, QMenu, QSystemTrayIcon, QFileDialog, 
    QDialog, QVBoxLayout, QLabel, QLineEdit, QComboBox, 
    QMessageBox, QStyle, QToolButton, QSpinBox, 
    QLayout, QSizePolicy, QScrollArea, QHBoxLayout,
    QGroupBox, QGridLayout, QListWidget, QDialogButtonBox
)
from PyQt6.QtGui import QIcon, QAction, QPixmap, QPalette, QBrush, QColor, QDrag, QShowEvent
from PyQt6.QtCore import Qt, QSize, QPoint, QRect, QMimeData, QSettings, QTimer, QEvent


# --- 自動起動設定用のヘルパー関数 ---
def set_autostart(app_name, enable):
    """Windowsのレジストリを操作して自動起動を設定"""
    if sys.platform != 'win32':
        return False

    # 実行ファイルの絶対パスを取得
    app_path = os.path.abspath(sys.argv[0])
    key = r"Software\Microsoft\Windows\CurrentVersion\Run"
    
    try:
        hkey = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_WRITE)
        if enable:
            winreg.SetValueEx(hkey, app_name, 0, winreg.REG_SZ, app_path)
        else:
            try:
                winreg.DeleteValue(hkey, app_name)
            except FileNotFoundError:
                pass
        winreg.CloseKey(hkey)
        return True
    except Exception as e:
        print(f"レジストリエラー: {e}")
        return False


# --- 時間変換ヘルパー関数 ---
def convert_hms_to_milliseconds(hours, minutes, seconds):
    """時、分、秒をミリ秒に変換して返します。"""
    # 最低10秒に制限 (0秒だとQTimerが動かないため)
    if hours == 0 and minutes == 0 and seconds < 10:
        seconds = 10
        
    total_seconds = (hours * 3600) + (minutes * 60) + seconds
    total_milliseconds = total_seconds * 1000
    
    return total_milliseconds


# --- FlowLayout クラス定義 ---
class FlowLayout(QLayout):
    """左から右へアイテムを並べ、スペースがなくなると自動で折り返すレイアウト"""
    
    def __init__(self, parent=None, margin=-1, h_spacing=-1, v_spacing=-1):
        super().__init__(parent)
        self.setContentsMargins(margin, margin, margin, margin)
        self.h_spacing = h_spacing if h_spacing != -1 else 10
        self.v_spacing = v_spacing if v_spacing != -1 else 10
        self.itemList = []
        if parent is not None:
            self.setParent(parent)

    def __del__(self):
        item = self.takeAt(0)
        while item:
            item = self.takeAt(0)

    def addItem(self, item):
        self.itemList.append(item)

    def count(self):
        return len(self.itemList)

    def itemAt(self, index):
        if 0 <= index < len(self.itemList):
            return self.itemList[index]
        return None

    def takeAt(self, index):
        if 0 <= index < len(self.itemList):
            return self.itemList.pop(index)
        return None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        margins = self.contentsMargins()
        effective_width = width - margins.left() - margins.right()
        height = self._do_layout(QRect(0, 0, effective_width, 0), True)
        return height + margins.top() + margins.bottom()

    def setGeometry(self, rect):
        super().setGeometry(rect)
        margins = self.contentsMargins()
        effective_rect = rect.adjusted(margins.left(), margins.top(), 
                                       -margins.right(), -margins.bottom())
        self._do_layout(effective_rect, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self.itemList:
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        size += QSize(margins.left() + margins.right(), margins.top() + margins.bottom())
        return size

    def _do_layout(self, rect, test_only):
        x = rect.x()
        y = rect.y()
        line_height = 0
        current_x = x
        
        for item in self.itemList:
            item_size = item.sizeHint()
            item_width = item_size.width()
            item_height = item_size.height()

            if current_x + item_width > rect.right() and line_height > 0:
                current_x = x
                y = y + line_height + self.v_spacing
                line_height = 0
            
            if not test_only:
                item.setGeometry(QRect(QPoint(current_x, y), item_size))
            
            current_x += item_width + self.h_spacing
            line_height = max(line_height, item_height)

        return y + line_height - rect.y()


# --- 定数・ヘルパー関数 ---
ACTION_TYPES = {
    "実行": "run_program",
    "URLを開く": "open_url",
    "ホットキー": "send_key",
    "テキストをコピー": "copy_text",
}
REVERSE_ACTION_TYPES = {v: k for k, v in ACTION_TYPES.items()}

def resource_path(relative_path):
    """PyInstallerでバンドルされたリソースへの絶対パスを返す"""
    if getattr(sys, 'frozen', False):
        base_path = sys._MEIPASS
    else:
        base_path = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base_path, relative_path)


# --- ButtonConfigDialog クラス ---
class ButtonConfigDialog(QDialog):
    """ボタンの設定を行うダイアログ"""
    def __init__(self, parent=None, config=None):
        super().__init__(parent)    

        self.setWindowTitle("ボタン設定")
        self.config = config or {"label": "新規ボタン", "action_type": "None", "value": "", "icon_path": ""}
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout()

        layout.addWidget(QLabel("ボタンのラベル:"))
        self.label_input = QLineEdit(self.config.get("label", ""))
        layout.addWidget(self.label_input)

        layout.addWidget(QLabel("アクションタイプ:"))
        self.type_combo = QComboBox()
        
        combo_items = list(ACTION_TYPES.keys())
        combo_items.insert(0, "アクションなし")
        self.type_combo.addItems(combo_items)
        layout.addWidget(self.type_combo)

        current_internal_type = self.config.get("action_type", "None")
        if current_internal_type == "None":
            current_display_text = "アクションなし"
        else:
            current_display_text = REVERSE_ACTION_TYPES.get(current_internal_type, "アクションなし")
            
        self.type_combo.setCurrentText(current_display_text)

        layout.addWidget(QLabel("値 (URL / コマンド / キー / コピーテキスト):"))
        self.value_input = QLineEdit(self.config.get("value", ""))
        layout.addWidget(self.value_input)

        self.icon_btn = QPushButton("アイコン画像を選択...")
        self.icon_btn.clicked.connect(self.select_icon)
        self.icon_path = self.config.get("icon_path", "")
        layout.addWidget(self.icon_btn)
        self.icon_label = QLabel(f"選択中: {os.path.basename(self.icon_path) if self.icon_path else 'なし'}")
        layout.addWidget(self.icon_label)

        save_btn = QPushButton("保存")
        save_btn.clicked.connect(self.accept)
        layout.addWidget(save_btn)
        
        save_btn.setDefault(True)
        save_btn.setAutoDefault(True) 

        self.setLayout(layout)

    def select_icon(self):
        # 💡 WebP拡張子を追加
        file_path, _ = QFileDialog.getOpenFileName(self, "画像を選択", "", "Images (*.png *.jpg *.jpeg *.bmp *.webp)")
        if file_path:
            self.icon_path = file_path
            self.icon_label.setText(f"選択中: {os.path.basename(file_path)}")

    def get_data(self):
        selected_display = self.type_combo.currentText()
        
        if selected_display == "アクションなし":
            action_internal_value = "None"
        else:
            action_internal_value = ACTION_TYPES.get(selected_display, "None")
        
        return {
            "label": self.label_input.text(),
            "action_type": action_internal_value,
            "value": self.value_input.text(),
            "icon_path": self.icon_path
        }


# --- RandomBgSettingDialog クラス ---
class RandomBgSettingDialog(QDialog):
    def __init__(self, parent=None, initial_folders=None, initial_h=0, initial_m=5, initial_s=0): # 変更: initial_folder を initial_folders に変更 (リスト型を期待)
        super().__init__(parent)
        self.setWindowTitle("ランダム背景切替設定")
        self.setFixedSize(450, 400)
        
        # フォルダリストの初期化。Noneの場合は空のリストを設定
        self.folders = initial_folders if initial_folders is not None else [] 

        self.initial_h = initial_h
        self.initial_m = initial_m
        self.initial_s = initial_s
        
        self._setup_ui()

    def _setup_ui(self): # 新規追加: UIのセットアップ（複数フォルダ対応）
        main_layout = QVBoxLayout(self)

        # 1. フォルダリストエリア
        folder_group = QGroupBox("対象フォルダ (複数選択可)")
        folder_layout = QVBoxLayout(folder_group)
        
        self.folder_list = QListWidget()
        for folder in self.folders:
            self.folder_list.addItem(folder)
            
        folder_layout.addWidget(self.folder_list)
        
        # フォルダ操作ボタン
        btn_layout = QHBoxLayout()
        add_btn = QPushButton("フォルダを追加")
        add_btn.clicked.connect(self._select_folder)
        remove_btn = QPushButton("選択を削除")
        remove_btn.clicked.connect(self._remove_selected_folder)
        
        btn_layout.addWidget(add_btn)
        btn_layout.addWidget(remove_btn)
        folder_layout.addLayout(btn_layout)
        
        main_layout.addWidget(folder_group)

        # 2. 時間設定エリア
        time_group = QGroupBox("切替間隔 (H:M:S)")
        time_layout = QHBoxLayout(time_group)
        
        self.hour_spin = QSpinBox()
        self.hour_spin.setRange(0, 24)
        self.hour_spin.setValue(self.initial_h)
        self.minute_spin = QSpinBox()
        self.minute_spin.setRange(0, 59)
        self.minute_spin.setValue(self.initial_m)
        self.second_spin = QSpinBox()
        self.second_spin.setRange(0, 59)
        self.second_spin.setValue(self.initial_s)

        time_layout.addWidget(QLabel("時:"))
        time_layout.addWidget(self.hour_spin)
        time_layout.addWidget(QLabel("分:"))
        time_layout.addWidget(self.minute_spin)
        time_layout.addWidget(QLabel("秒:"))
        time_layout.addWidget(self.second_spin)
        
        main_layout.addWidget(time_group)
        
        # 3. OK/Cancelボタン
        buttonBox = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttonBox.accepted.connect(self.accept)
        buttonBox.rejected.connect(self.reject)
        main_layout.addWidget(buttonBox)

    def _select_folder(self): # 新規追加: フォルダの追加処理
        directory = QFileDialog.getExistingDirectory(self, "背景画像フォルダを選択")
        if directory:
            # 重複チェック
            for i in range(self.folder_list.count()):
                if self.folder_list.item(i).text() == directory:
                    QMessageBox.warning(self, "警告", "そのフォルダは既に追加されています。")
                    return
            self.folder_list.addItem(directory)

    def _remove_selected_folder(self): # 新規追加: フォルダの削除処理
        for item in self.folder_list.selectedItems():
            self.folder_list.takeItem(self.folder_list.row(item))

    def get_data(self): # 変更: フォルダリストを取得するように変更
        # QListWidgetから現在のフォルダリストを取得
        current_folders = []
        for i in range(self.folder_list.count()):
            current_folders.append(self.folder_list.item(i).text())
            
        return {
            'folder': current_folders,
            'hours': self.hour_spin.value(),
            'minutes': self.minute_spin.value(),
            'seconds': self.second_spin.value(),
        }

# --- ButtonSizeSettingDialog クラス 💡 新規追加 ---
class ButtonSizeSettingDialog(QDialog):
    """ボタンのサイズを一律で設定するダイアログ"""
    def __init__(self, parent, button_size):
        super().__init__(parent)
        self.setWindowTitle("ボタンサイズ設定")
        self.button_size = button_size
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout()
        
        group = QGroupBox("全てのボタンサイズ")
        grid = QGridLayout()
        
        # 1. 幅設定
        grid.addWidget(QLabel("幅 (px):"), 0, 0)
        self.width_spin = QSpinBox()
        self.width_spin.setRange(50, 300) # 最小50px, 最大300px
        self.width_spin.setValue(self.button_size.width())
        grid.addWidget(self.width_spin, 0, 1)

        # 2. 高さ設定
        grid.addWidget(QLabel("高さ (px):"), 1, 0)
        self.height_spin = QSpinBox()
        self.height_spin.setRange(50, 300) # 最小50px, 最大300px
        self.height_spin.setValue(self.button_size.height())
        grid.addWidget(self.height_spin, 1, 1)

        group.setLayout(grid)
        layout.addWidget(group)

        layout.addWidget(QLabel("\n※この設定は全てのボタンに一律に適用されます。"))
        
        save_btn = QPushButton("保存して適用")
        save_btn.clicked.connect(self.accept)
        layout.addWidget(save_btn)
        
        self.setLayout(layout)

    def get_data(self):
        return QSize(self.width_spin.value(), self.height_spin.value())


# --- DeckButton クラス ---
class DeckButton(QToolButton):
    """機能を割り当て可能なカスタムボタン"""
    # 💡 サイズを受け取るように変更
    def __init__(self, config, button_size, parent=None):
        super().__init__(parent)
        self.config = config
        self.button_size = button_size
        
        # 💡 受け取ったサイズを適用
        self.setFixedSize(self.button_size) 
        
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        
        self.update_appearance()
        self.clicked.connect(self.execute_action)
        
        self.drag_start_position = QPoint()
        self.setAcceptDrops(False)

    def update_appearance(self):
        
        # 💡 アイコンサイズをボタンサイズの約2/3に動的に設定
        icon_w = int(self.button_size.width() * 0.7)
        icon_h = int(self.button_size.height() * 0.7)
        icon_size = min(icon_w, icon_h) 

        self.setStyleSheet("""
            QToolButton {
                background-color: #333333;
                color: white;
                border: 2px solid #555555;
                border-radius: 10px;
                font-weight: bold;
                padding: 5px; 
            }
            QToolButton:hover {
                background-color: #444444;
            }
        """)

        self.setText(self.config.get("label", "Button"))
        icon_path = self.config.get("icon_path", "")
        
        if icon_path and os.path.exists(icon_path):
            self.setIcon(QIcon(icon_path))
            self.setIconSize(QSize(icon_size, icon_size)) # 💡 動的サイズ
        else:
            self.setIcon(QIcon())
            self.setIconSize(QSize(0, 0))

    def execute_action(self):
        """アクション実行処理 (BATファイル/複数コマンド対応)"""
        action_type = self.config.get("action_type")
        value = self.config.get("value")
        
        normalized_action_type = action_type.lower().replace(" ", "_")
        if normalized_action_type == "launch_app":
            normalized_action_type = "run_program"
            
        try:
            if normalized_action_type == "open_url":
                webbrowser.open(value)
            
            elif normalized_action_type == "run_program":
                if not value:
                    QMessageBox.warning(self.parent().parent(), "エラー", "実行するファイルやコマンドが設定されていません。")
                    return
                
                # セミコロンで区切って複数コマンド実行
                commands = [cmd.strip() for cmd in value.split(';') if cmd.strip()]
                
                for command_to_execute in commands:
                    is_cui_with_output = command_to_execute.lower().startswith("cmd.exe /k") or command_to_execute.lower().startswith("cmd /k")
                    
                    if is_cui_with_output:
                        command = f'start "CUI Output" {command_to_execute}'
                        subprocess.Popen(command, shell=True)
                        print(f"DEBUG: CUIモードで実行: {command}")
                    else:
                        command = f"start \"\" {command_to_execute}" 
                        subprocess.Popen(command, shell=True)
                        print(f"DEBUG: GUIモードで実行: {command}")
            
            elif normalized_action_type == "send_key":
                keyboard.send(value)
            
            elif normalized_action_type == "copy_text":
                if value:
                    pyperclip.copy(value)
                else:
                    QMessageBox.warning(self.parent().parent(), "エラー", "コピーするテキストが設定されていません。")
            
            elif normalized_action_type == "none":
                pass 
                
        except Exception as e:
            QMessageBox.warning(self.parent().parent(), "エラー", f"アクションの実行に失敗しました。パスを確認してください:\n{e}")

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton: 
            self.drag_start_position = event.pos()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if event.buttons() != Qt.MouseButton.LeftButton:
            super().mouseMoveEvent(event)
            return

        if (event.pos() - self.drag_start_position).manhattanLength() < QApplication.startDragDistance():
            super().mouseMoveEvent(event)
            return

        drag = QDrag(self)
        mime_data = QMimeData()
        mime_data.setText("DeckButtonDrag") 
        drag.setMimeData(mime_data)
        
        pixmap = self.grab() 
        drag.setPixmap(pixmap)
        drag.setHotSpot(event.pos()) 

        drag.exec(Qt.DropAction.MoveAction)
        super().mouseMoveEvent(event)


# --- MainWindow クラス ---
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Virtual Stream Deck")

        # 1. QSettings の初期化
        self.settings = QSettings("Kisaragi Ririka", "VirtualStreamDeck")

        # 設定ファイル名 (実行ファイルと同じ場所に保存するため)
        self.config_filename = "deck_config.json"

        # 2. 初期アイコンと初期サイズの設定
        self.setGeometry(100, 100, 650, 450)
        
        main_icon_path = resource_path("app_icon.ico")
        if os.path.exists(main_icon_path):
            self.setWindowIcon(QIcon(main_icon_path))
            
        # 3. ウィンドウの位置とサイズを読み込み
        self.load_geometry()
        
        self.setMinimumSize(QSize(150, 150)) 

        # 設定データ
        self.buttons_data = []  
        self.bg_image_path = ""
        self.quitting = False
        self.autostart_enabled = False
        
        # 💡 ボタンサイズ設定の初期化 (デフォルト 120x120)
        self.button_width = 120
        self.button_height = 120
        
        # ランダム壁紙設定の初期化
        self.random_bg_enabled = False
        self.random_bg_folder = []
        self.random_bg_hours = 0
        self.random_bg_minutes = 5 # デフォルト5分
        self.random_bg_seconds = 0
        self.bg_files = [] # フォルダ内の画像ファイルリスト

        # --- タイマー初期化 ---
        self.bg_timer = QTimer(self)
        self.bg_timer.timeout.connect(self.slot_change_random_background)

        # --- UI初期化とスクロールエリアの導入 ---
        self.button_container = QWidget()
        self.flow_layout = FlowLayout(self.button_container, margin=10, h_spacing=10, v_spacing=10)
        self.button_container.setLayout(self.flow_layout)  

        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True) 
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff) 
        scroll_area.setWidget(self.button_container)
        
        # スクロールバーのスタイルシート (角ばったデザイン: border-radius: 0px)
        scroll_area.setStyleSheet("""
            QScrollBar:vertical {
                border: none;
                background: #121212;
                width: 15px;
                margin: 0px 0px 0px 0px;
            }
            QScrollBar::handle:vertical {
                background: #C8C8C8;
                min-height: 20px;
                border-radius: 0px; 
            }
            QScrollBar::handle:vertical:hover {
                background: #AAAAAA;
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
                border: none;
                background: none;
                height: 0px;
            }
        """)

        self.setCentralWidget(scroll_area)
        self.central_widget = self.button_container 
        
        # データの読み込み (ランダム設定もここで読み込む)
        self.load_config()
        self.setup_tray()  
        self.update_background()
        self.setAcceptDrops(True)
        
        # 起動時にタイマーの状態をチェックして開始
        self.start_bg_timer()

    def save_geometry(self):
        """ウィンドウの位置とサイズを保存"""
        self.settings.setValue("geometry", self.saveGeometry())

    def load_geometry(self):
        """ウィンドウの位置とサイズを復元"""
        geometry = self.settings.value("geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)

    def slot_show_window(self):
        """ウィンドウを通常表示に戻し、確実に最前面に持ってくる"""
        self.showNormal() 
        self.activateWindow() # OSに対してアクティブ化を要求
        self.raise_()         # Zオーダーを最上位に持ち上げる

    def changeEvent(self, event):
        """ウィンドウの状態変更（最小化、最大化、通常化など）を検知し、ツールチップを更新する"""
        super().changeEvent(event)
        
        # ウィンドウの状態が変更された場合
        if event.type() == QEvent.Type.WindowStateChange:
            # ツールチップの更新をトリガーする
            self.update_tray_tooltip()

    def update_tray_tooltip(self):
        """現在のアプリケーションの状態に応じてツールチップを動的に更新する"""
        
        app_name = "VirtualDeck"
        message = ""

        # 1. アクティブなウィンドウ表示中のチェック (最優先)
        # ウィンドウが「通常の状態 (WindowNoState)」で表示されているかを確認
        if self.isVisible() and self.windowState() == Qt.WindowState.WindowNoState:
            # 完全に表示されている場合
            message = "実行中。クリックでトレイに格納"
        
        # 2. デフォルト（最小化されている、またはトレイに格納されている）
        else:
            # 最小化された状態やトレイに隠された状態
            message = "待機中。クリックで復元"

        full_tooltip = f"{app_name} - ({message})"
        self.tray_icon.setToolTip(full_tooltip)
    
    def showEvent(self, event: QShowEvent):
        """ウィンドウが表示されたり、非表示状態から復元されたりしたときに呼ばれる"""
        super().showEvent(event)
        
        # ★★★ 追加：ウィンドウの状態が確定した直後に更新する ★★★
        self.update_tray_tooltip()

    def setup_tray(self):
        self.tray_icon = QSystemTrayIcon(self)
        icon_path = resource_path("tray_icon.ico")
        
        if os.path.exists(icon_path):
            self.tray_icon.setIcon(QIcon(icon_path))
        else:
            self.tray_icon.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon))
        
        self.tray_icon.setToolTip("カスタム検索アプリ - バックグラウンドで待機中") 

        tray_menu = QMenu()
        
        # 表示アクション
        show_action = QAction("表示", self)
        show_action.triggered.connect(self.show)
        
        # 自動起動アクション (チェックボックス付き)
        self.autostart_action = QAction("Windows起動時に自動起動", self)
        self.autostart_action.setCheckable(True)
        self.autostart_action.setChecked(self.autostart_enabled)
        self.autostart_action.triggered.connect(self.slot_autostart_changed)
        
        # 終了アクション
        quit_action = QAction("終了", self)
        quit_action.triggered.connect(self.quit_app)
        
        tray_menu.addAction(show_action)
        tray_menu.addSeparator()
        tray_menu.addAction(self.autostart_action)
        tray_menu.addSeparator()
        tray_menu.addAction(quit_action)
        
        self.tray_icon.setContextMenu(tray_menu)
        self.tray_icon.show()
        self.tray_icon.activated.connect(self.on_tray_icon_activated)

    def slot_autostart_changed(self):
        """自動起動設定の変更処理"""
        enable = self.autostart_action.isChecked()
        self.autostart_enabled = enable
        
        # QSettingsに保存
        self.settings.setValue("Autostart/Enabled", enable)
        
        # レジストリ更新
        success = set_autostart("VirtualStreamDeck", enable)
        if not success:
            QMessageBox.warning(self, "エラー", "自動起動の設定に失敗しました。\nレジストリへのアクセスが拒否された可能性があります。")
            # 失敗した場合はチェックを戻す
            self.autostart_action.setChecked(not enable)
            self.autostart_enabled = not enable

    def on_tray_icon_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger: 
            # ウィンドウが表示中で通常の状態の場合 -> 格納
            if self.isVisible() and self.windowState() == Qt.WindowState.WindowNoState:
                self.hide() 
                
                # ★★★ 修正箇所 ★★★
                # トレイに格納した直後に、ツールチップを「待機中」に更新する
                self.update_tray_tooltip() 
                # ★★★ ----------- ★★★
                
            else:
                # 非表示状態 または 最小化状態 の場合 -> 表示 (復元)
                self.slot_show_window()

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        add_btn_action = QAction("ボタンを追加", self)
        add_btn_action.triggered.connect(self.add_button_dialog)
        
        # 💡 ボタンサイズ設定アクション追加
        set_btn_size_action = QAction("ボタンサイズを設定", self)
        set_btn_size_action.triggered.connect(self.set_button_size)

        set_bg_action = QAction("背景画像を設定", self)
        set_bg_action.triggered.connect(self.set_background_image)
        
        # 「ランダム切替を設定」アクション
        set_rand_action = QAction("ランダム切替を設定", self)
        set_rand_action.triggered.connect(self.set_random_background_settings)

        clear_bg_action = QAction("背景をリセット", self)
        clear_bg_action.triggered.connect(self.clear_background_image)

        menu.addAction(add_btn_action)
        menu.addAction(set_btn_size_action) # メニューに追加
        menu.addSeparator()
        menu.addAction(set_bg_action)
        menu.addAction(set_rand_action)
        menu.addAction(clear_bg_action)
        menu.exec(event.globalPos())

    def dragEnterEvent(self, event):
        if event.mimeData().text() == "DeckButtonDrag":
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        event.acceptProposedAction()
        
    def dropEvent(self, event):
        if event.mimeData().text() != "DeckButtonDrag":
            event.ignore()
            return
            
        drop_pos = event.position().toPoint()
        target_widget = self.central_widget.childAt(drop_pos)
        
        dragged_button = event.source()
        if not isinstance(dragged_button, DeckButton):
             event.ignore()
             return

        try:
            old_index = self.buttons_data.index(dragged_button.config)
        except ValueError:
            event.ignore()
            return
            
        new_index = -1
        
        if isinstance(target_widget, DeckButton):
            try:
                new_index = self.buttons_data.index(target_widget.config)
            except ValueError:
                event.ignore()
                return
        else:
            event.ignore()
            return

        if old_index != new_index and new_index != -1:
            item = self.buttons_data.pop(old_index)
            self.buttons_data.insert(new_index, item)
            self.refresh_grid()
            self.save_config()
            event.acceptProposedAction()
        else:
            event.ignore()

    def update_background(self, new_image_path=None):
        palette = self.central_widget.palette()
        
        # ★★★ 修正箇所 1: パスを受け取り、内部変数に保存する ★★★
        if new_image_path is not None:
            self.bg_image_path = new_image_path
            
        path_to_use = self.bg_image_path
        
        if path_to_use and os.path.exists(path_to_use):
            pixmap = QPixmap(path_to_use)
            scaled_pixmap = pixmap.scaled(
                self.central_widget.size(), 
                Qt.AspectRatioMode.KeepAspectRatioByExpanding, 
                Qt.TransformationMode.SmoothTransformation
            )
            palette.setBrush(QPalette.ColorRole.Window, QBrush(scaled_pixmap))
            self.central_widget.setAutoFillBackground(True)
            self.central_widget.setPalette(palette)
        else:
            # パスがない場合、またはパスが存在しない場合、デフォルト色にリセット
            palette.setColor(QPalette.ColorRole.Window, QColor("#1e1e1e"))
            self.central_widget.setAutoFillBackground(True)
            self.central_widget.setPalette(palette)
            # ★追加: リセットされたことを確認 ★
            self.bg_image_path = ""

    def resizeEvent(self, event):
        self.update_background()
        super().resizeEvent(event)

    def add_button_dialog(self):
        dialog = ButtonConfigDialog(self)
        if dialog.exec():
            new_config = dialog.get_data()
            self.buttons_data.append(new_config)
            self.refresh_grid()
            self.save_config()

    def edit_button(self, index):
        dialog = ButtonConfigDialog(self, self.buttons_data[index])
        if dialog.exec():
            self.buttons_data[index] = dialog.get_data()
            self.refresh_grid()
            self.save_config()

    def delete_button(self, index):
        reply = QMessageBox.question(self, '確認', 'このボタンを削除しますか？',
                                      QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, 
                                      QMessageBox.StandardButton.No)
        if reply == QMessageBox.StandardButton.Yes:
            self.buttons_data.pop(index)
            self.refresh_grid()
            self.save_config()

    # 💡 ボタンサイズ設定メソッド追加
    def set_button_size(self):
        current_size = QSize(self.button_width, self.button_height)
        dialog = ButtonSizeSettingDialog(self, current_size)
        
        if dialog.exec():
            new_size = dialog.get_data()
            self.button_width = new_size.width()
            self.button_height = new_size.height()
            
            self.refresh_grid() # 全ボタンを新しいサイズで再生成
            self.save_config()

    def refresh_grid(self):
        """グリッドの再描画"""
        while self.flow_layout.count():
            item = self.flow_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        # 💡 現在のサイズを取得
        current_size = QSize(self.button_width, self.button_height)

        for i, config in enumerate(self.buttons_data):
            # 💡 サイズを渡してボタンを生成
            btn = DeckButton(config, current_size) 
            btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            btn.customContextMenuRequested.connect(lambda pos, idx=i: self.show_button_context_menu(pos, idx))
            self.flow_layout.addWidget(btn)

    def show_button_context_menu(self, pos, index):
        menu = QMenu()
        edit_action = QAction("編集", self)
        edit_action.triggered.connect(lambda: self.edit_button(index))
        delete_action = QAction("削除", self)
        delete_action.triggered.connect(lambda: self.delete_button(index))
        
        menu.addAction(edit_action)
        menu.addAction(delete_action)
        menu.exec(self.sender().mapToGlobal(pos))

    # --- ランダム壁紙用メソッド ---

    def clear_background(self):
        """背景画像の設定を解除し、デフォルトのスタイルに戻す"""
        
        # ★★★ 修正: 引数なしで呼び出すことで、リセットロジック(elseブロック)をトリガーする ★★★
        self.update_background() 
        
        self.background_folder_path = "" # フォルダパスもクリア
        
        QMessageBox.information(self, "VirtualDeck", "背景画像がリセットされました。")

    def change_background(self):
        """ユーザーにフォルダを選択させ、その中からランダムに画像を設定する"""
        
        # QFileDialog.getExistingDirectory を使用してフォルダパスを取得
        directory = QFileDialog.getExistingDirectory(
            self, 
            "背景画像フォルダを選択", 
            self.background_folder_path or os.path.expanduser('~') # 前回保存したフォルダを初期値にする
        )

        if directory:
            # フォルダ内の画像ファイルの拡張子パターンを定義
            image_extensions = ('*.png', '*.jpg', '*.jpeg', '*.webp', '*.gif')
            
            # フォルダ内の全ての画像ファイルを検索
            all_images = []
            for ext in image_extensions:
                all_images.extend(glob.glob(os.path.join(directory, ext)))

            if all_images:
                # ランダムに一つの画像を選択し、背景を設定
                random_image_path = random.choice(all_images)
                self.update_background(random_image_path)
                
                # フォルダパスを保存
                self.background_folder_path = directory
                
            else:
                QMessageBox.warning(self, "エラー", "選択されたフォルダに画像ファイルが見つかりませんでした。")
        
        # else: フォルダ選択がキャンセルされた場合は何もしない

    def get_image_files(self, folder_paths): # 変更: 引数を folder_paths (リスト) に変更
        """指定フォルダリスト内の有効な画像ファイルをリストアップする"""
        valid_extensions = ('.png', '.jpg', '.jpeg', '.bmp', '.webp') 
        all_files = [] # 変更: 全てのファイルを格納するリスト
    
        if not isinstance(folder_paths, list): # リストではない場合はリスト化
            folder_paths = [folder_paths] if folder_paths else []
        
        for folder_path in folder_paths:
            if not os.path.isdir(folder_path):
                continue
            
        # フォルダ内のファイルをリストに追加
            files = [os.path.join(folder_path, f) 
                     for f in os.listdir(folder_path) 
                     if f.lower().endswith(valid_extensions)]
            all_files.extend(files)
        
        return all_files

    def set_background_image(self):
        """単一の背景画像を設定し、ランダム切替をオフにする"""
        # 💡 WebP拡張子追加
        file_path, _ = QFileDialog.getOpenFileName(self, "背景画像を選択", "", "Images (*.png *.jpg *.jpeg *.webp)")
        if file_path:
            self.bg_image_path = file_path
            self.random_bg_enabled = False # 単一画像設定時はランダムをオフ
            self.bg_timer.stop()
            self.update_background()
            self.save_config()
            
            # 誘導ロジック
            reply = QMessageBox.question(self, '確認', 
                                         "単一の壁紙が設定されました。\n複数の壁紙をランダムに切り替える設定を行いますか？",
                                         QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, 
                                         QMessageBox.StandardButton.Yes)
            if reply == QMessageBox.StandardButton.Yes:
                self.set_random_background_settings()

    def set_random_background_settings(self):
        """ランダム切替設定ダイアログを表示する"""
        
        # 1. 初期フォルダリストの決定
        # 以前 self.random_bg_folder (単数) だったものを self.random_bg_folders (リスト) に変更しています。
        initial_folders = self.random_bg_folders if self.random_bg_folders is not None else []
        
        # 既存の単一パスからリスト形式への移行ロジック（初回実行時のみ機能）
        # self.random_bg_folders が空で、かつ以前の単一 bg_image_path が設定されている場合
        if not initial_folders and self.bg_image_path and os.path.exists(self.bg_image_path):
            # 既存の単一壁紙のフォルダを初期値として設定
            initial_folders = [os.path.dirname(self.bg_image_path)]
            
        # どちらも設定されていない場合は、ユーザーのホームディレクトリを初期値としてダイアログに渡す（空でも可）
        # ダイアログ側でこの初期リストが QListWidget に表示されます。
        
        # 2. ダイアログの生成と表示 (引数を変更)
        dialog = RandomBgSettingDialog(self, 
                                       initial_folders, # 変更: リストを渡す
                                       self.random_bg_hours, 
                                       self.random_bg_minutes, 
                                       self.random_bg_seconds)
                                       
        if dialog.exec():
            data = dialog.get_data()
            
            # 3. データの受け取り (単数から複数へ変更)
            self.random_bg_folders = data['folder'] # 変更: data['folder'] はリスト (RandomBgSettingDialogで変更済み)
            self.random_bg_hours = data['hours']
            self.random_bg_minutes = data['minutes']
            self.random_bg_seconds = data['seconds']
            
            # 4. 画像リストの取得 (リストを渡すように変更)
            self.bg_files = self.get_image_files(self.random_bg_folders) 
            
            if not self.bg_files:
                QMessageBox.warning(self, "警告", "選択されたフォルダに有効な画像ファイルが見つかりませんでした。ランダム切替は無効になります。")
                self.random_bg_enabled = False
                self.bg_timer.stop()
                self.save_config()
                return

            # 有効な画像があればランダム切替を有効化して即座に実行
            self.random_bg_enabled = True 
            self.start_bg_timer() 
            self.slot_change_random_background() # すぐに1枚目を表示
            self.save_config()

    def slot_change_random_background(self):
        """タイマーにより呼び出される、ランダム切替処理"""
        
        # 💡 修正箇所: self.random_bg_folder (単数) ではなく、self.random_bg_folders (リスト) をチェックするように変更
        if not self.random_bg_enabled or not self.bg_files or not self.random_bg_folders:
            self.bg_timer.stop()
            return
            
        new_path = random.choice(self.bg_files)
        self.bg_image_path = new_path 
        self.update_background()

    def start_bg_timer(self):
        """QTimerを開始または再設定する"""
        if self.random_bg_enabled and self.random_bg_folders:
            interval_ms = convert_hms_to_milliseconds(
                self.random_bg_hours, 
                self.random_bg_minutes, 
                self.random_bg_seconds
            )
            self.bg_timer.setInterval(interval_ms)
            self.bg_timer.start()
        else:
            self.bg_timer.stop()

    def clear_background_image(self):
        self.bg_image_path = ""
        self.random_bg_enabled = False
        self.bg_timer.stop()
        self.update_background()
        self.save_config()

    def save_config(self):
        """設定データを保存する"""
        app_dir = os.path.dirname(os.path.abspath(sys.argv[0]))
        config_path = os.path.join(app_dir, self.config_filename)

        data = {
            "background": self.bg_image_path,
            "buttons": self.buttons_data,
            # 💡 ボタンサイズ保存
            "button_width": self.button_width,
            "button_height": self.button_height
        }
        with open(config_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=4)
            
        self.settings.setValue("Autostart/Enabled", self.autostart_enabled)
        self.settings.setValue("RandomBg/Enabled", self.random_bg_enabled)
        self.settings.setValue("RandomBg/Folders", "|".join(self.random_bg_folders))
        self.settings.setValue("RandomBg/H", self.random_bg_hours)
        self.settings.setValue("RandomBg/M", self.random_bg_minutes)
        self.settings.setValue("RandomBg/S", self.random_bg_seconds)

    def load_config(self):
        """設定データを読み込む"""
        app_dir = os.path.dirname(os.path.abspath(sys.argv[0]))
        config_path = os.path.join(app_dir, self.config_filename)

        autostart_setting = self.settings.value("Autostart/Enabled", "false")
        self.autostart_enabled = (str(autostart_setting).lower() == "true")
        
        self.random_bg_enabled = self.settings.value("RandomBg/Enabled", False, type=bool)
        
        # ▼▼▼ 複数フォルダ対応のための変更 ▼▼▼
        # 1. 新しいキー (RandomBg/Folders) からリスト形式で読み込む
        folders_str = self.settings.value("RandomBg/Folders", "", type=str)
        self.random_bg_folders = [f for f in folders_str.split("|") if f]

        # 2. 移行処理: 新しいキーが空の場合のみ、古い単一フォルダのキーから移行を試みる
        if not self.random_bg_folders:
            old_folder = self.settings.value("RandomBg/Folder", "", type=str)
            if old_folder:
                self.random_bg_folders = [old_folder]
                # 古いキーはもう使わないため、削除または無視します。
        
        # 以前の self.random_bg_folder = self.settings.value("RandomBg/Folder", "", type=str) は削除されます。
        
        self.random_bg_hours = self.settings.value("RandomBg/H", 0, type=int)
        self.random_bg_minutes = self.settings.value("RandomBg/M", 5, type=int)
        self.random_bg_seconds = self.settings.value("RandomBg/S", 0, type=int)
        
        if self.random_bg_folder:
            self.bg_files = self.get_image_files(self.random_bg_folders)

        if os.path.exists(config_path):
            try:
                with open(config_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    self.bg_image_path = data.get("background", "")
                    self.buttons_data = data.get("buttons", [])
                    # 💡 ボタンサイズ読み込み
                    self.button_width = data.get("button_width", 120)
                    self.button_height = data.get("button_height", 120)
            except Exception:
                self.buttons_data = []
        self.refresh_grid()

    def closeEvent(self, event):
        self.save_geometry()
        
        if self.quitting:
            event.accept()
            return
        
        if self.tray_icon.isVisible():
            QMessageBox.information(self, "VirtualDeck", 
                                      "アプリケーションはシステムトレイに最小化されました。\n終了するにはトレイアイコンを右クリックしてください。")
            
            self.hide()
            
            # ★★★ 修正・追加箇所 ★★★
            # 1. トレイ通知を追加
            self.tray_icon.showMessage(
                "VirtualDeck はバックグラウンドで実行中", 
                "システムトレイに格納されました。いつでも復元できます。",
                QSystemTrayIcon.MessageIcon.Information,
                2000
            )
            # 2. ツールチップを「格納中」のメッセージに更新
            self.update_tray_tooltip() 
            # ★★★ ---------------- ★★★
            
            event.ignore()
        else:
            event.accept()

    def quit_app(self):
        self.quitting = True
        QApplication.quit()

if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False) 
    
    window = MainWindow()
    window.show()
    sys.exit(app.exec())