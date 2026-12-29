"""Twelve ways drawing offices set out a plan. Each drawing gets one; build.py draws it that way.

layers   what each kind of line is called (missing kinds go on "0")
unit     the drawing's unit; header = what the file claims (None: not set, "wrong": a wrong unit)
walls    "outline" closed polylines, "lines" separate lines, "boxes" every wall its own pair of lines, corners not cleaned
hatch    None, "SOLID" or a pattern name
door     "panel" (leaf as a thin box), "leaf" (one line), "half" (leaf open 45 degrees); block = as a block reference
window   lines across the opening (3 or 4); sill = the frame sticks out of the wall
mess     share of wall lines broken in two or drawn twice, plus a few stray lines
"""
MM, IN, M = "mm", "in", "m"


def style(name, layers, unit=MM, header=True, walls="outline", hatch=None, door="panel", block=False, window=3, sill=False, dims="chain",
          te=0.23, ti=0.115, columns=False, frame=True, mess=0.0, furn_blocks=False, text="ft", version="R2010", turn=0, mirror=False):
    return dict(locals())


def L(wall, door, window, furn, text, dim, **more):
    return {"wall": wall, "door": door, "window": window, "furn": furn, "text": text, "dim": dim, **more}


STYLES = [
    style("aia", L("A-WALL", "A-DOOR", "A-GLAZ", "A-FURN", "A-ANNO-TEXT", "A-ANNO-DIMS", hatch="A-WALL-PATT", rail="A-FLOR-HRAL", stair="A-FLOR-STRS",
                   sanitary="A-FLOR-PFIX", site="C-PROP"), text="m", hatch="SOLID", window=4),
    style("plain_caps", L("WALL", "DOOR", "WINDOW", "FURNITURE", "TEXT", "DIM", hatch="HATCH", rail="RAILING", stair="STAIR", column="COLUMN", site="PLOT"),
          unit=IN, columns=True, hatch="ANSI31", block=True),
    style("brick", L("BRICK WORK", "DR", "WIN", "FUR", "ROOM NAME", "DIMENSION", rail="PARAPET", stair="STEP", sanitary="SANITARY FIX", site="BOUNDARY"),
          unit=IN, walls="lines", door="leaf", sill=True, furn_blocks=True),
    style("all_on_zero", {}, walls="lines", door="leaf", frame=False, dims=None),
    style("numbered", L("Layer1", "Layer3", "Layer3", "Layer5", "Layer2", "Layer4", hatch="Layer6"), unit=IN, header=None, walls="boxes", window=4,
          turn=1, mess=0.08),
    style("nine_inch", L("WALL 9 INCH", "DOORS", "WINDOWS", "INTERIOR", "NAMES", "DIMS", wall_thin="WALL 4.5 INCH", rail="RAILING", stair="STAIRCASE",
                         column="RCC", site="PLOT LINE"), columns=True, block=True, sill=True, mirror=True),
    style("metres", L("Walls", "Doors", "Windows", "Furniture", "Annotation", "Dimensions", hatch="Wall hatch", rail="Handrail", stair="Stairs"),
          unit=M, text="m", door="half", te=0.3, ti=0.1, hatch="ANSI31"),
    style("joined", L("CIVIL", "WOODWORK", "WOODWORK", "LOOSE FURNITURE", "WRITING", "MEASUREMENT", rail="MS RAILING", stair="CIVIL"), walls="boxes",
          hatch="SOLID", door="panel", mess=0.05, turn=2),
    style("wrong_units", L("wall", "door", "window", "furniture", "text", "dim", stair="stair", rail="rail"), unit=MM, header="wrong", version="R2000",
          window=4, te=0.2, ti=0.1),
    style("western", L("A-WALL-FULL", "A-DOOR-PANL", "A-GLAZ-SILL", "I-FURN", "A-AREA-IDEN", "A-DIMS", hatch="A-WALL-FILL", sanitary="P-FIXT",
                       rail="A-DECK", wall_thin="A-WALL-PRTN"), text="m", te=0.25, ti=0.12, hatch="SOLID", block=True, furn_blocks=True, version="R2018"),
    style("office", L("PARTITION", "Door", "Glazing", "Office Furniture", "Text", "Dim", hatch="Hatch", column="Column"), unit=MM, columns=True,
          text="m", te=0.23, ti=0.1, window=4),
    style("busy", L("WALLS", "DOOR", "DOOR", "BLOCKS", "0", "0", rail="0", stair="0"), unit=IN, walls="lines", door="half", sill=True, mess=0.1,
          turn=3, mirror=True),
]
