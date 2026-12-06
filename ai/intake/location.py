"""Location: the place words → `x_km, y_km` on the local grid (km, x east, y north, post at `kb_params` post_x_km, post_y_km).

`read` takes the numbers out of the place words (grid coordinates, or a distance and a direction): the model only
copies the words, so no number is the model's own. Words with a distance or a direction that `read` cannot place
are not a place: the caller asks. `locate` resolves a validated place, in this order:

1. grid coordinates ("grid 4.2 6.1")                         → source `message`
2. a landmark, plus an offset ("2 km north of the tower")      → source `landmark`
   the post itself only with an offset ("3 km east of base")   → source `message`
3. a place we cannot find ("behind the old barn"), or two      → `needs_clarification`, never an old place
4. no place at all: the sender's last place, if recent enough  → source `last_place`
5. else                                                        → `needs_clarification`: "Where are you?"
"""

import math
import re
from dataclasses import dataclass

from text_to_num import alpha2digit

from intake.extract import Extraction

DIAGONAL = 1 / math.sqrt(2)
STEPS = {"N": (0, 1), "NE": (DIAGONAL, DIAGONAL), "E": (1, 0), "SE": (DIAGONAL, -DIAGONAL),
         "S": (0, -1), "SW": (-DIAGONAL, -DIAGONAL), "W": (-1, 0), "NW": (-DIAGONAL, DIAGONAL)}  # fmt: skip
COMPASS = re.compile(
    r"\b(north|south)[\s-]?(east|west)\b|\b(north|south|east|west)\b|(?<!')\b(ne|nw|se|sw|n|s|e|w)\b"  # not "tower's"
)
SIGNED = re.compile(r"(?:(?<![\w.])-|\bminus\s+)?\d+(?:\.\d+)?")
LABELLED = re.compile(r"\b([xy])\s*[:=]?\s*((?:-|minus\s+)?\d+(?:\.\d+)?)")
METRES = re.compile(r"\d\s*(?:m|met(?:re|er)s?)\b")
KM = re.compile(r"\d\s*(?:km|kms|kilomet(?:re|er)s?|klicks?)\b")
GRID = re.compile(r"\bgrid\b|\b[xy]\s*[:=]?\s*-?\d")
POST = {"post", "base", "the post", "the base", "our post", "the drone post"}
WHERE = "Where are you? Send grid x y in km."


@dataclass(frozen=True)
class Place:
    x_km: float
    y_km: float
    source: str  # message · landmark · last_place


def norm(text: str) -> str:
    return " ".join(text.lower().split())


def without_the(text: str) -> str:
    return text.removeprefix("the ")


def numbers(quote: str) -> list[float]:
    """The numbers in a quote, in order, with their sign: "grid -2 3.5" → [-2.0, 3.5]; words are read too."""
    text = alpha2digit(norm(quote), "en", threshold=0)
    return [float(n.replace("minus", "-").replace(" ", "")) for n in SIGNED.findall(text)]


def compass(quote: str) -> str | None:
    """The direction a quote names ("north-east" → NE, "w" → W), or None."""
    m = COMPASS.search(norm(quote))
    if not m:
        return None
    if m[1]:
        return m[1][0].upper() + m[2][0].upper()
    return (m[3][0] if m[3] else m[4]).upper()


def coordinates_in(quote: str) -> tuple[float, float] | None:
    """(x, y) as the quote states them: labelled "x 4.2 y 6.1" in any order, else the first two numbers."""
    text = alpha2digit(norm(quote), "en", threshold=0)
    labelled = {k: float(v.replace("minus", "-").replace(" ", "")) for k, v in LABELLED.findall(text)}
    if len(labelled) == 2:
        return labelled["x"], labelled["y"]
    found = numbers(quote)
    return (found[0], found[1]) if len(found) == 2 else None


def read(quote: str) -> tuple[float | None, float | None, float | None, str | None] | None:
    """(x_km, y_km, offset_km, direction) as the place words state them:
    - one distance in km, klicks or metres with a direction ("2 km north of the tower", "300 m west of the post");
    - grid coordinates ("grid 4.2 6.1", "x 4.2 y 6.1"): two numbers, no distance unit, and no direction word unless
      the words say "grid" or label x and y ("6.1 north 4.2 east" is not read: the order would be a guess);
    - a named place with no distance or direction: all None, the landmark decides.
    None when the words give a distance or a direction that fits neither ("2 km north, 1 km east of the tower",
    "500 yards north of the tower", "2 km from the tower"): placing them would be a guess, so the caller asks."""
    text = alpha2digit(norm(quote), "en", threshold=0)
    found, way, metres = numbers(quote), compass(quote), METRES.search(text)
    unit = metres or KM.search(text)
    if way and unit and len(found) == 1 and found[0] > 0:
        return None, None, found[0] / 1000 if metres else found[0], way
    if not unit and (not way or GRID.search(text)) and (xy := coordinates_in(quote)):
        return *xy, None, None
    return None if found and (way or unit) else (None, None, None, None)


def find_landmarks(text: str, landmarks: dict[str, tuple[float, float]]) -> set[tuple[float, float]]:
    """Coordinates of every landmark alias named in the text as whole words, longest alias first."""
    text, found = f" {norm(text)} ", set()
    for alias in sorted(landmarks, key=len, reverse=True):
        if f" {alias} " in text:
            found.add(landmarks[alias])
            text = text.replace(f" {alias} ", " | ")
    return found


def lookup(name: str, landmarks: dict[str, tuple[float, float]]) -> tuple[float, float] | None:
    key = norm(name)
    return landmarks.get(key) or landmarks.get(without_the(key)) or landmarks.get(f"the {key}")


def resolve(ex: Extraction, landmarks: dict[str, tuple[float, float]], last_place: tuple[float, float] | None,
            post: tuple[float, float] = (0.0, 0.0)) -> Place | str:
    """A validated extraction → a Place, or the question to ask. `landmarks`: lower-case alias → (x, y)."""
    if ex.x_km is not None and ex.y_km is not None:
        return Place(ex.x_km, ex.y_km, "message")
    phrase = norm(ex.location or "")
    is_post = (ex.landmark is not None and norm(ex.landmark) in POST) or phrase in POST
    if is_post and ex.offset_km is None:
        phrase = ""  # "Base, this is ..." names who is called, not where the sender is
    if not phrase:
        return Place(*last_place, "last_place") if last_place else WHERE
    if is_post:
        base, source = post, "message"
    else:
        named = lookup(ex.landmark, landmarks) if ex.landmark else None
        found = {named} if named else find_landmarks(ex.location_quote or phrase, landmarks)
        if len(found) != 1:
            return f"Where is {ex.location!r}? Send grid x y in km."
        base, source = found.pop(), "landmark"
    if ex.offset_km is None:
        return Place(*base, source)
    dx, dy = STEPS[ex.direction]
    return Place(round(base[0] + ex.offset_km * dx, 3), round(base[1] + ex.offset_km * dy, 3), source)


def locate(request: dict, ex: Extraction, landmarks: dict[str, tuple[float, float]],
           last_place: tuple[float, float] | None, post: tuple[float, float] = (0.0, 0.0)) -> dict:
    """The request with its place: coordinates and source, or a question first in `clarification`."""
    place = resolve(ex, landmarks, last_place, post)
    if ex.offset_km is None and POST & {norm(ex.location or ""), norm(ex.landmark or "")}:
        request = {**request, "location_note": None}  # "Base", "to base": the one called, not a place
    if isinstance(place, Place):
        return {**request, "x_km": place.x_km, "y_km": place.y_km, "location_source": place.source}
    clarification = " ".join(q for q in (place, request.get("clarification")) if q)
    return {**request, "status": "needs_clarification", "clarification": clarification}
