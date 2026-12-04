"""FeedEntity.alert → ServiceAlert (models/transit/ServiceAlert in geolonia/datamodels; #375).

One entity per alert: urn:ngsi-ld:ServiceAlert:<feedKey>:<FeedEntity.id> (an Alert has no id of its own).
TranslatedStrings become LanguageProperty values, a text without a language being @none; informed_entity
and active_period become lists of values. The experimental cause_detail, effect_detail, severity_level and
image are left out (D6); direction_id is kept (D15).
"""

from __future__ import annotations

from collections.abc import Iterator

from ..lang import normalize as normalize_lang
from ..ngsi import language_property, ordered
from ..static.context import FORMATS
from .context import Context, iso_time
from .descriptors import deleted, enum_name

TYPE = "ServiceAlert"

KINDS = {
    "activePeriods": "Property",
    "informedEntities": "Property",
    "cause": "Property",
    "effect": "Property",
    "alertUrl": "LanguageProperty",
    "headerText": "LanguageProperty",
    "descriptionText": "LanguageProperty",
    "ttsHeaderText": "LanguageProperty",
    "ttsDescriptionText": "LanguageProperty",
}

CAUSES = ("UNKNOWN_CAUSE", "OTHER_CAUSE", "TECHNICAL_PROBLEM", "STRIKE", "DEMONSTRATION", "ACCIDENT", "HOLIDAY",
          "WEATHER", "MAINTENANCE", "CONSTRUCTION", "POLICE_ACTIVITY", "MEDICAL_EMERGENCY", "SPECIAL_EVENT")
EFFECTS = ("NO_SERVICE", "REDUCED_SERVICE", "SIGNIFICANT_DELAYS", "DETOUR", "ADDITIONAL_SERVICE",
           "MODIFIED_SERVICE", "OTHER_EFFECT", "UNKNOWN_EFFECT", "STOP_MOVED", "NO_EFFECT", "ACCESSIBILITY_ISSUE")
ROUTE_TYPES = (0, 1, 2, 3, 4, 5, 6, 7, 11, 12)
# Attribute ← (field, required by GTFS-JP, the text is a URL).
TEXTS = (
    ("alertUrl", "url", False, True),
    ("headerText", "header_text", True, False),
    ("descriptionText", "description_text", True, False),
    ("ttsHeaderText", "tts_header_text", False, False),
    ("ttsDescriptionText", "tts_description_text", False, False),
)
URI = FORMATS["uri"][0]


def convert(ctx: Context, message) -> Iterator[dict]:
    seen: set[str] = set()
    for feed_entity in message.entity:
        if not feed_entity.HasField("alert"):
            continue
        where = f"entity {feed_entity.id}"
        if deleted(ctx, feed_entity, where):
            continue
        if not feed_entity.id:
            ctx.problem("entity", "no-key", "an alert has no FeedEntity.id, which its id needs; it is skipped",
                        "お知らせに id を作る FeedEntity.id が無いため、使いません")
            continue
        if feed_entity.id in seen:
            ctx.problem(where, "duplicate-id", f"FeedEntity.id {feed_entity.id!r} is given twice; the second is "
                        "skipped", f"FeedEntity.id {feed_entity.id!r} が 2 回あります。2 つ目は使いません")
            continue
        seen.add(feed_entity.id)
        yield _entity(ctx, feed_entity.alert, feed_entity.id, where)


def _entity(ctx: Context, alert, alert_id: str, where: str) -> dict:
    entity: dict = {"id": ctx.id(TYPE, alert_id), "type": TYPE}
    periods = [p for i, period in enumerate(alert.active_period)
               if (p := _period(ctx, period, f"{where}: alert.active_period[{i}]"))]
    always = [i for i, period in enumerate(alert.active_period)
              if not period.HasField("start") and not period.HasField("end")]
    if always:
        # A period without start and end is all the time: the alert is active whatever the other periods say.
        ctx.problem(f"{where}: alert.active_period[{always[0]}]", "unbounded",
                    "the period has neither start nor end, so the alert is active at all times; activePeriods "
                    "is left out", "期間に start も end も無いため、お知らせは常に有効です。activePeriods は書きません",
                    level="warning")
    elif periods:
        entity["activePeriods"] = periods
    selectors = [s for i, selector in enumerate(alert.informed_entity)
                 if (s := _selector(ctx, selector, f"{where}: alert.informed_entity[{i}]"))]
    if selectors:
        entity["informedEntities"] = selectors
    elif not len(alert.informed_entity):
        ctx.problem(f"{where}: alert.informed_entity", "required-missing",
                    "informed_entity is required: what the alert is about (GTFS-JP)",
                    "informed_entity は必須です。お知らせの対象です（GTFS-JP）")
    for attr, field, allowed in (("cause", "cause", CAUSES), ("effect", "effect", EFFECTS)):
        if not alert.HasField(field):
            ctx.problem(f"{where}: alert.{field}", "required-missing",
                        f"{field} is required (GTFS-JP); it is missing, or has a value this proto does not know",
                        f"{field} は必須です（GTFS-JP）。無いか、この proto に無い値です")
            continue
        name = enum_name(alert, field)
        if name in allowed:
            entity[attr] = name
        else:
            ctx.problem(f"{where}: alert.{field}", "not-allowed", f"{field} {name} is not a value the catalog "
                        "accepts; it is left out", f"{field} {name} はカタログで受け付ける値ではありません。書きません")
    for attr, field, required, url in TEXTS:
        if alert.HasField(field):
            texts = _translated(ctx, getattr(alert, field), f"{where}: alert.{field}", url)
            if texts:
                entity[attr] = language_property(texts)
                continue
        if required:
            ctx.problem(f"{where}: alert.{field}", "required-missing", f"{field} is required (GTFS-JP)",
                        f"{field} は必須です（GTFS-JP）")
    return ordered(entity, KINDS)


def _period(ctx: Context, period, where: str) -> dict | None:
    out: dict = {}
    for name in ("start", "end"):
        if period.HasField(name):
            text = iso_time(getattr(period, name))
            if text is None:
                ctx.problem(f"{where}.{name}", "out-of-range", f"{name} {getattr(period, name)} is not a time that "
                            "can be written; it is left out",
                            f"{name} {getattr(period, name)} は日時として書けない値です。書きません")
            else:
                out[name] = text
    if not out:
        if period.HasField("start") or period.HasField("end"):  # given, but not a time: already reported
            ctx.problem(where, "required-missing", "the period has no start or end that can be written; it is "
                        "left out", "期間に書ける start も end もありません。書きません", level="warning")
        return None
    if "start" in out and "end" in out and period.end < period.start:
        ctx.problem(where, "out-of-range", "the period ends before it starts", "期間の終わりが始まりより前です")
    return out


def _selector(ctx: Context, selector, where: str) -> dict | None:
    """An EntitySelector: agency, route, routeType, directionId, trip (with its run), stop."""
    out: dict = {}
    if selector.agency_id:
        out["agency"] = ctx.ref(f"{where}.agency_id", selector.agency_id, "Agency", "agency.txt", "agency_id")
    route_id = selector.route_id
    direction = selector.direction_id if selector.HasField("direction_id") else None
    if selector.HasField("trip"):
        trip = selector.trip
        if trip.trip_id:
            out["trip"] = ctx.ref(f"{where}.trip.trip_id", trip.trip_id, "Trip", "trips.txt", "trip_id")
            if trip.start_date and (day := ctx.date(f"{where}.trip.start_date", trip.start_date)):
                out["tripStartDate"] = day
            if trip.start_time and (time := ctx.time(f"{where}.trip.start_time", trip.start_time)):
                out["tripStartTime"] = time
        else:  # a TripDescriptor without trip_id selects by route and direction
            route_id = route_id or trip.route_id
            if direction is None and trip.HasField("direction_id"):
                direction = trip.direction_id
            if trip.start_date or trip.start_time:
                ctx.problem(f"{where}.trip", "not-allowed",
                            "start_date and start_time without trip_id cannot be written (the catalog ties them to "
                            "a trip); they are left out, so the alert reads as one for the whole route",
                            "trip_id の無い start_date と start_time は書けません（カタログでは便に結び付きます）。"
                            "書かないため、路線全体へのお知らせになります", level="warning")
    if route_id:
        out["route"] = ctx.ref(f"{where}.route_id", route_id, "Route", "routes.txt", "route_id")
    if selector.HasField("route_type"):
        if selector.route_type in ROUTE_TYPES:
            out["routeType"] = selector.route_type
        else:
            ctx.problem(f"{where}.route_type", "not-allowed", f"route_type {selector.route_type} is not one of "
                        f"{', '.join(map(str, ROUTE_TYPES))}; it is left out",
                        f"route_type {selector.route_type} は {', '.join(map(str, ROUTE_TYPES))} のどれでもありません。"
                        "書きません")
    if direction is not None:
        if "route" not in out:
            ctx.problem(f"{where}.direction_id", "required-missing", "direction_id needs route_id; it is left out",
                        "direction_id には route_id が必要です。書きません",
                        level="warning" if "trip" in out else "error")  # a trip implies its route
        elif direction in (0, 1):
            out["directionId"] = direction
        else:
            ctx.problem(f"{where}.direction_id", "not-allowed", f"direction_id {direction} is not 0 or 1; it is "
                        "left out", f"direction_id {direction} は 0 でも 1 でもありません。書きません")
    if selector.stop_id:
        out["stop"] = ctx.ref(f"{where}.stop_id", selector.stop_id, "Stop", "stops.txt", "stop_id")
    if not out:
        ctx.problem(where, "required-missing", "the informed entity selects nothing (no agency, route, route type, "
                    "trip or stop); it is left out",
                    "対象（事業者、路線、路線の種類、便、停留所）が何も指定されていません。書きません")
        return None
    return {k: out[k] for k in ("agency", "route", "routeType", "directionId", "trip", "tripStartDate",
                                "tripStartTime", "stop") if k in out}


def _translated(ctx: Context, translated, where: str, url: bool) -> dict[str, str]:
    """A TranslatedString as {language: text}; a translation without a language is @none."""
    out: dict[str, str] = {}
    for i, translation in enumerate(translated.translation):
        here = f"{where}.translation[{i}]"
        if not translation.text.strip():
            continue
        lang = "@none"
        if translation.language:
            lang = normalize_lang(translation.language)
            if lang is None:
                ctx.problem(f"{here}.language", "bad-format", f"{translation.language!r} is not a language tag "
                            "(BCP 47); the text is left out",
                            f"{translation.language!r} は言語タグ（BCP 47）ではありません。この文は書きません")
                continue
        if url and not URI.fullmatch(translation.text):
            ctx.problem(f"{here}.text", "bad-format", f"{translation.text!r} is not a URL; it is left out",
                        f"{translation.text!r} は URL ではありません。書きません")
            continue
        if lang in out:
            ctx.problem(f"{here}.language", "duplicate-id", f"a second text in {lang}; the first is used",
                        f"{lang} の文が 2 つ目です。1 つ目を使います", level="warning")
            continue
        out[lang] = translation.text
    if len(out) > 1 and "@none" in out:
        ctx.problem(where, "required-missing", "with texts in several languages, each needs a language code "
                    "(GTFS-JP)", "複数の言語の文がある場合、それぞれに言語コードが必要です（GTFS-JP）", level="warning")
    return out
