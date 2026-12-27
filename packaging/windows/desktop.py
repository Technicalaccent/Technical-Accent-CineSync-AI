import sys,os,ctypes
from pathlib import Path
base=Path(__file__).resolve().parent
state=Path(os.environ["LOCALAPPDATA"])/"Technical Accent"/"CineSync AI v2"
state.mkdir(parents=True,exist_ok=True)
os.chdir(state)
deps=Path(sys.executable).resolve().parents[1]
qt_dlls=os.add_dll_directory(str(deps/"python/Lib/site-packages/PySide6"))
win=Path(os.environ["SystemRoot"])
os.environ["PATH"]=os.pathsep.join(map(str,(deps/"bin",deps/"python",win/"System32",win)))
for key in ("QT_PLUGIN_PATH","QT_QPA_PLATFORM_PLUGIN_PATH","PYTHONPATH","PYTHONHOME"):
    os.environ.pop(key,None)
os.environ["NUMBA_CACHE_DIR"]=str(state/"numba")
if sys.stdout is None: sys.stdout=sys.stderr=open(os.devnull,"w")
def start():
    import main
    from src import learned
    from src import music_features
    music_features.STATE_DIR=state
    learned.ROOT=state/".cache"
    main.PROJECT_ROOT=str(state)
    if sys.argv[1:]==["--register-models"]:
        import register_learned
        register_learned.register()
        return 0
    return main.main()
if __name__=="__main__":
    try: sys.exit(start())
    except Exception as exc:
        if sys.argv[1:]: raise
        ctypes.windll.user32.MessageBoxW(None,str(exc)+"\nPlease check the installation guide.","Technical Accent - CineSync AI",16)
        sys.exit(1)


