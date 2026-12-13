"""Deterministic, bounded transcript-only highlight event analysis.

Transcript text is treated as untrusted data: it is tokenized and compared with
fixed local rules only. No transcript content is executed or interpreted as an
instruction. This module emits intermediate transcript events, not final
multimodal highlight candidates.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable, Iterator, Mapping, Sequence

from ..audio.extract import _sha256
from ..jobs.manifest import read_manifest
from ..transcription.faster_whisper import (
    TRANSCRIPT_SCHEMA_VERSION,
    TranscriptionError,
    _validate_transcript_document,
)

EVENT_SCHEMA_VERSION = "1.1"
ANALYZER_NAME = "transcript-highlight-analysis"
ANALYZER_VERSION = "0.2.1"
MAX_TRANSCRIPT_BYTES = 32 * 1024 * 1024
MAX_SEGMENTS_PER_CHUNK = 100_000
MAX_EVENTS_PER_CHUNK = 10_000


class TranscriptAnalysisError(RuntimeError):
    """Invalid analysis settings or unreadable job manifest."""


@dataclass(frozen=True)
class TranscriptAnalysisConfig:
    min_event_score: float = 35.0
    context_segments: int = 2
    context_before_seconds: float = 8.0
    context_after_seconds: float = 12.0
    event_merge_gap_seconds: float = 8.0
    max_checkpoint_bytes: int = MAX_TRANSCRIPT_BYTES
    max_segments_per_chunk: int = MAX_SEGMENTS_PER_CHUNK
    max_events_per_chunk: int = MAX_EVENTS_PER_CHUNK

    def __post_init__(self) -> None:
        if not math.isfinite(self.min_event_score) or not 0 <= self.min_event_score <= 100:
            raise ValueError("min_event_score must be finite and within 0..100")
        if isinstance(self.context_segments, bool) or not isinstance(self.context_segments, int) or self.context_segments not in range(0, 6):
            raise ValueError("context_segments must be an integer in 0..5")
        if not math.isfinite(self.context_before_seconds) or not 0 <= self.context_before_seconds <= 30:
            raise ValueError("context_before_seconds must be within 0..30")
        if not math.isfinite(self.context_after_seconds) or not 0 <= self.context_after_seconds <= 30:
            raise ValueError("context_after_seconds must be within 0..30")
        if not math.isfinite(self.event_merge_gap_seconds) or not 0 <= self.event_merge_gap_seconds <= 30:
            raise ValueError("event_merge_gap_seconds must be within 0..30")
        limits = (self.max_checkpoint_bytes, self.max_segments_per_chunk, self.max_events_per_chunk)
        if any(isinstance(value, bool) or not isinstance(value, int) for value in limits) or self.max_checkpoint_bytes < 1024 or self.max_segments_per_chunk < 1 or self.max_events_per_chunk < 1:
            raise ValueError("analysis size limits must be positive")

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class _Cue:
    phrase: tuple[str, ...]
    category: str
    family: str
    strength: float
    code: str
    gate: str = "always"


_CUES = (
    _Cue(("oh", "my", "god"), "surprise", "surprise", .96, "surprise_oh_my_god"),
    _Cue(("i", "can't", "believe"), "surprise", "surprise", .88, "surprise_cant_believe"),
    _Cue(("didn't", "expect"), "surprise", "surprise", .84, "surprise_unexpected"),
    _Cue(("what", "happened"), "surprise", "surprise", .82, "surprise_what_happened"),
    _Cue(("what", "is", "that"), "surprise", "surprise", .70, "surprise_what_is_that"),
    _Cue(("no", "way"), "surprise", "surprise", .82, "surprise_no_way", "no_way"),
    _Cue(("where", "did"), "surprise", "surprise", .68, "surprise_where_did"),
    _Cue(("that", "scared", "me"), "surprise", "surprise", .90, "surprise_scared"),
    _Cue(("what" ,), "surprise", "surprise", .26, "surprise_what", "short_reaction"),
    _Cue(("oh",), "unexpected_reaction", "reaction", .22, "reaction_oh", "reaction"),
    _Cue(("ooh",), "unexpected_reaction", "reaction", .24, "reaction_ooh", "discovery"),
    _Cue(("whoa",), "surprise", "surprise", .76, "surprise_whoa"),
    _Cue(("let's", "go"), "excitement", "excitement", .96, "celebration_lets_go"),
    _Cue(("we", "got", "it"), "celebration", "celebration", .84, "celebration_we_got_it"),
    _Cue(("we", "won"), "celebration", "celebration", .90, "celebration_we_won"),
    _Cue(("got", "him"), "excitement", "celebration", .72, "celebration_got_him"),
    _Cue(("yes",), "excitement", "celebration", .60, "excitement_yes", "reaction"),
    _Cue(("nice",), "celebration", "celebration", .55, "celebration_nice", "reaction"),
    _Cue(("not", "fair"), "frustration", "frustration", .86, "frustration_not_fair"),
    _Cue(("come", "on"), "frustration", "frustration", .62, "frustration_come_on", "reaction_or_repeat"),
    _Cue(("i", "died"), "frustration", "failure", .75, "failure_i_died"),
    _Cue(("i", "hate"), "frustration", "frustration", .78, "frustration_i_hate"),
    _Cue(("upset",), "frustration", "frustration", .62, "frustration_upset"),
    _Cue(("what's", "wrong"), "frustration", "frustration", .72, "frustration_whats_wrong"),
    _Cue(("again",), "frustration", "frustration", .54, "frustration_again", "reaction_or_repeat"),
    _Cue(("help", "me"), "panic", "distress", .86, "panic_help_me"),
    _Cue(("get", "out"), "panic", "distress", .65, "panic_get_out", "reaction"),
    _Cue(("he's", "coming"), "panic", "threat", .82, "panic_threat_approaching"),
    _Cue(("run", "run"), "panic", "threat", .82, "panic_repeated_run"),
    _Cue(("gg",), "gaming_slang", "gaming_slang", .68, "gaming_gg"),
    _Cue(("clutch",), "gaming_slang", "gaming_slang", .62, "gaming_clutch", "game_context"),
    _Cue(("one", "hp"), "gaming_slang", "gaming_slang", .82, "gaming_one_hp"),
    _Cue(("respawn",), "gaming_slang", "gaming_slang", .68, "gaming_respawn"),
    _Cue(("headshot",), "gaming_slang", "gaming_slang", .65, "gaming_headshot"),
    _Cue(("no", "scope"), "gaming_slang", "gaming_slang", .72, "gaming_noscope"),
    _Cue(("i", "thought"), "funny_dialogue_candidate", "contrast", .50, "humor_setup", "contrast"),
)

_TOKEN_RE = re.compile(r"[^\W_]+(?:['’][^\W_]+)*", re.UNICODE)
_NEGATORS = {"not", "never", "don't", "doesn't", "didn't", "isn't", "wasn't", "can't", "cannot", "hardly"}
_STOP_WORDS = {"a", "an", "and", "are", "as", "at", "be", "but", "for", "i", "i'm", "in", "is", "it", "of", "on", "or", "so", "the", "to", "was", "we", "you", "this", "that", "have", "now", "some", "like"}
_ROUTINE_REPETITION_WORDS = {"going", "listening", "playing", "walking", "driving", "looking", "looks", "okay", "get", "road", "door", "car"}
_ROUTINE_PHRASES = (
    ("i", "am", "going", "to"), ("i'm", "going", "to"),
    ("it", "looks", "like"), ("i'm", "listening"), ("i'm", "playing"),
    ("i", "have"), ("i'm", "driving"),
)
_CONTRAST = {"but", "instead", "suddenly", "turns", "although", "however"}
_RESPONSE_START = {"because", "so", "yeah", "well", "actually", "i", "that"}
_DISCOVERY_WORDS = {"found", "see", "saw", "have", "got", "picked", "there", "look"}
_GAME_WORDS = {"game", "enemy", "round", "team", "player", "boss", "match", "weapon", "kill", "respawn", "hp", "gg"}
_QUESTION_START = {"who", "what", "when", "where", "why", "how", "is", "are", "was", "were", "do", "does", "did", "can", "could", "would", "will", "should", "have", "has"}
_WEAK_SINGLE_CUES = {"reaction_oh", "reaction_ooh", "surprise_what"}
_CUE_BY_CODE = {cue.code: cue for cue in _CUES}


def _norm_token(value: str) -> str:
    return value.casefold().replace("’", "'")


def _finite_time(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    result = float(value)
    return result if math.isfinite(result) else None


def _prepare_segments(
    segments: Iterable[Mapping[str, Any]], *, warnings: list[str] | None = None,
) -> list[dict[str, Any]]:
    prepared: list[dict[str, Any]] = []
    previous_start = -math.inf
    ids: set[str] = set()
    for index, raw in enumerate(segments):
        if not isinstance(raw, Mapping):
            raise TranscriptAnalysisError("Transcript segment must be an object")
        text = raw.get("text")
        start = _finite_time(raw.get("start_seconds"))
        end = _finite_time(raw.get("end_seconds"))
        segment_id = raw.get("segment_id", f"segment-{index:06d}")
        if not isinstance(text, str):
            raise TranscriptAnalysisError("Transcript segment text must be a string")
        if start is None or end is None:
            if warnings is not None:
                warnings.append("segment_timestamp_missing")
            continue
        if start < 0 or end < start or start < previous_start:
            raise TranscriptAnalysisError("Transcript timestamps are invalid or not chronological")
        if not isinstance(segment_id, str) or not segment_id or segment_id in ids:
            raise TranscriptAnalysisError("Transcript segment IDs must be unique non-empty strings")
        previous_start = start
        ids.add(segment_id)
        prepared.append({
            "segment_id": segment_id,
            "chunk_id": raw.get("chunk_id"),
            "start_seconds": start,
            "end_seconds": end,
            "text": text,
            "words": raw.get("words"),
            "metrics": raw.get("metrics") if isinstance(raw.get("metrics"), Mapping) else {},
        })
    return prepared


def _flatten_tokens(segments: Sequence[dict[str, Any]], warnings: list[str]) -> list[dict[str, Any]]:
    tokens: list[dict[str, Any]] = []
    for segment_index, segment in enumerate(segments):
        words = segment.get("words")
        if isinstance(words, list) and words:
            for word in words:
                if not isinstance(word, Mapping) or not isinstance(word.get("text"), str):
                    warnings.append("word_timestamp_invalid_segment_fallback")
                    words = None
                    break
                start = _finite_time(word.get("start_seconds"))
                end = _finite_time(word.get("end_seconds"))
                if start is None or end is None or end < start:
                    warnings.append("word_timestamp_invalid_segment_fallback")
                    words = None
                    break
            if words is not None:
                for word in words:
                    for match in _TOKEN_RE.finditer(word["text"]):
                        tokens.append({
                            "text": _norm_token(match.group()),
                            "start_seconds": float(word["start_seconds"]),
                            "end_seconds": float(word["end_seconds"]),
                            "segment_index": segment_index,
                            "segment_id": segment["segment_id"],
                            "chunk_id": segment.get("chunk_id"),
                            "timestamp_source": "word",
                        })
                continue
        if not isinstance(words, list) or not words:
            warnings.append("word_timestamps_missing")
        for match in _TOKEN_RE.finditer(segment["text"]):
            tokens.append({
                "text": _norm_token(match.group()),
                "start_seconds": segment["start_seconds"],
                "end_seconds": segment["end_seconds"],
                "segment_index": segment_index,
                "segment_id": segment["segment_id"],
                "chunk_id": segment.get("chunk_id"),
                "timestamp_source": "segment",
            })
    return tokens


def _phrase_matches(tokens: Sequence[dict[str, Any]], segments: Sequence[dict[str, Any]]) -> Iterator[tuple[_Cue, int, int]]:
    for start_index, token in enumerate(tokens):
        for cue in _CUES:
            end_index = start_index + len(cue.phrase)
            if end_index > len(tokens):
                continue
            span = tokens[start_index:end_index]
            if tuple(item["text"] for item in span) != cue.phrase:
                continue
            if any(
                span[i]["start_seconds"] - span[i - 1]["end_seconds"] > 2.5
                or span[i]["segment_index"] - span[i - 1]["segment_index"] > 1
                for i in range(1, len(span))
            ):
                continue
            context_start = max(0, token["segment_index"] - 2)
            context_end = min(len(segments), span[-1]["segment_index"] + 3)
            context = segments[context_start:context_end]
            context_text = " ".join(item["text"] for item in context).casefold()
            preceding = tokens[max(0, start_index - 3):start_index]
            if any(
                item["text"] in _NEGATORS
                and token["start_seconds"] - item["end_seconds"] <= 1.5
                for item in preceding
            ):
                continue
            # ASR punctuation is retained verbatim but is never evidence by itself.
            if cue.gate == "short_reaction" and any(
                item["segment_index"] == token["segment_index"]
                for item in tokens[end_index:end_index + 1]
            ):
                continue
            if cue.gate == "reaction" and cue.code in {"excitement_yes", "celebration_nice"}:
                segment_tokens = [item for item in tokens if item["segment_index"] == token["segment_index"]]
                if len(segment_tokens) > 5:
                    continue
            if cue.code == "panic_get_out" and not any(
                marker in context_text for marker in ("help", "coming", "behind", "enemy", "scared", "run", "danger")
            ):
                continue
            if cue.gate == "no_way":
                following = tokens[end_index:end_index + 1]
                if following and following[0]["text"] in {"to", "of", "for"}:
                    continue
                follows_same_segment = bool(following and following[0]["segment_index"] == token["segment_index"])
                if follows_same_segment and not any(word in context_text for word in ("i can't", "i did", "look", "he", "that", "suddenly", "behind")):
                    continue
            if cue.gate == "discovery":
                if not any(word in context_text for word in _DISCOVERY_WORDS):
                    continue
            if cue.gate == "reaction_or_repeat":
                repeated = len(span) > 0 and any(
                    tokens[j]["text"] == tokens[j - 1]["text"]
                    for j in range(max(1, start_index - 4), min(len(tokens), end_index + 1))
                )
                if not repeated:
                    continue
            if cue.gate == "game_context":
                if not any(word in context_text.split() for word in _GAME_WORDS):
                    continue
            if cue.gate == "contrast" and not any(word in context_text.split() for word in _CONTRAST):
                continue
            yield cue, start_index, end_index - 1


def _context_structure(context: Sequence[dict[str, Any]]) -> tuple[float, float, float, list[str]]:
    text = " ".join(item["text"] for item in context)
    tokens = [_norm_token(m.group()) for m in _TOKEN_RE.finditer(text)]
    reasons: list[str] = []
    structure = 0.0
    if any(word in _CONTRAST for word in tokens):
        structure += .22
        reasons.append("contrast_or_setup_payoff_shape")
    if any(word in {"suddenly", "unexpectedly", "finally", "surprisingly"} for word in tokens):
        structure += .18
        reasons.append("contextual_change_marker")
    for left, right in zip(context, context[1:]):
        left_tokens = [_norm_token(m.group()) for m in _TOKEN_RE.finditer(left["text"])]
        right_tokens = [_norm_token(m.group()) for m in _TOKEN_RE.finditer(right["text"])]
        if left_tokens and left_tokens[0] in _QUESTION_START and right["start_seconds"] - left["end_seconds"] <= 8.0 and right_tokens and right_tokens[0] in _RESPONSE_START:
            structure += .28
            reasons.append("question_response_structure")
            break
    meaningful = [word for word in tokens if word not in _STOP_WORDS and word not in _ROUTINE_REPETITION_WORDS and len(word) > 2]
    ngrams = [tuple(meaningful[i:i + width]) for width in (2, 3) for i in range(max(0, len(meaningful) - width + 1))]
    counts: dict[tuple[str, ...], int] = {}
    for phrase in ngrams:
        counts[phrase] = counts.get(phrase, 0) + 1
    repeated = [phrase for phrase, count in counts.items() if count >= 2]
    repetition = min(.30, .12 * len(repeated))
    if repeated:
        structure += repetition
        reasons.append("meaningful_repetition")
    span = max(.1, context[-1]["end_seconds"] - context[0]["start_seconds"]) if context else .1
    density = min(1.0, len(tokens) / span / 3.0)
    support_markers = 0
    for item in context:
        item_tokens = {_norm_token(match.group()) for match in _TOKEN_RE.finditer(item["text"])}
        if item_tokens & (_CONTRAST | _RESPONSE_START | _DISCOVERY_WORDS | _QUESTION_START):
            support_markers += 1
    neighbor_coverage = min(1.0, max(0, len(context) - 1) / 4.0)
    context_support = min(1.0, .15 * neighbor_coverage + .55 * min(1.0, support_markers / 2.0) + .30 * structure)
    return min(1.0, structure), context_support, density, reasons


def _evidence_strength(event: Mapping[str, Any]) -> str:
    codes = {item["code"] for item in event.get("evidence", [])}
    warnings = set(event.get("quality_warnings", []))
    score = float(event.get("transcript_score", 0.0))
    if (codes and codes <= _WEAK_SINGLE_CUES) or warnings & {"truncated_utterance", "asr_quality_concern"}:
        return "weak"
    families = {_CUE_BY_CODE[code].family for code in codes if code in _CUE_BY_CODE}
    if score >= 55 and len(families) >= 2:
        return "strong"
    return "moderate" if score >= 35 else "weak"


def _ordinary_penalty(context: Sequence[dict[str, Any]]) -> float:
    text_tokens = [_norm_token(m.group()) for item in context for m in _TOKEN_RE.finditer(item["text"])]
    routine = any(
        tuple(text_tokens[i:i + len(phrase)]) == phrase
        for phrase in _ROUTINE_PHRASES
        for i in range(max(0, len(text_tokens) - len(phrase) + 1))
    )
    return .10 if routine else 0.0


def _event_from_matches(
    matches: Sequence[tuple[_Cue, int, int]], tokens: Sequence[dict[str, Any]],
    segments: Sequence[dict[str, Any]], *, source_identity: str, source_duration: float,
    config: TranscriptAnalysisConfig, warnings: list[str],
) -> dict[str, Any] | None:
    if not matches:
        return None
    categories = {match[0].category for match in matches}
    category = sorted(categories)[0] if len(categories) > 1 else next(iter(categories))
    first_index = min(match[1] for match in matches)
    last_index = max(match[2] for match in matches)
    first_token, last_token = tokens[first_index], tokens[last_index]
    segment_start = min(first_token["segment_index"], last_token["segment_index"])
    segment_end = max(first_token["segment_index"], last_token["segment_index"])
    anchor_start = first_token["start_seconds"]
    anchor_end = last_token["end_seconds"]
    context_lo = max(0, segment_start - config.context_segments)
    context_hi = min(len(segments), segment_end + config.context_segments + 1)
    context_segments = [
        item for item in segments[context_lo:context_hi]
        if item["end_seconds"] >= anchor_start - config.context_before_seconds
        and item["start_seconds"] <= anchor_end + config.context_after_seconds
    ]
    if not context_segments:
        return None
    cue_strengths: dict[str, float] = {}
    cue_codes: set[str] = set()
    for cue, _, _ in matches:
        cue_strengths[cue.family] = max(cue_strengths.get(cue.family, 0.0), cue.strength)
        cue_codes.add(cue.code)
    lexical = min(1.0, max(cue_strengths.values()) + .05 * max(0, len(cue_strengths) - 1))
    structure, context_support, density, structure_reasons = _context_structure(context_segments)
    routine_penalty = _ordinary_penalty(context_segments)
    score = max(0.0, min(1.0, .55 * lexical + .20 * structure + .15 * context_support + .10 * density - routine_penalty))
    score_100 = round(score * 100, 1)
    if score_100 < config.min_event_score and not cue_codes.intersection(_WEAK_SINGLE_CUES):
        return None
    trigger_start = max(0.0, first_token["start_seconds"])
    trigger_end = min(source_duration, last_token["end_seconds"])
    start = max(0.0, min(segments[segment_start]["start_seconds"], trigger_start))
    end = min(source_duration, max(segments[segment_end]["end_seconds"], trigger_end))
    if end < start or trigger_end < trigger_start:
        return None
    context_ids = list(dict.fromkeys(item["segment_id"] for item in context_segments))
    reasons = [{"code": code, "detail": f"Matched deterministic {code.replace('_', ' ')} transcript cue."} for code in sorted(cue_codes)]
    reasons.extend({"code": code, "detail": "Surrounding transcript structure supports a review candidate."} for code in structure_reasons)
    if routine_penalty:
        reasons.append({"code": "routine_commentary_downweighted", "detail": "Routine narration shape reduced this event score."})
    if len(cue_strengths) > 1:
        reasons.append({"code": "multiple_cue_families", "detail": "Distinct cue families support this event; repeats of the same cue are capped."})
    if first_token["timestamp_source"] == "segment" or last_token["timestamp_source"] == "segment":
        warnings.append("word_timestamps_missing")
    event_warnings: set[str] = set()
    if first_token["timestamp_source"] == "segment" or last_token["timestamp_source"] == "segment":
        event_warnings.add("word_timestamps_missing")
    if first_token["start_seconds"] == first_token["end_seconds"] or last_token["start_seconds"] == last_token["end_seconds"]:
        event_warnings.add("zero_duration_word_timestamp")
    if any(segments[index]["text"].rstrip().endswith(("-", "…", "...")) for index in range(segment_start, segment_end + 1)):
        event_warnings.add("truncated_utterance")
    if any(
        isinstance(item.get("metrics"), Mapping)
        and ((item["metrics"].get("no_speech_prob") or 0) > .5 or (item["metrics"].get("avg_logprob") is not None and item["metrics"]["avg_logprob"] < -1.0))
        for item in context_segments
    ):
        event_warnings.add("asr_quality_concern")
    evidence = [{
        "code": cue.code,
        "start_seconds": tokens[begin]["start_seconds"],
        "end_seconds": tokens[finish]["end_seconds"],
        "segment_ids": list(dict.fromkeys(tokens[position]["segment_id"] for position in range(begin, finish + 1))),
    } for cue, begin, finish in matches]
    evidence.sort(key=lambda item: (item["start_seconds"], item["code"], item["segment_ids"]))
    event_material = {
        "source_identity": source_identity,
        "category": category,
        "start_seconds": round(start, 3),
        "end_seconds": round(end, 3),
        "evidence": evidence,
    }
    event_id = "te-" + hashlib.sha256(json.dumps(event_material, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:16]
    reasons.sort(key=lambda item: item["code"])
    event = {
        "event_id": event_id,
        "source_identity": source_identity,
        "start_seconds": start,
        "end_seconds": end,
        "category": category,
        "transcript_score": score_100,
        "evidence_strength": "weak",
        "trigger_start_seconds": trigger_start,
        "trigger_end_seconds": trigger_end,
        "transcript_context": [{
            "segment_id": item["segment_id"],
            "start_seconds": item["start_seconds"],
            "end_seconds": item["end_seconds"],
            "text": item["text"],
        } for item in context_segments],
        "selection_reasons": reasons,
        "evidence": evidence,
        "available_signals": ["transcript"],
        "unavailable_signals": ["audio", "visual"],
        "quality_warnings": sorted(event_warnings),
    }
    event["evidence_strength"] = _evidence_strength(event)
    if "truncated_utterance" in event_warnings:
        reasons.append({"code": "incomplete_utterance", "detail": "The supporting ASR segment ends with a truncation marker."})
    if "asr_quality_concern" in event_warnings:
        reasons.append({"code": "asr_quality_concern", "detail": "ASR diagnostics lower confidence in this transcript evidence."})
    reasons.sort(key=lambda item: item["code"])
    return event


def _merge_events(events: Iterable[dict[str, Any]], config: TranscriptAnalysisConfig) -> list[dict[str, Any]]:
    ordered = sorted(events, key=lambda event: (event["start_seconds"], event["end_seconds"], event["category"], event["event_id"]))
    merged: list[dict[str, Any]] = []
    for event in ordered:
        related_span = event["start_seconds"] - merged[-1]["start_seconds"] <= config.event_merge_gap_seconds if merged else False
        if merged:
            previous = merged[-1]
            previous_ids = {segment_id for item in previous["evidence"] for segment_id in item["segment_ids"]}
            event_ids = {segment_id for item in event["evidence"] for segment_id in item["segment_ids"]}
            trigger_gap = max(
                0.0,
                max(previous["trigger_start_seconds"], event["trigger_start_seconds"])
                - min(previous["trigger_end_seconds"], event["trigger_end_seconds"]),
            )
            shared_support = (
                bool(previous_ids & event_ids) and trigger_gap <= 2.0
                and event["start_seconds"] <= previous["end_seconds"]
                and event["end_seconds"] >= previous["start_seconds"]
            )
            mergeable = (
                previous["category"] == event["category"] and related_span
                and event["start_seconds"] <= previous["end_seconds"] + config.event_merge_gap_seconds
            ) or shared_support
        else:
            mergeable = False
        if merged and mergeable:
            previous = merged[-1]
            prior_category = previous["category"]
            if prior_category != event["category"]:
                if event["transcript_score"] > previous["transcript_score"]:
                    previous["category"] = event["category"]
                else:
                    previous["category"] = min(prior_category, event["category"])
            previous["start_seconds"] = min(previous["start_seconds"], event["start_seconds"])
            previous["end_seconds"] = max(previous["end_seconds"], event["end_seconds"])
            previous["trigger_start_seconds"] = min(previous["trigger_start_seconds"], event["trigger_start_seconds"])
            previous["trigger_end_seconds"] = max(previous["trigger_end_seconds"], event["trigger_end_seconds"])
            previous["transcript_score"] = max(previous["transcript_score"], event["transcript_score"])
            previous["transcript_context"] = sorted(
                {item["segment_id"]: item for item in previous["transcript_context"] + event["transcript_context"]}.values(),
                key=lambda item: (item["start_seconds"], item["segment_id"]),
            )[:10]
            previous["selection_reasons"] = sorted({item["code"]: item for item in previous["selection_reasons"] + event["selection_reasons"]}.values(), key=lambda item: item["code"])[:30]
            previous["evidence"] = sorted({(item["code"], tuple(item["segment_ids"])): item for item in previous["evidence"] + event["evidence"]}.values(), key=lambda item: (item["start_seconds"], item["code"]))[:100]
            previous["quality_warnings"] = sorted(set(previous["quality_warnings"]) | set(event["quality_warnings"]))
            cue_families = {_CUE_BY_CODE[item["code"]].family for item in previous["evidence"] if item["code"] in _CUE_BY_CODE}
            if len(cue_families) >= 2:
                previous["selection_reasons"] = sorted(
                    {item["code"]: item for item in previous["selection_reasons"] + [{"code": "multiple_independent_cue_families", "detail": "Distinct transcript cue families support the same utterance."}]}.values(),
                    key=lambda item: item["code"],
                )
            previous["evidence_strength"] = _evidence_strength(previous)
            previous["event_id"] = "te-" + hashlib.sha256((previous["event_id"] + event["event_id"]).encode()).hexdigest()[:16]
        else:
            merged.append(event)
    return merged


def detect_transcript_events(
    segments: Iterable[Mapping[str, Any]], *, source_identity: str,
    source_duration: float, config: TranscriptAnalysisConfig | None = None,
    focus_chunk_id: str | None = None,
) -> list[dict[str, Any]]:
    """Detect transcript-only events from an ordered segment window.

    ``segments`` may include neighboring chunk tail/head context. When
    ``focus_chunk_id`` is supplied, only events whose cue begins in that chunk
    are emitted; this gives chunk seams deterministic ownership.
    """
    config = config or TranscriptAnalysisConfig()
    if not source_identity or not math.isfinite(source_duration) or source_duration <= 0:
        raise TranscriptAnalysisError("source identity and positive duration are required")
    warnings: list[str] = []
    prepared = _prepare_segments(segments, warnings=warnings)
    if not prepared:
        return []
    for segment in prepared:
        if segment["start_seconds"] < 0 or segment["end_seconds"] > source_duration + 1e-3:
            raise TranscriptAnalysisError("Transcript segment falls outside source duration")
    tokens = _flatten_tokens(prepared, warnings)
    grouped: dict[tuple[str, int, int], list[tuple[_Cue, int, int]]] = {}
    for cue, start_index, end_index in _phrase_matches(tokens, prepared):
        anchor = tokens[start_index]
        if focus_chunk_id is not None and anchor.get("chunk_id") != focus_chunk_id:
            continue
        key = (cue.category, start_index, end_index)
        grouped.setdefault(key, []).append((cue, start_index, end_index))
    raw_events: list[dict[str, Any]] = []
    for matches in grouped.values():
        event = _event_from_matches(matches, tokens, prepared, source_identity=source_identity, source_duration=source_duration, config=config, warnings=warnings)
        if event is not None:
            raw_events.append(event)

    # A structured conversation can be interesting without an excitement word.
    # This remains a review candidate, never an assertion that it is entertaining.
    focus_indices = [i for i, segment in enumerate(prepared) if focus_chunk_id is None or segment.get("chunk_id") == focus_chunk_id]
    for index in focus_indices:
        lo, hi = max(0, index - config.context_segments), min(len(prepared), index + config.context_segments + 1)
        center = prepared[index]
        window = [
            item for item in prepared[lo:hi]
            if item["end_seconds"] >= center["start_seconds"] - config.context_before_seconds
            and item["start_seconds"] <= center["end_seconds"] + config.context_after_seconds
        ]
        if len(window) < 3:
            continue
        if any(right["start_seconds"] - left["end_seconds"] > 8.0 for left, right in zip(window, window[1:])):
            continue
        window_text = " ".join(segment["text"] for segment in window)
        has_question = any(
            bool(tokens := [_norm_token(m.group()) for m in _TOKEN_RE.finditer(segment["text"])])
            and tokens[0] in _QUESTION_START
            for segment in window[:-1]
        )
        response = any(
            (_TOKEN_RE.search(left["text"]) is not None)
            and _norm_token(_TOKEN_RE.search(left["text"]).group()) in _QUESTION_START
            and right["start_seconds"] - left["end_seconds"] <= 8.0 and (_TOKEN_RE.search(right["text"]) is not None)
            and _norm_token(_TOKEN_RE.search(right["text"]).group()) in _RESPONSE_START
            for left, right in zip(window, window[1:])
        )
        has_reasoning = any(word in {_norm_token(m.group()) for m in _TOKEN_RE.finditer(window_text)} for word in {"because", "but", "remember", "when"})
        if not (has_question and response and has_reasoning):
            continue
        if any(event["category"] == "interesting_conversation" and event["start_seconds"] <= prepared[index]["end_seconds"] for event in raw_events):
            continue
        event_segments = window
        start, end = event_segments[0]["start_seconds"], event_segments[-1]["end_seconds"]
        rate = sum(len(_TOKEN_RE.findall(item["text"])) for item in event_segments) / max(.1, end - start)
        score = min(100.0, round((.48 * .55 + .22 * .75 + .20 * min(1.0, len(event_segments) / 5) + .10 * min(1.0, rate / 3)) * 100, 1))
        if score < config.min_event_score:
            continue
        ids = [item["segment_id"] for item in event_segments]
        evidence = [{"code": "question_response_reasoning", "start_seconds": start, "end_seconds": end, "segment_ids": ids}]
        material = {"source": source_identity, "category": "interesting_conversation", "start": round(start, 3), "end": round(end, 3), "segments": ids}
        event_id = "te-" + hashlib.sha256(json.dumps(material, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:16]
        raw_events.append({
            "event_id": event_id, "source_identity": source_identity,
            "start_seconds": start, "end_seconds": end,
            "trigger_start_seconds": start, "trigger_end_seconds": end,
            "category": "interesting_conversation", "transcript_score": score,
            "evidence_strength": "moderate",
            "transcript_context": [{"segment_id": item["segment_id"], "start_seconds": item["start_seconds"], "end_seconds": item["end_seconds"], "text": item["text"]} for item in event_segments],
            "selection_reasons": [
                {"code": "multi_turn_question_response", "detail": "Adjacent transcript segments form a question and follow-up pattern."},
                {"code": "narrative_or_reasoning_context", "detail": "Surrounding dialogue includes a reasoning or contrast marker."},
            ],
            "evidence": evidence,
            "available_signals": ["transcript"], "unavailable_signals": ["audio", "visual"],
            "quality_warnings": ["speaker_identity_unavailable"],
        })
    events = _merge_events(raw_events, config)
    if len(events) > config.max_events_per_chunk:
        raise TranscriptAnalysisError("Transcript event count exceeds configured per-chunk safety limit")
    return events


def _canonical_hash(value: Any) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, path)
    except BaseException:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass
        raise


_EVENT_CATEGORIES = {
    "excitement", "funny_dialogue_candidate", "surprise", "frustration", "panic",
    "celebration", "gaming_slang", "interesting_conversation", "unexpected_reaction",
}
_CODE_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")


def _validate_event(event: dict[str, Any], *, source_identity: str, source_duration: float) -> None:
    required = {
        "event_id", "source_identity", "start_seconds", "end_seconds", "category",
        "transcript_score", "evidence_strength", "trigger_start_seconds", "trigger_end_seconds",
        "transcript_context", "selection_reasons", "evidence",
        "available_signals", "unavailable_signals", "quality_warnings",
    }
    if set(event) != required:
        raise ValueError("Transcript event does not match schema v1 fields")
    if not isinstance(event["event_id"], str) or not re.fullmatch(r"te-[0-9a-f]{16}", event["event_id"]):
        raise ValueError("Transcript event ID is invalid")
    if event["evidence_strength"] not in {"weak", "moderate", "strong"}:
        raise ValueError("Transcript event evidence strength is invalid")
    if event["source_identity"] != source_identity or event["category"] not in _EVENT_CATEGORIES:
        raise ValueError("Transcript event source or category is invalid")
    start, end = _finite_time(event["start_seconds"]), _finite_time(event["end_seconds"])
    trigger_start = _finite_time(event["trigger_start_seconds"])
    trigger_end = _finite_time(event["trigger_end_seconds"])
    score = _finite_time(event["transcript_score"])
    if start is None or end is None or trigger_start is None or trigger_end is None or end < start or start < 0 or end > source_duration + 1e-3 or trigger_start < start or trigger_end > end or trigger_end < trigger_start:
        raise ValueError("Transcript event timestamp range is invalid")
    if score is None or not 0 <= score <= 100:
        raise ValueError("Transcript event score is invalid")
    if event["available_signals"] != ["transcript"] or event["unavailable_signals"] != ["audio", "visual"]:
        raise ValueError("Transcript event signal availability is invalid")
    if not isinstance(event["transcript_context"], list) or not 1 <= len(event["transcript_context"]) <= 10:
        raise ValueError("Transcript event context is invalid")
    for context in event["transcript_context"]:
        if not isinstance(context, dict) or set(context) != {"segment_id", "start_seconds", "end_seconds", "text"}:
            raise ValueError("Transcript event context segment is invalid")
        cstart, cend = _finite_time(context["start_seconds"]), _finite_time(context["end_seconds"])
        if not isinstance(context["segment_id"], str) or not isinstance(context["text"], str) or cstart is None or cend is None or cstart < 0 or cend < cstart or cend > source_duration + 1e-3:
            raise ValueError("Transcript event context range is invalid")
    if not isinstance(event["selection_reasons"], list) or len(event["selection_reasons"]) > 30:
        raise ValueError("Transcript event reason count is invalid")
    for reason in event["selection_reasons"]:
        if not isinstance(reason, dict) or set(reason) != {"code", "detail"} or not isinstance(reason["detail"], str) or not _CODE_RE.fullmatch(str(reason["code"])):
            raise ValueError("Transcript event reason is invalid")
    if not event["selection_reasons"]:
        raise ValueError("Transcript event must contain an explainable reason")
    if not isinstance(event["evidence"], list) or len(event["evidence"]) > 100:
        raise ValueError("Transcript event evidence count is invalid")
    for evidence in event["evidence"]:
        if not isinstance(evidence, dict) or set(evidence) != {"code", "start_seconds", "end_seconds", "segment_ids"}:
            raise ValueError("Transcript event evidence is invalid")
        estart, eend = _finite_time(evidence["start_seconds"]), _finite_time(evidence["end_seconds"])
        if not _CODE_RE.fullmatch(str(evidence["code"])) or estart is None or eend is None or estart < 0 or eend < estart or eend > source_duration + 1e-3 or not evidence["segment_ids"]:
            raise ValueError("Transcript event evidence range is invalid")
    if not event["evidence"] or not isinstance(event["quality_warnings"], list) or any(not isinstance(item, str) for item in event["quality_warnings"]):
        raise ValueError("Transcript event evidence/warnings are invalid")


def _load_input_checkpoint(
    job_dir: Path, manifest: dict[str, Any], chunk: dict[str, Any],
    transcript_record: dict[str, Any] | None, config: TranscriptAnalysisConfig,
) -> dict[str, Any]:
    index = int(chunk["index"])
    chunk_id = f"chunk-{index:05d}"
    result: dict[str, Any] = {"chunk_id": chunk_id, "segments": None, "sha256": None, "issue": None}
    if not transcript_record or transcript_record.get("status") != "complete":
        result["issue"] = {"chunk_id": chunk_id, "code": "missing_transcript_checkpoint"}
        return result
    raw_path = Path(str(transcript_record.get("path", "")))
    path = raw_path if raw_path.is_absolute() else job_dir / raw_path
    try:
        path = path.resolve(strict=True)
        path.relative_to(job_dir.resolve())
    except (OSError, ValueError):
        result["issue"] = {"chunk_id": chunk_id, "code": "transcript_checkpoint_path_invalid"}
        return result
    try:
        size = path.stat().st_size
        if size <= 0 or size > config.max_checkpoint_bytes:
            raise ValueError("checkpoint_size_invalid")
        digest = _sha256(path)
        result["sha256"] = digest
        if digest != transcript_record.get("document_sha256"):
            raise ValueError("transcript_checkpoint_checksum_mismatch")
        document = json.loads(path.read_text(encoding="utf-8"))
        _validate_transcript_document(document)
        source = manifest.get("source", {})
        source_identity = source.get("fingerprint")
        duration = float(source["duration_seconds"])
        expected_chunk = {
            "chunk_id": chunk_id,
            "start_seconds": float(chunk["start_seconds"]),
            "end_seconds": float(chunk["end_seconds"]),
            "audio_sha256": chunk.get("sha256"),
        }
        if document.get("job_id") != manifest.get("job_id") or document.get("source") != {"identity": source_identity, "duration_seconds": duration} or document.get("chunk") != expected_chunk:
            raise ValueError("transcript_checkpoint_identity_mismatch")
        if transcript_record.get("audio_sha256") != chunk.get("sha256"):
            raise ValueError("transcript_checkpoint_identity_mismatch")
        if document.get("schema_version") != TRANSCRIPT_SCHEMA_VERSION or document.get("configuration") != manifest.get("transcription", {}).get("configuration") or document.get("model") != manifest.get("transcription", {}).get("model") or document.get("configuration", {}).get("language") != "en" or document.get("configuration", {}).get("task") != "transcribe":
            raise ValueError("transcript_checkpoint_not_english_transcription")
        segments = document.get("segments")
        if not isinstance(segments, list) or len(segments) > config.max_segments_per_chunk:
            raise ValueError("transcript_segment_count_invalid")
        result["segments"] = [dict(segment, chunk_id=chunk_id) for segment in segments]
        return result
    except (OSError, json.JSONDecodeError, TranscriptionError, ValueError, TypeError, KeyError) as exc:
        code = str(exc) if str(exc) in {
            "checkpoint_size_invalid", "transcript_checkpoint_checksum_mismatch",
            "transcript_checkpoint_identity_mismatch", "transcript_checkpoint_not_english_transcription",
            "transcript_segment_count_invalid",
        } else "transcript_checkpoint_corrupt"
        result["issue"] = {"chunk_id": chunk_id, "code": code}
        return result


def _valid_event_checkpoint(path: Path, expected: dict[str, Any], max_bytes: int, source_duration: float) -> dict[str, Any] | None:
    try:
        if not path.is_file() or path.stat().st_size <= 0 or path.stat().st_size > max_bytes:
            return None
        value = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(value, dict) or value.get("status") != "complete" or any(value.get(key) != val for key, val in expected.items()):
            return None
        events = value.get("events")
        if not isinstance(events, list) or any(not isinstance(event, dict) for event in events):
            return None
        for event in events:
            _validate_event(event, source_identity=expected["source_identity"], source_duration=source_duration)
        return value
    except (OSError, ValueError, TypeError, KeyError):
        return None


def _tail(segments: Sequence[dict[str, Any]], count: int) -> list[dict[str, Any]]:
    return [dict(item) for item in segments[-count:]] if count else []


def _head(segments: Sequence[dict[str, Any]], count: int) -> list[dict[str, Any]]:
    return [dict(item) for item in segments[:count]] if count else []


def _write_package(
    path: Path, *, job_id: str, source_identity: str, source_duration: float,
    config: TranscriptAnalysisConfig, config_hash: str,
    chunk_paths: Sequence[Path], chunk_statuses: Sequence[dict[str, Any]],
    warnings: Sequence[dict[str, str]], max_bytes: int,
) -> tuple[int, str]:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    event_count = 0
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write("{")
            header = {
                "schema_version": EVENT_SCHEMA_VERSION,
                "analysis_stage": "transcript_analysis",
                "job_id": job_id,
                "source": {"identity": source_identity, "duration_seconds": source_duration},
                "analyzer": {"name": ANALYZER_NAME, "version": ANALYZER_VERSION, "config_sha256": config_hash, "configuration": config.as_dict()},
                "available_signals": ["transcript"],
                "unavailable_signals": ["audio", "visual"],
                "chunk_statuses": list(chunk_statuses),
            }
            # Keep the events array streaming; no whole-video event list is constructed.
            for key, value in header.items():
                stream.write(json.dumps(key) + ":" + json.dumps(value, ensure_ascii=False, separators=(",", ":")) + ",")
            stream.write('"events":[')
            first = True
            for checkpoint_path in chunk_paths:
                try:
                    if not checkpoint_path.is_file() or checkpoint_path.stat().st_size > max_bytes:
                        continue
                    record = json.loads(checkpoint_path.read_text(encoding="utf-8"))
                    if record.get("status") != "complete" or not isinstance(record.get("events"), list):
                        continue
                    for event in record["events"]:
                        if not first:
                            stream.write(",")
                        stream.write(json.dumps(event, ensure_ascii=False, separators=(",", ":"), allow_nan=False))
                        first = False
                        event_count += 1
                except (OSError, json.JSONDecodeError):
                    continue
            status = "partial" if warnings else ("no_meaningful_highlights" if event_count == 0 else "complete")
            stream.write('],"status":' + json.dumps(status) + ',"analysis_warnings":')
            stream.write(json.dumps(list(warnings), ensure_ascii=False, separators=(",", ":")))
            stream.write("}")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, path)
    except BaseException:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass
        raise
    return event_count, status


def analyze_transcript_job(
    job_dir: str | Path, *, config: TranscriptAnalysisConfig | None = None,
    output_path: str | Path | None = None,
) -> dict[str, Any]:
    """Analyze verified English transcript chunks sequentially and atomically.

    At most the current and following transcript chunk are loaded. Per-chunk
    event checkpoints bind to the input, neighbors and configuration; the final
    JSON streams checkpoint events rather than holding the full source result.
    """
    config = config or TranscriptAnalysisConfig()
    job_dir = Path(job_dir).expanduser().resolve()
    try:
        manifest = read_manifest(job_dir / "job.json")
        source = manifest["source"]
        source_identity = source["fingerprint"]
        duration = float(source["duration_seconds"])
        job_id = manifest["job_id"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise TranscriptAnalysisError(f"Cannot validate source job manifest: {exc}") from exc
    if not source_identity or not math.isfinite(duration) or duration <= 0:
        raise TranscriptAnalysisError("Job source identity or duration is invalid")
    transcription = manifest.get("transcription", {})
    config_record = transcription.get("configuration", {})
    if config_record and (config_record.get("language") != "en" or config_record.get("task") != "transcribe"):
        raise TranscriptAnalysisError("Transcript analysis requires English transcription checkpoints")
    if transcription.get("source_identity") not in (None, source_identity):
        raise TranscriptAnalysisError("Transcription manifest source identity mismatch")
    audio_chunks = sorted(
        (item for item in manifest.get("chunks", []) if item.get("status") == "complete"),
        key=lambda item: int(item["index"]),
    )
    if not audio_chunks:
        raise TranscriptAnalysisError("No completed audio chunks are listed in the source manifest")
    manifest_warnings: list[dict[str, str]] = []
    seen_indices: set[int] = set()
    previous_end = 0.0
    for position, chunk in enumerate(audio_chunks):
        try:
            index = int(chunk["index"])
            chunk_start, chunk_end = float(chunk["start_seconds"]), float(chunk["end_seconds"])
        except (KeyError, TypeError, ValueError) as exc:
            raise TranscriptAnalysisError("Audio chunk manifest contains invalid offsets or index") from exc
        if index in seen_indices or not math.isfinite(chunk_start) or not math.isfinite(chunk_end) or chunk_start < 0 or chunk_end <= chunk_start or chunk_end > duration + 1e-3:
            raise TranscriptAnalysisError("Audio chunk manifest contains duplicate indices or invalid source ranges")
        seen_indices.add(index)
        if position == 0 and chunk_start > 1e-3:
            manifest_warnings.append({"chunk_id": f"chunk-{index:05d}", "code": "source_chunk_coverage_gap"})
        elif chunk_start > previous_end + 1e-3:
            manifest_warnings.append({"chunk_id": f"chunk-{index:05d}", "code": "source_chunk_coverage_gap"})
        elif chunk_start < previous_end - 1e-3:
            raise TranscriptAnalysisError("Audio chunks overlap or are out of source order")
        previous_end = chunk_end
    if previous_end < duration - 1e-3:
        manifest_warnings.append({"chunk_id": "", "code": "source_chunk_coverage_gap"})
    transcript_records = transcription.get("chunks", {})
    config_hash = _canonical_hash({"analyzer_version": ANALYZER_VERSION, **config.as_dict()})
    out_dir = job_dir / "highlights" / "transcript-analysis"
    chunk_dir = out_dir / "chunks"
    chunk_dir.mkdir(parents=True, exist_ok=True)
    output_path = Path(output_path).resolve() if output_path else out_dir / "transcript-events-v1.json"
    try:
        output_path.relative_to(job_dir)
    except ValueError as exc:
        raise TranscriptAnalysisError("Transcript event output must stay inside the job directory") from exc
    input_rows: list[dict[str, Any]] = []
    warnings: list[dict[str, str]] = list(manifest_warnings)
    chunk_paths: list[Path] = []
    chunk_statuses: list[dict[str, Any]] = []
    processed_chunks = 0
    reused_chunks = 0

    def load_at(position: int) -> dict[str, Any] | None:
        if position >= len(audio_chunks):
            return None
        chunk = audio_chunks[position]
        chunk_id = f"chunk-{int(chunk['index']):05d}"
        return _load_input_checkpoint(job_dir, manifest, chunk, transcript_records.get(chunk_id), config)

    current = load_at(0)
    following = load_at(1)
    previous_tail: list[dict[str, Any]] = []
    for position, chunk in enumerate(audio_chunks):
        assert current is not None
        chunk_id = current["chunk_id"]
        chunk_start, chunk_end = float(chunk["start_seconds"]), float(chunk["end_seconds"])
        next_head = _head(following["segments"], config.context_segments) if following and following["segments"] is not None else []
        dependencies = {
            "source_identity": source_identity,
            "chunk_id": chunk_id,
            "transcript_sha256": current["sha256"],
            "previous_transcript_sha256": input_rows[-1]["sha256"] if input_rows and input_rows[-1].get("valid") else None,
            "next_transcript_sha256": following["sha256"] if following and following.get("segments") is not None else None,
            "config_sha256": config_hash,
        }
        event_path = chunk_dir / f"{chunk_id}.json"
        chunk_paths.append(event_path)
        if current["issue"]:
            warnings.append(current["issue"])
            _atomic_json(event_path, {**dependencies, "status": "invalid_input", "issue": current["issue"], "events": []})
            chunk_statuses.append({"chunk_id": chunk_id, "status": "invalid_input"})
            current_segments: list[dict[str, Any]] = []
            previous_tail = []
        else:
            current_segments = current["segments"]
            previous_sha = dependencies["previous_transcript_sha256"]
            if position and previous_sha is None:
                previous_tail = []
            expected = {**dependencies, "previous_transcript_sha256": previous_sha}
            cached = _valid_event_checkpoint(event_path, expected, config.max_checkpoint_bytes, duration)
            if cached is not None:
                reused_chunks += 1
                chunk_statuses.append({"chunk_id": chunk_id, "status": "reused"})
            else:
                focus = [dict(item) for item in current_segments]
                combined = previous_tail + focus + next_head
                events = detect_transcript_events(
                    combined, source_identity=source_identity, source_duration=duration,
                    config=config, focus_chunk_id=chunk_id,
                )
                for event in events:
                    _validate_event(event, source_identity=source_identity, source_duration=duration)
                checkpoint = {**dependencies, "status": "complete", "events": events}
                _atomic_json(event_path, checkpoint)
                processed_chunks += 1
                chunk_statuses.append({"chunk_id": chunk_id, "status": "processed", "events": len(events)})
            previous_tail = _tail(current_segments, config.context_segments)
        input_rows.append({"chunk_id": chunk_id, "sha256": current.get("sha256"), "valid": current.get("segments") is not None})
        if following and following.get("issue"):
            warnings.append({"chunk_id": following["chunk_id"], "code": "adjacent_transcript_checkpoint_unavailable"})
        current, following = following, load_at(position + 2)

    # A failed transcription run is incomplete even if some chunk checkpoints exist.
    if transcription.get("status") != "complete":
        warnings.append({"chunk_id": "", "code": "transcription_stage_incomplete"})
    event_count, status = _write_package(
        output_path, job_id=job_id, source_identity=source_identity,
        source_duration=duration, config=config, config_hash=config_hash,
        chunk_paths=chunk_paths, chunk_statuses=chunk_statuses,
        warnings=warnings, max_bytes=config.max_checkpoint_bytes,
    )
    return {
        "status": status,
        "job_id": job_id,
        "source_identity": source_identity,
        "source_duration_seconds": duration,
        "processed_chunks": processed_chunks,
        "reused_chunks": reused_chunks,
        "invalid_chunks": sum(1 for item in chunk_statuses if item["status"] == "invalid_input"),
        "event_count": event_count,
        "output_path": str(output_path),
        "analysis_warnings": warnings,
    }
