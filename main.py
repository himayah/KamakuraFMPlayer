"""
KamakuraFM Player UI & Process Controller
tkinterを用いたGUIを提供し、kamakurafm_player.pyをサブプロセスとして管理します。
"""
import os
import signal
import subprocess
import sys
import tkinter as tk
from typing import Optional

class KamakuraFMApp:
    def __init__(self, root: tk.Tk) -> None:
        """
        GUIの初期化およびプロセス管理の準備を行います。

        Args:
            root (tk.Tk): Tkinterのルートウィンドウ。
        """
        self.root = root
        self.root.title("KamakuraFM Player")
        self.root.geometry("300x120")
        self.root.resizable(False, False)
        
        # ウィンドウを画面中央に配置
        self.root.eval('tk::PlaceWindow . center')
        
        # サブプロセスを保持する変数の初期化
        self.process: Optional[subprocess.Popen] = None
        self.script_path: str = os.path.join(os.path.dirname(__file__), "kamakurafm_player.py")
        
        # UI要素の構築
        self._build_ui()
        
        # [X]ボタンでのウィンドウクローズ時のイベントハンドラを設定
        self.root.protocol("WM_DELETE_WINDOW", self.exit_app)
        
        # アプリ起動と同時にプレイヤープロセスを開始
        self.start_player()

    def _build_ui(self) -> None:
        """UIコンポーネントを配置します。"""
        self.status_label = tk.Label(
            self.root, 
            text="起動中... (Starting...)", 
            font=("Helvetica", 11), 
            fg="orange"
        )
        self.status_label.pack(pady=10)
        
        button_frame = tk.Frame(self.root)
        button_frame.pack(pady=5)
        
        self.restart_button = tk.Button(
            button_frame, 
            text="再開 (Restart)", 
            command=self.restart_player, 
            width=12, 
            bg="#d9edf7"
        )
        self.restart_button.pack(side=tk.LEFT, padx=10)
        
        self.exit_button = tk.Button(
            button_frame, 
            text="終了 (Exit)", 
            command=self.exit_app, 
            width=12, 
            bg="#f2dede"
        )
        self.exit_button.pack(side=tk.RIGHT, padx=10)

    def start_player(self) -> None:
        """
        サブプロセスとしてプレイヤー(kamakurafm_player.py)を起動します。
        既に起動中の場合は何もしません。
        """
        if self.process is None or self.process.poll() is not None:
            self.status_label.config(text="再生中 (Playing)", fg="green")
            
            kwargs = {}
            if sys.platform == "win32":
                kwargs["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
            else:
                kwargs["start_new_session"] = True # POSIX環境でのプロセスグループ分離
                
            try:
                self.process = subprocess.Popen(
                    [sys.executable, self.script_path],
                    **kwargs
                )
            except Exception as e:
                self.status_label.config(text="起動エラー (Error)", fg="red")
                print(f"プロセスの起動に失敗しました: {e}", file=sys.stderr)

    def stop_player(self) -> None:
        """
        稼働中のプレイヤープロセスを終了します。
        
        Playwright関連のバックグラウンドプロセス（node.exe, msedge.exe等）の
        ゾンビ化を防ぐため、OSに応じたプロセスツリー全体の強制終了を行います。
        """
        if self.process is not None and self.process.poll() is None:
            if sys.platform == "win32":
                # Windows: taskkillコマンドでプロセスツリー(/T)を強制終了(/F)
                try:
                    subprocess.run(
                        ["taskkill", "/F", "/T", "/PID", str(self.process.pid)],
                        creationflags=0x08000000,
                        check=False,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL
                    )
                except Exception as e:
                    print(f"プロセスの強制終了に失敗しました: {e}", file=sys.stderr)
            else:
                # Unix系(Mac/Linux): プロセスグループ全体にSIGTERMを送信して子孫ごと終了
                try:
                    # start_new_session=True で起動したため、子プロセス自身のPIDがPGIDとなる
                    pgid = os.getpgid(self.process.pid)
                    os.killpg(pgid, signal.SIGTERM)
                except Exception as e:
                    print(f"プロセスの強制終了に失敗しました: {e}", file=sys.stderr)
            
            # 終了処理が完了するまで待機（タイムアウト付き）
            try:
                self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                # 終了しきれなかった場合の最終手段（強制キル）
                if sys.platform == "win32":
                    self.process.kill()
                else:
                    try:
                        os.killpg(os.getpgid(self.process.pid), signal.SIGKILL)
                    except Exception:
                        self.process.kill()
                
            self.process = None

    def restart_player(self) -> None:
        """プレイヤープロセスを再起動します。"""
        self.status_label.config(text="再接続中... (Restarting...)", fg="orange")
        self.root.update()
        self.stop_player()
        self.start_player()

    def exit_app(self) -> None:
        """アプリケーションおよび関連するすべてのプロセスを完全に終了します。"""
        self.status_label.config(text="終了中... (Exiting...)")
        self.root.update()
        self.stop_player()
        self.root.destroy()

if __name__ == "__main__":
    root = tk.Tk()
    app = KamakuraFMApp(root)
    root.mainloop()
