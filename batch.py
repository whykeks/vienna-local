"""Server-owned batch jobs for a folder selected on this PC."""
import json
import logging
import os
import subprocess
import sys
import tempfile
import threading
from collections import Counter
from pathlib import Path

from qwen import QwenError
from vienna import MAX_BYTES

IMAGE_EXTENSIONS={".jpg",".jpeg",".png",".webp",".bmp",".gif",".tif",".tiff",".ico"}
ACTIVE_STATES={"choosing","scanning","running","stopping"}


def choose_folder():
    # Keep Tk and its native dialog on the main thread of a short-lived process.
    result=subprocess.run([sys.executable,"-B",str(Path(__file__).resolve())],
                          capture_output=True,encoding="utf-8",check=True)
    folder=json.loads(result.stdout)
    return Path(folder) if folder else None


def folder_dialog():
    import tkinter
    from tkinter import filedialog

    root=tkinter.Tk()
    try:
        root.withdraw()
        root.attributes("-topmost",True)
        folder=filedialog.askdirectory(parent=root,title="Vienna Local — папка для классификации",mustexist=True)
        return folder
    finally:
        root.destroy()


def image_files(folder):
    def fail(error):
        raise error
    for directory,dirs,files in os.walk(folder,onerror=fail):
        parent=Path(directory)
        dirs[:]=sorted(name for name in dirs if not (parent/name).is_junction()
                       and not (parent/name).is_symlink())
        for name in sorted(files):
            path=parent/name
            if (path.suffix.lower() in IMAGE_EXTENSIONS and not name.startswith("._")
                    and not path.is_symlink() and path.is_file()):
                yield path


def save_result(path,result):
    temp=None
    try:
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=path.parent,
                                         suffix=".tmp",delete=False) as handle:
            temp=Path(handle.name)
            json.dump(result,handle,ensure_ascii=False,allow_nan=False,indent=2)
            handle.write("\n")
        if os.name=="nt":
            temp.rename(path)
        else:
            os.link(temp,path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


class Batch:
    def __init__(self,classify):
        self.classify=classify
        self.lock=threading.Lock()
        self.cancelled=threading.Event()
        self.progress={"state":"idle"}

    def status(self):
        with self.lock:
            return dict(self.progress)

    def update(self,**changes):
        with self.lock:
            self.progress.update(changes)

    def start(self,level,top):
        with self.lock:
            if self.progress["state"] in ACTIVE_STATES:
                return False
            self.cancelled.clear()
            self.progress=dict(state="choosing",total=0,done=0,saved=0,skipped=0,failed=0)
        threading.Thread(target=self.run,args=(level,top),daemon=True).start()
        return True

    def stop(self):
        with self.lock:
            if self.progress["state"] in {"scanning","running","stopping"}:
                self.cancelled.set()
                self.progress["state"]="stopping"

    def run(self,level,top):
        try:
            self.process(level,top)
        except (OSError,QwenError) as error:
            self.update(state="error",error=str(error),current="")
        except Exception:
            logging.exception("Background classification failed")
            self.update(state="error",error="Ошибка фоновой классификации. Подробности в журнале Vienna Local.",
                        current="")

    def process(self,level,top):
        folder=choose_folder()
        if folder is None:
            self.update(state="cancelled")
            return
        self.update(state="scanning",folder=str(folder))
        files=[]
        for path in image_files(folder):
            if self.cancelled.is_set():
                self.update(state="cancelled")
                return
            files.append(path)
        names=Counter(path.with_suffix(".json").as_posix().casefold() for path in files)
        counts=dict(done=0,saved=0,skipped=0,failed=0)
        self.update(state="running",total=len(files))
        for path in files:
            if self.cancelled.is_set():
                break
            relative=path.relative_to(folder).as_posix()
            self.update(current=relative)
            output=path.with_suffix(".json")
            if names[output.as_posix().casefold()]>1:
                output=path.with_name(path.name+".json")
            try:
                if output.exists():
                    counts["skipped"]+=1
                else:
                    with path.open("rb") as handle:
                        data=handle.read(MAX_BYTES+1)
                    result=self.classify(data,level,top)
                    save_result(output,{"file":relative,"level":level,"top_k":top,**result})
                    counts["saved"]+=1
            except FileExistsError:
                counts["skipped"]+=1
            except (OSError,ValueError) as error:
                counts["failed"]+=1
                self.update(last_error=f"{relative}: {error}")
            counts["done"]+=1
            self.update(**counts)
        self.update(state="cancelled" if self.cancelled.is_set() else "complete",current="")


if __name__=="__main__":
    print(json.dumps(folder_dialog(),ensure_ascii=True))
