"""Room-name vocabulary shared by cluster ranking (Phase 1) and room typing (Phase 2).

Keys are the app's room types (what SceneCanvas/MaterialSelector display);
values are lowercase words/prefixes seen in CAD labels, including the Spanish
and Indian-English terms found in the Phase 0 samples.
"""
ROOM_WORDS = {
    "bedroom": ["bed", "bedroom", "guest room", "dormitorio", "recamara", "habitacion"],
    "living_room": ["living", "drawing room", "family", "lounge", "hall", "sala", "estar", "sit out", "sit-out", "seating room", "multi purpose", "multipurpose"],
    "kitchen": ["kitchen", "kit.", "cocina", "pantry"],
    "dining": ["dining", "dinning", "comedor"],
    "bath": ["bath", "toilet", "wc", "w.c", "wash", "shower", "powder", "bano", "baño", "aseo", "sanitario"],
    "closet": ["closet", "wardrobe", "dress", "vestidor"],
    "storage": ["store", "storage", "utility", "laundry", "lavanderia", "deposito", "bodega"],
    "office": ["study", "office", "estudio", "library"],
    "garage": ["garage", "parking", "car porch", "cochera", "garaje"],
    "outdoor": ["balcony", "terrace", "porch", "verandah", "veranda", "deck", "patio", "terraza", "balcon", "gazebo", "bbq"],
    "entry": ["entrance", "entry", "foyer", "lobby", "passage", "corridor", "vestibule", "pasillo", "recibidor", "arrival"],
    "pooja": ["pooja", "puja", "prayer", "mandir"],
}

def _unspace(text):
    """'S H O W E R' (letter-spaced lettering) -> 'SHOWER'; other text unchanged."""
    out, run = [], []
    for tok in text.split():
        if len(tok) == 1 and tok.isalpha():
            run.append(tok)
            continue
        if run:
            out.append("".join(run) if len(run) >= 4 else " ".join(run))
            run = []
        out.append(tok)
    if run:
        out.append("".join(run) if len(run) >= 4 else " ".join(run))
    return " ".join(out)


def room_type_for(text):
    """Map a CAD label ('BED ROOM - 3 12'-3\"X14'-0\"', 'SALA FAMILIAR') to an
    app room type, or None if it doesn't look like a room name."""
    t = " " + " ".join(_unspace(text).lower().replace("_", " ").split()) + " "
    if any(f" {w} " in t for w in _NOT_HERE) or t.endswith(_NOT_FLOOR):    # "ROOF OVER GARAGE", "PORCH ROOF"
        return None
    t = t.replace("bed room", "bedroom").replace("living room", "living").replace("dining room", "dining")
    for room_type, words in ROOM_WORDS.items():
        for w in words:
            if f" {w}" in t:
                return room_type
    return "bedroom" if " master" in t else None           # but not "MASTER WASHROOM"


_NOT_HERE = ("over", "below", "above")                     # the room named is on another floor
_NOT_FLOOR = (" roof ", " ceiling ")                       # but "ROOF TERRACE" is a place
_FURNITURE = ("wardrobe", "dresser", "cupboard", "cabinet")


def names_furniture(text):
    """'WARDROBE', 'DRESSER': printed inside a room, but not its name."""
    t = _unspace(text).lower()
    return any(w in t for w in _FURNITURE)


def looks_like_room_label(text):
    return len(text) <= 60 and room_type_for(text) is not None
