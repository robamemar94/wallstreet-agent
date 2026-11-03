"""
Lecciones de inversión (Diario → pestaña «Lecciones»): reglas cortas sacadas de tus errores y aciertos, de la historia o de
otros inversores, con las empresas que las ilustran. Las fijadas forman el decálogo.
- Estado: «hipótesis» (un solo ejemplo, puede ser casualidad) o «confirmada» (varios casos).
- Origen: «error» o «acierto» (también cuenta lo que se evitó); fuente: «mia», «historia» o «inversor».
Las escribes tú. La IA de la revisión trimestral y de la carta anual solo puede PROPONER (`proposed`, fuente «ia»): quedan
pendientes hasta que las aceptes, y hasta entonces no entran en el decálogo ni en sus prompts.
"""
import datetime
from typing import Any, Dict, List, Optional

from app.infrastructure.db.models import DBAsset, DBLesson, DBLessonExample, DBSetting

SOURCES = ("mia", "historia", "inversor", "ia")
ORIGINS = ("error", "acierto")
STATUSES = ("hipotesis", "confirmada")
MAX_TITLE, MAX_BODY, MAX_NOTE = 160, 600, 200
REJECTED_KEY = "lessons_rejected"   # títulos de propuestas de la IA que descartaste (settings): no se vuelven a proponer
_ORDER = (DBLesson.pinned.desc(), (DBLesson.status == "confirmada").desc(), DBLesson.id)


def _now() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def _example(e: DBLessonExample) -> Dict[str, Any]:
    return {"id": e.id, "ticker": e.ticker, "note": e.note or ""}


def _row(l: DBLesson, examples: List[DBLessonExample]) -> Dict[str, Any]:
    return {"id": l.id, "title": l.title, "body": l.body or "", "source": l.source, "source_name": l.source_name or "",
            "origin": l.origin, "status": l.status, "pinned": bool(l.pinned), "proposed": bool(l.proposed), "examples": [_example(e) for e in examples]}


def _choice(value: Optional[str], allowed, label: str, default: str) -> str:
    value = (value or default).strip().lower()
    if value not in allowed:
        raise ValueError(f"{label} no válido")
    return value


def _fields(title: str, body: Optional[str], source: Optional[str], source_name: Optional[str], origin: Optional[str],
            status: Optional[str]) -> Dict[str, Any]:
    title = (title or "").strip()[:MAX_TITLE]
    if not title:
        raise ValueError("La lección está vacía")
    return {"title": title, "body": (body or "").strip()[:MAX_BODY] or None,
            "source": _choice(source, SOURCES, "La fuente", "mia"),
            "source_name": (source_name or "").strip()[:80] or None,
            "origin": _choice(origin, ORIGINS, "El origen", "error"),
            "status": _choice(status, STATUSES, "El estado", "hipotesis")}


def _examples_by_lesson(db, ids=None) -> Dict[int, List[DBLessonExample]]:
    q = db.query(DBLessonExample)
    if ids is not None:
        q = q.filter(DBLessonExample.lesson_id.in_(ids))
    out: Dict[int, List[DBLessonExample]] = {}
    for e in q.order_by(DBLessonExample.id).all():
        out.setdefault(e.lesson_id, []).append(e)
    return out


def all_lessons(db) -> List[Dict[str, Any]]:
    """Todas: el decálogo primero y, dentro de cada grupo, las confirmadas y luego por antigüedad (como en la ficha)."""
    ex = _examples_by_lesson(db)
    rows = db.query(DBLesson).order_by(*_ORDER).all()
    return [_row(l, ex.get(l.id, [])) for l in rows]


def decalogue(db) -> List[Dict[str, str]]:
    """Las lecciones fijadas y aceptadas, cortas, para los prompts de la IA."""
    rows = db.query(DBLesson).filter(DBLesson.pinned.is_(True), DBLesson.proposed.is_(False)).order_by(*_ORDER).all()
    return [{"title": l.title, "why": (l.body or "")[:240], "status": l.status, "origin": l.origin} for l in rows]


def _rejected(db) -> List[str]:
    row = db.get(DBSetting, REJECTED_KEY)
    return [str(x) for x in (row.value if row and isinstance(row.value, list) else [])]


def add_proposals(db, items: Any, limit: int = 2) -> int:
    """Guarda como propuestas (sin aceptar) las lecciones que sugiere la IA. Ignora lo mal formado y lo que ya existe."""
    have = {t.strip().lower() for (t,) in db.query(DBLesson.title).all()} | set(_rejected(db))
    n = 0
    for it in (items if isinstance(items, list) else [])[:limit]:
        if not isinstance(it, dict):
            continue
        try:
            f = _fields(str(it.get("title") or ""), str(it.get("body") or ""), "ia", None, str(it.get("origin") or ""), "hipotesis")
        except ValueError:
            continue
        if f["title"].lower() in have:
            continue
        db.add(DBLesson(**f, pinned=False, proposed=True, created_at=_now()))
        have.add(f["title"].lower())
        n += 1
    if n:
        db.commit()
    return n


def accept(db, lesson_id: int) -> bool:
    l = db.get(DBLesson, lesson_id)
    if not l or not l.proposed:
        return False
    l.proposed, l.updated_at = False, _now()
    db.commit()
    return True


def for_ticker(db, ticker: str) -> List[Dict[str, Any]]:
    """Las lecciones de las que esta empresa es ejemplo (la ficha)."""
    t = ticker.upper()
    ids = [i for (i,) in db.query(DBLessonExample.lesson_id).filter(DBLessonExample.ticker == t).distinct().all()]
    if not ids:
        return []
    ex = _examples_by_lesson(db, ids)
    rows = db.query(DBLesson).filter(DBLesson.id.in_(ids), DBLesson.proposed.is_(False)).order_by(*_ORDER).all()
    out = []
    for l in rows:
        r = _row(l, ex.get(l.id, []))
        r["why"] = next((e["note"] for e in r["examples"] if e["ticker"] == t), "")
        out.append(r)
    return out


def add(db, title: str, body: Optional[str] = None, source: Optional[str] = None, source_name: Optional[str] = None,
        origin: Optional[str] = None, status: Optional[str] = None, pinned: bool = False) -> Dict[str, Any]:
    l = DBLesson(**_fields(title, body, source, source_name, origin, status), pinned=bool(pinned), created_at=_now())
    db.add(l)
    db.commit()
    return _row(l, [])


def update(db, lesson_id: int, title: str, body: Optional[str] = None, source: Optional[str] = None,
           source_name: Optional[str] = None, origin: Optional[str] = None, status: Optional[str] = None,
           pinned: Optional[bool] = None) -> Optional[Dict[str, Any]]:
    l = db.get(DBLesson, lesson_id)
    if not l:
        return None
    for k, v in _fields(title, body, source, source_name, origin, status).items():
        setattr(l, k, v)
    if pinned is not None:
        l.pinned = bool(pinned)
    l.updated_at = _now()
    db.commit()
    return _row(l, _examples_by_lesson(db, [l.id]).get(l.id, []))


def delete(db, lesson_id: int) -> bool:
    l = db.get(DBLesson, lesson_id)
    if not l:
        return False
    if l.proposed:                                    # descartar una propuesta: la IA no vuelve a sugerir esa misma
        title = l.title.strip().lower()
        row = db.get(DBSetting, REJECTED_KEY)
        if row:
            row.value = sorted(set(_rejected(db)) | {title})
        else:
            db.add(DBSetting(key=REJECTED_KEY, value=[title]))
    db.query(DBLessonExample).filter(DBLessonExample.lesson_id == lesson_id).delete()   # SQLite no aplica el CASCADE sin PRAGMA
    db.delete(l)
    db.commit()
    return True


def add_example(db, lesson_id: int, ticker: str, note: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Añade una empresa de ejemplo (si ya estaba, solo actualiza su nota)."""
    if not db.get(DBLesson, lesson_id):
        return None
    t = (ticker or "").strip().upper()
    if not t:
        raise ValueError("Falta la empresa")
    if not db.get(DBAsset, t):
        raise ValueError(f"{t} no está en la base: ábrela primero o escribe su ticker completo (p. ej. RMS.PA)")
    e = db.query(DBLessonExample).filter(DBLessonExample.lesson_id == lesson_id, DBLessonExample.ticker == t).first()
    if not e:
        e = DBLessonExample(lesson_id=lesson_id, ticker=t, created_at=_now())
        db.add(e)
    e.note = (note or "").strip()[:MAX_NOTE] or None
    db.commit()
    return _example(e)


def delete_example(db, example_id: int) -> bool:
    e = db.get(DBLessonExample, example_id)
    if not e:
        return False
    db.delete(e)
    db.commit()
    return True
