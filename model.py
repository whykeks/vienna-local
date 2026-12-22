"""Local CLIP image/text embedding and ranking. No remote inference."""
import hashlib
import threading
from pathlib import Path
from vienna import MODEL, ranked

class Predictor:
    def __init__(self, rows, cache):
        self.rows=rows
        self.cache=Path(cache)
        self.lock=threading.Lock()
        self.model=None
        self.index={}
    def _load(self):
        import torch
        from PIL import ImageOps
        from transformers import CLIPConfig, CLIPModel, CLIPProcessor
        from huggingface_hub import hf_hub_download
        from safetensors.torch import load_file
        self.torch=torch
        self.device="cuda" if torch.cuda.is_available() else "cpu"
        if self.device=="cpu":
            torch.set_num_threads(min(torch.get_num_threads(), 6))
        main="3d74acf9a28c67741b2f4f2ea7635f0aaf6f0268"
        converted="c237dc49a33fc61debc9276459120b7eac67e7ef"
        self.pad=ImageOps.pad
        self.processor=CLIPProcessor.from_pretrained(MODEL,revision=main,use_fast=False)
        config=CLIPConfig.from_pretrained(MODEL,revision=main)
        weights=hf_hub_download(MODEL,"model.safetensors",revision=converted)
        self.model=CLIPModel.from_pretrained(None,config=config,state_dict=load_file(weights)).to(self.device).eval()
    def _prompts(self,r):
        title=r["title"].lower().strip(".")
        simple=f"a trademark logo depicting {title}"
        if len(r["path"]) == 1:
            return [simple,simple]
        context=r["path"][-2].lower().strip(".")
        return [simple,f"a graphic symbol of {title}, related to {context}"]
    def _texts(self, level):
        import numpy as np
        import torch.nn.functional as F
        rows=[r for r in self.rows if r["level"]==level]
        prompts=[p for r in rows for p in self._prompts(r)]
        key=hashlib.sha256(repr((MODEL,prompts)).encode()).hexdigest()[:16]
        self.cache.mkdir(parents=True,exist_ok=True)
        path=self.cache/f"embeddings-{key}.npy"
        if path.exists():
            try:
                matrix=np.load(path,allow_pickle=False)
                if matrix.shape==(len(rows),self.model.config.projection_dim) and np.isfinite(matrix).all():
                    return rows,self.torch.from_numpy(matrix).to(self.device)
            except (OSError,ValueError):
                pass
        out=[]
        for i in range(0,len(prompts),64):
            if i % 1024 == 0:
                print(f"Building {level} index: {i}/{len(prompts)}",flush=True)
            inputs=self.processor(text=prompts[i:i+64],return_tensors="pt",padding=True,
                                  truncation=True,max_length=77).to(self.device)
            vector=self.model.get_text_features(**inputs)
            vector=getattr(vector,"pooler_output",vector)
            out.append(F.normalize(vector.float(),dim=-1))
        matrix=F.normalize(self.torch.cat(out).reshape(len(rows),2,-1).mean(1),dim=-1)
        tmp=path.with_suffix(".tmp")
        with tmp.open("wb") as file:
            np.save(file,matrix.cpu().numpy(),allow_pickle=False)
        tmp.replace(path)
        return rows,matrix
    def __call__(self,image,level,top):
        with self.lock:
            if self.model is None:
                self._load()
            import torch.nn.functional as F
            with self.torch.inference_mode():
                if level not in self.index:
                    self.index[level]=self._texts(level)
                rows,matrix=self.index[level]
                image=self.pad(image,(224,224),color="white")
                inp=self.processor(images=image,return_tensors="pt").to(self.device)
                vec=self.model.get_image_features(**inp)
                vec=getattr(vec,"pooler_output",vec)
                vec=F.normalize(vec.float(),dim=-1)
                scores=(matrix @ vec[0]).cpu().tolist()
                return ranked(rows,scores,top)
