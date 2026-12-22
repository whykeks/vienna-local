"""Taxonomy, validated image input and ranked candidate output."""
import io
import xml.etree.ElementTree as ET
from PIL import Image, ImageOps

MODEL = "openai/clip-vit-base-patch32"
MAX_BYTES = 30 * 1024 * 1024
MAX_PIXELS = 30_000_000
LEVELS = {"category", "division", "section"}

def flat(value):
    return " ".join((value or "").split())

def full_text(element):
    return flat("".join(element.itertext()))

def taxonomy(source):
    raw = source.read_bytes()
    if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
        raise ValueError("DTD не поддерживается.")
    root = ET.fromstring(raw)
    if root.tag != "index":
        raise ValueError("Ожидается <index>.")
    rows = {}
    def add(node, parent, level, auxiliary=False, scopes=()):
        chunk = str(int(node.attrib["id"]))
        code = f"{parent}.{chunk}" if parent else chunk
        title = flat(node.get("text") or node.text)
        if not title or code in rows:
            raise ValueError(f"Дублированный или пустой код: {code}")
        row = dict(code=code, title=title, level=level, parent=parent,
                   auxiliary=auxiliary, applies_to=list(scopes),
                   path=([*rows[parent]["path"],title] if parent else [title]),
                   notes=[full_text(n) for n in [*node.findall("note"),*node.findall("notes/note")]])
        rows[code] = row
        return code
    for cat in root.findall("category"):
        catcode = add(cat, None, "category")
        for div in cat.findall("division"):
            divcode = add(div, catcode, "division")
            principal = set()
            for sec in div.findall("section"):
                principal.add(add(sec, divcode, "section"))
            for group in div.findall("auxiliaries"):
                scopes = []
                for item in group:
                    if item.tag == "head":
                        scopes = [full_text(ref) for ref in item.findall("ref")]
                        scopes = [ref for ref in scopes if ref in principal]
                    elif item.tag == "auxiliary":
                        add(item, divcode, "section", True, scopes)
    if not rows:
        raise ValueError("Классы не найдены.")
    return list(rows.values())

def ranked(rows, scores, top):
    hits = sorted(zip(scores,rows,strict=True),key=lambda p:(-float(p[0]),p[1]["code"]))
    return [{**row,"rank":i,"score":round(float(score),6)} for i,(score,row) in enumerate(hits[:top],1)]

def analyze(data, level, top, predict):
    if level not in LEVELS or not isinstance(top,int) or not 1 <= top <= 30:
        raise ValueError("Некорректный уровень или число кодов (1–30).")
    if len(data)>MAX_BYTES:
        raise ValueError("Файл больше 30 МБ.")
    try:
        with Image.open(io.BytesIO(data),formats=["JPEG","PNG","WEBP","GIF","BMP","TIFF","ICO"]) as original:
            if original.width*original.height > MAX_PIXELS:
                raise ValueError("Изображение больше 30 мегапикселей.")
            original.seek(0)
            image=ImageOps.exif_transpose(original).convert("RGBA")
            width,height=image.size
            image.thumbnail((1024,1024),Image.Resampling.LANCZOS)
            bg=Image.new("RGBA",image.size,"white")
            bg.alpha_composite(image)
            image=bg.convert("RGB")
    except (OSError,SyntaxError,Image.DecompressionBombError) as error:
        raise ValueError("Не удалось прочитать изображение. Проверьте формат и целостность файла.") from error
    result=predict(image,level,top)
    if not isinstance(result,dict):
        result={"classes":result}
    return {"width":width,"height":height,**result}
