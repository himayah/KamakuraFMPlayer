"""
KamakuraFM Player Core Logic
Playwrightを利用して鎌倉FMのラジオストリームをバックグラウンドで再生するモジュールです。
"""
import json
import logging
import os
import sys
import time
from typing import Any, Dict

from playwright.sync_api import sync_playwright, Error as PlaywrightError

# ロガーの初期化
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

def load_config() -> Dict[str, Any]:
    """
    設定ファイル (config.json) を読み込みます。

    Returns:
        Dict[str, Any]: 読み込んだ設定情報の辞書。ファイルが存在しないか
                        パースに失敗した場合は空の辞書を返します。
    """
    config_path = os.path.join(os.path.dirname(__file__), "config.json")
    try:
        with open(config_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        logger.warning(f"設定ファイルが見つかりません。デフォルト値を使用します: {config_path}")
        return {}
    except json.JSONDecodeError as e:
        logger.error(f"設定ファイルのパースに失敗しました: {e}")
        return {}

def run_player() -> None:
    """
    プレイヤーのメインループを実行します。

    Playwrightを起動し、指定されたURLのメディア(ラジオ)を再生・監視します。
    クラッシュや再生停止が発生した場合は、自動的に再起動または復旧を試みます。
    """
    config: Dict[str, Any] = load_config()
    target_url: str = config.get("url", "https://www.jcbasimul.com/kamakurafm/rawplayer")
    headless: bool = config.get("headless", True)
    check_interval: int = config.get("check_interval_sec", 10)
    restart_delay: int = config.get("restart_delay_sec", 5)
    selector: str = config.get("play_button_selector", "button.MuiIconButton-root")

    # 全体の監視ループ（クラッシュ時は一定時間後に再起動）
    while True:
        try:
            logger.info("Playwrightを起動しています...")
            # コンテキストマネージャを使用してリソースの確実な解放を行う
            with sync_playwright() as p:
                # OSに応じたブラウザ設定
                browser_args = {
                    "headless": headless,
                    "ignore_default_args": ["--mute-audio"],
                    "args": ["--autoplay-policy=no-user-gesture-required", "--allow-running-insecure-content"]
                }
                
                # Windowsの場合のみ、音ミュート回避のためにmsedgeを明示的利用
                # Mac/Linuxの場合は標準のChromiumを使用（msedgeが存在しないため）
                if sys.platform == "win32":
                    browser_args["channel"] = "msedge"

                browser = p.chromium.launch(**browser_args)
                context = browser.new_context()
                page = context.new_page()
                
                logger.info(f"{target_url} へナビゲート中...")
                try:
                    # DOMの読み込み完了まで待機し、無駄なリソースロードによるタイムアウトを許容する
                    page.goto(target_url, wait_until="domcontentloaded", timeout=30000)
                except PlaywrightError as e:
                    logger.warning(f"ページのロード中にタイムアウトまたはエラーが発生しました: {e}")
                    
                # ページロード後、React等がレンダリングするのを少し待機
                page.wait_for_timeout(3000)

                # 指定した再生ボタンが画面上に表示されるまで待機する
                try:
                    page.wait_for_selector(selector, state="visible", timeout=10000)
                    # 再生状態を判定（SVGパスがPauseアイコンかPlayアイコンか）
                    # Pauseアイコン: "M6 19h4V5H6v14zm8-14v14h4V5h-4z"
                    # Playアイコン: "M8 5v14l11-7z"
                    path_d = page.locator(f"{selector} svg path").first.get_attribute("d", timeout=2000)
                    if path_d == "M6 19h4V5H6v14zm8-14v14h4V5h-4z":
                        logger.info("自動再生が既に開始されています。")
                    else:
                        page.locator(selector).first.click(timeout=3000)
                        logger.info("再生ボタンをクリックしました。")
                except PlaywrightError as e:
                    logger.warning(f"再生ボタンの待機またはクリック処理でエラーが発生しました: {e}")

                # 音声再生の死活監視ループ
                while True:
                    time.sleep(check_interval)
                    try:
                        # SVGアイコンのパスを取得して再生中か判定（KamakuraFMはWebAudio使用のため標準のaudioタグチェック不可）
                        try:
                            path_d = page.locator(f"{selector} svg path").first.get_attribute("d", timeout=2000)
                            is_playing = (path_d == "M6 19h4V5H6v14zm8-14v14h4V5h-4z")
                        except Exception:
                            is_playing = False
                        
                        if not is_playing:
                            logger.info("メディアが再生されていません。復旧を試みます...")
                            
                            # ボタンを再度クリックを試みる
                            try:
                                page.locator(selector).first.click(timeout=3000)
                                logger.info("復旧のため再生ボタンを再クリックしました。")
                            except Exception:
                                pass

                            time.sleep(3)
                            # 復旧できたか再検証
                            try:
                                path_d2 = page.locator(f"{selector} svg path").first.get_attribute("d", timeout=2000)
                                is_playing2 = (path_d2 == "M6 19h4V5H6v14zm8-14v14h4V5h-4z")
                            except Exception:
                                is_playing2 = False
                            
                            if not is_playing2:
                                logger.error("復旧に失敗しました。ブラウザコンテキストを再起動します。")
                                break # 内部ループを抜けてブラウザを再起動
                    except PlaywrightError as e:
                        # ブラウザが外部から閉じられた（プロセス終了など）場合は監視ループを抜ける
                        logger.info("ブラウザコンテキストが閉じられました。監視を終了します。")
                        break
                    except Exception as e:
                        logger.error(f"監視ループ内で予期せぬエラーが発生しました: {e}")
                        break

        except KeyboardInterrupt:
            # ユーザーによる中断（Ctrl+Cなど）
            logger.info("ユーザーによって処理が中断されました。")
            break
        except Exception as e:
            logger.error(f"再生エンジンで重大なエラーが発生しました: {e}")
            
        logger.info(f"{restart_delay} 秒後に再起動します...")
        time.sleep(restart_delay)

if __name__ == "__main__":
    run_player()
