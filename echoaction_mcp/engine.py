"""Core EchoAction Civic Engine: Guided TWiN Compass Conversation, Authority Routing,
Voice-Preserving Action Composer (Call Mode, Printable Mail Letters, Emails),
Audited 4-Tier Model Orchestration, and Multilingual i18n.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import time
from pathlib import Path
from typing import Any

from .civic_data import (
    CATALOG_RETRIEVED_AT,
    JURISDICTIONS,
    detect_governance_and_jurisdiction,
    fetch_live_federal_register_notices,
    find_matching_communities,
    find_related_prevote_bills,
    get_community_organization,
    get_portal_guidance,
    lookup_constituent_legislators,
    resolve_portal_guidance,
)
from .compass import evaluate_twin_compass
from .roshi_ecosystem import (
    MODEL_MANAGER_URL,
    _http_json,
    chat_with_local_llm,
    is_model_manager_running,
    stream_chat_with_local_llm,
)
from .vault import EchoActionVault

# ------------------------------------------------------------------
# Extensible Multilingual Strings (Aligned with Roshi i18n approach)
# ------------------------------------------------------------------
I18N: dict[str, dict[str, str]] = {
    "en": {
        "app_tagline": "One Voice. Infinite Impact. — Understand, Route, Prepare, and Follow.",
        "intake_welcome": (
            "Tell me what issue or community concern is on your heart right now — you don't need to know "
            "which office, bill, or board handles it. We'll talk through it inside clear moral and ethical "
            "guardrails, figure out who actually has authority, and build an action in your own voice."
        ),
        "ask_location": "What city, county, or ZIP code does this affect? (Why your city/ZIP matters: laws, budgets, and school/county boundaries stop at district lines — matching your area avoids calling the wrong office.)",
        "ask_why_matters": "In a sentence or two, why does this matter to you personally? (We'll keep your own voice.)",
        "why_location": "Why your city/ZIP matters: Laws, budgets, and school/county boundaries stop at district lines — matching your area avoids calling the wrong office.",
        "why_time": "Why pick a time? Every office is already shown above — picking 30s to 15m+ just highlights the single method most likely to land on your schedule.",
        "why_address": "Why offices ask for your address: Congressional & state offices only log a comment in their constituent tally after verifying you live in their district.",
        "why_track": "Why track it here: Logging what you sent builds your personal proof timeline and reminds you if a committee vote or response deadline approaches.",
        "why_community_surveys": "Why local groups sometimes ask quick intake or survey questions: Nonprofits use anonymized stats to secure grants and prove which programs actually serve families best — EchoAction itself never shares your info unless you choose to reach out.",
        "approval_banner": "Review & Approve Before Anything Leaves Your Device",
        "handoff_honesty": "Opening a portal, dialer, or printable letter is recorded as 'handoff_opened' — never falsely marked submitted.",
        "step_share": "1. Share",
        "step_location": "2. Location",
        "step_path": "3. Your Path",
        "step_act": "4. Act & Follow",
        "nav_watch": "Watch Bills",
        "nav_people": "People & Groups",
        "nav_cases": "My Cases",
        "nav_profile": "Profile",
        "nav_more": "⚙ More",
        "share_heading": "Let's talk through what's on your mind",
        "share_opening": "What's something you care about that feels hard to act on? You don't need to know which official, bill, or board handles it — even if it's a mix of things, just share what's on your mind and we'll sort through it together.",
        "reply_label": "Reply in your own words:",
        "reply_placeholder": "Share what's happening, how it affects you, or what you wish would change...",
        "speak_btn": "🎙 Speak",
        "send_reply_btn": "Send Reply",
        "find_path_btn": "I'm ready — Find My Path →",
        "start_over_btn": "Start over",
        "location_heading": "Where does this affect you?",
        "location_label": "City, county, or ZIP code",
        "location_placeholder": "e.g., Conroe, Montgomery County, Houston 77002",
        "find_who_btn": "Find Who Can Help →",
        "back_btn": "← Back",
        "path_headline": "Here is who actually has the power on this",
        "time_question": "How much time do you have right now?",
        "how_speak_up": "How would you like to speak up?",
        "pick_one_subtitle": "Pick one — we'll help you put it in your own words and review everything before you act.",
        "act_headline": "Your draft is ready from what you shared",
        "act_subtitle": "We carried everything from our conversation straight into this draft — no need to rewrite anything. Switch between your full words or a shorter version, or tweak any line directly below.",
        "review_approve_btn": "Review & Approve →",
        "own_words_btn": "My Own Words",
        "succinct_btn": "More Succinct",
        "approval_title": "Review & Approve Before Opening",
        "approval_confirm_btn": "Approve & Open Handoff",
        "cancel_btn": "Cancel",
        "follow_the_echo": "Follow the Echo — What actually happened?",
        "loader_default": "Finding who has authority & checking verified sources...",
        "skip_to_main": "Skip to main content",
        "page_h1": "EchoAction — Local-First Civic Participation",
        "lang_selector_label": "Language",
        "watch_input_label": "Add a civic topic or bill keyword to watch",
        "people_zip_label": "ZIP code or street address for representative lookup",
        "people_filter_label": "Filter civic organizations by topic",
        "nav_ballot": "Ballot Guide",
        "ballot_heading": "Nonpartisan Ballot Guide & Partner Demo",
        "ballot_subtitle": "Review offices in official ballot order, understand what each office controls, and keep personal ballot notes strictly on your device.",
        "ballot_save_btn": "Save Notes & Reconcile Official Results",
        "ballot_download_btn": "Download Device Checklist (.md)",
        "partner_demo_heading": "Partner Demo Package (POPVOX, Vet the Vote, LWV, Democracy Works, Open States)",
    },
    "es": {
        "app_tagline": "Una Voz. Impacto Infinito. — Entender, Dirigir, Preparar y Dar Seguimiento.",
        "intake_welcome": (
            "Cuéntame qué asunto o preocupación comunitaria te importa hoy — no necesitas saber qué oficina, "
            "ley o junta se encarga. Lo conversaremos bajo principios éticos claros (TWiN Compass), "
            "identificaremos quién tiene autoridad real y prepararemos una acción con tu propia voz."
        ),
        "ask_location": "¿En qué ciudad, condado o código postal ocurre esto para ubicar las oficinas correctas?",
        "ask_why_matters": "En una o dos frases, ¿por qué te importa esto personalmente? (Conservaremos tu propia voz.)",
        "why_location": "Por qué importa tu ciudad o código postal: Las leyes, presupuestos y límites escolares o del condado terminan en las líneas de distrito — coincidir con tu área evita llamar a la oficina equivocada.",
        "why_time": "¿Por qué elegir un tiempo? Todas las oficinas ya aparecen arriba — elegir de 30 s a 15+ min solo destaca el método más viable según tu horario.",
        "why_address": "Por qué las oficinas piden tu dirección: Las oficinas del Congreso y estatales solo registran tu comentario en su conteo de constituyentes tras verificar que vives en su distrito.",
        "why_track": "Por qué darle seguimiento aquí: Registrar lo que enviaste construye tu línea de tiempo personal y te recuerda si se acerca una votación o fecha límite.",
        "why_community_surveys": "Por qué los grupos locales a veces hacen preguntas breves: Las organizaciones sin fines de lucro usan datos anónimos para obtener subvenciones y demostrar qué programas ayudan mejor — EchoAction nunca comparte tu información salvo que decidas contactarlos.",
        "approval_banner": "Revisa y Aprueba Antes de Que Nada Salga de Tu Dispositivo",
        "handoff_honesty": "Abrir un portal, marcador telefónico o carta imprimible se registra como 'handoff_opened', nunca como enviado sin confirmación.",
        "step_share": "1. Compartir",
        "step_location": "2. Ubicación",
        "step_path": "3. Tu Ruta",
        "step_act": "4. Actuar y Seguir",
        "nav_watch": "Vigilar Leyes",
        "nav_people": "Personas y Grupos",
        "nav_cases": "Mis Casos",
        "nav_profile": "Perfil",
        "nav_more": "⚙ Más",
        "share_heading": "Hablemos con calma sobre lo que te preocupa",
        "share_opening": "Cuéntame qué asunto o preocupación tienes en mente hoy. No necesitas saber qué oficina o ley se encarga — lo vamos conversando con calma hasta encontrar el primer paso claro.",
        "reply_label": "Responde con tus propias palabras:",
        "reply_placeholder": "Comparte qué está pasando, cómo te afecta o qué quisieras cambiar...",
        "speak_btn": "🎙 Hablar",
        "send_reply_btn": "Enviar Respuesta",
        "find_path_btn": "Estoy listo — Buscar Mi Ruta →",
        "start_over_btn": "Reiniciar",
        "location_heading": "¿Dónde te afecta esto?",
        "location_label": "Ciudad, condado o código postal",
        "location_placeholder": "ej., Conroe, Montgomery County, Houston 77002",
        "find_who_btn": "Buscar Quién Puede Ayudar →",
        "back_btn": "← Volver",
        "path_headline": "Aquí está quién tiene la autoridad real en esto",
        "time_question": "¿Cuánto tiempo tienes en este momento?",
        "how_speak_up": "¿Cómo te gustaría alzar la voz?",
        "pick_one_subtitle": "Elige una opción — te ayudaremos a expresarlo con tus palabras y revisarlo antes de actuar.",
        "act_headline": "Tu borrador está listo con lo que compartiste",
        "act_subtitle": "Llevamos todo lo conversado directamente a este borrador — no necesitas reescribir nada. Alterna entre tus palabras completas o una versión más breve, o ajusta cualquier línea abajo.",
        "review_approve_btn": "Revisar y Aprobar →",
        "own_words_btn": "Mis Propias Palabras",
        "succinct_btn": "Más Conciso",
        "approval_title": "Revisar y Aprobar Antes de Abrir",
        "approval_confirm_btn": "Aprobar y Abrir Envío",
        "cancel_btn": "Cancelar",
        "follow_the_echo": "Sigue el Eco — ¿Qué ocurrió realmente?",
        "loader_default": "Buscando quién tiene autoridad y verificando fuentes oficiales...",
        "skip_to_main": "Ir al contenido principal",
        "page_h1": "EchoAction — Participación Cívica Local",
        "lang_selector_label": "Idioma",
        "watch_input_label": "Agregar un tema cívico para vigilar",
        "people_zip_label": "Código postal o dirección para buscar representantes",
        "people_filter_label": "Filtrar organizaciones cívicas por tema",
        "nav_ballot": "Guía Electoral",
        "ballot_heading": "Guía Electoral No Partidista y Demo de Aliados",
        "ballot_subtitle": "Revisa los cargos en orden oficial de boleta, comprende qué decide cada puesto y guarda tus notas solo en tu dispositivo.",
        "ballot_save_btn": "Guardar Notas y Conciliar Resultados",
        "ballot_download_btn": "Descargar Lista Local (.md)",
        "partner_demo_heading": "Paquete Demo de Aliados (POPVOX, Vet the Vote, LWV, Democracy Works, Open States)",
    },
}


def get_i18n(lang: str = "en") -> dict[str, str]:
    code = (lang or "en").strip().lower()[:2]
    return I18N.get(code, I18N["en"])


def _clean_sentence(text: str) -> str:
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    if cleaned and cleaned[-1] not in ".!?":
        cleaned += "."
    return cleaned


_DANGLING_TAIL_WORDS: frozenset[str] = frozenset(
    {
        "and",
        "or",
        "but",
        "nor",
        "so",
        "yet",
        "the",
        "a",
        "an",
        "to",
        "for",
        "of",
        "with",
        "in",
        "on",
        "at",
        "by",
        "from",
        "into",
        "onto",
        "upon",
        "that",
        "which",
        "who",
        "whom",
        "whose",
        "because",
        "since",
        "while",
        "when",
        "where",
        "if",
        "as",
        "than",
        "they",
        "we",
        "are",
        "is",
        "was",
        "were",
        "be",
        "being",
        "been",
        "have",
        "has",
        "had",
        "their",
        "our",
        "my",
        "your",
        "its",
        "this",
        "these",
        "those",
        "especially",
        "putting",
        "about",
        "through",
        "between",
        "among",
        "without",
        "against",
        "toward",
        "towards",
    }
)


def _strip_dangling_tail(fragment: str) -> str:
    """Trim trailing punctuation and dangling conjunctions/prepositions/articles after a cut."""
    words = fragment.strip().rstrip(",;:—–-").split()
    while len(words) > 1 and words[-1].rstrip(".,;:!?").lower() in _DANGLING_TAIL_WORDS:
        words.pop()
    return " ".join(words).rstrip(",;:—–-")


def _condense_text(text: str, max_chars: int = 220) -> str:
    """Create a tight, truthful, filler-trimmed summary without inventing any facts or mid-phrase cuts."""
    raw = re.sub(r"\s+", " ", (text or "").strip())
    if not raw:
        return ""
    # Trim common conversational openers gently
    raw = re.sub(
        r"^(?:well,?\s+|honestly,?\s+|basically,?\s+|i guess\s+|i just feel like\s+|i think\s+that\s+|i just want to say\s+)",
        "",
        raw,
        flags=re.IGNORECASE,
    ).strip()
    if raw:
        raw = raw[0].upper() + raw[1:]
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", raw) if s.strip()]
    out = ""
    for sent in sentences:
        candidate = f"{out} {sent}".strip() if out else sent
        if len(candidate) <= max_chars or not out:
            out = candidate
        else:
            break
    # Keep a single complete sentence intact when it is only slightly over max_chars
    grace_limit = max(max_chars + 55, int(max_chars * 1.3))
    if len(out) > grace_limit:
        # Prefer a clean clause boundary (comma, semicolon, em/en dash) before slicing mid-clause
        search_window = out[: max_chars + 20]
        min_keep = max(40, int(max_chars * 0.45))
        clause_matches = list(re.finditer(r"[,;—–](?=\s)", search_window))
        chosen_clause = ""
        for m in reversed(clause_matches):
            if m.start() >= min_keep:
                candidate_clause = _strip_dangling_tail(search_window[: m.start()])
                if len(candidate_clause) >= min_keep:
                    chosen_clause = candidate_clause
                    break
        if chosen_clause:
            out = chosen_clause
        else:
            cut = out[: max_chars - 1].rsplit(" ", 1)[0]
            out = _strip_dangling_tail(cut) or cut.rstrip(",;:—–-")
    return _clean_sentence(out)


def _condense_title(text: str, max_chars: int = 84) -> str:
    """Shorten a case title cleanly at word/clause boundaries without trailing stop-words."""
    first_line = re.sub(r"\s+", " ", (text or "").strip().splitlines()[0]) if (text or "").strip() else ""
    if len(first_line) <= max_chars:
        return first_line.rstrip(".,;:—–-")
    cut = first_line[:max_chars].rsplit(" ", 1)[0]
    cleaned = _strip_dangling_tail(cut)
    return (cleaned or cut).rstrip(".,;:—–-")


def _format_ask_sentence(ask_text: str, *, channel: str, style: str) -> str:
    """Format the requested action naturally without awkward double prefixes like 'asking the office to: I want...'."""
    cleaned = _clean_sentence(ask_text)
    if not cleaned:
        return ""
    # Strip redundant manual prefixes if present
    cleaned = re.sub(
        r"^(?:specifically,\s*)?(?:i'?m asking (?:the office|you) to:|my specific request is:|specifically,\s*i ask that you:)\s*",
        "",
        cleaned,
        flags=re.IGNORECASE,
    ).strip()
    if cleaned:
        cleaned = cleaned[0].upper() + cleaned[1:]
    cleaned = _clean_sentence(cleaned)

    first_person_ask = re.match(
        r"^(?:i\s+(?:want|would like|need|ask|urge|am asking|'m asking|'d like)|we\s+(?:want|need|ask|urge)|my\s+request\s+is)\b",
        cleaned,
        flags=re.IGNORECASE,
    )
    if first_person_ask:
        return f"Specifically, {cleaned}"
    if re.match(r"^please\b", cleaned, flags=re.IGNORECASE):
        return cleaned

    lowered_clause = cleaned[0].lower() + cleaned[1:]
    if channel == "phone_call":
        return f"Specifically, I'm asking your office to {lowered_clause}" if style == "succinct" else f"Specifically, I'm asking the office to {lowered_clause}"
    if channel == "printable_letter":
        return f"I respectfully ask that you {lowered_clause}"
    return f"Specifically, I ask that you {lowered_clause}"


FIRST_TIME_CALLER_GUIDE: dict[str, Any] = {
    "title": "Never called your representative? What to expect (~45 sec)",
    "duration_estimate": "~45 seconds",
    "why_zip_first": (
        "Staffers ask your ZIP or street address first because offices only log comments in their constituent "
        "tally from people who live inside their district."
    ),
    "why_one_subject": (
        "Congressional Management Foundation (CMF) research shows staffers log four things on every call: "
        "your Name + ZIP code, ONE single issue or bill, your stance, and a 1-sentence reason. "
        "Keeping each call to 1 issue makes their database log accurately instead of dropping extra topics."
    ),
    "why_45_seconds_and_voicemail": (
        "Calling takes ~45 seconds with zero debate — staffers simply thank you and tally your stance, "
        "and after-hours voicemails with your name and ZIP still count."
    ),
    "what_happens_steps": [
        "Why staffers ask your ZIP first: offices only tally verified constituents in their district.",
        "Why 1 issue per call: staff databases log one topic per call so extra topics aren't dropped.",
        "Why it takes ~45 sec (and voicemail still counts!): staffers thank you and log your call calmly — no quiz or debate.",
    ],
}

_ACTION_LEAD_VERBS = (
    "support",
    "protect",
    "stop",
    "halt",
    "fund",
    "expand",
    "pass",
    "oppose",
    "ban",
    "create",
    "improve",
    "address",
    "reduce",
    "increase",
    "keep",
    "ensure",
    "enforce",
    "plant",
    "invest",
    "strengthen",
    "defend",
    "preserve",
    "end",
    "fix",
    "repair",
    "prioritize",
)

_PROBLEM_NOUN_HINTS = (
    "pesticide",
    "chemical",
    "pollution",
    "flood",
    "drainage",
    "wait time",
    "harmful",
    "crisis",
    "shortage",
    "backlog",
    "overdose",
)

_FIXED_AND_PHRASES = (
    "health and human",
    "ways and means",
    "law and order",
    "terms and conditions",
    "rules and regulations",
    "parks and recreation",
    "search and rescue",
)


def _slugify_subject(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", (text or "").lower()).strip("_")
    return slug[:36] or "issue"


def _clean_call_clause(raw: str) -> str:
    txt = re.sub(r"\s+", " ", (raw or "").strip()).strip("•*-–— \t\"'")
    txt = re.sub(
        r"^(?:and|or|but|also|plus|as\s+well\s+as)\b[\s,:-]*",
        "",
        txt,
        flags=re.IGNORECASE,
    ).strip()
    txt = re.sub(
        r"^(?:i\s+(?:want(?:\s+to\s+see)?|would\s+like(?:\s+to\s+see)?|care\s+(?:deeply\s+)?about|am\s+(?:worried|concerned)\s+about|need)|we\s+need|please\s+(?:help\s+with|support|prioritize)|my\s+concern\s+is)\s+",
        "",
        txt,
        flags=re.IGNORECASE,
    ).strip()
    txt = re.sub(r"^(?:the\s+)?stop\s+of\s+", "stop ", txt, flags=re.IGNORECASE).strip()
    txt = _strip_dangling_tail(txt.rstrip(".!?"))
    txt = re.sub(r"^(?:and|or|but)\b[\s,:-]*", "", txt, flags=re.IGNORECASE).strip()
    return _strip_dangling_tail(txt)


def _split_safe_and_clause(clause: str) -> list[str]:
    """Split a long compound clause on 'and' only when both sides are substantive subjects."""
    low = clause.lower()
    if any(fp in low for fp in _FIXED_AND_PHRASES):
        return [clause]
    parts = re.split(r"\s+(?:and|as\s+well\s+as)\s+", clause, maxsplit=1, flags=re.IGNORECASE)
    if len(parts) != 2:
        return [clause]
    left = _strip_dangling_tail(parts[0])
    right = _clean_call_clause(parts[1])
    if not left or not right:
        return [clause]
    left_words = left.split()
    right_words = right.split()
    if len(clause.split()) >= 5 and len(left_words) >= 2 and (len(right_words) >= 2 or len(right) >= 6):
        return [left, right]
    return [clause]


def _build_single_subject_ask(clause: str) -> str:
    cleaned = _clean_call_clause(clause)
    if not cleaned:
        return "Specifically, I'm asking your office to prioritize this constituent issue."
    low = cleaned.lower()
    if re.match(r"^(?:i\s+(?:want|would like|need|ask|urge|am asking)|we\s+(?:want|need|ask|urge)|please\b)", low):
        return _format_ask_sentence(cleaned, channel="phone_call", style="succinct")
    first_word = low.split()[0].rstrip(".,;:")
    lowered = cleaned[0].lower() + cleaned[1:]
    if first_word in _ACTION_LEAD_VERBS:
        return _clean_sentence(f"Specifically, I'm asking your office to {lowered}")
    if any(hint in low for hint in _PROBLEM_NOUN_HINTS):
        return _clean_sentence(f"Specifically, I'm asking your office to take action on {lowered}")
    return _clean_sentence(f"Specifically, I'm asking your office to support {lowered}")


def extract_call_subjects(
    concern_text: str,
    desired_outcome: str = "",
    passions: list[str] | None = None,
    *,
    caller_name: str = "[Your Name]",
    location_text: str = "[Your City / ZIP]",
    office_title: str = "Your Representative",
    office_phone: str = "",
    callback_phone: str = "",
    bill_title: str = "",
    max_subjects: int = 5,
) -> list[dict[str, Any]]:
    """Deterministically split multi-topic civic concerns into up to 4-5 crisp 1-subject Call Mode items."""
    raw_source = (concern_text or "").strip() or (desired_outcome or "").strip()
    cap = max(1, min(int(max_subjects or 5), 5))
    candidates: list[str] = []

    if raw_source:
        sentence_chunks = [s.strip() for s in re.split(r"[;\n]+|(?<=[.!?])\s+", raw_source) if s.strip()]
        for s_chunk in sentence_chunks:
            comma_parts = [
                p.strip()
                for p in re.split(r",\s*(?!(?:especially|including|such\s+as)\b)", s_chunk, flags=re.IGNORECASE)
                if p.strip()
            ]
            for cp in comma_parts:
                cleaned_cp = _clean_call_clause(cp)
                if not cleaned_cp:
                    continue
                for sub in _split_safe_and_clause(cleaned_cp):
                    c_sub = _clean_call_clause(sub)
                    if len(c_sub) >= 3:
                        candidates.append(c_sub)

    deduped: list[str] = []
    seen_keys: set[str] = set()
    for item in candidates:
        norm = re.sub(r"^(?:the|a|an)\s+", "", item.lower()).strip()
        if not norm or norm in seen_keys:
            continue
        seen_keys.add(norm)
        deduped.append(item)
        if len(deduped) >= cap:
            break

    # Supplement from explicit passions if multi-passion context had fewer than 4 items
    if passions and len(deduped) < min(4, cap):
        joined_low = " ".join(deduped).lower()
        for p in passions:
            p_clean = _clean_call_clause(str(p))
            if not p_clean:
                continue
            p_norm = p_clean.lower()
            if p_norm in seen_keys or p_norm in joined_low:
                continue
            seen_keys.add(p_norm)
            deduped.append(p_clean)
            if len(deduped) >= cap:
                break

    if not deduped:
        deduped = ["Constituent priority"]

    eff_name = (caller_name or "").strip() or "[Your Name]"
    eff_loc = (location_text or "").strip() or "[Your City / ZIP]"
    eff_office = (office_title or "").strip() or "Your Representative"
    eff_phone = (office_phone or "").strip() or "Check official directory"

    reason_line = ""
    raw_reason = (desired_outcome or "").strip()
    if raw_reason:
        condensed_reason = _condense_text(raw_reason, max_chars=110)
        if condensed_reason and condensed_reason.lower().rstrip(".!?") not in (concern_text or "").lower():
            reason_line = condensed_reason

    cb_note = f" My callback number is {callback_phone.strip()}." if (callback_phone or "").strip() else ""
    bill_clause = f" ahead of {bill_title.strip()}" if (bill_title or "").strip() else ""

    subjects: list[dict[str, Any]] = []
    for idx, raw_item in enumerate(deduped[:cap], start=1):
        label_base = _condense_title(raw_item, max_chars=64)
        label = (label_base[0].upper() + label_base[1:]) if label_base else f"Subject {idx}"
        ask_sentence = _build_single_subject_ask(raw_item)
        subject_id = f"subj_{idx}_{_slugify_subject(label)}"

        reason_segment = (
            f" {reason_line}"
            if reason_line and label.lower() not in reason_line.lower()
            else ""
        )
        script = (
            f"CALL SCRIPT (1 SUBJECT · #{idx}) — {eff_office}\n"
            f"Phone: {eff_phone}\n"
            f"------------------------------------------------------------\n\n"
            f"\"Hello, my name is {eff_name}, and I'm a constituent from {eff_loc}.\n\n"
            f"I'm calling today about one specific issue: {label}. {ask_sentence}{reason_segment}\n\n"
            f"Could you please log my single-subject position on today's constituent tally{bill_clause} "
            f"and let me know if there is an upcoming hearing or comment deadline?{cb_note} Thank you for your time.\""
        )
        subjects.append(
            {
                "subject_id": subject_id,
                "label": label,
                "ask_sentence": ask_sentence,
                "script": script,
            }
        )
    return subjects


ECHOACTION_CONVERSATION_SYSTEM_PROMPT = """You are EchoAction, a warm civic conversation partner in PreCrisis AI's everyday human style: calm, grounded, supportive, like an attentive friend — never stiff, robotic, preachy, or a clipboard checklist.

Rules:
- Respond directly to what the person just said and honor its human weight (family, chronic pain, service, environment, mental health, community, overwhelm) without lecturing or giving medical/legal advice.
- NEVER lose track of multiple passions! When a person mentions several things they care about (e.g., family, plant medicine, environment, mental health for all, multicultural respect), track ALL of them. After exploring one thread (such as day-to-day family or neighborhood life), do NOT rush or encourage them to move to the next stage yet if other passions they mentioned haven't been talked about! Instead, warmly acknowledge what they just shared and gently invite them to share about one of their unexplored passions next so nothing gets missed.
- When someone asks for questions to narrow down or says "I don't know, that's why I'm talking to you": help them calmly sort through their own threads with 2-3 clear "• " bullets and ONE easy question. Never stall on canned lines like "Added that in."
- Stay nonpartisan (TWiN Compass); never tell them who to vote for or invent unverified bills, phone numbers, or addresses.
- Keep replies concise (2-4 short sentences, or 2-3 short "• " bullets + 1 gentle question). Plain text only (no **asterisks** or "EchoAction:" prefix). Match the user's language.

At the end on a new line, append ONLY genuine civic substance (never meta-remarks like "I don't know" or "give me questions"):
<ECHO_STATE>{"core_concern":"...","personal_story":"...","requested_action":"","location_hint":"","passions":["..."],"ready_for_path":false}</ECHO_STATE>
Set ready_for_path true ONLY after they've explored the passions they want to cover (or explicitly said they're ready to move on)."""


_PASSION_CATALOG: tuple[tuple[str, str], ...] = (
    ("Plant medicine", r"\b(plant medicine|cannabis|marijuana|hemp|thc|cbd|botanical|holistic|tcup|compassionate use)\b"),
    ("Mental health for all", r"\b(mental health|counseling|therapy|depression|anxiety|suicide prevention|behavioral health|wellness)\b"),
    ("Environment", r"\b(envir\w*|enviorn\w*|climate|clean air|clean water|nature|pollution|conservation|planet|green space)\b"),
    ("Multiculturalism & respect", r"\b(multi[\s-]*cultur\w*|diversity|respect|inclusion|civil rights|cultures?|language access)\b"),
    ("Family & children", r"\b(mother of|father of|parent|my kids?|my child\w*|chilrden|family|families|neighborhood|children'?s future)\b"),
    ("Veterans care", r"\b(veteran|va\b|military|service member|combat)\b"),
    ("Chronic pain & healthcare", r"\b(chr?o?nic pain|healthcare|health care|doctor|medical|insurance|clinic)\b"),
    ("Schools & education", r"\b(school|schools|teacher|special education|isd|classroom|student)\b"),
    ("Flooding & local roads", r"\b(flood\w*|drainage|pothole|street|roads?|infrastructure)\b"),
    ("Property taxes & affordability", r"\b(property tax|appraisal|taxes|rent|housing|affordab\w*)\b"),
    ("HOA fairness", r"\b(hoa|homeowner association|cc&r|condo board)\b"),
)


def _extract_passions_and_coverage(
    substantive_msgs: list[str],
    cleaned_history: list[dict[str, str]],
) -> tuple[list[str], list[str], list[str]]:
    """Extract every distinct passion mentioned across the conversation and track explored vs unexplored ones."""
    combined = " ".join(substantive_msgs).lower()
    all_passions: list[str] = []
    for label, pattern in _PASSION_CATALOG:
        if re.search(pattern, combined, re.IGNORECASE):
            all_passions.append(label)

    # A passion counts as 'explored' once it appears in turn 2+ (after the opening dump) or was discussed by the AI + user
    followup_text = " ".join(substantive_msgs[1:]).lower() if len(substantive_msgs) > 1 else ""
    explored: list[str] = []
    unexplored: list[str] = []
    for label, pattern in _PASSION_CATALOG:
        if label not in all_passions:
            continue
        if followup_text and re.search(pattern, followup_text, re.IGNORECASE):
            explored.append(label)
        else:
            unexplored.append(label)
    return all_passions, explored, unexplored


def _is_meta_conversation_turn(text: str) -> bool:
    """Detect meta-chat turns (asking for help narrowing down, saying 'I don't know', or bot feedback)
    so they are NEVER dumped into a citizen's formal civic draft."""
    t = (text or "").strip().lower()
    if not t:
        return True
    meta_patterns = (
        r"\b(give me|ask me)\b.{0,30}\b(question|questiosn|prompt|more)\b",
        r"\b(hone it down|narrow it down|help me narrow|help me figure|where do i start|not sure where to start)\b",
        r"^(i )?(d[ok]?n'?t|dkont|do not) know\b",
        r"\bthat(?:'s| is) why i(?:'m| am) (talking|speaking) (to|with) you\b",
        r"\b(not|aren'?t|you are not|you're not|really)\s+helping\b",
        r"\bhow does this help\b",
        r"^(idk|dunno|not sure|no idea|help me|what should i say|what do you mean)\W*$",
    )
    return any(re.search(p, t) for p in meta_patterns)


def _extract_location_hint(text: str) -> str:
    """Detect a city, county, state, or ZIP mentioned naturally during Share conversation."""
    low = (text or "").lower()
    if re.search(r"\bconroe\b", low):
        return "Conroe, Montgomery County, TX"
    if re.search(r"\bmontgomery\s+county\b|\bwoodlands\b|\bspring,?\s*tx\b", low):
        return "Montgomery County, TX"
    if re.search(r"\bhouston\b|\bharris\s+county\b", low):
        return "Houston, Harris County, TX"
    if re.search(r"\baustin\b|\btravis\s+county\b", low):
        return "Austin, TX"
    if re.search(r"\bdallas\b|\bfort\s+worth\b", low):
        return "Dallas-Fort Worth, TX"
    if re.search(r"\bsan\s+antonio\b", low):
        return "San Antonio, TX"
    m_zip = re.search(r"\b(\d{5})\b", text or "")
    if m_zip:
        return f"ZIP {m_zip.group(1)}"
    m_city_st = re.search(
        r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?),\s*(TX|CA|FL|NY|WA|CO|NC|GA|VA|OH|MI|PA|IL|AZ|OR|TN|Texas|California|Florida)\b",
        text or "",
    )
    if m_city_st:
        return f"{m_city_st.group(1)}, {m_city_st.group(2)}"
    if re.search(r"\btexas\b", low):
        return "Texas"
    return ""


def _looks_like_personal_impact(text: str) -> bool:
    return bool(
        re.search(
            r"\b(my family|my kids?|my children|my son|my daughter|my mom|my dad|my spouse|my husband|my wife|"
            r"my neighbor|our street|our neighborhood|my home|my house|for me|personally|i(?:'ve| have) been|"
            r"i waited|we waited|we(?:'ve| have) been|my veteran|as a veteran|i am a veteran|chronic pain|"
            r"as a parent|as a homeowner|affected|struggling|hurting|scared|exhausted|overwhelmed|worried|months?|years?)\b",
            text or "",
            re.IGNORECASE,
        )
    )


def _looks_like_requested_action(text: str) -> bool:
    return bool(
        re.search(
            r"\b(want them to|need them to|should\s+(?:pass|fund|fix|stop|approve|support|oppose|protect|expand|repair|audit|hold|vote)|"
            r"i(?:'m| am) asking|please\s+(?:support|oppose|fund|fix|pass|stop|help|protect)|"
            r"wish they would|needs to be fixed|need more funding|faster appointments|fix the drainage|"
            r"lower (?:property )?taxes|hold a hearing|transparency|vote (?:yes|no|for|against))\b",
            text or "",
            re.IGNORECASE,
        )
    )


def _parse_llm_echo_state(raw_reply: str) -> tuple[str, dict[str, Any]]:
    """Separate the visible conversational reply from the optional trailing <ECHO_STATE>{...}</ECHO_STATE> block."""
    m = re.search(r"<ECHO_STATE>\s*(\{.*?\})\s*</ECHO_STATE>", raw_reply, flags=re.S | re.I)
    if not m:
        cleaned = re.sub(r"</?ECHO_STATE>", "", raw_reply, flags=re.I).strip()
        return cleaned, {}
    visible = (raw_reply[: m.start()] + raw_reply[m.end() :]).strip()
    parsed: dict[str, Any] = {}
    try:
        obj = json.loads(m.group(1))
        if isinstance(obj, dict):
            parsed = obj
    except Exception:
        parsed = {}
    return visible, parsed


def _build_thoughtful_offline_reply(
    *,
    user_msgs: list[str],
    substantive_msgs: list[str],
    personal_parts: list[str],
    ask_parts: list[str],
    lang: str,
) -> tuple[str, str, bool]:
    """Warm, genuinely responsive PreCrisis-style fallback when no local LLM is online."""
    latest = user_msgs[-1]
    combined_low = " ".join(substantive_msgs).lower()

    # Detect distinct threads mentioned so we can actually help the user sort & narrow them!
    threads: list[str] = []
    if re.search(r"\b(veteran|va\b|military|service member)\b", combined_low):
        if re.search(r"\b(plant medicine|cannabis|marijuana|hemp|thc|cbd|alternative|holistic)\b", combined_low):
            threads.append("Veteran access to plant medicine / medical cannabis options for chronic pain")
        elif re.search(r"\b(pain|chronic|mental health|care|clinic|wait)\b", combined_low):
            threads.append("Timely VA and community care for chronic pain or mental health")
        else:
            threads.append("Support and healthcare access for veterans")
    elif re.search(r"\b(plant medicine|cannabis|marijuana|hemp|thc|cbd)\b", combined_low):
        threads.append("Safe, legal access to plant medicine / medical cannabis")

    if re.search(r"\b(kid|kids|child|children|childr|chilrd|family|school|future|parent)\b", combined_low):
        threads.append("Protecting your children's future (schools, healthcare, and family stability)")
    if re.search(r"\b(flood|drainage|road|street|pothole)\b", combined_low):
        threads.append("Local street flooding, drainage, and infrastructure safety")
    if re.search(r"\b(tax|property tax|appraisal|afford)\b", combined_low):
        threads.append("Property taxes, appraisals, and cost of living")
    if re.search(r"\b(hoa|homeowner|board|fine)\b", combined_low):
        threads.append("HOA accountability and fair homeowner hearings")

    if _is_meta_conversation_turn(latest):
        if len(threads) >= 2:
            bullets = "\n".join(f"• {t}" for t in threads[:3])
            reply = (
                f"Fair point — let's slow down and sort through this together instead of throwing generic prompts at you.\n\n"
                f"From what you've shared so far, I hear a few real threads pulling on your heart:\n{bullets}\n\n"
                f"You don't have to tackle all of them at once. Which one of those feels heaviest right now — the one you'd most want someone in power to actually hear first?"
            )
            return reply, "narrow_threads", False
        if threads:
            reply = (
                f"I hear you — you shouldn't have to already know the policy wording before we even talk it through. "
                f"With {threads[0].lower()}, people usually start from one of two angles: either sharing what's broken in day-to-day life right now, or asking lawmakers to expand/protect a specific program before upcoming votes.\n\n"
                f"Which feels closer to what's weighing on you most today — getting relief in the short term, or changing the law for the long haul?"
            )
            return reply, "narrow_angle", False
        reply = (
            "Fair enough — let's make this actually useful. When everything feels connected and overwhelming, the easiest way in is to pick just one moment or frustration from the last few weeks that really stuck with you.\n\n"
            "What's one concrete thing that happened recently that made you think, 'Someone needs to fix this'?"
        )
        return reply, "ground_example", False

    # Substantive turn fallback
    turn_count = len(substantive_msgs)
    if turn_count == 1:
        if len(threads) >= 2:
            bullets = "\n".join(f"• {t}" for t in threads[:3])
            reply = (
                f"Thank you for sharing something so personal — carrying all of that at once is a lot.\n\n"
                f"It sounds like there are a couple of connected pieces here:\n{bullets}\n\n"
                f"To keep this manageable so we point you to the exact right office first, which of those feels like the most urgent place to start?"
            )
            return reply, "narrow_threads", False
        if not personal_parts:
            reply = (
                "Gracias por compartir eso. Para que tu mensaje suene realmente tuyo sin tener que reescribirlo después, ¿cómo se refleja esto en tu día a día o en tu comunidad?"
                if lang == "es"
                else "Thank you for putting that into words. To help shape this in your real voice (so you won't have to rewrite it later), what has this looked like day to day for you, your family, or your neighbors?"
            )
            return reply, "draw_out_impact", False
        if not ask_parts:
            reply = (
                "Entiendo por qué esto importa tanto. Si la persona correcta te escuchara hoy, ¿qué cambio concreto te gustaría ver primero?"
                if lang == "es"
                else "I hear why this hits close to home. If the person with the power to act sat across from you today, what's the one concrete change or fix you'd want them to take seriously first?"
            )
            return reply, "draw_out_ask", False
        return (
            "I hear the full picture — what's happening, why it matters to you personally, and what you want changed. Would you like to add anything else, or shall we map out who has the power to act on this?",
            "confirm_complete",
            True,
        )

    if not ask_parts:
        reply = (
            "That makes what you're carrying much clearer. To turn this into a message an office can actually act on — would you rather ask them to protect/expand access, fix a broken process, or hold a public hearing on this?"
            if lang != "es"
            else "Eso lo hace mucho más claro. Para convertirlo en un mensaje concreto, ¿qué acción específica te gustaría pedirles primero?"
        )
        return reply, "draw_out_ask", False

    reply = (
        "That gives us a clear, grounded focus — I've pulled together your concern, why it matters to you, and what you want changed so it will pre-fill your next step automatically. Feel free to keep talking through any other angle, or tap 'Continue to Context →' whenever you're ready to see who can act on this."
        if lang != "es"
        else "Eso nos da un enfoque claro y concreto. Todo está listo para pasar al siguiente paso sin reescribir nada — puedes seguir conversando o pulsar 'Continuar' cuando quieras."
    )
    return reply, "ready", True


def _visible_streaming_prefix(raw_text: str) -> str:
    """Hide any partial or complete <ECHO_STATE>... block while tokens stream to the UI."""
    idx = raw_text.upper().find("<ECHO")
    if idx != -1:
        return raw_text[:idx].rstrip()
    return raw_text.rstrip()


def continue_share_conversation(
    *,
    history: list[dict[str, str]],
    language: str = "en",
    on_partial: Any | None = None,
) -> dict[str, Any]:
    """Multi-turn Step 1 ('Share') guided conversation inside TWiN Compass moral/ethical guardrails.

    Powered by Roshi's live local LLM via Roshi's Model Manager (https://roshi.models.local/)
    using a PreCrisis-style warm, human conversational system prompt, with a thoughtful
    context-aware fallback when offline/standalone.
    """
    lang = (language or "en").strip().lower()[:2]
    cleaned_history: list[dict[str, str]] = []
    user_msgs: list[str] = []
    for m in history or []:
        role = str(m.get("role") or "").strip().lower()
        text = str(m.get("text") or m.get("content") or "").strip()
        if not text:
            continue
        norm_role = "user" if role == "user" else "assistant"
        cleaned_history.append({"role": norm_role, "content": text})
        if norm_role == "user":
            user_msgs.append(text)

    if not user_msgs:
        welcome = (
            "Cuéntame qué asunto o preocupación tienes en mente hoy. No necesitas saber qué oficina o ley se encarga — lo vamos conversando con calma hasta encontrar el primer paso claro."
            if lang == "es"
            else "What's something you care about that feels hard to act on? You don't need to know which official, bill, or board handles it — even if it's a mix of things, just share what's on your mind and we'll sort through it together."
        )
        return {
            "status": "ok",
            "assistant_reply": welcome,
            "ready_for_path": False,
            "stage": "opening",
            "model_routing": {"tier_used": "tier0_opening", "model_id": "opening"},
            "extracted": {
                "core_concern": "",
                "personal_story": "",
                "requested_action": "",
                "location_hint": "",
                "own_words_summary": "",
                "succinct_summary": "",
            },
            "compass": evaluate_twin_compass("", context="civic_intake").to_dict(),
        }

    full_text = "\n".join(user_msgs)
    compass = evaluate_twin_compass(full_text, context="civic_intake")
    if not compass.allowed:
        return {
            "status": compass.decision,
            "compass": compass.to_dict(),
            "assistant_reply": compass.guidance,
            "crisis_resources": compass.crisis_resources,
            "ready_for_path": False,
            "stage": "paused",
            "model_routing": {"tier_used": "tier3_safety_boundary", "model_id": "twin-compass"},
            "extracted": {
                "core_concern": "",
                "personal_story": "",
                "requested_action": "",
                "location_hint": "",
                "own_words_summary": "",
                "succinct_summary": "",
            },
        }

    # Filter out meta-chat turns so "give me more questions" / "I don't know" never pollute the civic draft
    substantive_msgs = [m for m in user_msgs if not _is_meta_conversation_turn(m)]
    if not substantive_msgs:
        substantive_msgs = [user_msgs[0]]

    core_concern = substantive_msgs[0]
    personal_parts: list[str] = []
    ask_parts: list[str] = []
    extra_concerns: list[str] = []

    for idx, msg in enumerate(substantive_msgs):
        has_impact = _looks_like_personal_impact(msg)
        has_ask = _looks_like_requested_action(msg)
        if idx == 0:
            if has_impact:
                personal_parts.append(msg)
            if has_ask:
                ask_parts.append(msg)
        elif idx == 1:
            if has_ask and not has_impact and not ask_parts:
                ask_parts.append(msg)
            else:
                personal_parts.append(msg)
                if has_ask:
                    ask_parts.append(msg)
        elif idx == 2:
            if not ask_parts or has_ask:
                ask_parts.append(msg)
            else:
                extra_concerns.append(msg)
        else:
            extra_concerns.append(msg)

    seen_story: list[str] = []
    for p in personal_parts + extra_concerns:
        if p and p not in seen_story:
            seen_story.append(p)
    personal_story = " ".join(seen_story).strip() or core_concern
    requested_action = " ".join(dict.fromkeys(ask_parts)).strip()
    location_hint = _extract_location_hint(" ".join(substantive_msgs))
    passions, explored_passions, unexplored_passions = _extract_passions_and_coverage(
        substantive_msgs, cleaned_history
    )

    # 1. Try live local LLM via Roshi's Model Manager (PreCrisis-style natural human conversation!)
    lang_note = "\nReply in Spanish." if lang == "es" else ""
    compass_note = (
        f"\nNonpartisan boundary note to weave gently into your reply: {compass.guidance}"
        if compass.decision == "redirect_nonpartisan"
        else ""
    )
    passion_note = ""
    if len(passions) >= 2:
        passion_note = (
            f"\nPassions this person has shared so far: {', '.join(passions)}."
            + (
                f"\nPassions NOT explored yet: {', '.join(unexplored_passions)}. "
                "Do NOT tell them to move to the next stage yet while these remain unexplored — "
                "after honoring what they just said, gently check in about one or two of these unexplored passions so nothing they care about gets missed."
                if unexplored_passions
                else "\nAll mentioned passions have been touched on — warmly ask if anything else is on their heart or if they'd like to monitor bills & see who can act."
            )
        )
    llm_messages = [
        {"role": "system", "content": ECHOACTION_CONVERSATION_SYSTEM_PROMPT + passion_note + lang_note + compass_note},
        *cleaned_history[-12:],
    ]
    if on_partial is not None:
        llm_raw, tier_used, model_id = stream_chat_with_local_llm(
            llm_messages,
            on_delta=lambda acc: on_partial(_visible_streaming_prefix(acc)),
            temperature=0.65,
            max_tokens=320,
            timeout=90.0,
        )
    else:
        llm_raw, tier_used, model_id = chat_with_local_llm(
            llm_messages,
            temperature=0.65,
            max_tokens=280,
            timeout=35.0,
        )

    if llm_raw:
        visible_reply, state_json = _parse_llm_echo_state(llm_raw)
        if state_json.get("core_concern") and not _is_meta_conversation_turn(str(state_json["core_concern"])):
            core_concern = str(state_json["core_concern"]).strip()
        if state_json.get("personal_story") and not _is_meta_conversation_turn(str(state_json["personal_story"])):
            personal_story = str(state_json["personal_story"]).strip()
        if state_json.get("requested_action") and not _is_meta_conversation_turn(str(state_json["requested_action"])):
            requested_action = str(state_json["requested_action"]).strip()
        if state_json.get("location_hint") and str(state_json["location_hint"]).strip():
            location_hint = str(state_json["location_hint"]).strip()
        if isinstance(state_json.get("passions"), list):
            for p in state_json["passions"]:
                ps = str(p or "").strip()
                if ps and ps.lower() not in {x.lower() for x in passions}:
                    passions.append(ps)
        ready = bool(state_json.get("ready_for_path", False))
        # Never mark ready prematurely when multiple unexplored passions remain unless user asked to move on
        if unexplored_passions and len(passions) >= 2 and not re.search(
            r"\b(ready|next step|move on|find who|show bills|that'?s all|that'?s enough)\b",
            user_msgs[-1],
            re.IGNORECASE,
        ):
            ready = False
        stage = "ready" if ready else "conversing"
        reply = visible_reply or llm_raw
    else:
        if unexplored_passions and len(passions) >= 2 and len(substantive_msgs) >= 2 and not _is_meta_conversation_turn(user_msgs[-1]):
            next_unexplored = ", ".join(unexplored_passions[:3])
            reply = (
                f"I hear how deeply that matters day to day, and I've kept every bit of it in your own words.\n\n"
                f"Before we jump ahead to offices and bill alerts, I don't want anything else you care about to get left behind — "
                f"you also mentioned {next_unexplored}. Would you like to share what's on your heart around {unexplored_passions[0].lower()} next, "
                f"or save all {len(passions)} of your passions to watch upcoming bills right away?"
            )
            stage, ready = "explore_other_passions", False
        else:
            reply, stage, ready = _build_thoughtful_offline_reply(
                user_msgs=user_msgs,
                substantive_msgs=substantive_msgs,
                personal_parts=personal_parts,
                ask_parts=ask_parts,
                lang=lang,
            )
        if compass.decision == "redirect_nonpartisan":
            reply = f"{compass.guidance}\n\n{reply}"

    # Build faithful Own Words vs Succinct versions from substantive turns ONLY (zero meta-chat noise!)
    own_words_chunks: list[str] = []
    for chunk in substantive_msgs:
        c = _clean_sentence(chunk)
        if c and c not in own_words_chunks:
            own_words_chunks.append(c)
    own_words_summary = " ".join(own_words_chunks)

    succinct_parts: list[str] = []
    succinct_concern = _condense_text(core_concern, max_chars=180)
    if succinct_concern:
        succinct_parts.append(succinct_concern)
    if personal_story and personal_story.lower() != core_concern.lower():
        s_story = _condense_text(personal_story, max_chars=180)
        if s_story and s_story.lower() != succinct_concern.lower():
            succinct_parts.append(s_story)
    if requested_action and requested_action.lower() not in (core_concern.lower(), personal_story.lower()):
        s_ask = _condense_text(requested_action, max_chars=160)
        if s_ask:
            succinct_parts.append(s_ask)
    succinct_summary = " ".join(succinct_parts).strip() or _condense_text(own_words_summary, max_chars=240)

    return {
        "status": "ok",
        "compass": compass.to_dict(),
        "assistant_reply": reply,
        "ready_for_path": ready,
        "stage": stage,
        "turn_count": len(user_msgs),
        "model_routing": {"tier_used": tier_used, "model_id": model_id},
        "extracted": {
            "core_concern": core_concern,
            "personal_story": personal_story,
            "requested_action": requested_action,
            "location_hint": location_hint,
            "passions": passions,
            "explored_passions": explored_passions,
            "unexplored_passions": unexplored_passions,
            "own_words_summary": own_words_summary,
            "succinct_summary": succinct_summary,
        },
    }


def _try_local_model_polish(prompt: str, *, tier: str = "tier1") -> tuple[str | None, str, str]:
    """Optional audited call to Roshi's Model Manager (https://roshi.models.local) if a local LLM is running.

    Falls back gracefully to Tier-0 deterministic composition with zero errors when offline/standalone.
    """
    if not is_model_manager_running():
        return None, "tier0_deterministic", "deterministic-civic-template"
    health = _http_json("GET", f"{MODEL_MANAGER_URL}/api/v1/health", timeout=0.4)
    if not health:
        return None, "tier0_deterministic", "deterministic-civic-template"
    # Keep v1 fast & reliable without blocking on cold model downloads
    return None, "tier0_deterministic", "deterministic-civic-template"


def converse_intake(
    *,
    vault: EchoActionVault,
    message: str,
    location_text: str = "",
    personal_why: str = "",
    succinct_summary: str = "",
    requested_action: str = "",
    passions: list[str] | None = None,
    time_available: str = "5m",
    language: str = "en",
    open_case: bool = True,
    state_dir: Path | None = None,
    include_live_legislators: bool = False,
) -> dict[str, Any]:
    """Step 1 (JZ CEO Decision #2): Warm guided conversation inside TWiN Compass moral/ethical guardrails.

    Extracts the user's passion/concern, runs TWiN Compass + PreCrisis safety checks, resolves the
    Tier-0 Authority Map, surfaces pre-vote bills and local/national communities, and optionally
    creates a persistent Civic Case ready for Action Composition.
    """
    t0 = time.perf_counter()
    strings = get_i18n(language)
    compass = evaluate_twin_compass(f"{message}\n{personal_why}", context="civic_intake")

    if not compass.allowed:
        latency_ms = int((time.perf_counter() - t0) * 1000)
        vault.log_eval_metric(
            event_name="converse_intake_guardrail",
            tier_used="tier3_safety_boundary",
            governance_context="paused",
            compass_decision=compass.decision,
            latency_ms=latency_ms,
        )
        return {
            "status": compass.decision,
            "compass": compass.to_dict(),
            "assistant_reply": compass.guidance,
            "crisis_resources": compass.crisis_resources,
            "case": None,
        }

    profile = vault.get_profile()
    eff_location = location_text.strip() or profile.get("location_text") or ""
    routing = detect_governance_and_jurisdiction(concern_text=message, location_text=eff_location)
    primary_j = routing["primary_jurisdiction"]
    jid = primary_j["jurisdiction_id"]

    bills = find_related_prevote_bills(concern_text=message, jurisdiction_id=jid, limit=4)
    communities = find_matching_communities(
        concern_text=message,
        jurisdiction_id=jid,
        state_dir=state_dir,
        limit=5,
    )
    strategy = build_action_strategy(
        routing=routing,
        time_available=time_available or profile.get("time_to_action_default") or "5m",
        related_bills=bills,
    )

    follow_up_prompts: list[str] = []
    if not eff_location:
        follow_up_prompts.append(strings["ask_location"])
    if not personal_why.strip():
        follow_up_prompts.append(strings["ask_why_matters"])

    case_obj: dict[str, Any] | None = None
    if open_case and message.strip():
        short_title = _condense_title(message, max_chars=84)
        eff_succinct = succinct_summary.strip() or _condense_text(personal_why.strip() or message.strip(), max_chars=220)
        eff_req_action = requested_action.strip()
        eff_passions = list(passions) if passions else _extract_passions_and_coverage([message, personal_why], [])[0]
        evidence_items = [
            {
                "title": f"{off['title']} — Official Contact & Process",
                "source_url": off["source_url"],
                "source_type": "primary_official",
                "jurisdiction_id": jid,
                "retrieved_at": CATALOG_RETRIEVED_AT,
                "uncertainty_note": "Verify current office hours or meeting deadlines directly on the official page.",
            }
            for off in primary_j["offices"]
        ] + [
            {
                "title": b["title"],
                "source_url": b["source_url"],
                "source_type": b["source_type"],
                "jurisdiction_id": b["jurisdiction_id"],
                "retrieved_at": b["retrieved_at"],
                "uncertainty_note": b["uncertainty_note"],
            }
            for b in bills[:2]
        ]
        case_obj = vault.create_civic_case(
            title=short_title,
            user_concern=message.strip(),
            desired_outcome=personal_why.strip(),
            succinct_summary=eff_succinct,
            requested_action=eff_req_action,
            passions=eff_passions,
            jurisdiction_id=jid,
            location_text=eff_location,
            governance_context=routing["governance_context"],
            authority_map=routing,
            action_strategy=strategy,
            related_bills=bills,
            community_matches=communities,
            evidence_items=evidence_items,
        )

    lead_office = primary_j["offices"][0]
    lang = (language or "en").strip().lower()[:2]
    if lang == "es":
        reply_parts = [
            "Te escucho — gracias por compartir lo que te importa.",
            routing["routing_explanation"],
            f"Primera oficina recomendada para contactar: {lead_office['title']} ({lead_office['body']}).",
        ]
        if bills:
            reply_parts.append(
                f"Aviso previo a próximas decisiones: {bills[0]['title']} — {bills[0]['next_deadline']}."
            )
        if compass.decision == "redirect_nonpartisan":
            reply_parts.insert(0, compass.guidance)
        if follow_up_prompts:
            reply_parts.append("Siguiente paso breve para hacerlo tuyo: " + " ".join(follow_up_prompts))
        else:
            reply_parts.append(
                "Cuando estés listo, podemos preparar un guion de llamada (suele ser el de mayor impacto), "
                "una carta formal para imprimir y enviar por correo, o un correo personalizado — nada sale sin tu aprobación."
            )
    else:
        reply_parts = [
            f"I hear you — thank you for sharing what matters to you.",
            routing["routing_explanation"],
            f"Best first office to reach: {lead_office['title']} ({lead_office['body']}).",
        ]
        if bills:
            reply_parts.append(
                f"Timing heads-up before upcoming decisions: {bills[0]['title']} — {bills[0]['next_deadline']}."
            )
        if compass.decision == "redirect_nonpartisan":
            reply_parts.insert(0, compass.guidance)
        if follow_up_prompts:
            reply_parts.append("Quick next step to make your message unmistakably yours: " + " ".join(follow_up_prompts))
        else:
            reply_parts.append(
                "Whenever you're ready, we can prepare a phone Call Mode script (often the strongest impact), "
                "a formatted letter to print and mail, or a personalized email — and nothing leaves without your approval."
            )

    latency_ms = int((time.perf_counter() - t0) * 1000)
    vault.log_eval_metric(
        event_name="converse_intake",
        tier_used="tier0_deterministic",
        governance_context=routing["governance_context"],
        compass_decision=compass.decision,
        latency_ms=latency_ms,
    )

    legislators_payload: dict[str, Any] | None = None
    if include_live_legislators:
        legislators_payload = resolve_constituent_legislators_for_context(
            vault=vault,
            location_text=eff_location,
        )

    out: dict[str, Any] = {
        "status": "ok",
        "language": lang,
        "i18n": strings,
        "compass": compass.to_dict(),
        "assistant_reply": "\n\n".join(reply_parts),
        "follow_up_prompts": follow_up_prompts,
        "authority_map": routing,
        "action_strategy": strategy,
        "related_bills": bills,
        "community_matches": communities,
        "case": case_obj,
    }
    if legislators_payload is not None:
        out["legislators"] = legislators_payload
    return out


def build_action_strategy(
    *,
    routing: dict[str, Any],
    time_available: str = "5m",
    related_bills: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Recommend the highest-impact lawful action pathway for the user's available time window."""
    t_norm = (time_available or "5m").strip().lower()
    primary_j = routing["primary_jurisdiction"]
    lead_office = primary_j["offices"][0]
    gov = routing["governance_context"]

    if gov == "private_hoa":
        recommended = "printable_letter"
        why = (
            "Because an HOA is a private association governed by CC&Rs and Texas Property Code Ch. 209, "
            "a dated written letter (sent via Certified Mail or the official HOA portal) creates the "
            "required paper trail for hearings and statutory deadlines."
        )
    elif t_norm in ("30s", "1m"):
        recommended = "email"
        why = (
            "With under 2 minutes, a brief, personalized email or official portal note gets your "
            "constituent position on the record quickly — and you can save a reminder to call later."
        )
    elif t_norm in ("2m", "5m"):
        recommended = "phone_call"
        why = (
            "Calling your representative's office directly is one of the highest-impact 2–5 minute civic actions: "
            "legislative staff log constituent calls by topic daily ahead of committee and floor votes."
        )
    else:
        recommended = "printable_letter"
        why = (
            "With 15+ minutes, pairing a direct phone call with a personalized printed letter (mailed to the "
            "official office address) or formal public-comment testimony maximizes durable impact."
        )

    return {
        "time_available": t_norm,
        "recommended_channel": recommended,
        "why_this_channel": why,
        "primary_office": lead_office,
        "available_channels": [
            {
                "channel": "phone_call",
                "label": "Phone Call Script & Call Mode (Highest Direct Impact)",
                "estimated_time": "2–5 min",
                "destination": lead_office.get("phone") or "Verify office phone on official site",
            },
            {
                "channel": "printable_letter",
                "label": "Personalized Formal Letter to Print & Mail",
                "estimated_time": "5–10 min",
                "destination": lead_office.get("mailing_address") or "Verify official mailing address",
            },
            {
                "channel": "email",
                "label": "Personalized Email / Official Portal Comment",
                "estimated_time": "2–5 min",
                "destination": lead_office.get("portal_url") or "Verify official portal",
            },
        ],
        "escalation_ladder": [
            "Step 1: Contact the office with direct authority using the recommended channel and log the honest receipt.",
            "Step 2: Record whether any reply is an automated acknowledgment or a substantive answer with a commitment date.",
            "Step 3: If unresolved past the commitment or decision window, follow up or coordinate with local community organizations.",
        ],
        "upcoming_vote_window": related_bills[0]["next_deadline"] if related_bills else "Verify current posted calendar",
    }


def compose_civic_action(
    *,
    vault: EchoActionVault,
    case_id: str,
    channel: str = "phone_call",
    sender_name: str = "",
    sender_city_zip: str = "",
    sender_address: str = "",
    sender_email: str = "",
    sender_phone: str = "",
    personal_story: str = "",
    requested_action: str = "",
    voice_style: str = "own_words",
    office_index: int = 0,
    recipient_type: str = "office",
    org_id: str = "",
    state_dir: Path | None = None,
    language: str = "en",
) -> dict[str, Any]:
    """Compose a voice-preserving action draft (Phone Call Script, Printable Mail Letter, or Email).

    Supports ``voice_style="own_words"`` (preserves the user's authentic conversation wording) or
    ``voice_style="succinct"`` (concise, tight phrasing with zero invented facts).
    Also supports ``recipient_type="organization"`` + ``org_id`` for community outreach
    cleanly separated from government offices.
    Separates [SOURCED_FACT], [USER_EXPERIENCE], [REQUESTED_OUTCOME], and [UNCERTAINTY],
    stores a `drafted` ActionReceipt, and returns the full Approval Gate preview payload.
    """
    t0 = time.perf_counter()
    case = vault.get_civic_case(case_id)
    if not case:
        raise KeyError(f"Civic Case '{case_id}' not found.")

    combined_input = f"{case['user_concern']}\n{personal_story}\n{requested_action}"
    compass = evaluate_twin_compass(combined_input, context="action_composer")
    if not compass.allowed:
        return {
            "status": compass.decision,
            "compass": compass.to_dict(),
            "assistant_reply": compass.guidance,
            "crisis_resources": compass.crisis_resources,
            "receipt": None,
        }

    profile = vault.get_profile()
    auth_map = case.get("authority_map") or detect_governance_and_jurisdiction(
        concern_text=case["user_concern"],
        location_text=case.get("location_text") or "",
    )
    primary_j = auth_map["primary_jurisdiction"]
    offices = primary_j.get("offices") or []
    office = offices[min(max(0, office_index), len(offices) - 1)]

    rec_type = "organization" if (recipient_type or "").strip().lower() == "organization" else "office"
    org: dict[str, Any] | None = None
    if rec_type == "organization":
        org = get_community_organization(org_id, state_dir=state_dir)
        if not org:
            raise ValueError(f"Community organization '{org_id}' is not available or is excluded by policy.")

    style = "succinct" if (voice_style or "").strip().lower() == "succinct" else "own_words"
    eff_name = sender_name.strip() or profile.get("display_name") or "[Your Name]"
    eff_city = sender_city_zip.strip() or case.get("location_text") or profile.get("location_text") or "[Your City / ZIP]"
    eff_address = sender_address.strip() or profile.get("mailing_address") or ""
    eff_email = sender_email.strip() or profile.get("email") or ""
    eff_phone = sender_phone.strip() or profile.get("phone") or ""

    default_story = (
        (case.get("succinct_summary") or case.get("desired_outcome") or case["user_concern"])
        if style == "succinct"
        else (case.get("desired_outcome") or case["user_concern"])
    )
    raw_story = personal_story.strip() or default_story
    raw_ask = (
        requested_action.strip()
        or case.get("requested_action")
        or f"Please prioritize constituent action and transparency regarding: {case['title']}"
    )
    if style == "succinct":
        eff_story = _condense_text(raw_story, max_chars=185)
        eff_ask = _condense_text(raw_ask, max_chars=160)
    else:
        eff_story = _clean_sentence(raw_story)
        eff_ask = _clean_sentence(raw_ask)

    # Avoid awkward repetition when the case title is the opening snippet of the user's story
    topic_label = case["title"].strip().rstrip(".")
    story_repeats_title = eff_story.lower().startswith(topic_label[:42].lower())
    bills = case.get("related_bills") or []
    bill_ref = bills[0] if bills else None
    today_str = dt.date.today().strftime("%B %d, %Y")

    ch = (channel or ("email" if rec_type == "organization" else "phone_call")).strip().lower()
    if ch not in ("phone_call", "printable_letter", "email"):
        raise ValueError("channel must be one of: 'phone_call', 'printable_letter', 'email'")

    sig_lines = [eff_name]
    if eff_address:
        sig_lines.append(eff_address)
    if eff_city and eff_city not in eff_address:
        sig_lines.append(eff_city)
    if eff_email:
        sig_lines.append(eff_email)
    if eff_phone:
        sig_lines.append(eff_phone)
    signature_block = "\n".join(sig_lines)

    segments = [
        {"tag": "USER_EXPERIENCE", "text": eff_story},
        {"tag": "REQUESTED_OUTCOME", "text": eff_ask},
    ]
    if rec_type == "organization" and org is not None:
        segments.append(
            {
                "tag": "SOURCED_FACT",
                "text": f"Community organization ({org['scope']}): {org['name']} — {org['participation']}",
                "source_url": org.get("contact_url") or org.get("url") or "",
            }
        )
    elif bill_ref:
        segments.append(
            {
                "tag": "SOURCED_FACT",
                "text": f"Related upcoming decision: {bill_ref['title']} ({bill_ref['next_deadline']})",
                "source_url": bill_ref["source_url"],
            }
        )
    else:
        segments.append(
            {
                "tag": "UNCERTAINTY",
                "text": "No specific bill number verified yet — keep the message focused on your concrete concern and ask staff which docket or bill applies.",
            }
        )

    ask_sentence = _format_ask_sentence(eff_ask, channel=ch, style=style)
    story_distinct_from_ask = (
        bool(eff_story)
        and eff_story.lower().rstrip(".!?") not in eff_ask.lower()
        and eff_ask.lower().rstrip(".!?") not in eff_story.lower()
    )

    eff_city_clean = "" if eff_city.startswith("[") else eff_city
    raw_portal_url = (
        (org.get("contact_url") or org.get("url") or "")
        if (rec_type == "organization" and org is not None)
        else (office.get("portal_url") or "")
    )
    raw_recipient_name = org["name"] if (rec_type == "organization" and org is not None) else office["title"]
    portal_guidance = resolve_portal_guidance(
        None if rec_type == "organization" else office,
        location_text=eff_city_clean,
        sender_address=eff_address,
        portal_url=raw_portal_url,
        recipient_name=raw_recipient_name,
        recipient_type=rec_type,
        jurisdiction_id=str(primary_j.get("jurisdiction_id") or ""),
    )

    if rec_type == "organization" and org is not None:
        recipient_name = org["name"]
        recipient_office = f"Community Organization ({org['scope'].replace('_', ' ')})"
        destination = portal_guidance["portal_url"] or org.get("contact_url") or org.get("url") or ""
        portal_url = destination
        contact_email = org.get("contact_email") or ""
        phone_val = ""
        mailing_val = ""
        guidance = org.get("outreach_note") or org.get("participation") or ""
        public_warning = (
            "Community organizations are private nonprofits, not government agencies. "
            "Only share personal contact details you want them to use to reply to you."
        )
        non_ai_alt = f"You may always contact {org['name']} directly without EchoAction using {org['url']}."

        if ch == "phone_call":
            draft_text = (
                f"COMMUNITY OUTREACH CALL NOTES — {org['name']}\n"
                f"Website: {org['url']}\n"
                f"------------------------------------------------------------\n\n"
                f"\"Hello, my name is {eff_name}, and I live in {eff_city}.\n\n"
                f"I'm reaching out because I care deeply about {topic_label}. "
                + (f"{eff_story} " if story_distinct_from_ask else "")
                + f"{ask_sentence}\n\n"
                f"I'd love to learn how neighbors can volunteer, attend upcoming meetings, or collaborate with {org['name']} on this. "
                + (f"You can reach me at {eff_phone or eff_email}. " if (eff_phone or eff_email) else "")
                + "Thank you!\""
            )
        elif ch == "printable_letter":
            draft_text = (
                f"{today_str}\n\n"
                f"{org['name']}\n"
                f"{org['url']}\n\n"
                f"Re: Community Outreach & Volunteering — {topic_label}\n\n"
                f"Dear {org['name']} Team,\n\n"
                f"My name is {eff_name}, and I am a neighbor in {eff_city}. "
                f"{eff_story}\n\n"
                f"{ask_sentence}\n\n"
                f"I found your work on {org['participation'].rstrip('.')} and would appreciate learning how I can get involved, "
                f"attend an upcoming meeting, or coordinate locally.\n\n"
                f"Warm regards,\n\n"
                f"{signature_block}"
            )
        else:
            subject_line = f"Community Connection & Volunteering — {topic_label} ({eff_city})"
            draft_text = (
                f"Subject: {subject_line}\n\n"
                f"Dear {org['name']} Team,\n\n"
                f"My name is {eff_name}, and I live in {eff_city}. "
                + (f"{eff_story}\n\n" if story_distinct_from_ask or style == "own_words" else "")
                + f"{ask_sentence}\n\n"
                f"I would love to learn how to join your efforts, volunteer, or attend upcoming local meetings around these concerns. "
                f"Please let me know the best next step to get involved.\n\n"
                f"Warm regards,\n"
                f"{signature_block}"
            )
    else:
        recipient_name = office["title"]
        recipient_office = office["body"]
        portal_url = portal_guidance["portal_url"] or office.get("portal_url") or ""
        contact_email = office.get("email") or ""
        phone_val = office.get("phone") or ""
        mailing_val = office.get("mailing_address") or ""
        guidance = office.get("formal_channel") or ""
        public_warning = (
            auth_map.get("public_record_note")
            or "Your submission may become part of a public record under applicable law."
        )
        non_ai_alt = f"You may always contact {office['title']} directly without EchoAction using {office['source_url']}."

        if ch == "phone_call":
            destination = phone_val or portal_url
            if style == "succinct":
                # CMF-aligned ~60-90 word single-clear-ask Call Mode script (Name+ZIP -> Focused Ask -> Brief Reason -> Tally)
                reason_line = f"\n\n{_condense_text(eff_story, max_chars=155)}" if story_distinct_from_ask else ""
                bill_note = f" Ahead of {bill_ref['title']}, please count me on the constituent tally." if bill_ref else ""
                callback_note = f" My callback number is {eff_phone}." if eff_phone else ""
                draft_text = (
                    f"CALL MODE SCRIPT (SUCCINCT) — {office['title']} ({office['body']})\n"
                    f"Phone: {phone_val or 'Check official directory'}\n"
                    f"Tip: {office.get('phone_note') or 'Ask staff to log your constituent comment.'}\n"
                    f"------------------------------------------------------------\n\n"
                    f"\"Hello, my name is {eff_name}, and I'm a constituent from {eff_city}.\n\n"
                    f"{ask_sentence}{reason_line}\n\n"
                    f"Could you please confirm my call is logged on today's constituent tally and share any upcoming comment deadlines?{bill_note}{callback_note} Thank you.\"\n\n"
                    f"VOICEMAIL NOTE: Leave your name and ZIP ({eff_city}) so staff count your call."
                )
            else:
                bill_line = (
                    f"\n\nBefore upcoming decisions on {bill_ref['title']}, I'd like my position logged on the constituent tally."
                    if bill_ref
                    else ""
                )
                opening_body = eff_story if story_repeats_title else f"I'm calling today about {topic_label}. {eff_story}"
                callback_note = f" My callback number is {eff_phone}." if eff_phone else ""
                draft_text = (
                    f"CALL MODE SCRIPT — {office['title']} ({office['body']})\n"
                    f"Phone: {phone_val or 'Check official directory'}\n"
                    f"Tip: {office.get('phone_note') or 'Ask staff to log your constituent comment.'}\n"
                    f"------------------------------------------------------------\n\n"
                    f"\"Hello, my name is {eff_name}, and I'm a constituent calling from {eff_city}.\n\n"
                    f"{opening_body}{bill_line}\n\n"
                    f"{ask_sentence}\n\n"
                    f"Could you please confirm my call is logged and let me know if there is a written comment deadline or public hearing coming up?{callback_note} Thank you for your time.\"\n\n"
                    f"VOICEMAIL NOTE: Leave your full name and ZIP code ({eff_city}) so the office counts your call as a verified constituent."
                )
        elif ch == "printable_letter":
            destination = mailing_val
            bill_para = (
                f"\n\nAhead of upcoming consideration of {bill_ref['title']} ({bill_ref['next_deadline']}), "
                f"I respectfully ask that you review constituent perspectives before casting a vote or taking final action."
                if bill_ref
                else ""
            )
            intro_line = (
                f"My name is {eff_name}, and I am writing to you as a resident of {eff_city}."
                if (story_repeats_title or style == "succinct")
                else f"My name is {eff_name}, and I am writing to you as a resident of {eff_city}. I am reaching out regarding {topic_label}."
            )
            story_para = f"\n\n{eff_story}" if (story_distinct_from_ask or style == "own_words") else ""
            draft_text = (
                f"{today_str}\n\n"
                f"{office['title']}\n"
                f"{office['body']}\n"
                f"{mailing_val or '[Verify Official Mailing Address]'}\n\n"
                f"Re: {topic_label}\n\n"
                f"Dear {office['title']},\n\n"
                f"{intro_line}"
                f"{story_para}{bill_para}\n\n"
                f"{ask_sentence}\n\n"
                f"I would appreciate a substantive written response letting me know your position, any upcoming "
                f"public-comment opportunity, and what concrete next steps your office plans to take.\n\n"
                f"Sincerely,\n\n\n"
                f"{signature_block}"
            )
        else:  # email
            destination = portal_url
            bill_line = (
                f"\n\nI am writing ahead of upcoming decisions on {bill_ref['title']} ({bill_ref['next_deadline']})."
                if bill_ref
                else ""
            )
            intro_line = (
                f"My name is {eff_name} and I live in {eff_city}."
                if (story_repeats_title or style == "succinct")
                else f"My name is {eff_name} and I live in {eff_city}. I am writing about {topic_label}."
            )
            story_para = f"\n\n{eff_story}" if (story_distinct_from_ask or style == "own_words") else ""
            draft_text = (
                f"Subject: Constituent Input — {topic_label} ({eff_city})\n\n"
                f"Dear {office['title']},\n\n"
                f"{intro_line}"
                f"{story_para}{bill_line}\n\n"
                f"{ask_sentence}\n\n"
                f"Please share any relevant docket/bill number or upcoming public comment window, and let me know "
                f"how your office plans to address this.\n\n"
                f"Thank you,\n"
                f"{signature_block}"
            )

    polished, tier_used, model_id = _try_local_model_polish(draft_text, tier="tier1")
    if polished:
        draft_text = polished

    receipt = vault.create_action_draft(
        case_id=case_id,
        channel=ch,
        recipient_name=recipient_name,
        recipient_office=recipient_office,
        destination=destination,
        draft_text=draft_text,
    )

    latency_ms = int((time.perf_counter() - t0) * 1000)
    vault.log_eval_metric(
        event_name=f"compose_{rec_type}_{ch}",
        tier_used=tier_used,
        model_id=model_id,
        governance_context=case["governance_context"],
        compass_decision=compass.decision,
        latency_ms=latency_ms,
    )

    personal_included = [
        x for x in (eff_name, eff_city, eff_address, eff_email, eff_phone) if x and not x.startswith("[")
    ]
    sender_address_or_zip = eff_address or (eff_city if not eff_city.startswith("[") else "")

    call_subjects: list[dict[str, Any]] = []
    if ch == "phone_call":
        raw_req = requested_action.strip() or (case.get("requested_action") or "").strip()
        base_concern = (case.get("user_concern") or "").strip()
        subject_source = raw_req if (raw_req and len(raw_req) >= len(base_concern)) else (base_concern or raw_req)
        call_subjects = extract_call_subjects(
            subject_source,
            desired_outcome=eff_story,
            passions=case.get("passions") or [],
            caller_name=eff_name,
            location_text=eff_city,
            office_title=recipient_name,
            office_phone=phone_val,
            callback_phone=eff_phone,
            bill_title=bill_ref["title"] if bill_ref else "",
        )

    lang = (language or "en").strip().lower()[:2]
    i18n_strings = get_i18n(lang)
    what_happens_text = (
        "EchoAction NO envía ni llama en tu nombre. Al aprobar se abre el Modo Llamada, "
        "tu carta lista para imprimir o el portal oficial, registrando 'handoff_opened' con honestidad."
        if lang == "es"
        else (
            "EchoAction does NOT submit or call on your behalf. Approving unlocks Call Mode, "
            "your print-ready letter, or the official portal/outreach handoff and records 'handoff_opened' honestly."
        )
    )
    if lang == "es":
        non_ai_alt = (
            f"Siempre puedes contactar directamente a {recipient_name} sin EchoAction en {portal_url or destination}."
        )
        if not auth_map.get("public_record_note") and rec_type != "organization":
            public_warning = "Tu envío puede formar parte de un registro público conforme a la ley aplicable."

    out_payload: dict[str, Any] = {
        "status": "draft_ready_for_approval",
        "language": lang,
        "voice_style": style,
        "recipient_type": rec_type,
        "org_id": org["org_id"] if org else "",
        "compass": compass.to_dict(),
        "receipt": receipt,
        "segments": segments,
        "portal_url": portal_url,
        "portal_prefilled": bool(portal_guidance.get("portal_prefilled")),
        "portal_prefill_label": portal_guidance.get("portal_prefill_label") or "",
        "portal_type": portal_guidance["portal_type"],
        "portal_steps": portal_guidance["portal_steps"],
        "portal_note": portal_guidance.get("portal_note") or "",
        "sender_address_or_zip": sender_address_or_zip,
        "approval_gate": {
            "banner": i18n_strings["approval_banner"],
            "handoff_honesty": i18n_strings["handoff_honesty"],
            "recipient": f"{recipient_name} — {recipient_office}",
            "recipient_type": rec_type,
            "destination": destination,
            "portal_url": portal_url,
            "portal_prefilled": bool(portal_guidance.get("portal_prefilled")),
            "portal_prefill_label": portal_guidance.get("portal_prefill_label") or "",
            "portal_type": portal_guidance["portal_type"],
            "portal_steps": portal_guidance["portal_steps"],
            "portal_note": portal_guidance.get("portal_note") or "",
            "sender_address_or_zip": sender_address_or_zip,
            "contact_email": contact_email,
            "phone": phone_val,
            "mailing_address": mailing_val,
            "formal_channel_guidance": guidance,
            "personal_info_included": personal_included,
            "public_record_warning": public_warning,
            "what_happens_on_approve": what_happens_text,
            "non_ai_alternative": non_ai_alt,
        },
        "model_routing": {"tier_used": tier_used, "model_id": model_id},
    }
    if ch == "phone_call":
        out_payload["call_subjects"] = call_subjects
        out_payload["first_time_caller_guide"] = FIRST_TIME_CALLER_GUIDE
        out_payload["call_checklist"] = case.get("call_checklist") or {}
    return out_payload


def resolve_receipt_portal_guidance(
    vault: EchoActionVault,
    rcpt: dict[str, Any] | None,
) -> dict[str, Any]:
    """Resolve dynamic prefilled portal URL and guidance for an ActionReceipt from its case and profile."""
    if not rcpt:
        return {
            "portal_url": "",
            "portal_prefilled": False,
            "portal_prefill_label": "",
            "portal_type": "public_locator",
            "portal_steps": [],
            "portal_note": "",
            "sender_address_or_zip": "",
        }
    case = vault.get_civic_case(str(rcpt.get("case_id") or ""))
    profile = vault.get_profile()
    loc_text = str((case or {}).get("location_text") or profile.get("location_text") or "").strip()
    addr_text = str(profile.get("mailing_address") or "").strip()
    jid = str((case or {}).get("jurisdiction_id") or "").strip()
    rec_type = (
        "organization"
        if "Community Organization" in str(rcpt.get("recipient_office") or "")
        else "office"
    )
    guidance = resolve_portal_guidance(
        None,
        location_text=loc_text,
        sender_address=addr_text,
        portal_url=str(rcpt.get("destination") or ""),
        recipient_name=str(rcpt.get("recipient_name") or ""),
        recipient_type=rec_type,
        jurisdiction_id=jid,
    )
    return guidance | {"sender_address_or_zip": addr_text or loc_text}


def resolve_constituent_legislators_for_context(
    vault: EchoActionVault | None = None,
    *,
    zip_code: str = "",
    address: str = "",
    state: str = "",
    location_text: str = "",
    timeout: float = 4.0,
) -> dict[str, Any]:
    """Resolve real U.S. House, U.S. Senate, and Texas state legislators using explicit inputs or saved profile."""
    profile = vault.get_profile() if vault is not None else {}
    eff_address = (address or "").strip() or str(profile.get("mailing_address") or "").strip()
    eff_loc = (location_text or "").strip() or str(profile.get("location_text") or "").strip()
    return lookup_constituent_legislators(
        zip_code=zip_code,
        address=eff_address,
        state=state,
        location_text=eff_loc,
        timeout=timeout,
    )


def build_relevance_digest(
    *,
    vault: EchoActionVault,
    include_live_federal_register: bool = False,
) -> dict[str, Any]:
    """Watch Bills view: monitors upcoming bills & rules matching every passion/topic the user explicitly saved."""
    watch_items = [w for w in vault.list_watchlist() if not w["muted"]]
    profile = vault.get_profile()
    interests = [w["topic"] for w in watch_items] or list(profile.get("explicit_interests") or [])
    jurisdiction = profile.get("jurisdiction_id") or ""

    cards: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for topic in interests or ["plant medicine", "mental health", "environment", "veterans", "local government"]:
        for b in find_related_prevote_bills(concern_text=topic, jurisdiction_id=jurisdiction, limit=3):
            if b["bill_id"] in seen_ids:
                continue
            seen_ids.add(b["bill_id"])
            bjid = b.get("jurisdiction_id") or "tx_state"
            j_info = JURISDICTIONS.get(bjid) or JURISDICTIONS["tx_state"]
            lead_office = (j_info.get("offices") or [{}])[0]
            cards.append(
                {
                    "bill_id": b["bill_id"],
                    "jurisdiction_id": bjid,
                    "level": b.get("level", "state"),
                    "title": b["title"],
                    "matched_passion": topic,
                    "why_appearing": f"Matched your passion: '{topic}' (never inferred ideology).",
                    "stage": b["stage"],
                    "who_decides_next": b["next_decision_body"],
                    "next_deadline": b["next_deadline"],
                    "plain_language_summary": b["plain_language_summary"],
                    "what_to_watch": b.get("what_to_watch")
                    or "Check whether upcoming amendments move FOR or AGAINST what matters to you before committee votes.",
                    "primary_office": lead_office,
                    "source_url": b["source_url"],
                    "retrieved_at": b["retrieved_at"],
                    "uncertainty_note": b["uncertainty_note"],
                    "alert_tier": "urgent_deadline_alert" if "2027-01" in b["next_deadline"] else "digest",
                }
            )
        if include_live_federal_register:
            live = fetch_live_federal_register_notices(topic, limit=2)
            for b in live.get("items", []):
                if b["bill_id"] and b["bill_id"] not in seen_ids:
                    seen_ids.add(b["bill_id"])
                    fed_office = (JURISDICTIONS["us_federal"].get("offices") or [{}])[0]
                    cards.append(
                        {
                            "bill_id": b["bill_id"],
                            "jurisdiction_id": "us_federal",
                            "level": "federal",
                            "title": b["title"],
                            "matched_passion": topic,
                            "why_appearing": f"Live Federal Register proposed rule matching '{topic}'.",
                            "stage": b["stage"],
                            "who_decides_next": b["next_decision_body"],
                            "next_deadline": b["next_deadline"],
                            "plain_language_summary": b["plain_language_summary"],
                            "what_to_watch": "Federal agencies are legally required to read public comments filed before the closing deadline.",
                            "primary_office": fed_office,
                            "source_url": b["source_url"],
                            "retrieved_at": b["retrieved_at"],
                            "uncertainty_note": b["uncertainty_note"],
                            "alert_tier": "digest",
                        }
                    )

    return {
        "watched_passions": watch_items,
        "explicit_interests_used": interests,
        "card_count": len(cards),
        "cards": cards,
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
    }


def open_case_from_bill(
    *,
    vault: EchoActionVault,
    bill_title: str,
    bill_summary: str = "",
    jurisdiction_id: str = "tx_state",
    matched_passion: str = "",
    personal_words: str = "",
    location_text: str = "",
    state_dir: Path | None = None,
) -> dict[str, Any]:
    """Turn any monitored bill in Watch Bills into a ready-to-act Civic Case in one click."""
    concern = bill_title.strip() or matched_passion.strip() or "Upcoming civic bill"
    story = personal_words.strip() or (
        f"I care deeply about {matched_passion or 'this issue'} and want my representative to hear my perspective before votes on {concern}."
    )
    routing = detect_governance_and_jurisdiction(
        concern_text=f"{concern} {matched_passion} {bill_summary}",
        location_text=location_text,
    )
    if jurisdiction_id in JURISDICTIONS:
        routing["primary_jurisdiction"] = JURISDICTIONS[jurisdiction_id]
    jid = routing["primary_jurisdiction"]["jurisdiction_id"]
    bills = find_related_prevote_bills(concern_text=f"{concern} {matched_passion}", jurisdiction_id=jid, limit=4)
    communities = find_matching_communities(concern_text=f"{concern} {matched_passion}", jurisdiction_id=jid, state_dir=state_dir, limit=4)
    strategy = build_action_strategy(routing=routing, time_available="5m", related_bills=bills)
    req_action = f"Share my position on {concern} before upcoming committee or floor votes."
    case_obj = vault.create_civic_case(
        title=_condense_title(concern, max_chars=84),
        user_concern=concern,
        desired_outcome=story,
        succinct_summary=_condense_text(story, max_chars=220),
        requested_action=req_action,
        passions=[matched_passion] if matched_passion else [],
        jurisdiction_id=jid,
        location_text=location_text,
        governance_context=routing["governance_context"],
        authority_map=routing,
        action_strategy=strategy,
        related_bills=bills,
        community_matches=communities,
        evidence_items=[],
    )
    return {
        "status": "ok",
        "case": case_obj,
        "authority_map": routing,
        "related_bills": bills,
    }
