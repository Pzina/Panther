"""Lancement : python -m pantherclip"""
import argparse
import logging
import threading
import webbrowser


def main() -> None:
    ap = argparse.ArgumentParser(prog="pantherclip", description="Panther Clip, clips courts depuis vos vidéos longues.")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--sans-navigateur", action="store_true", help="ne pas ouvrir le navigateur")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    import uvicorn

    url = f"http://127.0.0.1:{a.port}"
    print(f"\n  Panther Clip est prêt : {url}\n  Laissez cette fenêtre ouverte. Ctrl+C pour quitter.\n")
    if not a.sans_navigateur:
        threading.Timer(1.5, webbrowser.open, [url]).start()
    uvicorn.run("pantherclip.server:app", host="127.0.0.1", port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
