"""Loopback HTTP entry point."""
import argparse
import hashlib
import json
import logging
import os
import secrets
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

from vienna import analyze, taxonomy, MODEL, MAX_BYTES, LEVELS
from batch import Batch
from model import Predictor
from qwen import Qwen, QwenError, QWEN_MODEL, REVIEW_MODEL

BASE=Path(__file__).resolve().parent
os.environ.setdefault("HF_HOME",str(BASE/"cache"/"huggingface"))
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY","1")

def make_server(port=8765, predictor=None, qwen_predictor=None):
    xml=BASE/"full.xml"
    rows=taxonomy(xml)
    digest=hashlib.sha256(xml.read_bytes()).hexdigest()
    predictors={"clip":predictor or Predictor(rows,BASE/"cache"),
                "qwen":qwen_predictor or Qwen(rows,review=True).analyze}
    model_info={
        "clip":{"id":MODEL,"name":"CLIP ViT-B/32","score_type":"clip_cosine_similarity"},
        "qwen":{"id":QWEN_MODEL,"name":"Gemma 4 12B + Qwen3-VL 8B","review_model":REVIEW_MODEL,"score_type":None},
    }
    model_lock=threading.Lock()

    def classify(data,level,top,engine="qwen"):
        with model_lock:
            started=time.perf_counter()
            result=analyze(data,level,top,predictors[engine])
            return {**result,**model_info[engine],"elapsed_ms":round((time.perf_counter()-started)*1000)}

    batch=Batch(classify)
    token=secrets.token_urlsafe(27)
    assets={
        "/":("index.html","text/html; charset=utf-8"),
        "/app.js":("app.js","text/javascript; charset=utf-8"),
        "/style.css":("style.css","text/css; charset=utf-8"),
        "/taxonomy.json":("taxonomy.json","application/json; charset=utf-8"),
    }
    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(1800)
        def allowed_host(self):
            p=self.server.server_port
            return self.headers.get("Host") in (f"127.0.0.1:{p}",f"localhost:{p}")
        def reply(self,status,data,mime="application/json; charset=utf-8"):
            if not isinstance(data,bytes):
                data=json.dumps(data,ensure_ascii=False,allow_nan=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type",mime)
            self.send_header("Content-Length",str(len(data)))
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Cross-Origin-Resource-Policy","same-origin")
            self.send_header("Content-Security-Policy","default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
            self.end_headers()
            self.wfile.write(data)
        def do_GET(self):
            if not self.allowed_host():
                return self.reply(403,{"error":"Недопустимый адрес."})
            p=urlsplit(self.path).path
            if p=="/api/batch":
                if not self.authorized():
                    return self.reply(403,{"error":"Откройте страницу локального сервиса заново."})
                return self.reply(200,batch.status())
            if p=="/api/info":
                return self.reply(200,{"models":model_info,"source":"full.xml","sha256":digest,"entries":len(rows)})
            if p not in assets:
                return self.reply(404,{"error":"Страница не найдена."})
            name,mime=assets[p]
            if p=="/taxonomy.json":
                return self.reply(200,{"source":"full.xml","sha256":digest,"entries":rows})
            data=(BASE/name).read_bytes()
            if p=="/":
                data=data.replace(b"__LOCAL_TOKEN__",token.encode("ascii"))
            return self.reply(200,data,mime)
        def authorized(self):
            port=self.server.server_port
            origin=self.headers.get("Origin")
            supplied=self.headers.get("X-Vienna-Token","").encode("utf-8")
            return (self.allowed_host() and origin in (None,f"http://127.0.0.1:{port}",f"http://localhost:{port}")
                    and secrets.compare_digest(supplied,token.encode("ascii")))

        def do_POST(self):
            if not self.authorized():
                return self.reply(403,{"error":"Откройте страницу локального сервиса заново."})
            request=urlsplit(self.path)
            if request.path=="/api/batch/start":
                params=parse_qs(request.query)
                level=params.get("level",["section"])[0]
                try:
                    top=int(params.get("top",["8"])[0])
                    if level not in LEVELS or not 1<=top<=30:
                        raise ValueError
                except ValueError:
                    return self.reply(400,{"error":"Некорректный уровень или число кодов (1–30)."})
                if not batch.start(level,top):
                    return self.reply(409,{"error":"Фоновая обработка уже запущена."})
                return self.reply(202,batch.status())
            if request.path=="/api/batch/stop":
                batch.stop()
                return self.reply(200,batch.status())
            if request.path!="/api/classify":
                return self.reply(404,{"error":"Маршрут не найден."})
            if self.headers.get("Content-Type")!="application/octet-stream":
                return self.reply(415,{"error":"Некорректный формат запроса."})
            try:
                params=parse_qs(request.query)
                length=int(self.headers.get("Content-Length","0"))
                engine=params.get('model',['clip'])[0]
                top=int(params.get("top",["8"])[0])
            except ValueError:
                return self.reply(400,{"error":"Некорректные параметры запроса."})
            if engine not in predictors:
                return self.reply(400,{"error":"Неизвестная модель."})
            if not 0<length<=MAX_BYTES:
                return self.reply(413,{"error":"Файл пустой или больше 30 МБ."})
            data=self.rfile.read(length)
            if len(data)!=length:
                return self.reply(400,{"error":"Файл передан не полностью."})
            try:
                return self.reply(200,classify(data,params.get("level",["section"])[0],top,engine))
            except ValueError as error:
                return self.reply(422,{"error":str(error)})
            except QwenError as error:
                return self.reply(503,{"error":str(error)})
            except Exception:
                logging.exception("Model inference failed")
                return self.reply(503,{"error":"Модель не запустилась. Посмотрите журнал в окне запуска; при первом запуске нужны интернет и свободное место."})
    return ThreadingHTTPServer(("127.0.0.1",port),Handler)

if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--port",default=8765,type=int)
    ap.add_argument("--no-browser",action="store_true")
    ap.add_argument("--prepare",action="store_true",help="Download and check model weights")
    args=ap.parse_args()
    if args.prepare:
        p=Predictor(taxonomy(BASE/"full.xml"),BASE/"cache")
        p._load()
        print("Model weights ready.")
    else:
        with make_server(args.port) as httpd:
            url=f"http://127.0.0.1:{httpd.server_port}"
            print(url,flush=True)
            if not args.no_browser:
                threading.Timer(.5,webbrowser.open,args=(url,)).start()
            try:
                httpd.serve_forever()
            except KeyboardInterrupt:
                pass
